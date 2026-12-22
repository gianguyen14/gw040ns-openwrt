#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# gw040ns-silicon: refuses the wrong device/state, stops on trouble, masks
# identity data, keeps the WED reads last, never writes flash or boot flags.
set -uo pipefail
cd "$(dirname "$0")/.."
S=overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-silicon
SH=sh; command -v busybox >/dev/null 2>&1 && SH="busybox sh"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok() { pass=$((pass+1)); echo "  ok   $1"; }
ko() { fail=$((fail+1)); echo "  FAIL $1"; [ -f "$T/log" ] && tail -5 "$T/log"; }

mk() {	# rootfs-type
	R=$T/r; rm -rf "$R" "$T/out" "$T/out.tar.gz"
	mkdir -p "$R"/{tmp/sysinfo,proc/device-tree,etc,sys/kernel/debug/ppe,sys/module/airoha_eth/parameters} \
		"$R"/sys/{class/thermal/thermal_zone0,class/mtd/mtd0,bus/platform/drivers/airoha_eth}
	echo vnpt,gw040-ns >"$R/tmp/sysinfo/board_name"
	printf 'vnpt,gw040-ns\0airoha,en7523\0' >"$R/proc/device-tree/compatible"
	echo "rootfs / $1 rw 0 0" >"$R/proc/mounts"
	echo N >"$R/sys/module/airoha_eth/parameters/en7523_hw_offload"
	echo 0 >"$R/sys/module/airoha_eth/parameters/en7523_age_off"
	printf 'fault 0\nretired_dirty_entries 0\n' >"$R/sys/kernel/debug/ppe/en7523_accel"
	echo 61000 >"$R/sys/class/thermal/thermal_zone0/temp"
	echo bootloader >"$R/sys/class/mtd/mtd0/name"; echo 0 >"$R/sys/class/mtd/mtd0/flags"
	for f in ecc_failures corrected_bits bad_blocks; do echo 0 >"$R/sys/class/mtd/mtd0/$f"; done
	echo "console=ttyS0 serial=VNPT12345678" >"$R/proc/cmdline"
	: >"$R/proc/mtd"; echo "MemTotal: 1 kB" >"$R/proc/meminfo"; : >"$R/proc/interrupts"
	: >"$R/sys/bus/platform/drivers/airoha_eth/1fb50000.ethernet"
	echo "airoha_eth: MAC a4:f4:c2:01:02:03 up" >"$T/dmesg.txt"
	: >"$T/calls"
	cat >"$T/devmem" <<X
#!/bin/sh
echo "devmem \$*" >>"$T/calls"
[ \$# -le 2 ] || { echo WRITE >>"$T/calls"; }
echo 0x000C0000
X
	cat >"$T/diag" <<X
#!/bin/sh
echo "diag \$1" >>"$T/calls"
echo "sram_selftest_fail_total 0"; exit \${DIAG_RC:-0}
X
	printf '#!/bin/sh\ncat "%s"\n' "$T/dmesg.txt" >"$T/dmesg"
	printf '#!/bin/sh\nexec sleep 0.05\n' >"$T/nap"
	chmod +x "$T/devmem" "$T/diag" "$T/dmesg" "$T/nap"
}
run() {
	GW040NS_SI_ROOT=$R GW040NS_SI_OUT=$T/out GW040NS_SI_DEVMEM=$T/devmem \
	GW040NS_SI_DIAG=$T/diag GW040NS_SI_DMESG=$T/dmesg GW040NS_SI_SLEEP=$T/nap \
		$SH "$S" "$@" >"$T/log" 2>&1
}
P=sys/module/airoha_eth/parameters
D=sys/kernel/debug/ppe/en7523_accel

mk rootfs; run run && grep -q 'RESULT PASS' "$T/log" && [ -s "$T/out.tar.gz" ] && ok "RAM boot: full run passes and packs" || ko "full run"
[ "$(grep -c '^PASS  reprobe' "$T/out/summary.txt")" = 6 ] && ok "three reprobes per age_off value" || ko "reprobe count"
[ "$(cat "$R/$P/en7523_age_off")" = 0 ] && ok "en7523_age_off restored" || ko "age_off not restored"
! grep -rqE 'a4:f4:c2|VNPT12345678' "$T/out" && ok "MAC and serial masked" || ko "identity data leaked"
! grep -q WRITE "$T/calls" && ok "devmem never writes" || ko "devmem write"
! grep -q '0x1fa0[23]' "$T/calls" && ok "WED not touched unless asked" || ko "WED read by default"
mk rootfs; run run wed regs && l=$(grep -n '0x1fa02000' "$T/calls" | head -1 | cut -d: -f1) &&
	r=$(grep -n '0x1fb00064' "$T/calls" | tail -1 | cut -d: -f1) && [ "$l" -gt "$r" ] && ok "WED stage runs last" || ko "WED order"

mk overlay; run run && ! grep -q diag "$T/calls" && ok "installed system: read-only stage only" || ko "installed default"
mk overlay; run run ppe; [ $? = 2 ] && ok "ppe refused on an installed system" || ko "ppe on overlay"
mk rootfs; mkdir "$R/sys/module/airoha_xpon"; run run reprobe; [ $? = 2 ] && ok "refused with GPON loaded" || ko "gpon loaded"
mk rootfs; echo vnpt,other >"$R/tmp/sysinfo/board_name"; run check; [ $? = 2 ] && ok "other board refused" || ko "board"
mk rootfs; printf 'mediatek,mt7622\0' >"$R/proc/device-tree/compatible"; run check; [ $? = 2 ] && ok "other SoC refused" || ko "soc"
mk rootfs; echo Y >"$R/$P/en7523_hw_offload"; run run; [ $? = 2 ] && ok "offload on refused" || ko "offload on"
mk rootfs; : >"$R/$P/en7523_hw_offload"; run run; [ $? = 2 ] && ok "offload unreadable refused" || ko "offload unreadable"
mk rootfs; echo "fault 1" >"$R/$D"; run run; [ $? = 2 ] && ok "latched fault refused" || ko "fault"
mk rootfs; echo "Internal error: Oops" >>"$T/dmesg.txt"; run run; [ $? = 2 ] && ok "earlier oops refused" || ko "oops"
mk rootfs; DIAG_RC=1; export DIAG_RC; run run; rc=$?; unset DIAG_RC
[ $rc = 1 ] && ! grep -q 'reprobe-' "$T/out/summary.txt" && [ -s "$T/out.tar.gz" ] && ok "failed step stops the run, evidence kept" || ko "stop on failure"
mk rootfs; echo 120000 >"$R/sys/class/thermal/thermal_zone0/temp"; run run; [ $? = 1 ] && ! grep -q diag "$T/calls" && ok "over-temperature stops the run" || ko "temperature"
mk rootfs; printf 'fault 0\nretired_dirty_entries 3\n' >"$R/$D"; run run; [ $? = 1 ] && grep -q 'FAIL  retired-table' "$T/out/summary.txt" && ok "late write-back reported" || ko "retired table"
! grep -nE 'mtd (write|erase)|flash_erase|nandwrite|gw040ns-bootflag|omcictl|dd .*of=/dev|devmem "?\$?[a-z0-9]*"? 32 [^2]' "$S" && ok "no flash, boot flag or OMCI command in the script" || ko "forbidden command"

echo "RESULT: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
