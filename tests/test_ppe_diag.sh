#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# gw040ns-ppe-diag must refuse everywhere except a GPON-free RAM-boot image
# with offload off, and must fail when the engine is not left stopped.
set -uo pipefail
cd "$(dirname "$0")/.."
S=overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-ppe-diag
SH=sh; command -v busybox >/dev/null 2>&1 && SH="busybox sh"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
pass=0; fail=0

mk() {	# root_fstype offload fault engine_end diag_fault [module]
	rm -rf "$T/d"; mkdir -p "$T/d/params" "$T/d/sys"
	D=$T/d
	printf 'rootfs / %s rw 0 0\n' "$1" > "$D/mounts"
	echo "$2" > "$D/params/en7523_hw_offload"
	printf 'fault %s\n' "$3" > "$D/dbg"
	printf 'busy_samples_en0 0/200\nflush_result 0\nengine_on_at_end %s\nfault %s\n' "$4" "$5" > "$D/res"
	[ -z "${6:-}" ] || mkdir "$D/sys/$6"
}
run() {
	env GW040NS_PPE_DIAG=/dev/null GW040NS_PPE_DIAG_READ="$D/res" GW040NS_PPE_DBG="$D/dbg" \
	    GW040NS_PPE_PARAMS="$D/params" GW040NS_PPE_MOUNTS="$D/mounts" GW040NS_PPE_SYSMOD="$D/sys" \
	    $SH "$S" "$@" 2>&1
}
check() {	# name want_rc pattern args...
	local n=$1 want=$2 pat=$3; shift 3
	local out rc; out=$(run "$@"); rc=$?
	if [ "$rc" = "$want" ] && { [ -z "$pat" ] || echo "$out" | grep -q -- "$pat"; }; then
		pass=$((pass+1)); echo "  ok   $n"
	else
		fail=$((fail+1)); echo "  FAIL $n (rc=$rc) -> $out"
	fi
}

mk rootfs N 0 0 0;            check "RAM-boot, offload off: runs" 0 "engine ends stopped" busy
mk rootfs N 0 0 0;            check "bad argument" 2 "" frobnicate
mk overlay N 0 0 0;           check "production root (overlay): refused" 1 "not RAM" busy
mk squashfs N 0 0 0;          check "squashfs root: refused" 1 "not RAM" sram
mk rootfs Y 0 0 0;            check "offload on: refused" 1 "must be off" busy
mk rootfs N 1 0 0;            check "PPE fault latched: refused" 1 "fault latched" busy
mk rootfs N 0 0 0 airoha_xpon; check "GPON module loaded: refused" 1 "GPON module" busy
mk rootfs N 0 1 0;            check "engine left running: FAIL" 1 "engine not stopped" busy
mk rootfs N 0 0 1;            check "fault after run: FAIL" 1 "fault latched" busy
mk rootfs N 0 0 0; : > "$D/params/en7523_hw_offload"; check "offload state unreadable: refused" 1 "must be off" busy

mk rootfs N 0 1 0; echo "engine_at_boot 1" >> "$D/res"; check "engine found running, left running" 0 "" busy
mk rootfs N 0 0 0; echo "engine_at_boot 1" >> "$D/res"; check "engine found running, left stopped: FAIL" 1 "engine not stopped" busy

# path: ping answers a of 4 before, b of 2 during and c of 4 after
pcheck() {	# name want_rc pattern sw_path a b c
	mk overlay N 0 0 0; printf 'gdm1_fwd 1 -> 2 -> 1\nsw_path %s\n' "$4" > "$D/res"; mkdir "$D/bin"
	printf '%s\n' "$5" "$6" "$7" > "$D/n"
	printf '#!/bin/sh\nn=$(head -n 1 %s/n); sed -i 1d %s/n; echo "4 packets transmitted, $n packets received, 0%% packet loss"\n' "$D" "$D" > "$D/bin/ping"
	printf '#!/bin/sh\n:\n' > "$D/bin/sleep"; printf '#!/bin/sh\necho "$*" >> %s/syslog\n' "$D" > "$D/bin/logger"
	chmod +x "$D/bin/ping" "$D/bin/sleep" "$D/bin/logger"
	PATH="$D/bin:$PATH" check "path: $1" "$2" "$3" path 192.0.2.1
}
pcheck "connection stays" 0 "^PASS" 1 4 2 4
pcheck "no answer past the PPE: FAIL, do not enable" 1 "do NOT enable" 1 4 0 4
pcheck "ingress not put back: FAIL" 1 "not put back" 0 4 2 4
pcheck "nothing answers to begin with: refused" 1 "does not answer now" 1 0 0 0
pcheck "nothing afterwards: FAIL" 1 "no connection afterwards" 1 4 2 0
pcheck "one of two lost past the PPE: FAIL" 1 "do NOT enable" 1 4 1 4
pcheck "result in the system log" 0 "" 1 4 2 4; grep -q "rc 0, before 4/4, past the PPE 2/2, after 4/4" "$D/syslog" 2>/dev/null &&
	{ pass=$((pass+1)); echo "  ok   path: ... is there"; } || { fail=$((fail+1)); echo "  FAIL path: nothing in the log"; }
# the kernel says no, or a register did not take the value
sed 's,DIAG=.*,DIAG=/dev/full,' "$S" > "$T/full"; O=$S; S=$T/full
pcheck "write to the kernel fails: FAIL" 1 "kernel refused, or a port" 1 4 2 4; S=$O
# the SSH session goes away in the middle: the script goes on and writes to the log
pcheck "(prepare)" 0 "" 1 4 2 4; rm -f "$D/syslog"; printf '%s\n' 4 2 4 > "$D/n"; printf '#!/bin/sh\nexec /bin/sleep 1\n' > "$D/bin/sleep"
(PATH="$D/bin:$PATH" run path 192.0.2.1 & echo $! > "$D/pid"; wait) | head -n 1 > /dev/null &
/bin/sleep 0.5; pkill -HUP -P "$(cat "$D/pid")" 2>/dev/null; /bin/sleep 1.5
grep -q "after 4/4" "$D/syslog" 2>/dev/null && { pass=$((pass+1)); echo "  ok   path: goes on without its terminal"; } ||
	{ fail=$((fail+1)); echo "  FAIL path: ended with its terminal"; }
mk overlay N 0 0 0; check "path: without a host" 1 "needs a HOST" path
mk overlay Y 0 0 0; check "path: HW NAT on" 1 "is on" path 192.0.2.1

echo "RESULT: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
