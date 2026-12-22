#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
#
# H-01 measurement on a real GW040-NS (GPON up, hardware offload on).
# Question: after a bound flow is destroyed (rule removed / flow torn down),
# does anything still forward it in hardware once the gate has stopped,
# wiped and restarted the engine?
#
# Device side only. An operator-side sender must be sending a steady UDP
# stream (known pps) through the modem, LAN -> GPON, matching --match, before
# this starts, and should log what the far end receives.
#
#   h01-measure.sh --match 'udp dport 5001' --rate 1000 [--drain 0|1]
#                  [--cycles 10] [--trigger destroy|disable]
#
# What it changes (all reverted on exit, also on error):
#   - one nft rule 'h01' (counter + drop) for --match, inserted first in
#     inet fw4 forward; it only affects the stream under test
#   - conntrack entries of that stream (destroy trigger)
#   - the en7523_drain module parameter (volatile) when --drain is given
#   - 'gw040ns-accel disable' / 'enable' (disable trigger); enable is only
#     re-run if offload was on when we started
# It never writes GPON/optics, OMCI, NAND or boot flags.
#
# Evidence rule: a PASS here is VERIFIED-HW for this stream, this build and
# this timing only. Any stale packet is a FAIL.
set -u

DBG=${H01_DBG:-/sys/kernel/debug/ppe/en7523_accel}
PARAMS=${H01_PARAMS:-/sys/module/airoha_eth/parameters}
ACCEL=${H01_ACCEL:-gw040ns-accel}
NFT=${H01_NFT:-nft}
CT=${H01_CONNTRACK:-conntrack}
SLEEP=${H01_SLEEP:-sleep}

MATCH=; RATE=; DRAIN=; AGEOFF=; CYCLES=10; TRIG=destroy; WIN=${H01_WINDOW:-3}
while [ $# -gt 0 ]; do
	case "$1" in
	--match) MATCH=$2; shift 2 ;;
	--rate) RATE=$2; shift 2 ;;
	--drain) DRAIN=$2; shift 2 ;;
	--age-off) AGEOFF=$2; shift 2 ;;
	--cycles) CYCLES=$2; shift 2 ;;
	--trigger) TRIG=$2; shift 2 ;;
	*) echo "usage: $0 --match 'udp dport N' --rate PPS [--drain 0|1] [--age-off 0|1] [--cycles N] [--trigger destroy|disable]" >&2; exit 2 ;;
	esac
done
die() { echo "REFUSE $*" >&2; exit 2; }

