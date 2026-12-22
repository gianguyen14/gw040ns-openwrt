#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end HW NAT test: the real driver on the EN7523 QEMU twin, with real
connections routed between lan1 and lan4 through an nftables flowtable.

Needs a twin with "ppe-learn" (qemu-ppe-learn.patch here): it reports a slot for
a packet it does not know, as the PPE does, so the driver can bind the flow, and
it then forwards the flow itself. Frames enter and leave the twin over a UDP
socket; both ends of every connection are played by this script.

MODEL-TESTED only. Which slot is offered, when a write-back lands and what a
FIN does are choices of the model.

usage: hil_flow.py --qemu QEMU --kernel Image --dtb DTB [--case NAME ...]"""
import argparse, collections, os, pty, re, select, socket, struct, subprocess, sys, tempfile, time

P = "/sys/module/airoha_eth/parameters"
DBG = "/sys/kernel/debug/ppe/en7523_accel"
CMAC, SMAC = bytes.fromhex("020000000001"), bytes.fromhex("020000000004")
CIP, SIP = "192.168.50.2", "10.9.0.2"
SETUP = """dmesg -n 1; mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null
/etc/init.d/network stop; /etc/init.d/firewall stop; sleep 2
for i in 1 4; do ip link set lan$i nomaster; ip addr flush dev lan$i; done; ip link set br-lan down
ip link set eth0 up; ip link set lan1 up; ip link set lan4 up
ip addr add 192.168.50.1/24 dev lan1; ip addr add 10.9.0.1/24 dev lan4
echo 1 > /proc/sys/net/ipv4/ip_forward; echo 3 > %s/en7523_offload
""" % P
RULES = """nft flush ruleset; printf 'table inet t {
 flowtable f { hook ingress priority 0; devices = { lan1, lan4 }; flags offload; }
 chain c_forward { type filter hook forward priority 0; meta l4proto { tcp, udp } flow add @f; }
 chain c_nat { type nat hook postrouting priority 100; oifname "lan4" masquerade; }
 }' | nft -f - ; echo NFT=$?"""


