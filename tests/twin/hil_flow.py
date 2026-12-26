#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end HW NAT test: the real driver, with real connections routed through
an nftables flowtable. Both ends of every connection are played by this script.

On the EN7523 QEMU twin (lan1 to lan4, or both ends on lan1 with --one-port):

Needs a twin with "ppe-learn" (part of it by now): it reports a slot for
a packet it does not know, as the PPE does, so the driver can bind the flow, and
it then forwards the flow itself. MODEL-TESTED only: which slot is offered, when a
write-back lands and what a FIN does are choices of the model.

  hil_flow.py --qemu QEMU --kernel Image --dtb DTB [--case NAME ...]

On a real GW040-NS, from a Linux PC with one cable to lan1 and the serial console:

  sudo hil_flow.py --tty /dev/ttyUSB0 --iface eth0 --i-booted-from-ram

Only with the RAM-boot image and its shell prompt open; the script refuses any
other root file system. It takes the network of the router down, changes nothing
in flash, and leaves the offload off. The network card must not be used for
anything else. What the PPE forwarded is what the CPU port did not count."""
import threading, argparse, collections, os, pty, re, select, socket, struct, subprocess, sys, tempfile, termios, time, tty, json

P = "/sys/module/airoha_eth/parameters"
DBG = "/sys/kernel/debug/ppe/en7523_accel"
CMAC, SMAC = bytes.fromhex("020000000001"), bytes.fromhex("020000000004")
CIP, SIP = "192.168.50.2", "10.9.0.2"
SETUP = """dmesg -n 1; mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null
/etc/init.d/network stop; /etc/init.d/firewall stop; sleep 2
for i in 1 4; do ip link set lan$i nomaster; ip addr flush dev lan$i; done; ip link set br-lan down
ip link set eth0 up; ip link set lan1 up; ip link set SRV up
ip addr add 192.168.50.1/24 dev lan1; ip addr add 10.9.0.1/24 dev SRV
for i in all lan1; do echo 0 > /proc/sys/net/ipv4/conf/$i/send_redirects; done
echo 1 > /proc/sys/net/ipv4/ip_forward; echo 3 > %s/en7523_offload
""" % P
RULES = """nft flush ruleset; printf 'table inet t {
 flowtable f { hook ingress priority 0; devices = { DEVS }; flags offload; }
 chain c_forward { type filter hook forward priority 0; meta l4proto { tcp, udp } flow add @f; }
 chain c_nat { type nat hook postrouting priority 100; ip daddr 10.9.0.0/24 masquerade; }
 }' | nft -f - ; echo NFT=$?"""


# what the kernel must never say, whatever the test was about
COMPLAINT = (r"WARNING: |UBSAN: |BUG: |BUG |Oops|ODEBUG: |DMA-API: [^:]*: |Internal error|Unable to handle|INFO: (possible|trying|"
             r"inconsistent|rcu|task|suspicious)|scheduling while atomic|sleeping function|irq [0-9]+: nobody cared|suspicious RCU")
KLOG = []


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


