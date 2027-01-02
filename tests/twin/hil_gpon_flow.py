#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""HW NAT towards GPON on the EN7523 QEMU twin, full image from NAND:
PLOAM to O5, OMCI, PPPoE on VLAN 226, then a connection from a LAN client that the
driver binds in the PPE with the GEM port and T-CONT the OMCI service gave it.

Checked: frames the PPE sends are the same as those of the CPU path (VLAN,
PPPoE session, NAT, checksums) and carry the right GEM; the downstream direction
never leaves the CPU path; leaving O5 and the end of the PPPoE session stop
the PPE before the next packet, and the flow comes back afterwards.

Needs a twin with ppe-learn and the OLT simulator of the
twin. MODEL-TESTED only.

usage: hil_gpon_flow.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND"""
import argparse, json, os, re, select, socket, struct, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf

REMOTE, WAN = "100.64.226.1", "100.64.226.2"


class Wan(threading.Thread):
    """Between the twin and the OLT simulator: passes everything on, but answers
    UDP itself and keeps those frames."""

    def __init__(self, path, olt):
        super().__init__(daemon=True)
        self.srv = socket.socket(socket.AF_UNIX); self.srv.bind(path); self.srv.listen(1)
        self.olt, self.seen, self.reply = olt, [], True
        self.other = None                       # a test that wants to look first
        self.twin, self.omci = None, []         # to send as the OLT; what the ONU sent on the OMCC

    def run(self):
        a, _ = self.srv.accept()
        self.twin = a
        b = socket.socket(socket.AF_UNIX); b.connect(self.olt)
        buf = b""
        while True:
            r, _, _ = select.select([a, b], [], [])
            if b in r:
                d = b.recv(65536)
                if not d:
                    return
                a.sendall(d)
            if a in r:
                d = a.recv(65536)
                if not d:
                    return
                buf += d
                while len(buf) >= 12:
                    n, m0, m1 = struct.unpack("<III", buf[:12])
                    if len(buf) < 12 + n:
                        break
                    f, whole, buf = buf[12:12 + n], buf[:12 + n], buf[12 + n:]
                    # VLAN, PPPoE session, IPv4, UDP
                    if self.other and self.other(m0, m1, f):
                        pass
                    elif f[12:14] == b"\x81\0" and f[16:18] == b"\x88\x64" and f[24:26] == b"\0\x21" and f[35] == 17:
                        self.seen.append((m0, m1, f))
                        if self.reply:
                            ip = f[26:26 + struct.unpack("!H", f[28:30])[0]]
                            sp, dp = struct.unpack("!HH", ip[20:24])
                            p = hf.udp(REMOTE, WAN, dp, sp, ip[28:])
                            g = f[6:12] + f[:6] + f[12:22] + struct.pack("!H", len(p) + 2) + b"\0\x21" + p
                            a.sendall(struct.pack("<III", len(g), 257 << 14, 2 << 20 | 0x7fff) + g)
                    else:
                        if len(f) >= 10 and f[3] in (0x0a, 0x0b):
                            self.omci.append(f)
                        b.sendall(whole)


class Pon(threading.Thread):
    """The same for the PON side (lines of JSON), to send PLOAM as the OLT"""

    def __init__(self, path, olt):
        super().__init__(daemon=True)
        self.srv = socket.socket(socket.AF_UNIX); self.srv.bind(path); self.srv.listen(1)
        self.olt, self.twin = olt, None

    def run(self):
        a, _ = self.srv.accept()
        b = socket.socket(socket.AF_UNIX); b.connect(self.olt)
        self.twin = a
        while True:
            for x, y in ((a, b), (b, a)):
                if select.select([x], [], [], 0.01)[0]:
                    d = x.recv(65536)
                    if not d:
                        return
                    y.sendall(d)


def ctrl(path, cmd):
    s = socket.socket(socket.AF_UNIX); s.settimeout(5); s.connect(path)
    s.sendall((json.dumps({"cmd": cmd}) + "\n").encode())
    return json.loads(s.recv(4096).decode() or "{}")


class Full(hf.Guest):
    def setup(self, one_port):
        self.srv, self.sent = "lan1", 0
        for _ in range(20):
            self.k += 1; self.buf = ""
            os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)):
                return
        raise SystemExit("FAIL: no shell on the console")


def bring_up(a, accel=True):
    """boot, identity, light: returns when the ONU is in O5 with its services.
    accel=False leaves the firewall, the LAN and the offload switches as the image sets them"""
    td = tempfile.mkdtemp()
    p = {n: os.path.join(td, n) for n in ("olt", "wan", "ctrl", "proxy", "pon", "cow", "bob")}
    bob = bytearray(512); bob[0x15c] = bob[0x170] = 3          # synthetic optics ID
    open(p["bob"], "wb").write(bob)
    olt = subprocess.Popen([sys.executable, "-u", a.olt, "--full-gpon", "--keep-los", "--serve", p["olt"],
                            "--wan-sock", p["wan"], "--ctrl-sock", p["ctrl"], "--onu-id", "87"],
                           stdout=open(os.path.join(td, "olt.log"), "w"), stderr=subprocess.STDOUT)
    while not all(os.path.exists(p[n]) for n in ("olt", "wan", "ctrl")):
        time.sleep(0.1)
    wan = Wan(p["proxy"], p["wan"]); wan.start()
    wan.pon = Pon(p["pon"], p["olt"]); wan.pon.start()
    a.machine = "en7523-gw040ns,pdidr=2,hir=12,nand-image=%s,cow-file=%s,bob-file=%s" % (a.nand, p["cow"], p["bob"])
    g = Full(a, ["-global", "en7523-xpon.olt-sock=" + p["pon"], "-global", "en7523-eth.wan-sock=" + p["proxy"]])

    def o5(secs=60):
        """O5 with the services provisioned"""
        end = time.time() + secs
        while time.time() < end:
            t = g.sh("omcictl status")
            if re.search(r"state:\s*5\b", t) and re.search(r"agent-operational:\s*1\b", t):
                return True
            g.pump(1)
        return False

    for _ in range(40):
        if "N=0" not in g.sh("echo N=$(logread | grep -c 'init complete')") and \
           "state:" in g.sh("omcictl status 2>&1"):
            break
        g.pump(3)
    g.pump(10)
    for c in ("dmesg -n 1; mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null; true",
              "/etc/init.d/firewall stop; ip link set lan1 nomaster; ip addr flush dev lan1; ip link set lan1 up",
              "ip addr add 192.168.50.1/24 dev lan1; echo 1 > /proc/sys/net/ipv4/ip_forward",
              "uci set omci.main.serial=TWIN00000001; uci set omci.main.vendor_id=TWIN; "
              "uci set omci.main.olt_profile=generic; uci commit omci",
              "echo 1 > /sys/module/phy_airoha_xpon/parameters/en7523_allow_ext_preamble; omcictl apply; ip link set eth1 up",
              "echo 3 > %s/en7523_offload; echo 1 > %s/en7523_hw_offload; echo ON=$?" % (hf.P, hf.P)):
        if accel or c.startswith(("dmesg", "uci", "echo 1 > /sys/module/phy")):
            g.sh(c)
    # the agent restarts the MAC with the new identity: light only after that
    for _ in range(30):
        if "N=0" not in g.sh("echo N=$(dmesg | grep -c 'applied runtime GPON identity')"):
            break
        g.pump(2)
    g.pump(6)
    ctrl(p["ctrl"], "restore")
    if not o5():
        why = g.sh("omcictl status; ip link show eth1; dmesg | tail -30")
        g.close(); olt.kill()
        raise SystemExit("FAIL: no O5 with services\n" + why +
                         open(os.path.join(td, "olt.log")).read()[-3000:])
    return g, wan, olt, p, o5


def session(g, ok, dial=True, devs="lan1, eth1"):
    """PPPoE on VLAN 226, NAT and a flowtable with the offload flag, one client on lan1"""
    ppp = ("ip link add link eth1 name eth1.226 type vlan id 226 2>/dev/null; ip link set eth1.226 up; "
           "(pppd plugin pppoe.so eth1.226 user twin password twin noauth nodetach nodefaultroute noipdefault "
           "lcp-echo-interval 0 >/tmp/ppp.log 2>&1 &); for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do "
           "ip -4 addr show 2>/dev/null | grep -q 100.64.226.2 && break; sleep 1; done; echo UP=$(ip -4 addr show | grep -c 100.64.226.2)")
    ok(not dial or "UP=1" in g.sh(ppp, 40), "no PPPoE session: " + g.buf[-300:])
    rules = ("nft flush ruleset; printf 'table inet t {\n flowtable f { hook ingress priority 0; devices = { " + devs + " }; "
             "flags offload; }\n chain c_forward { type filter hook forward priority 0; meta l4proto udp flow add @f; }\n "
             "chain c_nat { type nat hook postrouting priority 100; ip saddr 192.168.50.0/24 masquerade; }\n }' | nft -f -; echo NFT=$?")
    ok("NFT=0" in g.sh(rules), "nft: " + g.buf[-300:])
    for _ in range(10):
        g.put((b"\xff" * 6 + hf.CMAC + b"\x08\x06" + struct.pack("!HHBBH", 1, 0x800, 6, 4, 1) + hf.CMAC +
               socket.inet_aton(hf.CIP) + b"\0" * 6 + socket.inet_aton("192.168.50.1")).ljust(60, b"\0"))
        if g.pump(1, lambda: hf.CMAC in g.gw):
            break
    else:
        raise SystemExit("FAIL: no ARP reply\n" + g.sh("ip addr; ip neigh; logread | tail -20"))


def main():
    ap = argparse.ArgumentParser()
    for o in ("qemu", "olt", "kernel", "dtb", "nand"):
        ap.add_argument("--" + o, required=True)
    a = ap.parse_args()
    a.one_port = True
    errs = []
    ok = lambda c, w: hf.expect(errs, c, w)
    g, wan, olt, p, o5 = bring_up(a)
    try:
        session(g, ok)

        def shot(i=0, n=40):
            """one request; (frame on the GPON side or None, reply seen at the client)"""
            wan.seen.clear(); g.rx.clear()
            g.send(hf.CMAC, hf.udp(hf.CIP, REMOTE, 45000, 9000, bytes([i & 255]) * n))
            r = g.recv(hf.CMAC, 1.0)
            return (wan.seen[-1] if wan.seen else None), r is not None and r[9] == 17 and r[-n:] == bytes([i & 255]) * n    # UDP: an ICMP error has it inside too

        def bound():
            for i in range(25):
                h = g.hits(); s = shot(i)
                if g.hits() > h:
                    return s
                g.pump(0.3)

        first = shot()
        ok(first[0] and first[1], "no answer over the CPU path")
        s = bound()
        ok(s, "the upstream flow was never bound")
        if s and first[0]:
            cpu, ppe = first[0][2], s[0][2]
            ok(ppe[:24] == cpu[:24], "L2 of the PPE differs: %s / %s" % (ppe[:26].hex(), cpu[:26].hex()))
            ok(ppe[24:26] == cpu[24:26] and ppe[38:50] == cpu[38:50], "addresses or ports differ")
            ip = ppe[26:]
            ok(hf.csum(ip[:20]) == 0 and ip[8] == cpu[26 + 8] == 63, "IP header")
            ok(hf.csum(ip[12:20] + struct.pack("!BBH", 0, 17, len(ip) - 20) + ip[20:]) == 0, "UDP checksum")
            ok(s[0][0] >> 16 == 257, "GEM %d" % (s[0][0] >> 16))
            bind_line = g.sh("grep 'etype=0101' /sys/kernel/debug/ppe/bind | head -n 1")
            m_ib2 = re.search(r"ib2=([0-9a-fA-F]{8})", bind_line)
            ok(bool(m_ib2) and (int(m_ib2.group(1), 16) & 0x1f) == 1,
               "GPON upstream IB2_NBQ must equal T-CONT 1, got: %s" % bind_line.strip())
            m_lan = re.search(r"([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})",
                              g.sh("cat /sys/class/net/lan1/address"))
            lan_mac_raw = m_lan.group(1).replace(":", "").lower() if m_lan else ""
            accel_mac = g.sh("grep '^fe_lan_mac ' /sys/kernel/debug/ppe/en7523_accel").strip()
            m_lm = re.search(r"fe_lan_mac ([0-9a-f]{6}):([0-9a-f]{6})-([0-9a-f]{6})", accel_mac)
            ok(bool(m_lm) and len(lan_mac_raw) == 12 and m_lm.group(1) == lan_mac_raw[:6]
               and int(m_lm.group(2), 16) <= int(lan_mac_raw[6:], 16) <= int(m_lm.group(3), 16),
               "FE_LAN_MAC must cover lan1 MAC %s, got: %s" % (lan_mac_raw, accel_mac))
            h = g.hits()
            ok(all(all(shot(i)) for i in range(30)), "answers missing on the bound flow")
            ok(g.hits() - h == 30, "%d of 30 upstream packets through the PPE (downstream must not be)" % (g.hits() - h))
        st = g.stats()
        ok(st["bound"] == 1 and st["bound_gpon_upstream"] == 1 and st["ingress_reject"] >= 1, "counters: %s" % dict(st))
        print("  bound: gpon_upstream=%d ingress_reject=%d" % (st["bound_gpon_upstream"], st["ingress_reject"]))

        # 50 ms without light: shorter than the driver's poll, the ONU stays in O5
        ctrl(p["ctrl"], "popup_loss"); g.pump(4)
        ok(o5(), "no O5 after a short loss of signal")
        ok(g.stats()["fault"] == 0 and bound(), "the flow did not survive a short loss of signal")

        q = g.stats()["quiesce_events"]
        ctrl(p["ctrl"], "los"); g.pump(2)
        ok(g.stats()["quiesce_events"] > q, "leaving O5 did not stop the PPE")
        h = g.hits()
        for i in range(5):
            shot(i)
        ok(g.hits() == h, "the PPE forwards without O5")
        ctrl(p["ctrl"], "restore")
        ok(o5(), "no O5 after the signal came back")

        ok(all(shot()) and bound(), "no bound flow before the end of the PPPoE session")
        g.sh("killall pppd; sleep 2")
        h = g.hits()
        for i in range(5):
            shot(i)
        ok(g.hits() == h, "the PPE uses a PPPoE session that has ended")
        st = g.stats()
        ok(st["fault"] == 0 and st["orphan_bind"] == 0 and st["bound"] == 0, "at the end: %s" % dict(st))
        ok("N=0" in g.sh("echo N=$(dmesg | grep -cE 'Oops|BUG|WARNING')"), "kernel log: " + g.sh("dmesg | grep -A12 -E 'Oops|BUG|WARNING' | head -40"))
    finally:
        g.close(); olt.kill(); errs += hf.KLOG
    print("%s GPON upstream flow%s" % ("FAIL" if errs else "PASS", "".join("\n  - " + e for e in errs)))
    print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
