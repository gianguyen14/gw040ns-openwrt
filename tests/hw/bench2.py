#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Forwarding speed of a GW040-NS, measured from two computers outside of it.

    client A -- LAN port -- GW040-NS -- GPON or test WAN -- server B

  bench2.py --a USER@A --b USER@B --modem root@192.168.1.1 --server ADDRESS-OF-B-SEEN-FROM-A
            --mode sw|hw --out DIR [--server6 ADDRESS] [--seconds 30] [--dry-run]

Runs on any computer that reaches all three over SSH with keys. A and B need iperf3 and ping. It
only reads from the modem. HW NAT is switched by its owner ("gw040ns-accel enable" for a trial),
and --mode says what it should be now: a run in the wrong state is refused. Do sw, hw, hw, sw, with
the same cables, and compare those.

iperf3 on the modem measures its CPU and says nothing about forwarding: A or B being the modem is
refused. The byte counters of eth0 and eth1 come from the port hardware and include what the PPE
forwards, so they prove nothing. A run counts as HW NAT only if the PPE had bound flows, no fault, and
the network stack of the modem saw less than a fifth of the packets it saw in the software run of the
same test (--baseline). DIR holds addresses of your network: read before you publish it.

Stops, and ends the load, when the PPE reports a fault or the modem does not answer any more."""
import argparse, json, os, re, shlex, subprocess, sys, threading, time

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for o in ("a", "b", "modem", "server", "out"):
    ap.add_argument("--" + o, required=True)
ap.add_argument("--mode", choices=("sw", "hw"), required=True)
ap.add_argument("--baseline", help="--out of a finished sw run, needed for --mode hw"); ap.add_argument("--server6"); ap.add_argument("--seconds", type=int, default=30); ap.add_argument("--port", type=int, default=5201)
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()
SSH = os.environ.get("BENCH2_SSH", "ssh")
DBG = "/sys/kernel/debug/ppe/en7523_accel"
SNAP = ("mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null; echo @uptime; cat /proc/uptime; echo @stat; head -5 /proc/stat; echo @irq; cat /proc/interrupts; echo @soft; "
        "cat /proc/softirqs; echo @softnet; cat /proc/net/softnet_stat; echo @dev; cat /proc/net/dev; echo @ppe; cat %s 2>/dev/null; echo @hw; cat /sys/module/airoha_eth/parameters/en7523_hw_offload; "
        "echo @lro; ethtool -S eth0 2>/dev/null | grep hw_lro; echo @npu; cat /sys/kernel/debug/airoha_npu/status 2>/dev/null; echo @end" % DBG)


def die(m):
    print("STOP: " + m, file=sys.stderr); raise SystemExit(2)


def ssh(host, cmd, t=20, check=True):
    if a.dry_run:
        print("  %s: %s" % (host, cmd)); return ""
    try:
        r = subprocess.run([*shlex.split(SSH), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", host, cmd], capture_output=True, text=True, timeout=t)
    except subprocess.TimeoutExpired:
        if check:
            die("%s does not answer" % host)
        return ""
    if check and r.returncode:
        die("%s: %s: %s" % (host, cmd[:60], r.stderr.strip()[-200:]))
    return r.stdout


def snap():
    s = dict(zip(*[iter(re.split(r"^@(\w+)\n", ssh(a.modem, SNAP), flags=re.M)[1:])] * 2))
    s["cpu"] = [sum(int(x) for x in l.split()[1:]) for l in s["stat"].splitlines()[:1]] + [int(s["stat"].split()[4]) + int(s["stat"].split()[5])]
    s["ppe"] = {k: int(v) for k, v in re.findall(r"^(\w+) (-?\d+)\s*$", s.get("ppe", ""), re.M)}
    s["stack"] = [int(l.split()[0], 16) for l in s["softnet"].splitlines() if l.strip()]
    s["irqs"] = {f[-1]: sum(int(x) for x in f[1:] if x.isdigit()) for f in (l.split() for l in s["irq"].splitlines()[1:]) if len(f) > 2}
    s["on"] = s["hw"].strip() in ("1", "Y")
    return s


BASE = {}


def judge(name, r, s0, s1, sent):
    """what the counters of the modem say about a run"""
    tot = s1["cpu"][0] - s0["cpu"][0]; idle = s1["cpu"][1] - s0["cpu"][1]
    r["cpu_busy_percent"] = round(100 * (1 - idle / tot), 1) if tot else None
    d = {k: v - s0["irqs"].get(k, 0) for k, v in s1["irqs"].items()}
    r["irqs"] = {k: v for k, v in sorted(d.items(), key=lambda x: -x[1])[:8] if v}
    # packets given to the network stack, 32-bit counters, one for each CPU, counted after GRO
    cpu = sum((y - x) & 0xffffffff for x, y in zip(s0["stack"], s1["stack"]))
    r["packets_in_modem_stack"], r["packets_sent_by_endpoints"] = cpu, sent
    r["ppe"] = {k: s1["ppe"].get(k) for k in ("engine", "running", "bound", "bound_gpon_upstream", "fault", "last_stale", "late_writeback")}
    share = cpu / sent if sent else None
    r["stack_share"] = round(share, 4) if share is not None else None
    r["stack_share_sw"] = old = BASE.get(name)
    peak = max(s0["ppe"].get("bound", 0), s1["ppe"].get("bound", 0), r.pop("bound_max", 0))
    r["bound_max"] = peak
    r["path"] = ("HW NAT" if a.mode == "hw" and peak > 0 and not s1["ppe"].get("fault") and share is not None and old and share < old / 5
                 else "software" if a.mode == "sw" and not s1["on"] else "NOT PROVEN to be HW NAT")
    return r


def run(name, args, six=False):
    dst = a.server6 if six else a.server
    s0 = snap(); stop, load = threading.Event(), {"bound": 0, "why": None, "ping": ""}

    def ping():
        load["ping"] = ssh(a.a, "ping -i 0.2 -w %d %s | tail -3" % (a.seconds, dst), a.seconds + 20, False)

    def guard():
        miss = 0
        while not stop.wait(3):
            t = ssh(a.modem, "cat %s" % DBG, 6, False)
            f = dict(re.findall(r"^(\w+) (-?\d+)\s*$", t, re.M)); miss = 0 if t else miss + 1
            load["bound"] = max(load["bound"], int(f.get("bound", 0)))
            if f.get("fault", "0") != "0" or (a.mode == "hw" and miss >= 3):
                load["why"] = "PPE fault" if miss < 3 else "the modem does not answer"
                ssh(a.a, "pkill -x iperf3", 6, False); return
    ts = [threading.Thread(target=f, daemon=True) for f in (ping, guard)]; [t.start() for t in ts]
    out = ssh(a.a, "iperf3 -J -p %d -c %s -t %d %s" % (a.port, dst, a.seconds, args), a.seconds + 40, False)
    stop.set(); [t.join(a.seconds + 20) for t in ts]; s1 = snap()
    open(os.path.join(a.out, name + ".json"), "w").write(out)
    json.dump({"before": s0, "after": s1}, open(os.path.join(a.out, name + ".modem.json"), "w"), indent=1)
    if load["why"]:
        die("%s during %s. Now on the modem: gw040ns-accel disable" % (load["why"], name))
    try:
        j = json.loads(out)
    except ValueError:
        die("%s: no result of iperf3: %s" % (name, out[-200:]))
    if j.get("error"):
        die("%s: iperf3: %s" % (name, j["error"]))
    e = j["end"]; udp = "sum" in e and "lost_packets" in e["sum"]
    r = {"test": name, "ip": 6 if six else 4, "bound_max": load["bound"]}
    if udp:
        s = e["sum"]; r.update(mbit=round(s["bits_per_second"] / 1e6 * (1 - s["lost_percent"] / 100), 1), pps=round((s["packets"] - s["lost_packets"]) / s["seconds"]),
                               lost_percent=round(s["lost_percent"], 3), jitter_ms=round(s["jitter_ms"], 3)); sent = s["packets"]
    else:
        # the receiver counts, not the sender
        s = e["sum_received"]; r.update(mbit=round(s["bits_per_second"] / 1e6, 1), retransmits=e["sum_sent"].get("retransmits")); sent = round(s["bytes"] / 1448)
    m = re.search(r"([\d.]+)% packet loss", load["ping"]); q = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)", load["ping"])
    r.update(ping_loss_percent=float(m[1]) if m else None, ping_ms_min_avg_max=[float(x) for x in q.groups()] if q else None)
    r = judge(name, r, s0, s1, sent)
    print("  %-14s %8.1f Mbit/s  CPU %s %%  to the stack %s  bound %d  %s" % (name, r["mbit"], r["cpu_busy_percent"], r["stack_share"], r["bound_max"], r["path"]), flush=True)
    return r


TESTS = [("tcp_up_1", ""), ("tcp_up_8", "-P 8"), ("tcp_down_1", "-R"), ("tcp_down_8", "-R -P 8"),
         ("udp_up_1400", "-u -l 1400 -b 0"), ("udp_down_1400", "-u -l 1400 -b 0 -R"), ("udp_up_64", "-u -l 64 -b 0"), ("udp_down_64", "-u -l 64 -b 0 -R")]
if a.mode == "hw" and not a.dry_run:
    try:
        old = json.load(open(os.path.join(a.baseline or "", "summary.json")))
        assert old["mode"] == "sw"
    except (OSError, ValueError, KeyError, AssertionError):
        die("--mode hw needs --baseline with the directory of a finished sw run")
    BASE.update({x["test"]: x["stack_share"] for x in old["results"]})
if a.dry_run:
    print("would run, %d s each: %s" % (a.seconds, ", ".join(t[0] for t in TESTS))); ssh(a.modem, SNAP); raise SystemExit(0)
for h, n in ((a.a, "A"), (a.b, "B")):
    if "gw040-ns" in ssh(h, "cat /tmp/sysinfo/board_name 2>/dev/null; true"):
        die("%s is the modem itself: that does not measure forwarding" % n)
    if "yes" not in ssh(h, "command -v iperf3 >/dev/null && echo yes; true"):
        die("%s has no iperf3" % n)
own = ssh(a.modem, "cat /tmp/sysinfo/board_name; ip -o addr show | awk '{print $4}' | cut -d/ -f1").split()
if own[:1] != ["vnpt,gw040-ns"]:
    die("%s is not a GW040-NS" % a.modem)
if a.server in own or a.server6 in own:
    die("the server address belongs to the modem")
for d in filter(None, (a.server, a.server6)):
    via = re.search(r"via (\S+)", ssh(a.a, "ip route get " + d))
    if not via or not (via[1] in own):
        die("A does not send to %s through the modem (%s)" % (d, via[1] if via else "direct"))
s = snap()
if s["on"] != (a.mode == "hw"):
    die("HW NAT is %s, --mode says %s" % ("on" if s["on"] else "off", a.mode))
if s["ppe"].get("fault"):
    die("the PPE has a fault")
if os.path.exists(os.path.join(a.out, "summary.json")):
    die("%s holds a run already" % a.out)
os.makedirs(a.out, exist_ok=True)
open(os.path.join(a.out, "versions.txt"), "w").write(ssh(a.modem, "cat /etc/openwrt_release; uname -a; gw040ns-accel status 2>/dev/null; true") + ssh(a.a, "uname -a; iperf3 -v | head -1") + ssh(a.b, "uname -a; iperf3 -v | head -1"))
ssh(a.b, "pkill -x iperf3; sleep 1; iperf3 -s -D -p %d" % a.port)
try:
    res = [run(n + ("_v6" if six else ""), x, six) for six in ((False, True) if a.server6 else (False,)) for n, x in TESTS]
finally:
    ssh(a.b, "pkill -x iperf3", check=False)
json.dump({"mode": a.mode, "seconds": a.seconds, "results": res}, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
print("written to %s" % a.out)