class Outside:
    """Registers and memory of the twin, read and written from outside the guest (qtest), and
    counters of the model (QMP). Does not ask the driver under test anything."""
    GLO, TB_CFG, TB_BASE, GDM = 0x1fb50e00, 0x1fb50e1c, 0x1fb50e20, (0x1fb50500, 0x1fb51500)

    def __init__(self):
        self.dir = tempfile.mkdtemp()
        self.args = ["-accel", "tcg", "-qtest", "unix:%s/qt,server=on,wait=off" % self.dir, "-qtest-log", "none",
                     "-qmp", "unix:%s/qmp,server=on,wait=off" % self.dir]
        self.q = self.m = None

    def _line(self, s, buf):
        while b"\n" not in buf:
            d = s.recv(1 << 20)
            if not d:
                raise SystemExit("FAIL: the twin is gone")
            buf += d
        i = buf.index(b"\n"); l = bytes(buf[:i]).decode(); del buf[:i + 1]
        return l

    def cmd(self, c):
        if not self.q:
            self.q = socket.socket(socket.AF_UNIX); self.q.settimeout(20); self.q.connect(self.dir + "/qt"); self.qb = bytearray()
        self.q.sendall((c + "\n").encode())
        while True:
            l = self._line(self.q, self.qb)
            if l.startswith("OK"):
                return l[3:]
            if not l.startswith("IRQ"):
                raise SystemExit("FAIL: qtest: " + l)

    def rd(self, a):
        return int(self.cmd("readl 0x%x" % a), 16)

    def wr(self, a, v):
        self.cmd("writel 0x%x 0x%x" % (a, v))

    def mem(self, a, n):
        return bytes.fromhex(self.cmd("read 0x%x 0x%x" % (a, n))[2:])

    def keep_en(self):
        """For a twin whose PPE does not survive the FE reset of the driver: EN is set again from
        outside right after it, as on the modem, where the engine still runs then. The driver
        reads EN later in its probe."""
        def f():
            while not os.path.exists(self.dir + "/qt"):
                time.sleep(0.01)
            while self.rd(self.GLO) & 1:
                pass
            self.wr(self.GLO, self.rd(self.GLO) | 1)
        self.keeper = threading.Thread(target=f, daemon=True); self.keeper.start()

    def gdm(self):
        return self.rd(self.GDM[0]), self.rd(self.GDM[1])

    def qmp(self, ex, **k):
        if not self.m:
            self.m = socket.socket(socket.AF_UNIX); self.m.settimeout(20); self.m.connect(self.dir + "/qmp"); self.mb = bytearray()
            self._line(self.m, self.mb); self.qmp("qmp_capabilities")
        self.m.sendall((json.dumps({"execute": ex, "arguments": k}) + "\n").encode())
        while True:
            r = json.loads(self._line(self.m, self.mb))
            if "return" in r:
                return r["return"]
            if "error" in r:
                raise SystemExit("FAIL: qmp: %s" % r["error"])

    def drops(self):
        """packets sent to a stopped PPE, to a closed port or to the wrong CPU port"""
        if not hasattr(self, "eth"):
            self.eth = next("/machine/unattached/" + e["name"] for e in self.qmp("qom-list", path="/machine/unattached")
                            if e["type"] == "child<en7523-eth>")
        return self.qmp("qom-get", path=self.eth, property="ppe-debug-disabled-drops")


# how the SRAM port of the PPE refuses, in the words of the twin
PORTS = {"works": (), "timeout": ("ppe-sram-stopped=timeout",), "timeout-read": ("ppe-sram-stopped=read-needs-en",),
           "timeout-table": ("ppe-sram-off-mode=timeout",), "timeout-both": ("ppe-sram-stopped=timeout", "ppe-sram-off-mode=timeout"),
           "timeout-table-late": ("ppe-sram-off-mode=timeout-late",), "dead-read": ("ppe-sram-stopped=dead-read",), "dead": ("ppe-sram-stopped=dead",)}


def port_props(port, boot_en, strict=True):
    """options of the twin. boot_en: the PPE runs from the boot on, and loses packets when it is
    stopped. strict: needs qemu-ppe-learn.patch"""
    p = [*PORTS[port], *(("ppe-boot-en=on", "ppe-drop-when-disabled=on") if boot_en else ()),
         *(("ppe-cpu-port-strict=on",) if boot_en and strict else ())]
    return [y for q in p for y in ("-global", "en7523-eth." + q)]


def classes(v):
    """ports of unicast, broadcast, multicast and other packets in a GDM_FWD_CFG value"""
    return [v >> n & 15 for n in (12, 8, 4, 0)]


def on_stopped_ppe(trace, en, gdm):
    """Every register write of the driver in order: how often is EN off while a packet class of
    GDM1 or GDM2 is on PPE1? EN and the two values are those before the first write in TRACE."""
    gdm, bad, stops = list(gdm), [], 0
    for off, v in re.findall(r"wr off=0x(0e00|0500|1500) val=0x(\w+)", trace):
        v = int(v, 16)
        if off == "0e00":
            stops += en and not v & 1; en = v & 1
        else:
            gdm[off == "1500"] = v
        if not en and (4 in classes(gdm[0]) or 4 in classes(gdm[1])):
            bad.append("EN=0 GDM1=%08x GDM2=%08x" % tuple(gdm))
    return bad, stops


