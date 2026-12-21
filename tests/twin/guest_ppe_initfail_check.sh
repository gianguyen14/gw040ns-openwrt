#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
#
# Guest-side regression check for "the PPE fails at probe, Ethernet must not".
# Run inside the QEMU guest (or on a modem) after boot, once per twin
# profile, saying which profile the machine was started with:
#
#   guest_ppe_initfail_check.sh --expect works|sram_silent|sram_timeout|busy_stuck|isolation_unproven
#
#   works / sram_silent / busy_stuck   probe succeeds, Ethernet present (the
#                                      silent/stuck cases are caught later by
#                                      the gate, not at probe)
#   sram_timeout                       probe SUCCEEDS with the PPE locked:
#                                      fault 1, engine 0, init_err -110,
#                                      Ethernet present, HW NAT refused
#   isolation_unproven                 SRAM port dead AND BUSY stuck at probe
#                                      (both QOM options): the probe must FAIL
#                                      and the table must be leaked
#
# Results are MODEL-TESTED when run on QEMU, VERIFIED-HW only on a modem.
# Overrides for tests: GI_SYSNET, GI_DBG, GI_PARAMS, GI_DMESG, GI_ACCEL.
set -u
EXPECT=
while [ $# -gt 0 ]; do
	case "$1" in
	--expect) EXPECT=$2; shift 2 ;;
	*) echo "usage: $0 --expect works|sram_silent|sram_timeout|busy_stuck|isolation_unproven" >&2; exit 2 ;;
	esac
done
case "$EXPECT" in works|sram_silent|sram_timeout|busy_stuck|isolation_unproven) ;; *) echo "usage: --expect <profile>" >&2; exit 2 ;; esac

SYSNET=${GI_SYSNET:-/sys/class/net}
DBG=${GI_DBG:-/sys/kernel/debug/ppe/en7523_accel}
PARAMS=${GI_PARAMS:-/sys/module/airoha_eth/parameters}
DMESG=${GI_DMESG:-dmesg}
ACCEL=${GI_ACCEL:-gw040ns-accel}
FAIL=0
pass() { echo "PASS $*"; }
fail() { echo "FAIL $*"; FAIL=1; }
dbg() { awk -v k="$1" '$1==k {print $2; exit}' "$DBG" 2>/dev/null; }
LOG=$($DMESG 2>/dev/null)
has() { printf '%s\n' "$LOG" | grep -q "$1"; }
eth_present() { for d in "$SYSNET"/eth* "$SYSNET"/lan* ; do [ -e "$d" ] && return 0; done; return 1; }

if [ "$EXPECT" = isolation_unproven ]; then
	has "probe with driver airoha_eth failed" && pass "probe failed (engine not proven stopped)" || fail "probe must fail when isolation is unproven"
	has "could not be proven stopped" && pass "reason logged" || fail "missing 'could not be proven stopped'"
	has "FOE table leaked" && pass "table leaked, not freed" || fail "table must be leaked"
	eth_present && fail "Ethernet present although the probe must fail" || pass "no Ethernet (fail-closed, as before)"
	[ "$FAIL" = 0 ] && { echo "RESULT PASS"; exit 0; } || { echo "RESULT FAIL"; exit 1; }
fi

has "probe with driver airoha_eth failed" && fail "airoha_eth probe failed: Ethernet lost because of the PPE" || pass "airoha_eth probe did not fail"
eth_present && pass "Ethernet netdev present" || fail "no Ethernet netdev"
[ -r "$DBG" ] && pass "PPE debugfs present" || fail "no $DBG"

if [ "$EXPECT" = sram_timeout ]; then
	[ "$(dbg fault)" = 1 ] && pass "fault latched" || fail "fault must be 1"
	[ "$(dbg engine)" = 0 ] && pass "engine stopped" || fail "engine must be 0"
	[ "$(dbg ready)" = 0 ] && pass "PPE never set up (no TB_BASE written)" || fail "ready must be 0"
	[ "$(dbg init_err)" = -110 ] && pass "init_err -110 reported" || fail "init_err must be -110, got '$(dbg init_err)'"
	has "EN7523 PPE unavailable" && pass "fault logged" || fail "missing 'EN7523 PPE unavailable'"
	[ "$(dbg bound)" = 0 ] && pass "nothing bound" || fail "bound must be 0"
	if echo 1 >"$PARAMS/en7523_hw_offload" 2>/dev/null; then
		fail "en7523_hw_offload=1 accepted while the PPE is unavailable"
		echo 0 >"$PARAMS/en7523_hw_offload" 2>/dev/null
	else
		pass "HW NAT enable refused"
	fi
	if out=$("$ACCEL" preflight 2>&1); then fail "gw040ns-accel preflight accepted a faulted PPE"; else pass "preflight refuses ($(echo "$out" | head -1))"; fi
else
	[ "$(dbg fault)" = 0 ] || [ "$EXPECT" != works ] || fail "fault set on the healthy profile"
	[ "$(dbg init_err)" = 0 ] && pass "no init error" || fail "init_err must be 0, got '$(dbg init_err)'"
	[ "$(dbg engine)" = 0 ] && pass "engine stopped" || fail "engine must be 0"
fi
[ "$FAIL" = 0 ] && { echo "RESULT PASS"; exit 0; } || { echo "RESULT FAIL"; exit 1; }
