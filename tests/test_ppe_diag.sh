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

echo "RESULT: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