class Guest:
    def __init__(self, a, extra=()):
        self.log = tempfile.TemporaryFile()
        self.n = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.n.bind(("127.0.0.1", 0))
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0))
        self.peer = s.getsockname(); s.close()
        self.m, sl = pty.openpty()
        cmd = [a.qemu, "-M", getattr(a, "machine", "en7523-gw040ns,pdidr=2"), "-m", "512M", "-smp", "2",
               "-kernel", a.kernel, "-dtb", a.dtb,
               "-netdev", "socket,id=n0,udp=127.0.0.1:%d,localaddr=127.0.0.1:%d" % (self.n.getsockname()[1], self.peer[1]),
               "-global", "en7523-eth.netdev=n0", "-global", "en7523-eth.ppe-trace=on",
               "-global", "en7523-eth.ppe-learn=on", *getattr(a, "twin", ()), *extra, "-nographic", "-no-reboot"]
        self.out = Outside(); cmd += self.out.args
        self.p = subprocess.Popen(cmd, stdin=sl, stdout=sl, stderr=self.log, close_fds=True)
        os.close(sl)
        if getattr(a, "keep_en", False):
            self.out.keep_en()
        self.buf, self.rx, self.gw, self.k = "", [], {}, 0
        self.wait(r"Please press Enter", 150); os.write(self.m, b"\n")
        self.wait(r"root@[^#]*#", 30); self.pump(12)
        self.setup(a.one_port)

    def setup(self, one_port):
        global SMAC
        self.srv = "lan1" if one_port else "lan4"
        SMAC = bytes.fromhex("020000000401" if one_port else "020000000004")
        self.sent = 0
        for _ in range(10):         # the console may still be busy with boot messages
            self.k += 1; self.buf = ""
            os.write(self.m, ("\necho __E''ND%d_$?__\n" % self.k).encode())
            if self.pump(6, lambda: re.search(r"__END%d_\d+__" % self.k, self.buf)):
                break
        else:
            raise SystemExit("FAIL: no shell on the console")
        # S18gw040ns-accel switches HW NAT off: not after the test has switched it on
        for _ in range(60):
            if "N=0" not in self.sh("echo N=$( (dmesg; logread 2>/dev/null) | grep -c 'init complete')"):
                break
            self.pump(2)
        for l in SETUP.replace("SRV", self.srv).strip().splitlines():
            self.sh(l)
        self.sh("echo 0 > %s/en7523_hw_offload" % P)

    def klog(self):
        """collect complaints of the kernel in KLOG"""
        try:
            if self.p.poll() is None:
                self.pump(0.5)
                t = self.sh("dmesg | grep -A110 -E '%s' | head -160; echo" % COMPLAINT.replace("'", ""), 60)
                t = "\n".join(l for l in t.splitlines() if re.match(r"\s*\[ *\d+\.\d+\]", l))
                # Debug kernel, unmodified JFFS2: the mutex of a directory (readdir) and of a
                # file (page fault) are one lockdep class, but a directory is never mapped
                if "jffs2_readdir" in t and "possible circular" in t and len(re.findall("WARNING: |BUG: ", t)) == 1:
                    print("  note: known lockdep report about jffs2_readdir; no lock reports after it")
                elif t:
                    KLOG.append("kernel log:\n" + t)
        except (SystemExit, OSError):
            pass                        # no shell any more: the test itself says so

    def close(self):
        self.klog()
        self.p.kill(); self.p.wait(); os.close(self.m); self.n.close(); self.log.close()

    def put(self, f):
        self.n.sendto(f, self.peer)

    def hits(self):
        """packets the PPE forwarded by itself so far"""
        return len(re.findall("PPE_TRACE pkt-hit", self.trace()))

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
                self.put((f[6:12] + me + b"\x08\x06" + struct.pack("!HHBBH", 1, 0x800, 6, 4, 2) +
                               me + who + f[22:32]).ljust(60, b"\0"))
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

    def val(self, cmd):
        m = re.search(r"VAL=\[(.*?)\]", self.sh("echo VA''L=[$(%s)]" % cmd))
        return m[1] if m else None

    def arp(self):
        for mac, ip, gw in ((CMAC, CIP, "192.168.50.1"), (SMAC, SIP, "10.9.0.1")):
            for _ in range(10):
                self.put((b"\xff" * 6 + mac + b"\x08\x06" + struct.pack("!HHBBH", 1, 0x800, 6, 4, 1) + mac +
                               socket.inet_aton(ip) + b"\0" * 6 + socket.inet_aton(gw)).ljust(60, b"\0"))
                if self.pump(1, lambda: mac in self.gw):
                    break
            else:
                raise SystemExit("FAIL: no ARP reply from " + gw)

    def send(self, mac, pkt):
        self.sent += 1
        self.put((self.gw[mac] + mac + b"\x08\x00" + pkt).ljust(60, b"\0"))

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


