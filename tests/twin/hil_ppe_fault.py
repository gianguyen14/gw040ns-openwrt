#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""gw040ns-accel in the full image on the EN7523 QEMU twin with its own network and
firewall configuration: PPPoE over GPON, a LAN client behind NAT. What becomes of
the connection when HW NAT is tried on a PPE whose SRAM port behaves like PORT?

  works, timeout-read, timeout-table-late
          always answers; does not for reads with EN=0; does not with the SRAM table
          off, which is on after a reset. HW NAT must run, and go away again
  dead-read
          reads are never answered: enable must fail, the connection must stay
  timeout, timeout-table, timeout-both, dead
          not even the writes at probe are answered: locked from the boot on

--boot-en the engine runs from the boot on and both GDMs send to it, as read on hardware; a
          packet that is sent to it while it is stopped is lost (that part is a guess)
--mixed   the packet classes of GDM1 and GDM2 do not all have the same port when HW NAT is
          tried: unicast on the PPE, the rest partly not, one class closed
--plain-twin  the twin with its patches 0001 to 0013 and nothing else: ports works, timeout,
          timeout-read, timeout-table and timeout-both only
--en-survives  with --plain-twin: the twin has its patch 0014 too, and keeps EN over the FE reset itself
--rc3     negative control: v1.3.0-rc3. With timeout-read it must show the state read on
          hardware, with timeout-table-late nearly the same after the next wipe; with the last group it does not start at all, so those
          are not what the hardware does

Wi-Fi is not part of the twin; a LAN port with the name of an access point stands in for
it where the filter of bridger is concerned. The optics of the twin report alarms, so the
preflight gets a filtered "omcictl status"; everything else is that of the image.
Registers, lost packets and the order of the register writes are taken from the twin,
not from the driver. Needs qemu-ppe-learn.patch, unless --plain-twin is given. MODEL-TESTED only; nothing here says how the port of
the SoC behaves.

