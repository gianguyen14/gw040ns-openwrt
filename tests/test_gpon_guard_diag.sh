#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# gw040ns-gpon-guard: the laser state is empty while the driver is busy. That must not keep
# GPON off, and a laser that is not ready or has a fault must.
set -u; cd "$(dirname "$0")/.."; . tests/ash.sh
G=$PWD/overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-gpon-guard; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0
is() { if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1: '$2', not '$3'"; bad=$((bad + 1)); fi; }
sed -n '/^activate_gpon_safely() {/,/^}/p' "$G" > "$T/f"; grep -q 'laser\|BOB_DIAG' "$T/f" || exit 1
# one line of $T/reads for each read of the state
go() {
	printf "$1" > "$T/reads"; echo N > "$T/param"; : > "$T/diag"
	cat > "$T/s" <<X
PARAM=$T/param BOB_DIAG=$T/diag SAFE_FLAG=$T/flag SENTINEL=$T/sentinel safe_mode=0
sleep() { :; }; sync() { :; }; logger() { :; }; omcictl() { echo "serial: TEST00000001"; }
grep() { l=\$(sed -n 1p $T/reads); sed -i 1d $T/reads; echo "\$l" | command grep "\$1" "\$2"; }
. $T/f
activate_gpon_safely; echo "safe=\$safe_mode gpon=\$(cat $T/param)"
X
	$SH "$T/s"
}
OK='ready: 1 tx_fault=0\n' F='ready: 1 tx_fault=1\n'
is "good at once, busy right after" "$(go "$OK\n\n")" "safe=0 gpon=1"
is "busy three times, then good" "$(go "\n\n\n$OK\n")" "safe=0 gpon=1"
is "always busy: off" "$(go '')" "safe=1 gpon=N"
is "laser fault: off" "$(go "$F$F$F$F$F$F$F$F$F$F$F$F")" "safe=1 gpon=N"
echo "RESULT: $bad failed"; [ "$bad" = 0 ]
