#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
""""gw040ns-ppe-diag port" in the RAM-boot image on the EN7523 QEMU twin: does it tell the
kinds of SRAM port apart, and is the engine off afterwards? All kinds in parallel.

usage: hil_ppe_diag.py --qemu QEMU --kernel Image --dtb DTB      MODEL-TESTED only."""
import argparse, os, re, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hil_flow as hf

# EN/table: (write, read) that must be acknowledged. None: the PPE has been locked since the
# probe, it was never set up and the test is refused
A, T = "ack", "timeout"
WANT = {"works": {}, "timeout-read": {"00": (A, T), "01": (A, T)}, "timeout-table-late": {"00": (T, T), "10": (T, T)},
        "timeout": None, "dead-read": {k: (A, T) for k in ("00", "01", "10", "11")}}
ap = argparse.ArgumentParser()
for o in ("qemu", "kernel", "dtb"):
    ap.add_argument("--" + o, required=True)
ap.add_argument("--boot-en", action="store_true")
a = ap.parse_args()
if a.boot_en:       # the port answers at probe, the engine runs then
    WANT["timeout"] = {"00": (T, T), "01": (T, T)}
a.one_port = True


def one(port):
    errs = []
    g = hf.Guest(a, ["-global", "en7523-eth.ppe-sram-stopped=" + port, "-global", "en7523-eth.ppe-boot-en=" + ("on" if a.boot_en else "off")])
    try:
        t = g.sh("gw040ns-ppe-diag port; echo RC=$?", 60)
        if WANT[port] is None:
            if "RC=1" not in t or g.stats()["engine"] != 0:
                errs.append("not refused: " + t[-400:])
            return port, errs
        got = {e + b: (w, r, d) for e, b, w, r, d in re.findall(r"port_en(\d)_table(\d) write=(\w+) read=(\w+) data=(\w+)", t)}
        for k in ("00", "01", "10", "11"):
            w = WANT[port].get(k, (A, A))
            if k not in got or got[k][:2] != w or (got[k][2] == "ok") != (w == (A, A)):
                errs.append("EN=%s table=%s: %s, expected %s" % (k[0], k[1], got.get(k), w))
        if port != "dead-read" and not re.search(r"flush_result 0\s", t):
            errs.append("flush failed")
        if "engine_on_at_end %d" % (a.boot_en and port != "dead-read") not in t or "sw_path 1" not in t or \
           "RC=%d" % (a.boot_en and port == "dead-read") not in t:     # locked, so not as at boot
            errs.append("not off at the end: " + t[-400:])
    finally:
        g.close()
    return port, errs


bad = 0
with ThreadPoolExecutor(5) as ex:
    for port, errs in ex.map(one, WANT):
        bad += bool(errs)
        print("%s %s %s" % ("FAIL" if errs else "ok  ", port, "; ".join(errs)), flush=True)
bad += bool(hf.KLOG)
print("RESULT %s %s(MODEL-TESTED)" % ("FAIL" if bad else "PASS", "\n".join(hf.KLOG)))
raise SystemExit(bool(bad))