usage: hil_ppe_fault.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND --port PORT [--rc3]"""
import argparse, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf

LAN = "192.168.50.1"
ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand", "port"):
    ap.add_argument("--" + o, required=True)
ap.add_argument("--rc3", action="store_true")
ap.add_argument("--boot-en", action="store_true")
ap.add_argument("--mixed", action="store_true")
ap.add_argument("--plain-twin", action="store_true")
ap.add_argument("--en-survives", action="store_true")
a = ap.parse_args()
a.one_port = True
init = gf.Full.__init__
a.keep_en = a.boot_en and a.plain_twin and not a.en_survives
props = hf.port_props(a.port, a.boot_en, not a.plain_twin)
gf.Full.__init__ = lambda s, a_, x=(): init(s, a_, [*x, *props])
errs = []
ok = lambda c, w: (print("  %s %s" % ("ok  " if c else "BAD ", w), flush=True), hf.expect(errs, c, w))
g, wan, olt, p, o5 = gf.bring_up(a, accel=False)
KEYS = ("engine", "quiesced", "fault", "bound", "bound_gpon_upstream", "last_stale", "flush_verify_fail", "wipe_retry", "flushed_entries")
ENV = "GW040NS_ACCEL_OMCICTL=/tmp/omcictl "
seq = [0]
# ports that do not answer at probe. With the engine running at boot EN is no reason for that, but
# the SRAM table is still off then
PROBE = ("timeout-table", "timeout-both", "dead") if a.boot_en else ("timeout", "timeout-table", "timeout-both", "dead")


mark = [0, 0, (0, 0), 0]


def watch():
    """from now on nothing may be sent to a stopped PPE"""
    o = g.out
    mark[:] = [len(g.trace()), o.rd(o.GLO) & 1, o.gdm(), o.drops()]


def watched(what):
    if not a.boot_en:
        return watch()          # the model lets packets through a stopped PPE then
    bad, stops = hf.on_stopped_ppe(g.trace()[mark[0]:], mark[1], mark[2])
    lost = g.out.drops() - mark[3]
    ok(not bad and not lost, "%s: PPE stopped %d times, packet classes left on it: %d, packets lost there: %d %s" % (
        what, stops, len(bad), lost, bad[:1] or ""))
    watch()


class Done(Exception):
    pass


def shot(t=1.0):
    """one request of the LAN client to the Internet: was it answered?"""
    seq[0] += 1
    d = b"%08d" % seq[0] * 5
    g.rx.clear()
    g.send(hf.CMAC, hf.udp(hf.CIP, gf.REMOTE, 45000, 9000, d))
    r = g.recv(hf.CMAC, t)
    return r is not None and r[-len(d):] == d


def traffic(what, n=30, ppe=None):
    h = g.hits(); good = sum(shot() for _ in range(n)); h = g.hits() - h
    if ppe is not None:
        ok(good == n, "%s: %d of %d answered, %d by the PPE" % (what, good, n, h))
        ok((h > 0) == ppe, "%s: the PPE %s" % (what, "forwards" if ppe else "forwards nothing"))
    return good, n, h


gap = [0]       # longest time without an answer in the last busy()


def busy(cmd, limit=120):
    """run CMD in the guest while the client keeps sending; output, exit status, seconds, answered, sent"""
    g.sh("rm -f /tmp/o /tmp/rc; (%s; echo $? > /tmp/rc) > /tmp/o 2>&1 &" % cmd)
    t0, good, n = time.time(), 0, 0
    last, gap[0] = t0, 0
    while time.time() - t0 < limit:
        for _ in range(5):
            n += 1
            if shot(0.5):
                good += 1; gap[0] = max(gap[0], time.time() - last); last = time.time()
        if g.val("cat /tmp/rc 2>/dev/null"):
            break
    out = "\n".join(l.strip() for l in g.sh("cat /tmp/o").split("\n") if "cat /tmp/o" not in l and "__E" not in l)
    return out, g.val("cat /tmp/rc"), time.time() - t0, good, n


def services(what):
    t = g.sh("omcictl status")
    ok(re.search(r"state:\s*5\b", t) and re.search(r"agent-operational:\s*1\b", t), what + ": O5, OMCI operational")
    ok(g.val("ip -4 addr show pppoe-wan | grep -c " + gf.WAN) == "1", what + ": PPPoE session up")
    ok(g.val("ping -c 2 -W 2 %s >/dev/null && echo up" % hf.CIP) in ("up", "") and lan(), what + ": LAN")


def lan():
    g.gw.pop(hf.CMAC, None)
    for _ in range(5):
        g.put((b"\xff" * 6 + hf.CMAC + b"\x08\x06" + hf.struct.pack("!HHBBH", 1, 0x800, 6, 4, 1) + hf.CMAC +
               hf.socket.inet_aton(hf.CIP) + b"\0" * 6 + hf.socket.inet_aton(LAN)).ljust(60, b"\0"))
        if g.pump(1, lambda: hf.CMAC in g.gw):
            return True
    return False


def preflight():
    """The optics and the OMCI agent of the twin report a short trouble now and then:
    refused as it should be, but not what is tested here"""
    for _ in range(8):
        r = g.sh(ENV + "gw040ns-accel preflight; echo RC=$?", 60)
        if not re.search("FAILED: (optical|EN7571|OMCI|omcictl|GPON)", r):
            break
        g.pump(3)
    return r


def enable(secs, limit=120):
    for _ in range(8):
        r = busy(ENV + "gw040ns-accel enable %s" % secs, limit)
        if not re.search("refused: (optical|EN7571|OMCI|omcictl|GPON)", r[0]):
            break
        g.pump(3)
    return r


def state():
    s = g.stats()
    print("      " + " ".join("%s=%d" % (k, s[k]) for k in KEYS), flush=True)
    return s


def fw():
    return g.val("uci get firewall.@defaults[0].flow_offloading_hw") + " " + \
        g.val("sed -n 's/.*flow_offloading_hw .\\([01]\\).*/\\1/p' /etc/config/firewall") + " " + g.val("cat %s/en7523_hw_offload" % hf.P)


try:
    for c in ("uci set network.lan.ipaddr=%s; uci set network.lan.netmask=255.255.255.0" % LAN,
              "uci set network.wan=interface; uci set network.wan.proto=pppoe; uci set network.wan.device=eth1.226",
              "uci set network.wan.username=twin; uci set network.wan.password=twin; uci set network.wan.ipv6=0",
              "uci commit network; /etc/init.d/network restart",
              "printf '#!/bin/sh\\n/usr/sbin/omcictl \"$@\" | sed \"s/bosa-alarms:.*/bosa-alarms: 0/\"\\n' > /tmp/omcictl; "
              "[ -x /usr/sbin/omcictl ] || sed -i \"s,/usr/sbin/omcictl,$(command -v omcictl),\" /tmp/omcictl; chmod +x /tmp/omcictl"):
        g.sh(c)
    for _ in range(40):
        if g.val("ip -4 addr show pppoe-wan 2>/dev/null | grep -c " + gf.WAN) == "1":
            break
        g.pump(2)
    ok(o5(), "O5 after the network restart")
    services("before")
    g.pump(5)
    traffic("software path", ppe=False)
    print("  qdiscs: " + " / ".join(re.findall(r"qdisc \w+ [^\r\n]*dev [^\r\n]*", g.sh("tc qdisc show"))[:12]))
    # bridger leaves this on the ports of the board
    g.sh("tc qdisc add dev pppoe-wan clsact; tc qdisc add dev eth1 clsact")
    r = preflight()
    print("      preflight: " + " ".join(l.strip() for l in r.split("\n") if "reflight" in l and "ENV" not in l and "echo RC" not in l))
    if a.port in PROBE:
        ok("RC=1" in r and "fault latched" in r, "locked since the probe, preflight refuses")
        ok(g.stats()["engine"] == 0 and fw().startswith("0 0"), "engine off, firewall on software")
        traffic("locked PPE", ppe=False)
        services("locked PPE")
        raise Done
    if a.rc3:
        ok("SQM/QoS active" in r, "preflight of rc3 takes the empty clsact for SQM")
        g.sh("for i in $(ls /sys/class/net); do tc qdisc del dev $i clsact 2>/dev/null; done; /etc/init.d/bridger stop; "
             "for i in $(ls /sys/class/net); do tc qdisc del dev $i clsact 2>/dev/null; done")
    else:
        ok("RC=0" in r, "preflight passes with the empty clsact")
        g.sh("tc filter add dev pppoe-wan ingress protocol all matchall action pass")
        r = preflight()
        ok("RC=1" in r and "tc filters on pppoe-wan ingress" in r, "preflight refuses a real filter")
        g.sh("tc filter del dev pppoe-wan ingress")
        # a port like that of an access point: bridger puts its program on it
        r = g.sh("ip link set lan4 down; ip link set lan4 name phy0-ap0; ip link set phy0-ap0 master br-lan; "
                 "ip link set phy0-ap0 up; sleep 1; ip link show phy0-ap0; tc qdisc show dev phy0-ap0")
        for _ in range(20):
            fl = g.sh("tc filter show dev phy0-ap0 ingress")
            if "bridger_input" in fl:
                break
            g.pump(1)
        print("      phy0-ap0: " + repr(r[-600:]))
        print("      phy0-ap0: " + repr(fl[-700:]))
        ok("bridger_input" in fl, "bridger has its filter on a bridge port that is not a LAN port")
        r = preflight()
        ok("RC=0" in r, "preflight passes with the filter of bridger: %s" % re.findall(r"preflight .*", r)[-1:])
        g.sh("tc filter add dev phy0-ap0 ingress pref 1 protocol all matchall action pass")
        r = preflight()
        ok("RC=1" in r and "tc filters on phy0-ap0 ingress" in r, "preflight refuses another filter next to that of bridger")
        g.sh("tc filter del dev phy0-ap0 ingress pref 1")

    if not a.rc3:
        ok(g.stats()["engine"] == a.boot_en and g.stats()["sw_path"] == 1, "never set up: engine as at boot, software path")
        regs = [g.out.rd(0x1fb50e00 + r) for r in range(0, 0x100, 4)]
        before = g.out.gdm()
        watch()
        # the other end of the PPPoE session answers pings, the LAN client does not
        out, rc, sec, good, n = busy("gw040ns-ppe-diag path %s" % gf.REMOTE)
        print("      path: %s" % [l for l in out.split("\n") if l])
        ok(rc == "0" and "past the PPE 2/2" in out and good >= n - 2, "path: rc=%s, %d of %d answered while the PPE is passed by" % (rc, good, n))
        wr = re.findall(r"wr off=0x(\w+) val=0x(\w+)", g.trace()[mark[0]:])
        ok({w[0] for w in wr} == {"0500", "1500"} and g.out.gdm() == before and
           regs == [g.out.rd(0x1fb50e00 + r) for r in range(0, 0x100, 4)],
           "path writes GDM1/GDM2_FWD_CFG only and puts them back: %s" % " ".join("%s=%s" % w for w in wr))
        ok(len({(w[0], int(w[1], 16) >> 16) for w in wr}) == 2, "path leaves the upper half of both registers alone")
        watched("path")
        # the script and its session are killed while the packets pass the PPE by
        g.sh("(setsid gw040ns-ppe-diag path %s >/dev/null 2>&1 &); for i in 1 2 3 4 5 6 7 8 9 10; do "
             "grep -q 'gdm_redirected 1' %s && break; sleep 1; done; killall -9 gw040ns-ppe-diag ping" % (gf.REMOTE, hf.DBG))
        now = g.out.gdm(); g.pump(5)
        ok(now != before and g.out.gdm() == before and g.val("pidof gw040ns-ppe-diag") == "",
           "path: script killed half-way (%08x %08x), the kernel puts the ports back" % now)
        if a.boot_en and not a.plain_twin:      # a CPU port that does not take the packets of the GPON side
            s0 = g.val("cat /sys/class/net/pppoe-wan/ifindex")
            g.sh("echo 0 > %s/en7523_drain_port" % hf.P)
            out, rc, sec, good, n = busy("gw040ns-ppe-diag path %s" % gf.REMOTE)
            ok(rc == "1" and "do NOT enable" in out, "path: a CPU port that does not work is noticed (%d of %d answered)" % (good, n))
            ok(1 < gap[0] < 6 and g.val("cat /sys/class/net/pppoe-wan/ifindex") == s0,
               "path: no answer for %.1f s then, and the PPPoE session survives" % gap[0])
            g.sh("echo 15 > %s/en7523_drain_port" % hf.P)
            traffic("after that", ppe=False)
        if a.mixed:
            o = g.out
            before = (before[0] & 0xffff0000 | 0x4000, before[1] & 0xffff0000 | 0x455f)
            for r_, v in zip(o.GDM, before):
                o.wr(r_, v)
            ok(o.gdm() == before, "ingress now GDM1 %08x GDM2 %08x" % before)
        watch()
        ok("RC=0" in g.sh("gw040ns-accel disable; echo RC=$?", 60), "disable before the first enable")
    g.sh("dmesg -c >/dev/null")
    if a.rc3:
        before = g.out.gdm()
    out, rc, sec, good, n = enable(600)
    print("      enable: rc=%s, %.0f s, %d of %d answered: %s" % (rc, sec, good, n, out.strip().split("\n")))
    for _ in range(20):
        shot(); g.pump(0.2)
    s = state()
    if a.rc3:
        if a.port == "works":
            ok(rc == "0" and s["engine"] == 1 and not s["fault"], "rc3 with a port that always works: runs")
        else:
            ok(rc == "0", "rc3 reports success")
            if a.port == "timeout-table-late":
                # the first wipe is done with the table still on: it fails at the next one
                ok(s["engine"] == 1 and s["fault"] == 0 and s["bound"] >= 512, "rc3: runs until the next wipe, 512 unreadable entries counted as bound")
                g.sh("gw040ns-accel disable", 60); s = state()
                ok(s["engine"] == 0 and s["fault"] == 1 and s["last_stale"] == 512 and s["flushed_entries"] >= 1,
                   "rc3: then the same, but with flushed_entries > 0, which is not what was read on hardware")
                raise Done
            ok(s["engine"] == 0 and s["quiesced"] == 1 and s["fault"] == 1 and s["bound"] == 512 and s["bound_gpon_upstream"] == 0 and
               s["last_stale"] == 512 and s["flushed_entries"] == 0 and s["flush_verify_fail"] >= 1, "rc3: the state read on hardware")
            ok(fw() == "1 1 Y" or fw() == "1 1 1", "rc3: hw=1 on flash, switch on: %s" % fw())
            t0 = time.time(); g.sh("cat %s >/dev/null" % hf.DBG)
            print("      one read of the status: %.1f s, %s kernel lines so far" % (time.time() - t0, g.val("dmesg | wc -l")))
            r = traffic("", 30)
            print("      traffic afterwards: %d of %d answered, %d by the PPE" % r)
            ok((r[0] == 0) == a.boot_en, "rc3: the connection is " + ("lost, as on hardware" if a.boot_en else "still there"))
            out, rc, sec, good, n = busy("gw040ns-accel disable")
            print("      disable: rc=%s, %.0f s, %d of %d answered: %s" % (rc, sec, good, n, out.strip().split("\n")[1:3]))
            ok(rc != "0", "rc3: disable fails")
    elif a.port == "dead-read":
        if a.boot_en:
            now = g.out.gdm(); want = []
            for i, v in enumerate(before):
                want.append(v & 0xffff0000 | sum((5 * i if c == 4 else c) << n_ for c, n_ in zip(hf.classes(v), (12, 8, 4, 0))))
            ok(list(now) == want and not g.out.rd(g.out.GLO) & 1, "PPE stopped; GDM1 %08x GDM2 %08x, only the classes that were on it moved" % now)
        ok(rc != "0" and "sram-port" in out, "enable fails and names the reason")
        ok(good >= n - 2, "connection during the attempt: %d of %d answered" % (good, n))
        ok(s["engine"] == 0 and s["sw_path"] == 1 and s["last_stale"] == 0 and s["bound"] == 0, "engine off, registers as before, nothing counted as a flow")
        ok(fw().startswith("0 0"), "firewall back on software, nothing on flash: %s" % fw())
        traffic("after the fault", ppe=False)
        ok(int(g.val("dmesg | grep -c 'PPE SRAM'") or 99) < 40, "no flood of the console")
        r = g.sh(ENV + "gw040ns-accel enable; echo RC=$?", 90)
        ok("RC=1" in r and "fault latched" in r, "a second enable is refused")
        watched("fault")
        services("after the fault")
    else:
        ok(rc == "0", "enable succeeds")
        ok(s["engine"] == 1 and s["running"] == 1 and s["fault"] == 0 and s["last_stale"] == 0 and s["last_unreadable"] == 0, "engine runs, no fault")
        ok(fw()[:3] == "1 0", "hw=1 is staged, not on flash: %s" % fw())
        ok(g.out.gdm() == before, "ingress as before the enable: %08x %08x" % g.out.gdm())
        traffic("HW NAT", 60, ppe=True)
        s = state()
        ok(s["bound"] >= 1 and s["bound_gpon_upstream"] == s["bound"], "bound flows are GPON upstream")
        r = g.sh(ENV + "gw040ns-accel validate; echo RC=$?", 90)
        ok("Bound HW flows: %d" % s["bound"] in r or "[PASS] Bound HW flows" in r, "validate counts them")
        services("with HW NAT")
        # every flow goes and has to come back
        out, rc, sec, good, n = busy("fw4 reload; sleep 2")
        ok(good >= n - 3, "firewall reload: %d of %d answered" % (good, n))
        g.pump(5); traffic("HW NAT after the reload", 60, ppe=True)
        watched("enable and firewall reload")
        ok("kept on" in g.sh("gw040ns-accel keep"), "keep")
        out, rc, sec, good, n = busy("gw040ns-accel disable")
        ok(rc == "0", "disable: rc=%s, %.0f s, %d of %d answered" % (rc, sec, good, n))
        s = state()
        ok(s["engine"] == a.boot_en and s["running"] == 0 and s["sw_path"] == 1 and s["bound"] == 0 and s["fault"] == 0 and fw().startswith("0 0"),
           "off, engine and registers as before, firewall on software")
        traffic("after disable", ppe=False)
        ok(g.out.gdm() == before and g.out.rd(g.out.GLO) & 1 == a.boot_en, "ingress and EN as before, read from outside")
        # nobody says keep; and the kernel side goes away under the watcher
        enable(12)
        ok(g.stats()["running"] == 1, "on again, 12 s")
        t0 = time.time()
        while time.time() - t0 < 90 and not fw().startswith("0 0"):
            g.pump(2)
        ok(fw().startswith("0 0") and g.stats()["engine"] == a.boot_en and g.stats()["running"] == 0, "the trial ended by itself")
        enable(600); g.sh("echo 0 > %s/en7523_hw_offload" % hf.P)
        t0 = time.time()
        while time.time() - t0 < 90 and not fw().startswith("0 0"):
            g.pump(2)
        ok(fw().startswith("0 0"), "kernel switched off: the watcher puts the firewall back")
        traffic("at the end", ppe=False)
        watched("disable, end of a trial, kernel switched off")
        services("at the end")
    if not a.rc3:
        ok("N=0" in g.sh("echo N=$(dmesg | grep -cE 'Oops|BUG|WARNING')"), "kernel log clean")
except Done:
    pass
finally:
    g.close(); olt.kill(); errs += hf.KLOG
print("RESULT %s %s%s (MODEL-TESTED)" % ("FAIL" if errs else "PASS", a.port, " rc3" if a.rc3 else ""))
raise SystemExit(bool(errs))
