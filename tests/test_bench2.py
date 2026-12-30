#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""tests/hw/bench2.py against a made-up SSH: does it refuse what it has to refuse, and does it call only
a run that passed the stack by HW NAT? The numbers here are invented to test the script. They are no benchmark."""
import json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
host, cmd = sys.argv[-2:]; W = os.environ["W"]; m = os.environ["CASE"]; hw = "hw" in m
def n():
    f = W + "/n"; v = int(open(f).read()) + 1 if os.path.exists(f) else 1; open(f, "w").write(str(v)); return v
if "@uptime" in cmd:
    k = n(); step = 1000 if "hwgood" in m else 90000
    print("@uptime\n1 1\n@stat\ncpu %d 0 0 %d 0 0 0 0\n@irq\n CPU0 CPU1\n 1: %d 0 x eth\n@soft\n@softnet\n%08x 0 0\n%08x 0 0\n@dev\n@ppe\nengine 1\nbound %d\nfault 0\n@hw\n%s\n@lro\n@npu\n@end" % (
        k * 100, k * 100, k * 10, (0xffffff00 + k * step) & 0xffffffff, 5, 4 if hw else 0, "Y" if hw else "N"))
elif "en7523_accel" in cmd: print("bound 4\nfault %d" % ("fault" in m))
elif "ip -o addr" in cmd: print("vnpt,gw040-ns\n192.168.1.1\n100.64.0.2")
elif "board_name" in cmd: print("vnpt,gw040-ns" if ("self" in m and host == "a") else "")
elif "command -v" in cmd: print("yes")
elif "ip route get" in cmd: print("10.9.9.9 via %s dev e" % ("192.168.1.254" if "around" in m else "192.168.1.1"))
elif "ping" in cmd: print("5 packets, 0% packet loss\nrtt min/avg/max/mdev = 1.0/2.0/3.0/0 ms")
elif "iperf3 -J" in cmd:
    if "fault" in m: import time; time.sleep(5)
    print(json.dumps({"end": {"sum": {"bits_per_second": 1e8, "lost_percent": 0, "packets": 100000, "lost_packets": 0, "seconds": 1, "jitter_ms": 0}}} if " -u " in cmd else
        {"end": {"sum_received": {"bits_per_second": 1e8, "bytes": 144800000}, "sum_sent": {"retransmits": 3}}}))
'''
bad = 0
with tempfile.TemporaryDirectory() as d:
    f = d + "/ssh"; open(f, "w").write(FAKE); os.chmod(f, 0o755)

    def run(case, mode, *x, server="10.9.9.9"):
        e = dict(os.environ, W=d, CASE=case, BENCH2_SSH=f)
        r = subprocess.run([sys.executable, HERE + "/hw/bench2.py", "--a", "a", "--b", "b", "--modem", "m", "--server", server,
                            "--mode", mode, "--out", d + "/" + case, "--seconds", "1", *x], env=e, capture_output=True, text=True)
        p = d + "/" + case + "/summary.json"
        return r.returncode, r.stdout + r.stderr, {x["path"] for x in json.load(open(p))["results"]} if os.path.exists(p) else set()

    def ok(c, w):
        global bad
        bad += not c; print("  %s %s" % ("ok  " if c else "FAIL", w))
    r = run("sw", "sw"); ok(r[0] == 0 and r[2] == {"software"}, "software run %s" % (r[1][-200:] if r[0] else ""))
    b = ("--baseline", d + "/sw")
    r = run("hwgood", "hw", *b); ok(r[0] == 0 and r[2] == {"HW NAT"}, "flows bound and the stack passed by: HW NAT")
    r = run("hwslow", "hw", *b); ok(r[0] == 0 and r[2] == {"NOT PROVEN to be HW NAT"}, "flows bound, but everything went through the stack: not called HW NAT")
    for case, mode, x, s, why in (("hw1", "hw", (), "10.9.9.9", "--baseline"), ("sw2", "hw", b, "10.9.9.9", "HW NAT is off"), ("hw3", "sw", (), "10.9.9.9", "HW NAT is on"),
                                  ("self", "sw", (), "10.9.9.9", "is the modem itself"), ("around", "sw", (), "10.9.9.9", "through the modem"),
                                  ("own", "sw", (), "192.168.1.1", "belongs to the modem"), ("hwfault", "hw", b, "10.9.9.9", "PPE fault"), ("sw", "sw", (), "10.9.9.9", "holds a run")):
        r = run(case, mode, *x, server=s); ok(r[0] == 2 and why in r[1], "refused: " + why)
print("[%s] two-endpoint benchmark script" % ("FAIL" if bad else "PASS")); sys.exit(bool(bad))