def csum(b):
    b += b"\0" * (len(b) & 1)
    s = sum(struct.unpack("!%dH" % (len(b) // 2), b))
    while s >> 16:
        s = (s & 0xffff) + (s >> 16)
    return ~s & 0xffff


def ip4(src, dst, proto, l4, ttl=64):
    h = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(l4), 1, 0, ttl, proto, 0,
                    socket.inet_aton(src), socket.inet_aton(dst))
    return h[:10] + struct.pack("!H", csum(h)) + h[12:] + l4


def l4sum(src, dst, proto, l4, off):
    ph = socket.inet_aton(src) + socket.inet_aton(dst) + struct.pack("!BBH", 0, proto, len(l4))
    c = csum(ph + l4)
    return l4[:off] + struct.pack("!H", c or 0xffff) + l4[off + 2:]


def udp(src, dst, sp, dp, data):
    return ip4(src, dst, 17, l4sum(src, dst, 17, struct.pack("!4H", sp, dp, 8 + len(data), 0) + data, 6))


def tcp(src, dst, sp, dp, seq, ack, flags, data=b""):
    return ip4(src, dst, 6, l4sum(src, dst, 6, struct.pack("!HHIIBBHHH", sp, dp, seq & 0xffffffff,
               ack & 0xffffffff, 0x50, flags, 65000, 0, 0) + data, 16))


class Guest:
    def __init__(self, a, extra=()):
        self.log = tempfile.TemporaryFile()
        self.n = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.n.bind(("127.0.0.1", 0))
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0))
        self.peer = s.getsockname(); s.close()
        self.m, sl = pty.openpty()
        cmd = [a.qemu, "-M", "en7523-gw040ns,pdidr=2", "-m", "512M", "-smp", "2",
               "-kernel", a.kernel, "-dtb", a.dtb,
               "-netdev", "socket,id=n0,udp=127.0.0.1:%d,localaddr=127.0.0.1:%d" % (self.n.getsockname()[1], self.peer[1]),
               "-global", "en7523-eth.netdev=n0", "-global", "en7523-eth.ppe-trace=on",
               "-global", "en7523-eth.ppe-learn=on", *extra, "-nographic", "-no-reboot"]
        self.p = subprocess.Popen(cmd, stdin=sl, stdout=sl, stderr=self.log, close_fds=True)
        os.close(sl)
        self.buf, self.rx, self.gw, self.k = "", [], {}, 0
        self.wait(r"Please press Enter", 150); os.write(self.m, b"\n")
        self.wait(r"root@[^#]*#", 30); self.pump(12)
        for _ in range(10):         # the console may still be busy with boot messages
            self.k += 1; self.buf = ""
            os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)):
                break
        for l in SETUP.strip().splitlines():
            self.sh(l)

    def close(self):
        self.p.kill(); self.p.wait(); os.close(self.m); self.n.close(); self.log.close()

    def trace(self):
        self.log.seek(0)
        return self.log.read().decode("utf-8", "replace")

    def frame(self, f):
        """Answer ARP for both hosts, learn the router's MACs, keep the rest."""
        et = f[12:14]
        if et == b"\x08\x06" and f[20:22] == b"\0\1":
            who, me = f[38:42], None
            if who == socket.inet_aton(CIP): me = CMAC
            if who == socket.inet_aton(SIP): me = SMAC
            if me:
                self.gw[me] = f[6:12]
                self.n.sendto((f[6:12] + me + b"\x08\x06" + struct.pack("!HHBBH", 1, 0x800, 6, 4, 2) +
                               me + who + f[22:32]).ljust(60, b"\0"), self.peer)
        elif et == b"\x08\x06" and f[20:22] == b"\0\2":
            self.gw[f[32:38]] = f[22:28]
        elif et == b"\x08\x00":
            self.rx.append(f)

    def pump(self, t, until=None):
        end = time.time() + t
        while True:
            left = end - time.time()
            r, _, _ = select.select([self.m, self.n], [], [], max(0, min(left, 0.1)))
            if self.m in r:
                self.buf += os.read(self.m, 65536).decode("utf-8", "replace")
            if self.n in r:
                self.frame(self.n.recv(65536))
            if until and until():
                return True
            if left <= 0:
                return False

    def wait(self, pat, t):
        if not self.pump(t, lambda: re.search(pat, self.buf)):
            raise SystemExit("FAIL: no '%s' on the console; last output:\n%s" % (pat, self.buf[-1500:]))

    def sh(self, cmd, t=60):
        self.k += 1
        self.buf = ""
        # the marker is split so that the echo of the command does not match
        os.write(self.m, (cmd + "\necho __E''ND%d_$?__\n" % self.k).encode())
        self.wait(r"__END%d_\d+__" % self.k, t)
        return self.buf

    def arp(self):
        for mac, ip, gw in ((CMAC, CIP, "192.168.50.1"), (SMAC, SIP, "10.9.0.1")):
            for _ in range(10):
                self.n.sendto((b"\xff" * 6 + mac + b"\x08\x06" + struct.pack("!HHBBH", 1, 0x800, 6, 4, 1) + mac +
                               socket.inet_aton(ip) + b"\0" * 6 + socket.inet_aton(gw)).ljust(60, b"\0"), self.peer)
                if self.pump(1, lambda: mac in self.gw):
                    break
            else:
                raise SystemExit("FAIL: no ARP reply from " + gw)

    def send(self, mac, pkt):
        self.n.sendto((self.gw[mac] + mac + b"\x08\x00" + pkt).ljust(60, b"\0"), self.peer)

    def recv(self, mac, t=2.0):
        def got():
            for i, f in enumerate(self.rx):
                if f[:6] == mac:
                    return i + 1
        self.pump(t, got)
        i = got()
        return self.rx.pop(i - 1)[14:] if i else None

    def stats(self):
        r = {k: int(v) for k, v in re.findall(r"^(\w+) (-?\d+)\s*$", self.sh("cat " + DBG), re.M)}
        # counters an older driver does not have
        return collections.defaultdict(lambda: -1, r)