[ "${GW040NS_H01_TEST_VLAN:-0}" = 1 ] || die "set GW040NS_H01_TEST_VLAN=1 to confirm the stream under test is on a lab VLAN/OLT"
[ -n "$MATCH" ] && [ -n "$RATE" ] || die "--match and --rate are required"
case "$RATE$CYCLES" in *[!0-9]*) die "--rate and --cycles must be numbers" ;; esac
case "$TRIG" in destroy|disable) ;; *) die "--trigger destroy|disable" ;; esac
case "$DRAIN" in ""|0|1) ;; *) die "--drain 0|1" ;; esac
case "$AGEOFF" in ""|0|1) ;; *) die "--age-off 0|1" ;; esac
case "$MATCH" in *[\;\{\}\`\$]*) die "--match may not contain ; { } \` \$" ;; esac

dbg() { awk -v k="$1" '$1==k {print $2; exit}' "$DBG" 2>/dev/null; }
[ -r "$DBG" ] || die "no $DBG"
[ "$(cat "$PARAMS/en7523_hw_offload" 2>/dev/null)" = 1 ] || die "hardware offload is off (gw040ns-accel enable first)"
[ "$(dbg fault)" = 0 ] || die "PPE fault latched"
[ "$(dbg engine)" = 1 ] || die "engine is not running"
[ "$(dbg bound)" -ge 1 ] 2>/dev/null || die "no bound entry: start the sender and wait for the flow to offload"

OLD_DRAIN=
if [ -n "$DRAIN" ]; then
	[ -w "$PARAMS/en7523_drain" ] || die "kernel has no en7523_drain (exp5 build needed)"
	OLD_DRAIN=$(cat "$PARAMS/en7523_drain")
	echo "$DRAIN" >"$PARAMS/en7523_drain"
fi
OLD_AGE=
if [ -n "$AGEOFF" ]; then
	[ -w "$PARAMS/en7523_age_off" ] || die "kernel has no en7523_age_off (exp7 build needed)"
	OLD_AGE=$(cat "$PARAMS/en7523_age_off")
	echo "$AGEOFF" >"$PARAMS/en7523_age_off"
fi

RULE_ADDED=0
rule_cleanup() {
	if [ "$RULE_ADDED" = 1 ]; then
		h=$($NFT -a list chain inet fw4 forward 2>/dev/null | awk '/comment "h01"/ {print $NF; exit}')
		[ -n "$h" ] && $NFT delete rule inet fw4 forward handle "$h" 2>/dev/null
		RULE_ADDED=0
	fi
}
cleanup() {
	rule_cleanup
	[ -n "$OLD_DRAIN" ] && echo "$OLD_DRAIN" >"$PARAMS/en7523_drain"
	[ -n "$OLD_AGE" ] && echo "$OLD_AGE" >"$PARAMS/en7523_age_off"
	return 0
}
trap cleanup EXIT INT TERM

drops() { $NFT list chain inet fw4 forward 2>/dev/null | awk '/comment "h01"/ { for (i=1;i<=NF;i++) if ($i=="packets") {print $(i+1); exit} }'; }

bad=0
n=1
while [ "$n" -le "$CYCLES" ]; do
	b0=$(dbg bound); lw0=$(dbg late_writeback); fr0=$(dbg flush_runs)
	if [ "$TRIG" = destroy ]; then
		$NFT insert rule inet fw4 forward $MATCH counter drop comment '"h01"' || die "nft rule failed"
		RULE_ADDED=1
		$CT -D -p "$(echo "$MATCH" | awk '{print $1}')" >/dev/null 2>&1
	else
		$ACCEL disable >/dev/null 2>&1 || { echo "FAIL cycle $n: accel disable"; bad=1; break; }
	fi
	# wait for the gate to finish (flush_runs moves, not quiesced)
	t=0
	while [ "$t" -lt 100 ]; do
		[ "$(dbg flush_runs)" != "$fr0" ] && [ "$(dbg quiesced)" = 0 ] && break
		[ "$TRIG" = disable ] && break
		$SLEEP 0.1; t=$((t + 1))
	done
	d0=$(drops); $SLEEP "$WIN"; d1=$(drops)
	b1=$(dbg bound); lw1=$(dbg late_writeback); fl=$(dbg fault)
	res=PASS
	if [ "$TRIG" = destroy ]; then
		dp=$(( (${d1:-0} - ${d0:-0}) / WIN ))
		# every packet of the stream must now take the CPU path and hit the drop
		[ "$dp" -ge $((RATE * 9 / 10)) ] || res="FAIL(stale: cpu-path drops ${dp}/s of ${RATE}/s)"
	else
		dp=-
		[ "$(dbg engine)" = 0 ] || res="FAIL(engine still on after disable)"
	fi
	[ "${b1:-0}" -le "${b0:-0}" ] || res="FAIL(bound grew)"
	[ "$lw1" = "$lw0" ] || res="FAIL(late_writeback $lw0 -> $lw1)"
	[ "$fl" = 0 ] || res="FAIL(fault latched)"
	echo "CYCLE $n drain=${DRAIN:-keep} age_off=${AGEOFF:-keep} trigger=$TRIG bound $b0->$b1 drop_pps=$dp late_wb $lw0->$lw1 $res"
	case "$res" in FAIL*) bad=1 ;; esac
	# put the stream back: remove the rule, re-enable, let it offload again
	if [ "$TRIG" = destroy ]; then
		rule_cleanup
	else
		$ACCEL enable >/dev/null 2>&1 || { echo "FAIL cycle $n: accel enable refused"; bad=1; break; }
	fi
	t=0
	while [ "$t" -lt 100 ] && [ "$(dbg bound)" -lt 1 ] 2>/dev/null; do $SLEEP 0.2; t=$((t + 1)); done
	[ "$(dbg bound)" -ge 1 ] 2>/dev/null || { echo "STOP flow did not re-offload (sender stopped?)"; break; }
	n=$((n + 1))
done
[ "$bad" = 0 ] && echo "RESULT PASS (VERIFIED-HW for this stream/build only)" || echo "RESULT FAIL"
exit "$bad"