class Board(Guest):
    """The same on hardware: serial console and a network card."""

    def __init__(self, a, extra=()):
        self.m = os.open(a.tty, os.O_RDWR | os.O_NOCTTY)
        t = termios.tcgetattr(self.m)
        tty.setraw(self.m); t = termios.tcgetattr(self.m)
        t[4] = t[5] = termios.B115200
        termios.tcsetattr(self.m, termios.TCSANOW, t)
        self.n = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
        self.n.bind((a.iface, 0))
        # PACKET_ADD_MEMBERSHIP, PACKET_MR_PROMISC
        self.n.setsockopt(263, 1, struct.pack("iHH8s", socket.if_nametoindex(a.iface), 1, 0, b""))
        self.buf, self.rx, self.gw, self.k = "", [], {}, 0
        os.write(self.m, b"\n"); self.pump(1)
        t = self.sh("awk '$2 == \"/\" {print \"ROOT=\" $3}' /proc/mounts; cat /tmp/sysinfo/board_name")
        if "ROOT=squashfs" in t or "ROOT=overlay" in t or "vnpt,gw040-ns" not in t:
            raise SystemExit("REFUSED: not the RAM-boot image of a GW040-NS")
        self.setup(True)

    def put(self, f):
        self.n.send(f)

    def frame(self, f):
        if f[6:9] != b"\x02\0\0":          # not our own
            super().frame(f)

    def hits(self):
        n = re.search(r"CNT=(\d+)", self.sh("echo CNT=$(cat /sys/class/net/eth0/statistics/rx_packets)"))
        return self.sent - int(n[1])

    def trace(self):
        return ""

    def close(self):
        try:
            self.sh("nft flush ruleset; echo 0 > %s/en7523_hw_offload" % P)
        finally:
            os.close(self.m); self.n.close()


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
    return g.hits()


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
    assert "NFT=0" in g.sh(RULES.replace("DEVS", ", ".join(dict.fromkeys(("lan1", g.srv))))), g.buf
    g.arp()
    g.sh("echo 1 > %s/en7523_hw_offload" % P)


def expect(errs, cond, what):
    if not cond:
        errs.append(what)


def case_nat(a, errs):
    """Flows bind, are translated correctly, end without a wipe, and a removed
    ruleset stops them at once."""
    g = (Board if a.tty else Guest)(a)
    try:
        start(g)
        t, u = Conn(g, "tcp", 40001), Conn(g, "udp", 40002)
        expect(errs, t.open() and u.open(), "connections do not open")
        expect(errs, bind(g, t), "TCP flow never bound")
        expect(errs, bind(g, u), "UDP flow never bound")
        h = hits(g)
        expect(errs, t.run(20) and u.run(20), "packets lost on bound flows")
        n = hits(g) - h                 # a few strays on hardware
        expect(errs, 75 <= n <= 90, "bound flows not forwarded by the PPE (%d of 80)" % n)
        s = g.stats()
        expect(errs, s["bound"] == 4, "bound %d, expected 4" % s["bound"])
        expect(errs, s["sram_on"] == 0, "SRAM table in use")
        # the hardware ends the entries itself on FIN: no wipe needed
        t.up(0x11, b""); t.down(0x11, b""); t.up(0x10, b""); g.pump(4)
        s2 = g.stats()
        expect(errs, s2["table_switches"] == s["table_switches"], "a closed connection caused a wipe")
        expect(errs, u.run(5), "UDP flow broken by the end of the TCP flow")
        g.pump(3); s2 = g.stats()
        expect(errs, s2["orphan_bind"] == 0 and s2["fault"] == 0 and s2["audit_runs"] > 0, "audit: %s" % dict(s2))
        # a new rule that forbids the traffic must stop the bound flow
        g.sh("nft flush ruleset; nft 'table inet deny { chain c_forward { type filter hook forward priority 0; policy drop; }; }'")
        g.pump(4)
        h = hits(g)
        expect(errs, not any(u.up(t=0.5) for _ in range(5)), "traffic passes after it was forbidden")
        expect(errs, hits(g) - h < 3, "PPE still forwards a removed flow")
        s2 = g.stats()
        expect(errs, s2["bound"] == 0 and s2["fault"] == 0 and s2["engine"] == 1, "after removal: %s" % dict(s2))
        errs += [c.bad for c in (t, u) if c.bad]
        keep = ("engine sram_on bound table_switches flush_runs destroy_not_bound unbind_dropped sram_slot_skipped "
                "late_writeback retired_writeback retired_dirty_entries orphan_bind engine_busy_timeout")
        print("  counters: " + " ".join("%s=%d" % (k, s2[k]) for k in keep.split()))
    finally:
        g.close()