class Conn:
    """One connection from the client; the server end answers from here too."""

    def __init__(self, g, proto, sp, dp=80):
        self.g, self.proto, self.sp, self.dp, self.nat = g, proto, sp, dp, None
        self.cs, self.ss = 1000, 5000
        self.bad = ""

    def parse(self, p, src, dst):
        """Checks what the router did to the packet, returns (sport, dport, l4)."""
        n = struct.unpack("!H", p[2:4])[0]; p = p[:n]
        l4 = p[20:]
        ph = p[12:20] + struct.pack("!BBH", 0, p[9], len(l4))
        if csum(p[:20]) or csum(ph + l4) or p[8] != 63 or \
           p[12:20] != socket.inet_aton(src) + socket.inet_aton(dst):
            self.bad = "bad packet " + p[:40].hex()
        return struct.unpack("!HH", l4[:4]) + (l4,)

    def up(self, flags=0x18, data=b"x" * 32, t=2.0):
        """client -> server; True if it arrived translated"""
        pkt = udp(CIP, SIP, self.sp, self.dp, data) if self.proto == "udp" else \
            tcp(CIP, SIP, self.sp, self.dp, self.cs, self.ss, flags, data)
        self.g.rx.clear(); self.g.send(CMAC, pkt)
        p = self.g.recv(SMAC, t)
        if p is None:
            return False
        self.nat = self.parse(p, "10.9.0.1", SIP)[0]
        self.cs += len(data) + bool(flags & 3) if self.proto == "tcp" else 0
        return True

    def down(self, flags=0x18, data=b"y" * 32, t=2.0):
        pkt = udp(SIP, "10.9.0.1", self.dp, self.nat, data) if self.proto == "udp" else \
            tcp(SIP, "10.9.0.1", self.dp, self.nat, self.ss, self.cs, flags, data)
        self.g.rx.clear(); self.g.send(SMAC, pkt)
        p = self.g.recv(CMAC, t)
        if p is None:
            return False
        self.parse(p, SIP, CIP)
        self.ss += len(data) + bool(flags & 3) if self.proto == "tcp" else 0
        return True

    def open(self):
        if self.proto == "tcp":
            self.ss = 0
            ok = self.up(2, b"")
            self.ss = 5000
            ok = ok and self.down(0x12, b"") and self.up(0x10, b"")
        else:
            ok = self.up() and self.down()
        return ok

    def run(self, n):
        return all(self.up() and self.down() for _ in range(n))


def hits(g):
    return len(re.findall("PPE_TRACE pkt-hit", g.trace()))


def bind(g, c, tries=30):
    """Keep the connection busy until the PPE forwards it in both directions."""
    for _ in range(tries):
        h = hits(g)
        if not c.run(1):
            return False
        if hits(g) >= h + 2:
            return True
        g.pump(0.3)
    return False


def start(g):
    assert "NFT=0" in g.sh(RULES), g.buf
    g.arp()
    g.sh("echo 1 > %s/en7523_hw_offload" % P)


def expect(errs, cond, what):
    if not cond:
        errs.append(what)


