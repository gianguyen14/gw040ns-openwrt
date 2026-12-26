#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Late write-back sweep with the real driver on the EN7523 QEMU twin.

Boots a RAM-boot kernel, switches the PPE on and off (en7523_hw_offload) and
lets the twin write one FOE entry into the DRAM table the engine was using,
a chosen time after the engine was stopped. The question is whether that entry
is in the table the driver is using afterwards. MODEL-TESTED only: the twin
decides that the write happens, the silicon may never do it.

usage: hil_late_wb.py --qemu QEMU --kernel Image --dtb DTB [--expect old|new]
  old  one table (up to exp7): entries that land after the settle time stay
  new  table ring (950-41): no entry stays; late ones are reported instead"""
import argparse, os, pty, re, select, subprocess, sys, time

# Milliseconds of guest time. TCG is slow, a wipe takes hundreds of ms there, so
# the verdict goes by the order of events in the trace, not by the delay.
DELAYS = (5, 2500, 4000)
P = "/sys/module/airoha_eth/parameters"
DBG = "/sys/kernel/debug/ppe/en7523_accel"


def boot(a, extra, cmds, done, limit=120):
    m, s = pty.openpty()
    cmd = [a.qemu, "-M", "en7523-gw040ns,pdidr=2", "-m", "512M", "-smp", "2",
           "-kernel", a.kernel, "-dtb", a.dtb, "-global", "en7523-eth.ppe-trace=on",
           *extra, "-nographic", "-no-reboot"]
    p = subprocess.Popen(cmd, stdin=s, stdout=s, stderr=subprocess.PIPE, close_fds=True)
    os.close(s)
    os.set_blocking(p.stderr.fileno(), False)
    buf, trace, sent, end = bytearray(), bytearray(), 0, time.time() + limit
    try:
        while time.time() < end:
            r, _, _ = select.select([m, p.stderr], [], [], 0.2)
            if p.stderr in r:
                trace += p.stderr.read() or b""
            if m in r:
                try:
                    buf += os.read(m, 65536)
                except OSError:
                    break
            t = buf.decode("utf-8", "replace")
            if sent == 0 and "Please press Enter" in t:
                os.write(m, b"\n"); sent = 1
            elif sent == 1 and re.search(r"root@[^#]*#", t):
                time.sleep(12); os.write(m, cmds.encode()); sent = 2
            elif sent == 2 and t.count(done) >= 2:
                break
    finally:
        p.kill(); p.wait(); os.close(m)
    return buf.decode("utf-8", "replace"), trace.decode("utf-8", "replace")


def case(a, delay, post):
    """One offload on/off cycle with a write 'delay' ms after the stop."""
    # S18gw040ns-accel switches HW NAT off once during the boot
    cmds = ("while ! (dmesg; logread 2>/dev/null) | grep -q 'init complete'; do sleep 1; done\n"
            "dmesg -n 1; mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null; "
            "echo sram > /sys/kernel/debug/ppe/en7523_diag\n"
            "echo 1 > %s/en7523_hw_offload; echo ON_RC=$?\n"
            "echo 0 > %s/en7523_hw_offload; echo OFF_RC=$?\n"
            "sleep %d; echo ==A; cat %s; echo ==B\n"
            "echo 1 > %s/en7523_hw_offload; echo AGAIN_RC=$?\n"
            "echo ==C; cat %s; echo ==D; echo HIL_DONE\n" % (P, P, post, DBG, P, DBG))
    # wb-repeat counts from boot; the diag run already stops the engine once
    ser, trc = boot(a, ["-global", "en7523-eth.ppe-late-wb=on",
                        "-global", "en7523-eth.ppe-busy-covers-wb=off",
                        "-global", "en7523-eth.ppe-wb-delay-ms=%d" % delay,
                        "-global", "en7523-eth.ppe-wb-word0=0x20000000",
                        "-global", "en7523-eth.ppe-wb-repeat=1"], cmds, "HIL_DONE")

    def block(b, e):
        t = ser.rsplit("==" + b + "\r", 1)[-1].split("==" + e)[0]
        return {k: int(v, 0) for k, v in re.findall(r"^(\w+) (-?\d+)\s*$", t, re.M)}
    x, y = block("A", "B"), block("C", "D")
    rc = lambda n: (re.findall(n + r"=(\d+)", ser) or ["?"])[-1]
    # did the write land after the wipe that followed the stop had finished?
    wrote = trc.find("late-wb fired")
    # (no SRAM port write between it and the next change of PPE_GLO_CFG; the
    # debugfs scan only reads)
    after = wrote > 0 and not re.search(r"wr off=0x0f1c val=0x[0-9a-f]*[37bf]\b",
                                        trc[wrote:].split("wr off=0x0e00")[0])
    return dict(after=after, fired=len(re.findall("late-wb fired", trc)), bound=x.get("bound", -1),
                dirty=x.get("retired_dirty_entries"), late=x.get("late_writeback", -1),
                off=rc("OFF_RC"), again=rc("AGAIN_RC"), fault=y.get("fault", -1),
                tb=re.findall(r"wr off=0x0e20 val=(0x\w+)", trc), oops="Oops" in ser)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qemu", required=True); ap.add_argument("--kernel", required=True)
    ap.add_argument("--dtb", required=True); ap.add_argument("--expect", choices=("old", "new"))
    a = ap.parse_args()
    bad = 0
    for d in DELAYS:
        r = case(a, d, 6)
        verdict = ""
        if a.expect:
            ok = r["fired"] == 1 and not r["oops"]
            if a.expect == "old":
                ok &= r["after"] == (d >= 2000)       # else the run proves nothing
            if a.expect == "old" and r["after"]:
                ok &= r["bound"] >= 1                 # the control shows the hazard
            if a.expect == "new":
                ok &= r["bound"] == 0 and len(set(r["tb"])) > 1
                # The SRAM is wiped before the last stop (950-90), so the order of register
                # writes says nothing here. The counters of the driver do: every write must
                # have been seen, the short one in the settle time, the others afterwards
                if d >= 2000:                            # seen, and refused next time
                    ok &= r["dirty"] > 0 and r["fault"] == 1 and r["again"] != "0"
                else:                                    # seen, wiped again, no harm
                    ok &= r["late"] >= 1 and r["dirty"] == 0 and r["fault"] == 0 and r["again"] == "0"
            bad += not ok
            verdict = "PASS" if ok else "FAIL"
        print("delay %4d ms: fired=%d after_wipe=%d bound_after=%d retired_dirty=%s late_writeback=%d "
              "enable_again_rc=%s fault=%d tables=%d %s" % (
                  d, r["fired"], r["after"], r["bound"], r["dirty"], r["late"], r["again"],
                  r["fault"], len(set(r["tb"])), verdict), flush=True)
    print("RESULT %s (MODEL-TESTED)" % ("PASS" if not bad else "FAIL"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
