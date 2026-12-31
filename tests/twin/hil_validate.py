#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""gw040ns-validate in the full image on the EN7523 QEMU twin, ONU in O5, all
settings as the image has them. Also checks that nothing experimental is on.
Then the overlay is marked as a fallback and a warning is put in the kernel log: both
must be a FAIL.

--script FILE runs that copy instead of the one in the image.
MODEL-TESTED only.

usage: hil_validate.py --qemu QEMU --olt olt_sim.py --kernel Image --dtb DTB --nand NAND"""
import argparse, re
import hil_flow as hf
from hil_gpon_flow import bring_up

ap = argparse.ArgumentParser()
for o in ("qemu", "olt", "kernel", "dtb", "nand"):
    ap.add_argument("--" + o, required=True)
ap.add_argument("--script")
a = ap.parse_args()
a.one_port = True
errs = []
ok = lambda c, w: hf.expect(errs, c, w)
g, wan, olt, p, o5 = bring_up(a, accel=False)
try:
    v = "gw040ns-validate"
    if a.script:
        # no base64 in the image; the console must not see tabs or quotes
        v, raw = "sh /tmp/v", open(a.script, "rb").read()
        g.sh(": > /tmp/v")
        for i in range(0, len(raw), 100):
            g.sh("printf '%s' >> /tmp/v" % "".join(
                chr(c) if chr(c).isalnum() and c < 128 or c in b" .:/=-" else "\\%03o" % c for c in raw[i:i + 100]))
        ok("V=%d " % len(raw) in g.sh("echo V=$(wc -c < /tmp/v) ."), "script not copied")
    off = g.sh("cat %s/en7523_hw_offload %s/en7523_wed; uci get firewall.@defaults[0].flow_offloading_hw; echo" % (hf.P, hf.P))
    ok(re.search(r"^N\s+0\s+0\s*$", off, re.M), "something experimental is on: " + off[-300:])
    # The node of the NPU is on in the device tree since dp4. The driver says "used 0" and no more until its
    # first access to the block; then there is a line ready_marker.
    npu = g.sh("mount -t debugfs none /sys/kernel/debug 2>/dev/null; cat /sys/kernel/debug/airoha_npu/status")
    ok(re.search(r"^used 0\s+running 0\s+enabled 0\s+dead 0\s", npu, re.M) and "ready_marker" not in npu, "the NPU was touched: " + npu[-300:])
    irq = [l for l in g.sh("grep npu /proc/interrupts; echo").splitlines() if re.match(r"\s*\d+:", l)]
    ok(irq and all(re.match(r"\s*\d+:(\s+0)+\s", l) for l in irq), "interrupts of the NPU: %s" % irq)
    fw = g.sh("F=$( (ls /lib/firmware/airoha 2>/dev/null | grep -i npu; grep -rsE 'npu_enable=[1yY]' /etc/modules.d /etc/modprobe.d /etc/modules.conf; "
              "grep -s Y /sys/module/mt7915e/parameters/npu_enable) | tee /tmp/npu | wc -l); echo F=$F; cat /tmp/npu")
    ok(re.search(r"^F=0\s*$", fw, re.M), "NPU firmware or a setting that starts it is in the image: " + fw[-300:])
    t = g.sh(v, 60)
    print(t)
    # the optics of the twin have no temperature or power, nothing else may be reported
    bad = [l for l in t.splitlines() if l.startswith(("[FAIL]", "[WARN]")) and "Optical alarms" not in l]
    ok("Summary: PASS=" in t and not bad, "reported: %s" % bad)
    ok("[PASS] Settings are on flash" in t and "[PASS] No kernel warning" in t, "checks 7 missing")
    t = g.sh("touch /tmp/.gw040ns-overlay-fallback; echo 'WARNING: CPU: 0 test' > /dev/kmsg; %s; echo RC=$?" % v, 60)
    ok("[FAIL] Settings are NOT on flash" in t and "[FAIL] Kernel warnings" in t and "RC=1" in t,
       "a broken state passes: " + t[-600:])
finally:
    g.close(); olt.kill()
print("FAIL " + "; ".join(errs) if errs else "PASS gw040ns-validate, defaults off")
raise SystemExit(bool(errs))
