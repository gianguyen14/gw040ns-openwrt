#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Is the Internet back after a HW NAT trial that ended badly? Full image on the EN7523 QEMU
twin: a LAN client behind NAT, PPPoE over GPON. The verdict is what the client gets answered,
through the CPU, and the registers read from outside; not what sysfs says.

  1 the time is up   2 the shell that started the trial is killed with its session
  3 the watcher is killed, again and again   4 the trial was only armed
  5 negative control: sysfs says software, the port still points to the stopped PPE:
    the test has to notice
  6 the kernel stops: nothing in software helps (this is a limit, not a feature)

usage: hil_rollback.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND
MODEL-TESTED only."""
import argparse, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
import hil_gpon_flow as gf

LAN = "192.168.50.1"
ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand"):
    ap.add_argument("--" + o, required=True)
a = ap.parse_args()
a.one_port, a.boot_en, a.keep_en = True, True, False
init = gf.Full.__init__
props = hf.port_props("works", True, True)
gf.Full.__init__ = lambda s, a_, x=(): init(s, a_, [*x, *props])
errs = []
ok = lambda c, w: (print("  %s %s" % ("ok  " if c else "BAD ", w), flush=True), hf.expect(errs, c, w))
g, wan, olt, p, o5 = gf.bring_up(a, accel=False)
ENV = "GW040NS_ACCEL_OMCICTL=/tmp/omcictl "
seq = [0]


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


def shot(t=1.0):
    """one request of the LAN client to the Internet: was it answered?"""
    seq[0] += 1
    d = b"%08d" % seq[0] * 5
    g.rx.clear()
    g.send(hf.CMAC, hf.udp(hf.CIP, gf.REMOTE, 45000, 9000, d))
    end = time.time() + t
    while (left := end - time.time()) > 0:      # the answer to an earlier one may still come in
        r = g.recv(hf.CMAC, left)
        if r is None:
            break
        if r[-len(d):] == d:
            if r[9] == 17:
                return True
            icmp.append(r[20:22]); return False     # the modem itself: "unreachable", with our packet in it
        late.append((seq[0], r[-8:]))
    return False


late = []       # answers that came after the time of their request
icmp = []       # type and code of ICMP errors instead of an answer


def traffic(what, n=30, ppe=None):
    late.clear(); icmp.clear(); h = g.hits(); got = [shot() for _ in range(n)]; good = sum(got); h = g.hits() - h
    if ppe is not None and good != n:
        print("      not answered in time: requests %s; answers that came later: %d, ICMP errors: %d" % ([i for i, x in enumerate(got) if not x], len(late), len(icmp)))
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


def enable(secs, limit=120):
    for _ in range(8):
        r = busy(ENV + "gw040ns-accel enable %s" % secs, limit)
        if not re.search("refused: (optical|EN7571|OMCI|omcictl|GPON)", r[0]):
            break
        g.pump(3)
    return r


def idle(what, limit=100):
    """wait for the end of the trial, with traffic all the time"""
    t0 = time.time(); last, worst = t0, 0
    while time.time() - t0 < limit:
        for _ in range(3):
            if shot(0.5):
                worst = max(worst, time.time() - last); last = time.time()
        if g.stats()["running"] == 0 and g.val("uci get firewall.@defaults[0].flow_offloading_hw") == "0":
            break
    worst = max(worst, time.time() - last)
    print("      %s: over after %.0f s, longest time without an answer %.1f s" % (what, time.time() - t0, worst))
    return worst


def back(what):
    """everything that has to be as before the trial"""
    worst = idle(what)
    ok(worst < 6, what + ": the client was never without an answer for long")
    s = g.stats()
    ok(s["running"] == 0 and s["bound"] == 0 and s["fault"] == 0, what + ": no bound flow, no fault")
    ok(g.out.gdm() == gdm, what + ": GDM1/GDM2 as before, read from outside (%08x %08x)" % g.out.gdm())
    n0 = len(wan.seen)
    traffic(what, 40, ppe=False)
    ok(len(wan.seen) - n0 >= 40, what + ": the requests came out of the GPON side (%d)" % (len(wan.seen) - n0))
    ok(g.val("cat /sys/class/net/pppoe-wan/ifindex") == ppp, what + ": the same PPPoE session")
    ok(g.val("ls /var/run/gw040ns-accel/watch 2>/dev/null") == "", what + ": no watcher left")
    services(what)


def on(what, secs=25, how=""):
    out, rc, sec, good, n = enable(secs)
    ok(rc == "0" and g.stats()["running"] == 1, what + ": HW NAT on (%s) %s" % (rc, "" if rc == "0" else out[-300:]))
    good, n, h = traffic(what, 30)
    ok(good == n and h > 0, what + ": %d of %d answered, %d by the PPE" % (good, n, h))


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
    g.pump(5); traffic("software path", ppe=False)
    gdm = g.out.gdm(); ppp = g.val("cat /sys/class/net/pppoe-wan/ifindex")

    on("1 time"); back("1 time")

    # the trial is started from a session of its own, which then dies like a closed SSH.
    # Refused for a moment of the simulated optics: again, as enable() does
    g.sh("printf '#!/bin/sh\\nexport GW040NS_ACCEL_OMCICTL=/tmp/omcictl\\nfor i in 1 2 3 4 5 6 7 8; do gw040ns-accel enable 25 >/tmp/t.log 2>&1; grep -qE \"refused: (optical|EN7571|OMCI|omcictl|GPON)\" /tmp/t.log || break; sleep 3; done\\nsleep 1000\\n' > /tmp/t.sh; setsid sh /tmp/t.sh & sleep 1")
    t0 = time.time()        # answered packets take no time: count seconds, or a second try is never seen
    while time.time() - t0 < 60:
        shot(0.5)
        if g.stats()["running"] == 1:
            break
    ok(g.stats()["running"] == 1, "2 shell: HW NAT on: " + g.val("tail -1 /tmp/t.log"))
    g.pump(2)
    g.sh("s=$(pgrep -f /tmp/t.sh | head -1); for x in $(awk -v s=$s '$6 == s {print $1}' /proc/[0-9]*/stat 2>/dev/null); do kill -9 $x; done; sleep 1")
    ok(g.val("pgrep -f /tmp/t.sh") == "", "2 shell: killed, with everything in its session")
    back("2 shell")

    on("3 watcher", 40)
    for i in range(4):
        w = g.val("pgrep -f 'gw040ns-accel watch' | head -1")
        ok(w, "3 watcher: running (pid %s)" % w)
        g.sh("kill -9 %s; sleep 3" % w); shot(0.5)
    back("3 watcher")

    g.sh("ethtool -K eth0 rx-gro-hw on; ethtool -k eth0 | grep rx-gro-hw")
    ok("RC=0" in g.sh("gw040ns-accel arm 15; echo RC=$?"), "4 armed only")
    t0 = time.time()
    while time.time() - t0 < 60 and g.val("ls /var/run/gw040ns-accel/watch 2>/dev/null"):
        shot(0.5)
    ok("on" not in g.val("ethtool -k eth0 | awk '/^rx-gro-hw/{print $2}'"), "4 armed only: LRO off again")
    back("4 armed only")

    # what a rollback that only looks at sysfs would call good
    o = g.out; o.wr(o.GDM[0], gdm[0] & 0xffff0000 | 0x4444); o.wr(o.GLO, o.rd(o.GLO) & ~1)
    r = traffic("", 10)
    ok(g.val("cat %s/en7523_hw_offload" % hf.P) in ("0", "N") and r[0] == 0, "5 control: sysfs says off, %d of %d answered: noticed" % r[:2])
    o.wr(o.GDM[0], gdm[0]); o.wr(o.GLO, o.rd(o.GLO) | 1)
    # ten seconds without an answer end the PPPoE session, pppd has to dial again
    t0 = time.time()
    while not shot() and time.time() - t0 < 60:
        pass
    print("      5 control: the Internet is back after %.1f s, PPPoE interface %s, was %s" % (time.time() - t0, g.val("cat /sys/class/net/pppoe-wan/ifindex"), ppp))
    # A new PPPoE session loses one packet after 4 to 7 s, also when HW NAT was never on and
    # with software offload off (9 of 9 redials; none in 150000 packets without a redial).
    t0, r = time.time(), []
    while time.time() - t0 < 15:
        r.append(shot())
    print("      5 control: first 15 s of the new session: %d of %d not answered" % (r.count(False), len(r)))
    ok(r.count(False) <= 1, "5 control: no more than the one packet of a redial")
    traffic("5 control, undone", ppe=False)
    ok("N=0" in g.sh("echo N=$(dmesg | grep -cE 'Oops|BUG|WARNING')"), "kernel log clean")

    on("6 kernel stops", 20)
    wd = g.val("ls /dev/watchdog* 2>/dev/null")
    os.write(g.m, b"echo 0 > /proc/sys/kernel/panic; echo c > /proc/sysrq-trigger\n"); g.pump(30)
    good = sum(shot(0.5) for _ in range(10))
    print("      LIMIT 6 kernel stopped, 30 s after a 20 s trial: %d of 10 answered over the CPU, /dev/watchdog: %s" % (good, wd or "none"))
finally:
    g.close(); olt.kill(); errs += hf.KLOG
print("RESULT %s rollback (MODEL-TESTED)" % ("FAIL" if errs else "PASS"))
raise SystemExit(bool(errs))
