#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""A cable loop between lan1 and lan4 as STP sees it, in the firmware on the EN7523 QEMU twin: the
BPDU the bridge sends on lan1 comes back on lan4, and the bridge has to block lan4.

The switch marks frames it traps. Which bits of its tag that sets is not known from hardware, so
--bits says it to the emulator (qemu-trap-tag.patch). With 0x80 the old driver loses the frame, as it
was seen on a modem. 0x08 is a frame that is not from a LAN port for the vendor driver either: never
taken for one. MODEL-TESTED: this shows what the driver does with such a tag, not that the chip sets it.

usage: hil_stp.py --qemu QEMU --kernel Image --dtb DTB --flow hil_flow.py [--bits 0x80] [--expect blocked|lost]"""
import argparse, importlib.util, re, struct, sys
p = argparse.ArgumentParser()
for x in "qemu kernel dtb flow".split(): p.add_argument("--" + x, required=True)
p.add_argument("--bits", type=lambda s: int(s, 0), default=0x80); p.add_argument("--expect", choices=("blocked", "lost"), default="blocked")
a = p.parse_args(); a.one_port = False
s = importlib.util.spec_from_file_location("hf", a.flow); hf = importlib.util.module_from_spec(s); s.loader.exec_module(hf)
errs = []
ok = lambda c, w: (print(("  ok   " if c else "  FAIL ") + w, flush=True), c or errs.append(w))
class G(hf.Guest):
    def setup(self, one_port):
        for _ in range(10):
            self.k += 1; self.buf = ""; hf.os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)): break
        self.sh("dmesg -n 1; /etc/init.d/network stop; sleep 2; ip link add br-lan type bridge forward_delay 400 stp_state 1; ip link set eth0 up; "
                "for i in 1 2 3 4; do ip link set lan$i master br-lan; ip link set lan$i up; done; ip link set br-lan up; sleep 12")
g = G(a, ["-global", "en7523-eth.rx-port=4", "-global", "en7523-eth.rx-trap-bits=%d" % a.bits])
num = lambda c: int(g.val(c) or "0", 0)
state = lambda n: num("cat /sys/class/net/lan%d/brport/state" % n)
cnt = lambda k: num("ethtool -S eth0 | awk '/%s:/ {print $2}'" % k)
try:
    ok(state(1) == 3 and state(4) == 3, "lan1 and lan4 forward")
    b = g.val("cat /sys/class/net/br-lan/bridge/bridge_id").replace(".", ""); b = bytes.fromhex(b.zfill(16))
    bpdu = (b"\x42\x42\x03" + struct.pack("!HBBB", 0, 0, 0, 0) + b + struct.pack("!I", 0) + b +
            struct.pack("!HHHHH", num("cat /sys/class/net/lan1/brport/port_id"), 0, 20 << 8, 2 << 8, 4 << 8))
    f = (bytes.fromhex("0180c2000000") + bytes.fromhex("020000000704")[:5] + b"\x09" + struct.pack("!H", len(bpdu)) + bpdu).ljust(60, b"\0")
    f0, n0 = cnt("rx_dsa_tag_flags"), cnt("rx_dsa_no_port")
    for _ in range(6): g.put(f); g.pump(1)
    st, fl, no = state(4), cnt("rx_dsa_tag_flags") - f0, cnt("rx_dsa_no_port") - n0
    print("  lan4 state %d (3 forwards, 4 blocked), rx_dsa_tag_flags +%d, rx_dsa_no_port +%d" % (st, fl, no))
    if a.expect == "blocked":
        ok(st == 4 and state(1) == 3, "the loop is seen: lan4 is blocked, lan1 goes on")
        ok(fl >= 6 if a.bits else fl == 0, "the frames were counted for what they are")
        g.pump(28); ok(state(4) == 3, "without the loop lan4 forwards again")
    else:
        ok(st == 3, "the frame reached no port, lan4 goes on forwarding")
finally:
    g.close()
print("RESULT %s (MODEL-TESTED)" % ("FAIL" if errs else "PASS")); sys.exit(1 if errs else 0)
