#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
#
# EN7523 PPE checks that run the same way on the QEMU digital twin / the
# reference model and on a real GW040-NS, and turn what they see into
# evidence for or against the hardware behaviour profiles in
# tests/twin/en7523-ppe-twin.json.
#
#   run_ppe_vectors.sh --target model            reference model (host, python3)
#   run_ppe_vectors.sh --target device           on the modem: READ-ONLY
#   run_ppe_vectors.sh --target device --cycle   on the modem: if hardware
#        offload is ALREADY on, 'gw040ns-accel disable' then 'enable' once
#        (exercises the exp3 gate; enable re-runs the GPON preflight) and
#        read the counters. Never turns offload on when it
#        was off; never touches GPON/optics, NAND or the boot flags.
#
# Device mode needs busybox sh and, optionally, devmem (read only). On the
# QEMU twin, device mode runs inside the guest exactly as on the modem.
# Environment overrides (testing): PPE_DBG, PPE_PARAMS, PPE_DMESG, PPE_DEVMEM,
# PPE_ACCEL.
set -u

TARGET=model
CYCLE=0
while [ $# -gt 0 ]; do
	case "$1" in
	--target) TARGET=$2; shift 2 ;;
	--cycle) CYCLE=1; shift ;;
	*) echo "usage: $0 --target model|device [--cycle]" >&2; exit 2 ;;
	esac
done

HERE=$(cd "$(dirname "$0")" && pwd)

if [ "$TARGET" = model ]; then
	exec python3 "$HERE/ppe_ref_model.py" --check "$HERE/ppe_vectors.json" --run
fi
[ "$TARGET" = device ] || { echo "unknown target $TARGET" >&2; exit 2; }

DBG=${PPE_DBG:-/sys/kernel/debug/ppe/en7523_accel}
PARAMS=${PPE_PARAMS:-/sys/module/airoha_eth/parameters}
DMESG=${PPE_DMESG:-dmesg}
DEVMEM=${PPE_DEVMEM:-devmem}
ACCEL=${PPE_ACCEL:-gw040ns-accel}
FAIL=0
pass() { echo "PASS $*"; }
fail() { echo "FAIL $*"; FAIL=1; }
info() { echo "INFO $*"; }
ev() { echo "EVIDENCE $*"; }

dbg() { awk -v k="$1" '$1==k {print $2; exit}' "$DBG" 2>/dev/null; }

# D1: gate state consistency (debugfs) ---------------------------------
if [ ! -r "$DBG" ]; then
	# nothing could be checked: that is not a pass
	fail "D1 no $DBG (debugfs not mounted, or a kernel without 950-40): PPE state cannot be verified"
else
	for c in ready engine quiesced fault bound late_writeback wipe_retry sram_selftest_fail engine_busy_timeout flush_verify_fail flush_runs; do
		[ -n "$(dbg $c)" ] || fail "D1 counter '$c' missing from $DBG"
	done
	off=$(cat "$PARAMS/en7523_hw_offload" 2>/dev/null)
	ready=$(dbg ready); engine=$(dbg engine); fault=$(dbg fault)
	bound=$(dbg bound); q=$(dbg quiesced)
	info "offload=$off ready=$ready engine=$engine quiesced=$q fault=$fault bound=$bound"
	[ "$fault" = 0 ] && pass "D1 no latched fault" || fail "D1 fault latched (engine held off)"
	if [ "$off" = 0 ] && [ "$ready" = 1 ]; then
		[ "$engine" = 0 ] && [ "$bound" = 0 ] && pass "D1 offload off: engine off, nothing bound" \
			|| fail "D1 offload off but engine=$engine bound=$bound"
	fi
	if [ "$off" = 1 ] && [ "$ready" = 1 ] && [ "$fault" = 0 ] && [ "$q" = 0 ]; then
		[ "$engine" = 1 ] && pass "D1 offload on: engine running" || info "D1 engine=$engine (quiesce pending?)"
	fi
	gr=$(dbg gdm_redirected)
	[ -n "$gr" ] || fail "D1 gdm_redirected missing from $DBG (kernel without exp5)"
	if [ "$q" = 0 ] && [ "$gr" = 1 ]; then
		fail "D1 GDM ingress still redirected to CDM1 while the gate is not quiesced"
	fi
	for c in late_writeback wipe_retry sram_selftest_fail engine_busy_timeout flush_verify_fail flush_runs; do
		info "counter $c=$(dbg $c)"
	done
	[ "$(dbg sram_selftest_fail)" = 0 ] || ev "SRAM self-test failed although the engine was on (950-90) -> the port is not usable at all"
	[ "$(dbg late_writeback)" = 0 ] || ev "a write-back landed after a clean read-back -> BUSY does not cover write-back (busy_short_*)"
	[ "$(dbg engine_busy_timeout)" = 0 ] || ev "BUSY stayed set > 20 ms after EN=0"
	runs=$(dbg flush_runs)
	if [ -n "$runs" ] && [ "$runs" -gt 0 ] && [ "$(dbg flush_verify_fail)" = 0 ] && [ "$(dbg sram_selftest_fail)" = 0 ]; then
		ev "$runs verified flush(es), SRAM self-test passed with the engine on; says nothing about the port with EN=0 (gw040ns-ppe-diag port)"
	fi