def late(a, errs, sram):
    g = Guest(a, ["-global", "en7523-eth.ppe-wb-real-ms=%d" % 25000])
    try:
        g.sh("echo %d > %s/en7523_sram" % (sram, P))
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


def case_churn(a, errs):
    """Hardware too: 25 flows bound under traffic and torn down again, one wipe
    each. Any write-back that comes after a wipe shows up in the counters."""
    g = (Board if a.tty else Guest)(a)
    try:
        start(g)
        n = 25 if a.tty else 5
        for i in range(n):
            u = Conn(g, "udp", 41000 + i)
            if not (u.open() and bind(g, u)):
                errs.append("flow %d never bound" % i)
                break
            u.run(3)
            g.sh("nft flush ruleset")   # packets go on while the engine stops
            for _ in range(20):
                u.up(t=0.01)
            g.pump(1.5)
            s = g.stats()
            if s["fault"] or s["bound"]:
                errs.append("after wipe %d: %s" % (i, dict(s)))
                break
            assert "NFT=0" in g.sh(RULES.replace("DEVS", ", ".join(dict.fromkeys(("lan1", g.srv)))))
        s = g.stats()
        print("  %d wipes: late_writeback=%d retired_writeback=%d retired_dirty=%d orphan_bind=%d busy_timeout=%d" % (
            s["flush_runs"], s["late_writeback"], s["retired_writeback"], s["retired_dirty_entries"],
            s["orphan_bind"], s["engine_busy_timeout"]))
    finally:
        g.close()


CASES = {"nat": case_nat, "churn": case_churn, "late-table": case_late_table, "late-sram": case_late_sram}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qemu"); ap.add_argument("--kernel"); ap.add_argument("--dtb")
    ap.add_argument("--nand", help="boot the full image from this instead of the RAM-boot one")
    ap.add_argument("--one-port", action="store_true")
    ap.add_argument("--tty"); ap.add_argument("--iface"); ap.add_argument("--i-booted-from-ram", action="store_true")
    ap.add_argument("--case", action="append", choices=sorted(CASES))
    a = ap.parse_args()
    if a.tty:
        if not (a.iface and a.i_booted_from_ram):
            ap.error("--tty needs --iface and --i-booted-from-ram")
    elif not (a.qemu and a.kernel and a.dtb):
        ap.error("--qemu, --kernel and --dtb, or --tty and --iface")
    if a.nand:
        a.machine = "en7523-gw040ns,pdidr=2,nand-image=" + a.nand
    bad = 0
    for n in a.case or ([c for c in CASES if not c.startswith("late")] if a.tty else CASES):
        errs = []
        try:
            CASES[n](a, errs)
        except (SystemExit, KeyError, AssertionError) as e:
            errs.append(repr(e)[:1500])
        errs += KLOG; KLOG.clear()
        print("%s %s%s" % ("FAIL" if errs else "PASS", n, "".join("\n  - " + e for e in errs)), flush=True)
        bad += bool(errs)
    print("RESULT %s (%s)" % ("FAIL" if bad else "PASS", "hardware" if a.tty else "MODEL-TESTED"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
