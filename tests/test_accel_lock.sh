#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# gw040ns-accel: "disable" waits for a change that is still going on
set -u; cd "$(dirname "$0")/.."; . tests/ash.sh
A=$PWD/overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-accel; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0
is() { if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1: '$2', not '$3'"; bad=$((bad + 1)); fi; }
mkdir -p "$T/bin" "$T/p"; echo N > "$T/p/en7523_hw_offload"
printf '#!/bin/sh\n:\n' | tee "$T/bin/logger" "$T/bin/uci" "$T/bin/ethtool" > "$T/fw"; chmod +x "$T"/bin/* "$T/fw"
run() { env PATH="$T/bin:$PATH" GW040NS_ACCEL_PARAMS="$T/p" GW040NS_ACCEL_RUN="$T/run" GW040NS_ACCEL_FWINIT="$T/fw" GW040NS_ACCEL_WATCHINIT=/bin/true GW040NS_ACCEL_DBG="$T/none" timeout 20 $SH "$A" "$@" > "$T/out" 2>&1; }
( flock 8; sleep 4; echo held > "$T/order" ) 8> "$T/run.lock" &
sleep 1; s=$SECONDS; run disable; w=$((SECONDS - s))
is "disable waited for the other one" "$(cat "$T/order" 2>/dev/null) $([ $w -ge 2 ] && echo waited)" "held waited"
( flock 8; sleep 5 ) 8> "$T/run.lock" & sleep 0.5; s=$SECONDS; run status; is "status does not wait" "$((SECONDS - s < 3))" 1; wait
run disable; is "the lock is free again afterwards" "$(flock -n "$T/run.lock" echo free)" free
echo "RESULT: $bad failed"; [ "$bad" = 0 ]