fi

# D2: probe-time SRAM flush with the engine off (upstream airoha_ppe_init)
log=$($DMESG 2>/dev/null)
if echo "$log" | grep -q "Flushing [0-9]* SRAM entries"; then
	if echo "$log" | grep -Eq "failed to flush SRAM entry|Timeout committing SRAM|Timeout reading PPE SRAM"; then
		ev "SRAM port timed out (see dmesg) -> sram_stopped=timeout likely"
		fail "D2 SRAM port errors in dmesg"
	else
		pass "D2 probe flushed SRAM with EN=0 and every write was ACKed (writes: sram_stopped != timeout)"
	fi
else
	info "D2 no probe-time SRAM flush line in dmesg (ring buffer rotated?)"
fi

# D3: register snapshot, read only ---------------------------------------
if command -v "$DEVMEM" >/dev/null 2>&1; then
	glo=$($DEVMEM 0x1fb50e00 32 2>/dev/null); tb=$($DEVMEM 0x1fb50e1c 32 2>/dev/null)
	hc=$($DEVMEM 0x1fb50e50 32 2>/dev/null)
	info "PPE_GLO_CFG=$glo PPE_TB_CFG=$tb PPE_TB_HASH_CFG=$hc"
	if [ -n "$tb" ]; then
		v=$(printf '%d' "$tb")
		[ $((v & 8)) -eq 0 ] && pass "D3 TB_CFG BIT(3)=0 (64-byte entries, as stock)" || fail "D3 TB_CFG BIT(3)=1 (80-byte) on a 64-byte driver"
		if [ "${ready:-0}" = 1 ]; then
			[ $(( (v >> 29) & 7 )) -eq 7 ] && pass "D3 TB_CFG[31:29]=7 (SRAM+DRAM tables, as stock HIR 12)" \
				|| info "D3 TB_CFG[31:29]=$(( (v >> 29) & 7 ))"
		fi
	fi
else
	info "D3 skipped (no devmem)"
fi

# D4: optional gate cycle, only when offload is already on ----------------
if [ "$CYCLE" = 1 ]; then
	off=$(cat "$PARAMS/en7523_hw_offload" 2>/dev/null)
	if [ "$off" != 1 ]; then
		info "D4 skipped: hardware offload is off (this script never turns it on)"
	else
		r0=$(dbg flush_runs)
		# through gw040ns-accel: disable is the safe direction; enable
		# re-runs the fail-closed GPON preflight before restoring the
		# state the user had chosen
		if $ACCEL disable; then
			[ "$(dbg engine)" = 0 ] && [ "$(dbg bound)" = 0 ] && pass "D4 disable: engine off, table empty" \
				|| fail "D4 disable: engine=$(dbg engine) bound=$(dbg bound)"
		else
			fail "D4 disable failed (fault latched?)"
		fi
		# enable re-runs the GPON preflight; if it refuses, offload stays OFF
		# (the safe direction) and this run is reported as FAIL
		if $ACCEL enable; then
			[ "$(dbg fault)" = 0 ] && pass "D4 re-enable: no fault latched (a new trial: goes off again unless you run gw040ns-accel keep)" || fail "D4 fault latched after re-enable"
		else
			fail "D4 re-enable refused (preflight or latched fault): offload stays off"
		fi
		info "D4 flush_runs $r0 -> $(dbg flush_runs), late_writeback=$(dbg late_writeback) wipe_retry=$(dbg wipe_retry) sram_selftest_fail=$(dbg sram_selftest_fail)"
	fi
fi

[ "$FAIL" = 0 ] && echo "RESULT PASS" || echo "RESULT FAIL"
exit $FAIL
