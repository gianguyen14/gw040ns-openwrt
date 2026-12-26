#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Late write-back sweep with the real driver on the EN7523 QEMU twin.

Boots a RAM-boot kernel, switches the PPE on and off (en7523_hw_offload) and
lets the twin write one FOE entry into the DRAM table the engine was using,
a chosen time after the engine was stopped. The question is whether that entry
is in the table the driver is using afterwards. MODEL-TESTED only: the twin
decides that the write happens, the silicon may never do it.

The verdict comes from the memory of the guest, read from outside (qtest), and from the
address of the write that the twin reports: is the entry in a table the engine uses, is it
still anywhere after it should have been cleared? The counters of the driver are only
compared with that: a driver that does not see the write fails too.

usage: hil_late_wb.py --qemu QEMU --kernel Image --dtb DTB [--nand NAND] [--expect old|new]
                       [--in-use [--settle]] [--delays 5,5,5,5]
  old  one table (up to exp7): entries that land after the settle time stay
  new  table ring (950-41): no entry stays; late ones are reported instead"""
import argparse, threading, os, pty, re, select, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf
from concurrent.futures import ThreadPoolExecutor

# Milliseconds of guest time. TCG is slow, a wipe takes hundreds of ms there, so
# the verdict goes by the order of events in the trace, not by the delay.
DELAYS = (5, 15, 2500, 4000)
TABLE = 16384 * 64
P = "/sys/module/airoha_eth/parameters"
DBG = "/sys/kernel/debug/ppe/en7523_accel"


def boot(a, extra, cmds, done, looks, limit=170):
    m, s = pty.openpty()
    out = hf.Outside(); extra = [*extra, *out.args]
    cmd = [a.qemu, "-M", "en7523-gw040ns,pdidr=2" + (",nand-image=%s,cow-file=%s/cow" % (a.nand, out.dir) if a.nand else ""), "-m", "512M", "-smp", "2",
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
            elif sent == 2:
                # the guest waits at each of these marks for a moment
                for k, f in looks.items():
                    if f and "==" + k + "\r" in t:
                        looks[k] = None
                        if p.stderr in select.select([p.stderr], [], [], 0)[0]:
                            trace += p.stderr.read() or b""
                        f(out, trace.decode("utf-8", "replace"))
                if done in t:
                    break
    finally:
        p.kill(); p.wait(); os.close(m)
    return buf.decode("utf-8", "replace"), trace.decode("utf-8", "replace")


def case(a, delay, post):
    """One offload on/off cycle with a write 'delay' ms after the stop."""
    # S18gw040ns-accel switches HW NAT off once during the boot
    cmds = ("while ! (dmesg; logread 2>/dev/null) | grep -q 'init complete'; do sleep 1; done\n"
            "dmesg -n 1; mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null\n"
            + ("echo %d > %s/en7523_mutant; echo MUTANT=$(cat %s/en7523_mutant)\n" % (a.mutant, P, P) if a.mutant is not None else "") +
            "echo sram > /sys/kernel/debug/ppe/en7523_diag\n"
            "echo 1 > %s/en7523_hw_offload; echo ON_RC=$?\n"
            "echo ==ARM; sleep 3; echo 0 > %s/en7523_hw_offload; echo OFF_RC=$?\n"
            "sleep %d; echo ==A; cat %s; echo ==B; sleep 2\n"
            "echo 1 > %s/en7523_hw_offload; echo AGAIN_RC=$?\n"
            "echo ==C; cat %s; echo ==D; sleep 3; echo HIL_DO''NE\n" % (P, P, post, DBG, P, DBG))
    seen, mine, early = {}, [], []

    def arm(out, trc):
        base = out.rd(out.TB_BASE)
        if not out.rd(out.GLO) & 1:
            raise SystemExit("FAIL: the PPE does not run")

        def f():
            for run in (1, 0, 1) if a.settle else (1,):
                while out.rd(out.GLO) & 1 == run:
                    pass
            time.sleep(delay / 1000)
            d = base + 5 * 64
            out.cmd("write 0x%x 0x8 0x%s" % (d, ((2 << 28).to_bytes(4, "little") + bytes([192, 168, 1, 100])).hex()))
            # before the driver has put another table in place, the write is one into the table
            # it is about to clear anyway: cleared, but nothing to report
            early.append(out.rd(out.TB_BASE) == base)
            mine.append(d)
        threading.Thread(target=f, daemon=True).start()

    def look(name):
        def f(out, trc):
            """entry at the address of the write; bound entries in the table in use and in all others"""
            dst = mine or [int(x, 16) for x in re.findall(r"late-wb fired .*?dst=0x(\w+)", trc)]
            word = [int.from_bytes(out.mem(d, 4), "little") for d in dst]
            use = out.rd(out.TB_BASE)
            bound = {}
            for t in {int(x, 16) for x in re.findall(r"wr off=0x0e20 val=0x(\w+)", trc)} - {0}:
                m = memoryview(out.mem(t, TABLE)).cast("I")
                bound[t] = sum((m[k] >> 28 & 3) >= 2 for k in range(0, TABLE // 4, 16))
            seen[name] = dict(dst=dst, word=word, on=out.rd(out.GLO) & 1, use=bound.get(use, 0),
                              other=sum(v for t, v in bound.items() if t != use),
                              in_use=any(use <= d < use + TABLE for d in dst))
        return f
    # wb-repeat counts from boot: the diag run stops the engine first
    ser, trc = boot(a, ["-global", "en7523-eth.ppe-late-wb=" + ("off" if a.in_use else "on"),
                        "-global", "en7523-eth.ppe-busy-covers-wb=off",
                        "-global", "en7523-eth.ppe-wb-delay-ms=%d" % delay,
                        "-global", "en7523-eth.ppe-wb-word0=0x20000000",
                        "-global", "en7523-eth.ppe-wb-repeat=1"], cmds, "HIL_DONE",
                    {"ARM": arm if a.in_use else None, "B": look("off"), "D": look("again")})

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
    off, on = seen.get("off"), seen.get("again")
    if a.mutant is not None and "MUTANT=%d" % a.mutant not in ser:
        raise SystemExit("FAIL: the kernel has no such fault to switch on, or did not get there\n" + ser[-700:])
    if not off or not on:
        raise SystemExit("FAIL: no result from the guest\n" + ser[-1500:])
    return dict(early=any(early), why=(re.findall(r"fault_reason (\S+)", ser) or ["?"])[-1], mem_off=off, mem_on=on, after=after, fired=len(mine or re.findall("late-wb fired", trc)), bound=x.get("bound", -1),
                dirty=x.get("retired_dirty_entries"), late=x.get("late_writeback", -1),
                off=rc("OFF_RC"), again=rc("AGAIN_RC"), fault=y.get("fault", -1),
                tb=re.findall(r"wr off=0x0e20 val=(0x\w+)", trc), oops="Oops" in ser)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qemu", required=True); ap.add_argument("--kernel", required=True)
    ap.add_argument("--dtb", required=True); ap.add_argument("--expect", choices=("old", "new"))
    ap.add_argument("--nand", help="KERNEL has no root filesystem of its own")
    ap.add_argument("--delays", type=lambda s: [int(x) for x in s.split(",")], default=DELAYS)
    ap.add_argument("--in-use", action="store_true",
                    help="the write goes to the table the PPE forwarded with until the stop, from outside (qtest). "
                         "Without it the twin writes after the very first stop, which is one of the SRAM port table")
    ap.add_argument("--settle", action="store_true",
                    help="with --in-use: the delay counts from the last stop of the wipe, after the SRAM port was used. "
                         "That is when the settle time begins, however slow the computer is")
    ap.add_argument("--mutant", type=int, help="for a kernel with the test-only parameter en7523_mutant")
    a = ap.parse_args()
    bad = 0
    with ThreadPoolExecutor(2) as x:
        res = list(x.map(lambda d: case(a, d, 6), a.delays))
    for d, r in zip(a.delays, res):
        verdict = ""
        if a.expect:
            ok = r["fired"] == 1 and not r["oops"]
            off, on = r["mem_off"], r["mem_on"]
            ok &= len(off["dst"]) == 1
            if a.expect == "old":
                ok &= off["word"][0] >> 28 & 3 == 2 or on["use"] > 0      # the control shows the hazard
            else:
                # the engine never gets to see it: not in the table in use, off or on again
                # nor is the PPE started again on the table it was stopped with
                ok &= not on["in_use"]
                ok &= not off["in_use"] and off["use"] == 0 and on["use"] == 0 and len(set(r["tb"])) > 1
                if d >= 2000:       # noticed, and the PPE is not used any more: the entry is still
                    # there, or a wipe that came across it has cleared it and locked the PPE
                    ok &= (off["word"][0] >> 28 & 3 == 2 and r["dirty"] > 0 or
                           off["word"][0] == 0 and r["late"] >= 1) and r["fault"] == 1 and r["again"] != "0" and not on["on"]
                else:               # within the settle time: noticed, cleared everywhere, works
                    ok &= not any(off["word"] + on["word"]) and off["other"] == on["other"] == 0
                    ok &= (r["late"] >= 1 or r["early"]) and r["dirty"] == 0 and r["fault"] == 0 and r["again"] == "0" and on["on"] == 1
            bad += not ok
            verdict = "PASS" if ok else "FAIL"
        o, y = r["mem_off"], r["mem_on"]
        print("delay %4d ms: entry afterwards %s, bound in the table in use %d/%d, in others %d/%d (off/on again)" % (
              d, " ".join("0x%08x" % w for w in o["word"]), o["use"], y["use"], o["other"], y["other"]))
        print("delay %4d ms: fired=%d after_wipe=%d bound_after=%d retired_dirty=%s late_writeback=%d "
              "enable_again_rc=%s fault=%d (%s) tables=%d%s %s" % (
                  d, r["fired"], r["after"], r["bound"], r["dirty"], r["late"], r["again"],
                  r["fault"], r["why"], len(set(r["tb"])), " before the switch" if r["early"] else "", verdict), flush=True)
    print("RESULT %s (MODEL-TESTED)" % ("PASS" if not bad else "FAIL"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
