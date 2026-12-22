#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Run all H-01 stop arms one after the other with h01-measure.sh and print one
# table. Same requirements and same evidence rule as h01-measure.sh; this adds
# nothing to what it changes. Stops at the first latched PPE fault.
#
#   GW040NS_H01_TEST_VLAN=1 h01-arms.sh 'udp dport 5001' RATE [CYCLES]
set -u
M=${H01_MEASURE:-$(dirname "$0")/h01-measure.sh}
DBG=${H01_DBG:-/sys/kernel/debug/ppe/en7523_accel}
LOG=${H01_LOG:-/tmp/h01-arms.log}
[ $# -ge 2 ] || { sed -n '3,8p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
key() { awk -v k="$1" '$1 == k {print $2; exit}' "$DBG" 2>/dev/null; }
: >"$LOG"; bad=0; out=
for arm in "A0 0 0" "A1 1 0" "A3 0 1" "A3+A1 1 1"; do
	set -- "$1" "$2" "${3:-10}" $arm		# match rate cycles name drain age
	r0=$(key retired_writeback)
	echo "== $4 drain=$5 age_off=$6" >>"$LOG"
	sh "$M" --match "$1" --rate "$2" --cycles "$3" --drain "$5" --age-off "$6" >>"$LOG" 2>&1
	rc=$?
	[ $rc = 2 ] && { tail -1 "$LOG" >&2; exit 2; }
	r1=$(key retired_writeback); d=$(key retired_dirty_entries); f=$(key fault)
	v=PASS; [ $rc = 0 ] && [ "$r0" = "$r1" ] && [ "$d" = 0 ] && [ "$f" = 0 ] || { v=FAIL; bad=1; }
	out="$out$(printf '%-6s %s  retired_writeback %s->%s  retired_dirty_entries %s  fault %s' "$4" "$v" "$r0" "$r1" "$d" "$f")
"
	set -- "$1" "$2" "$3"
	[ "$f" = 0 ] || { out="${out}stopped: PPE fault latched, reboot
"; break; }
done
printf '%s' "$out" | tee -a "$LOG"
echo "log: $LOG"
exit $bad
