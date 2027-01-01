#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""scripts/loop-guard.sh in the firmware on the EN7523 QEMU twin, with its real nft, service and
frames from outside. The twin does not forward between LAN ports, so the flood of a loop is sent
in on lan1, and the limit is lowered to what the twin can carry. MODEL-TESTED only.

usage: hil_loop.py --qemu QEMU --kernel Image --dtb DTB --flow hil_flow.py"""
import argparse, importlib.util, os, re, sys, time
p = argparse.ArgumentParser()
for x in "qemu kernel dtb flow".split(): p.add_argument("--" + x, required=True)
a = p.parse_args(); a.one_port = False
s = importlib.util.spec_from_file_location("hf", a.flow); hf = importlib.util.module_from_spec(s); s.loader.exec_module(hf)
errs = []
ok = lambda c, w: (print(("  ok   " if c else "  FAIL ") + w, flush=True), c or errs.append(w))
class G(hf.Guest):
    def setup(self, one_port):
        self.srv, self.sent = "lan4", 0
        for _ in range(10):
            self.k += 1; self.buf = ""; hf.os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)): break
        self.sh("dmesg -n 1; /etc/init.d/network stop; sleep 2; ip link add br-lan type bridge; ip link set eth0 up; for i in 1 2 3 4; do ip link set lan$i master br-lan; ip link set lan$i up; done; ip link set br-lan up; sleep 4")
g = G(a, [])
up = lambda p: "U=1" in g.sh("echo U=$(ip link show %s | grep -c '[<,]UP[,>]')" % p)
def send(dst, sec):
    n, end = 0, time.time() + sec
    while time.time() < end:
        for _ in range(16): g.put(dst + bytes.fromhex("020000000001") + b"\x88\xb5" + bytes(50)); n += 1
        g.pump(0.02)
    return n / sec
try:
    raw = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../scripts/loop-guard.sh")).read()
    raw = raw.replace("MAX:-5000", "MAX:-100").replace("HOLD:-120", "HOLD:-20").encode()
    for i in range(0, len(raw), 480):
        g.sh("\n".join("printf '%s' >> /tmp/l.sh" % "".join("\\%03o" % c for c in raw[j:j + 96]) for j in range(i, min(i + 480, len(raw)), 96)))
    ok("S=%d" % len(raw) in g.sh("echo S=$(wc -c < /tmp/l.sh)"), "copied")
    ok("INSTALLED" in g.sh("sh /tmp/l.sh install", 60), "installed"); g.pump(4)
    ok("N=4" in g.sh("echo N=$(nft list table netdev loop_guard | grep -c 'counter packets')"), "nft took a counter for each port")
    gw = bytes.fromhex(g.val("cat /sys/class/net/br-lan/address").replace(":", ""))
    r = send(gw, 6); ok(up("lan1"), "unicast to the router, %d a second: nothing happens" % r)
    r = send(b"\xff" * 6, 6); print(g.sh("ip -br link | grep '^lan'")); ok(not up("lan1") and up("lan2") and up("lan4"), "broadcast, %d a second: lan1 goes down, the others stay" % r)
    print(g.sh("logread | grep loop-guard | tail -3"))
    g.pump(25); ok(up("lan1"), "tried again after the wait, and it stays up without a storm")
    g.sh("nft delete table netdev loop_guard"); g.pump(4)
    ok("N=4" in g.sh("echo N=$(nft list table netdev loop_guard | grep -c 'counter packets')"), "the counters come back when something deletes them")
    send(b"\xff" * 6, 6); ok(not up("lan1"), "down once more")
    ok("REMOVED" in g.sh("sh /etc/loop-guard.sh remove", 60), "removed"); g.pump(3)
    ok(up("lan1"), "a port that was held down comes back with the removal")
    ok("N=0" in g.sh("echo N=$( (nft list tables; ls /etc /etc/init.d /etc/rc.d) | grep -c 'loop.guard')"), "nothing left behind")
finally:
    g.close()
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS")); sys.exit(1 if errs else 0)