def case_nat(a, errs):
    """Flows bind, are translated correctly, end without a wipe, and a removed
    ruleset stops them at once."""
    g = Guest(a)
    try:
        start(g)
        t, u = Conn(g, "tcp", 40001), Conn(g, "udp", 40002)
        expect(errs, t.open() and u.open(), "connections do not open")
        expect(errs, bind(g, t), "TCP flow never bound")
        expect(errs, bind(g, u), "UDP flow never bound")
        h = hits(g)
        expect(errs, t.run(20) and u.run(20), "packets lost on bound flows")
        expect(errs, hits(g) >= h + 80, "bound flows not forwarded by the PPE (%d hits)" % (hits(g) - h))
        s = g.stats()
        expect(errs, s["bound"] == 4, "bound %d, expected 4" % s["bound"])
        expect(errs, "sram=1" not in g.trace(), "SRAM table in use")
        # the hardware ends the entries itself on FIN: no wipe needed
        t.up(0x11, b""); t.down(0x11, b""); t.up(0x10, b""); g.pump(4)
        s2 = g.stats()
        expect(errs, s2["table_switches"] == s["table_switches"], "a closed connection caused a wipe")
        expect(errs, u.run(5), "UDP flow broken by the end of the TCP flow")
        g.pump(3); s2 = g.stats()
        expect(errs, s2["orphan_bind"] == 0 and s2["fault"] == 0 and s2["audit_runs"] > 0, "audit: %s" % dict(s)2)
        # a new rule that forbids the traffic must stop the bound flow
        g.sh("nft flush ruleset; nft 'table inet deny { chain c_forward { type filter hook forward priority 0; policy drop; }; }'")
        g.pump(4)
        h = hits(g)
        expect(errs, not any(u.up(t=0.5) for _ in range(5)), "traffic passes after it was forbidden")
        expect(errs, hits(g) == h, "PPE still forwards a removed flow")
        s2 = g.stats()
        expect(errs, s2["bound"] == 0 and s2["fault"] == 0 and s2["engine"] == 1, "after removal: %s" % dict(s)2)
        errs += [c.bad for c in (t, u) if c.bad]
    finally:
        g.close()


def late(a, errs, sram):
    g = Guest(a, ["-global", "en7523-eth.ppe-wb-real-ms=%d" % 25000])
    try:
        if sram:
            g.sh("echo 1 > %s/en7523_sram" % P)
        start(g)
        u = Conn(g, "udp", 40002)
        expect(errs, u.open() and bind(g, u), "flow never bound")
        expect(errs, ("sram=1" in g.trace()) == sram, "SRAM use differs from en7523_sram=%d" % sram)
        g.sh("nft flush ruleset"); g.pump(3)
        s = g.stats()
        expect(errs, s["bound"] == 0 and s["fault"] == 0, "after removal: %s" % dict(s))
        # come back to the table the write is aimed at
        for _ in range(8):
            tb = re.findall(r"wr off=0x0e20 val=(0x\w+)", g.trace())
            if sram or tb[-1] == tb[len(tb) - 1 - s["table_switches"] % 4] and len(set(tb)) == 4 and tb.count(tb[-1]) > 1 \
               and not re.search("real-wb", g.trace()):
                break
            g.sh("echo 0 > %s/en7523_hw_offload; echo 1 > %s/en7523_hw_offload" % (P, P))
        g.pump(60, lambda: "real-wb landed" in g.trace())
        m = re.search(r"real-wb landed.*live=(\d)", g.trace())
        expect(errs, bool(m), "the write-back never landed")
        g.pump(8)
        s = g.stats()
        if not sram and m and m[1] == "0":
            print("  (landed in a retired table: %d found)" % s["retired_dirty_entries"])
            expect(errs, s["retired_dirty_entries"] >= 1, "write into a retired table not seen")
        else:
            expect(errs, s["orphan_bind"] == 1 and s["fault"] == 1 and s["engine"] == 0,
                   "stale entry in the live table not caught: %s" % dict(s))
    finally:
        g.close()


def case_late_table(a, errs):
    """A write-back that outlives the whole table ring is found by the audit."""
    late(a, errs, False)


def case_late_sram(a, errs):
    """The same for an SRAM entry, with en7523_sram=1."""
    late(a, errs, True)


CASES = {"nat": case_nat, "late-table": case_late_table, "late-sram": case_late_sram}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qemu", required=True); ap.add_argument("--kernel", required=True)
    ap.add_argument("--dtb", required=True); ap.add_argument("--case", action="append", choices=sorted(CASES))
    ap.add_argument("--keep-trace", help="unused twin output goes to this file on failure")
    a = ap.parse_args()
    bad = 0
    for n in a.case or CASES:
        errs = []
        try:
            CASES[n](a, errs)
        except (SystemExit, KeyError, AssertionError) as e:
            errs.append(repr(e)[:1500])
        print("%s %s%s" % ("FAIL" if errs else "PASS", n, "".join("\n  - " + e for e in errs)), flush=True)
        bad += bool(errs)
    print("RESULT %s (MODEL-TESTED)" % ("FAIL" if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
