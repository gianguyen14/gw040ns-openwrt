#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Downloads of a Wi-Fi client through the PPE and the CPU port (en7523_wifi_cpu) on the
EN7523 QEMU twin, full image: PPPoE on GPON, the real mac80211 with two simulated access
points in the bridge (mac80211_hwsim) and a client in a namespace of its own.

Checked: off by default; every answer from 1 to 1400 bytes arrives as it was sent, all of them
rewritten by the PPE; the client moves to the other access point and the same entry
goes on; switched off, a renamed address and a bridge that is down lose or use nothing
of the old entries; TCP downloads with the kernel's own TCP, several at a time, some cut off
half way. --split hands every frame to the CPU in several buffers.

Needs qemu-ppe-downstream.patch, the OLT simulator, mac80211_hwsim.ko and likemt76.ko for the
kernel of the image and wsta (wifi/, static). No radio, no mt76: MODEL-TESTED only.

usage: hil_wifi_ppe.py --qemu Q --olt olt_sim.py --kernel Image --dtb DTB --nand NAND --hwsim KO --like KO --wsta BIN [--split] [--ap] [--roam]"""
import argparse, gzip, hashlib, os, re, socket, struct, sys, time, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf

ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand", "hwsim", "like", "wsta"):
    ap.add_argument("--" + o, required=True)
ap.add_argument("--split", action="store_true")
ap.add_argument("--ap", action="store_true", help="a Wi-Fi driver that lets the flowtable name the access point itself; not that of the board")
ap.add_argument("--roam", action="store_true", help="only: a client moves while HW NAT for Wi-Fi is off, with the flowtables fw4 makes")
a = ap.parse_args(); a.one_port = True
if a.split:
    a.twin = ("-global", "en7523-eth.ppe-cpu-split=on")
errs = []


def ok(c, w):
    print("  %s %s" % ("ok  " if c else "FAIL", w), flush=True)
    if not c:
        errs.append(w)
    return c


class Web:
    """A web server on the other side of the PPPoE session: GET /N gives N bytes. Just enough TCP."""

    def __init__(self, wan):
        self.wan, self.c, self.sent, self.again = wan, {}, 0, 0

    def body(self, n):
        return (bytes(range(251)) * (n // 251 + 1))[:n]

    def out(self, k, flags, seq, data=b"", opt=b""):
        c = self.c[k]; t = struct.pack("!HHIIBBHHH", 80, k, seq & 0xffffffff, c["ack"], (5 + len(opt) // 4) << 4, flags, 65535, 0, 0) + opt + data
        q = hf.ip4(gf.REMOTE, gf.WAN, 6, hf.l4sum(gf.REMOTE, gf.WAN, 6, t, 16))
        f = c["l2"] + struct.pack("!H", len(q) + 2) + b"\0\x21" + q
        self.wan.twin.sendall(struct.pack("<III", len(f), 257 << 14, 2 << 20 | 0x7fff) + f)

    def push(self, k):
        c = self.c[k]
        while c["next"] < len(c["data"]) and c["next"] - c["una"] < min(c["win"], 24 * 1452):
            d = c["data"][c["next"]:c["next"] + 1452]; self.out(k, 0x18, c["isn"] + 1 + c["next"], d); c["next"] += len(d); self.sent += 1
        if c["data"] and c["una"] == len(c["data"]):
            self.out(k, 0x11, c["isn"] + 1 + c["una"])

    def frame(self, m0, m1, f):
        now = time.time()
        for k, c in list(self.c.items()):               # nothing heard: from the last byte that was acknowledged
            if c["data"] and c["una"] < len(c["data"]) and now - c["t"] > 0.6:
                c["next"], c["t"] = c["una"], now; self.again += 1; self.push(k)
        if f[12:14] != b"\x81\0" or f[16:18] != b"\x88\x64" or f[24:26] != b"\0\x21" or f[35] != 6:
            return False
        ip = f[26:26 + struct.unpack("!H", f[28:30])[0]]; t = ip[20:]
        k, dp, seq, ack, off, fl, win = struct.unpack("!HHIIBBH", t[:16]); data = t[(off >> 4) * 4:]
        if fl & 2:
            self.c[k] = dict(isn=zlib.crc32(t) & 0xffffff, ack=seq + 1 & 0xffffffff, una=0, next=0, data=b"", win=win, t=now, dup=0, req=b"", l2=f[6:12] + f[:6] + f[12:22])
            self.out(k, 0x12, self.c[k]["isn"], opt=struct.pack("!BBH", 2, 4, 1452)); return True
        c = self.c.get(k)
        if not c:
            return True
        if fl & 4:
            del self.c[k]; return True
        una = (ack - c["isn"] - 1) & 0xffffffff; c["win"] = win
        if una <= len(c["data"]) + 1:
            una = min(una, len(c["data"]))
            c["dup"] = c["dup"] + 1 if una == c["una"] and c["data"] and not data else 0
            if una > c["una"]:
                c["t"] = now
            c["una"] = max(c["una"], una)
        if data and seq == c["ack"]:
            c["ack"] = seq + len(data) & 0xffffffff; c["req"] += data
            if b"\r\n\r\n" not in c["req"]:           # wget sends it in pieces
                self.out(k, 0x10, c["isn"] + 1); return True
            n = int(c["req"].split(b"/", 2)[1].split()[0])
            c["data"] = b"HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n" % n + self.body(n); c["t"] = now
        if c["dup"] == 3:
            c["next"] = c["una"]; self.again += 1
        if fl & 1 and c["una"] == len(c["data"]):
            c["ack"] = seq + 1 & 0xffffffff; self.out(k, 0x10, c["isn"] + 2 + len(c["data"])); del self.c[k]; return True
        self.push(k); return True


g, wan, olt, p, o5 = gf.bring_up(a)
cpu_hits = lambda: len(re.findall("PPE_TRACE cpu-hit", g.trace()))
par = lambda n, v: "RC=0" in g.sh("echo %s > %s/%s; echo RC=$?" % (v, hf.P, n))


def push(path, to):
    raw = open(path, "rb").read(); b = gzip.compress(raw); g.sh("rm -f %s %s.gz" % (to, to))
    for i in range(0, len(b), 768):         # several lines at a time
        g.sh("\n".join("printf '%s' >> %s.gz" % ("".join("\\%03o" % c for c in b[j:j + 96]), to) for j in range(i, min(i + 768, len(b)), 96)))
    ok("S=%d" % len(raw) in g.sh("gunzip %s.gz; echo S=$(wc -c < %s)" % (to, to)), "copied " + os.path.basename(path))


def echo(n, size=0):
    m = re.search(r"GOOD=(\d+) BAD=(\d+)", g.sh("/tmp/wsta in $S /tmp/wsta echo %d %d %s 9000" % (n, size, gf.REMOTE), 30 + 2 * n))
    return (int(m[1]), int(m[2])) if m else (-1, -1)


def join(ssid):
    """like a real client: scan again when the access point was not heard"""
    for n in range(1, 6):
        t = g.sh("/tmp/wsta in $S iw dev wsta disconnect; /tmp/wsta in $S iw dev wsta connect -w %s; sleep 1" % ssid, 40)
        if ssid in g.sh("/tmp/wsta in $S iw dev wsta link"):
            return True
        print("  note: try %d to join %s: %s" % (n, ssid, " ".join(t.split())[-160:]))
    return False


try:
    push(a.wsta, "/tmp/wsta"); push(a.hwsim, "/tmp/hwsim.ko"); push(a.like, "/tmp/like.ko")
    g.sh("chmod +x /tmp/wsta; for m in cfg80211 mac80211; do modprobe $m; done; insmod /tmp/hwsim.ko radios=3; %s; sleep 2" % ("true" if a.ap else "insmod /tmp/like.ko"))
    phys = re.findall(r"^(phy\d+)", g.sh("ls /sys/class/ieee80211"), re.M) or re.findall(r"phy\d+", g.sh("ls -1 /sys/class/ieee80211"))
    if not ok(len(phys) >= 3, "three simulated radios: %s" % phys):
        raise SystemExit(g.sh("dmesg | tail -20; lsmod | grep 80211"))
    g.sh("wifi down; killall hostapd wpad wpa_supplicant; sleep 1; for i in $(iw dev | awk '$1==\"Interface\"{print $2}'); do iw dev $i del; done")
    g.sh("ip link add br-w type bridge; ip link set br-w address 02:00:00:00:aa:01; ip addr add 192.168.60.1/24 dev br-w; ip link set br-w up")
    for i in (0, 1):
        g.sh("iw phy %s interface add ap%d type __ap; printf 'interface=ap%d\\nbridge=br-w\\nssid=twin%d\\nhw_mode=g\\nchannel=%d\\n' > /tmp/h%d; hostapd -B /tmp/h%d"
             % (phys[i], i, i, i, 1 + 10 * i, i, i))
    g.sh("(/tmp/wsta hold > /tmp/pid &) ; sleep 1; S=$(sed -n 's/PID=//p' /tmp/pid); iw phy %s interface add wsta type managed; iw phy %s set netns $S" % (phys[2], phys[2]))
    g.sh("N='/tmp/wsta in '$S; $N ip link set lo up; $N ip link set wsta up; $N ip addr add 192.168.60.2/24 dev wsta; $N ip route add default via 192.168.60.1")
    if not ok(join("twin0"), "the client is associated"):
        raise SystemExit(g.sh("iw dev; brctl show; dmesg | tail -20"))
    bad = lambda c, w: c or ok(False, w)
    gf.session(g, bad)
    g.sh("nft add rule inet t c_nat ip saddr 192.168.60.0/24 masquerade")
    ok(echo(3, 100)[0] == 3, "answers over the CPU path: " + g.buf.strip()[-60:])

    if a.roam:
        for devs in ("lan1, eth1", "lan1, eth1, br-w", "lan1, eth1, ap0, ap1"):
            join("twin0"); gf.session(g, bad, dial=False, devs=devs); g.sh("nft add rule inet t c_nat ip saddr 192.168.60.0/24 masquerade")
            r = echo(20); join("twin1"); r2 = echo(20)
            ok(r == (20, 0) and r2[0] >= 18, "flowtable of %s: %d of 20 answers, after moving %d" % (devs, r[0], r2[0]))
        raise SystemExit
    par("en7523_gpon_dir", 3); echo(5, 100); st = g.stats()
    ok(st["wifi_cpu_prepared"] == 0 and not cpu_hits(), "default: no flow to Wi-Fi is offloaded")
    ok(not par("en7523_wifi_cpu", 2) and par("en7523_wifi_cpu", 1), "switched on, 2 is refused")

    gf.session(g, bad, dial=False, devs="lan1, eth1, ap0, ap1"); g.sh("nft add rule inet t c_nat ip saddr 192.168.60.0/24 masquerade")
    for _ in range(10):
        echo(4, 100)
        if cpu_hits():
            break
        g.pump(0.5)
    st = g.stats(); ok(cpu_hits() and st["wifi_cpu_prepared"] >= 1, "the download is bound in the PPE")
    h, x = cpu_hits(), st["wifi_cpu_xmit"]
    r = echo(200); st = g.stats()
    ok(r == (200, 0), "200 answers of 1 to 1400 bytes: %d right, %d wrong" % r)
    ok(cpu_hits() - h == 200 and st["wifi_cpu_xmit"] - x == 200 and not st["wifi_cpu_drop"],
       "all through the PPE: %d, sent on by the driver: %d" % (cpu_hits() - h, st["wifi_cpu_xmit"] - x))
    ok(st["bound_gpon_downstream"] == 1 and st["bound_gpon_upstream"] == 0, "bound: down 1, up 0 (Wi-Fi upload stays on the CPU)")

    ok(join("twin1"), "the client moves to the other access point"); h = cpu_hits()
    r = echo(50); ok(r[0] >= 49 and not r[1] and cpu_hits() - h >= 49, "the same entry goes on: %d of 50" % r[0])

    # the address of the bridge changes: the old entry must not be sent anywhere
    x = g.stats()["wifi_cpu_xmit"]; g.sh("ip link set br-w address 02:00:00:00:aa:02"); echo(2, 100)
    st = g.stats(); ok(st["wifi_cpu_xmit"] == x or st["quiesce_events"], "address of the bridge changed: nothing sent with the old one")
    g.sh("ip link set br-w address 02:00:00:00:aa:01; sleep 1")
    g.sh("ip link set br-w down"); g.sh("ip link set br-w up; $N ip neigh flush all; sleep 2")
    r = echo(20); ok(r[0] >= 18, "bridge down and up while bound: the client has its answers again: %d of 20" % r[0])

    # TCP: what a speed test is made of
    web = Web(wan); wan.other = web.frame; st0 = g.stats(); h = cpu_hits()
    g.sh("nft add rule inet t c_forward meta l4proto tcp flow add @f; rm -f /tmp/w.*")
    size = 600000; want = hashlib.sha256(web.body(size)).hexdigest()
    for r in (1, 2):
        t = g.sh("for i in 1 2 3 4; do (/tmp/wsta in $S wget -q -O - http://%s/%d | sha256sum > /tmp/w.$i) & done; wait; cat /tmp/w.*; rm /tmp/w.*" % (gf.REMOTE, size), 120)
        n = t.count(want); ok(n == 4, "round %d: 4 downloads of %d bytes at the same time, %d right" % (r, size, n))
    d = cpu_hits() - h; ok(d > web.sent * 0.7, "%d of %d TCP segments through the PPE, %d sent twice" % (d, web.sent, web.again))
    g.sh("for i in 1 2 3; do /tmp/wsta in $S wget -q -O /dev/null http://%s/9000000 & x=$!; sleep 2; kill -9 $x; done" % gf.REMOTE, 60)
    t = g.sh("/tmp/wsta in $S wget -q -O - http://%s/%d | sha256sum" % (gf.REMOTE, size), 60)
    ok(want in t, "three cut off half way, the next one is right")
    for _ in range(30):
        if g.stats()["bound"] <= 1:
            break
        g.pump(2)
    st = g.stats(); ok(st["bound"] <= 1 and not st["fault"] and not st["orphan_bind"], "closed connections leave the table: %d bound" % st["bound"])
    ok(not st["wifi_cpu_drop"] - st0["wifi_cpu_drop"], "nothing dropped in the driver"); wan.other = None
    ok(par("en7523_wifi_cpu", 0), "switched off"); h = cpu_hits()
    if a.ap:
        join("twin0")       # in software such a flow does not follow the client, a limit of the kernel
    r = echo(20); ok(r == (20, 0) and cpu_hits() == h, "all over the CPU path: %d of 20" % r[0])
    st = g.stats(); ok(not st["fault"] and not st["orphan_bind"], "no fault, no stale entry")
except SystemExit as e:
    if e.code:
        ok(False, str(e.code))
finally:
    g.close(); olt.kill(); errs += hf.KLOG
    for e in hf.KLOG: print("  - " + e)
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
sys.exit(1 if errs else 0)
