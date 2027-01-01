#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# scripts/accel-auto.sh against a stand-in for gw040ns-accel: what it starts, when it gives
# up, and that a boot that was cut off is not repeated.
set -u; cd "$(dirname "$0")/.."; . tests/ash.sh
S=$PWD/scripts/accel-auto.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0
is() { if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1: '$2', not '$3'"; bad=$((bad + 1)); fi; }
mk() {
	rm -rf "$T/r" "$T/bin"; export ROOT=$T/r; mkdir -p "$T/bin" "$ROOT"/etc/init.d "$ROOT"/lib/firmware/airoha "$ROOT"/sys/kernel/debug/airoha_npu
	echo x > "$ROOT/lib/firmware/airoha/en7523_npu_rv32.bin"; echo x > "$ROOT/lib/firmware/airoha/en7523_npu_data.bin"; : > "$T/calls"
	npu 0 0 0
	printf '#!/bin/sh\n:\n' > "$T/bin/logger"; printf '#!/bin/sh\n[ "$1" = 0 ] || echo "sleep $1" >> %s/calls\n[ ! -e %s/onsleep ] || . %s/onsleep\n' "$T" "$T" "$T" > "$T/bin/sleep"
	cat > "$T/bin/accel" <<X
#!/bin/sh
echo "\$*" >> $T/calls
case "\$*" in "\$(cat $T/fail 2>/dev/null)") exit 1 ;; "set wed on") printf 'used 1\nrunning 1\ndead 0\nband0_rx_packets 5\nband1_rx_packets 5\n' > $T/r/sys/kernel/debug/airoha_npu/status ;;
keep) [ ! -e $T/r/etc/accel-auto.tried ] || echo "tried kept" >> $T/calls ;; esac
X
	chmod +x "$T"/bin/*; rm -f "$T/fail" "$T/onsleep"
}
npu() { printf 'used %s\nrunning %s\ndead 0\nband0_rx_packets %s\nband1_rx_packets 5\n' "$1" "$2" "$3" > "$ROOT/sys/kernel/debug/airoha_npu/status"; }
go() { env PATH="$T/bin:$PATH" ACCEL="$T/bin/accel" ONCE=1 $SH "$S" run > "$T/out" 2>&1; rc=$?; calls=$(grep -v '^sleep' "$T/calls" | tr '\n' ';'); tried=$(ls "$ROOT/etc" | grep -c tried); }
grow='case "$1" in 600) sed -i "s/band0_rx_packets .*/band0_rx_packets 99/" '$T'/r/sys/kernel/debug/airoha_npu/status ;; esac'
ALL="preflight;arm 900;set wed on;set downstream on;set wdma on;enable 900;"

mk; echo "$grow" > "$T/onsleep"; go; is "all three" "$calls $tried $rc" "${ALL}keep;tried kept; 0 0"
mk; go; is "Wi-Fi hears nobody: software" "$calls $tried $rc" "${ALL}disable; 0 1"
mk; rm "$ROOT"/lib/firmware/airoha/*data.bin; go; is "no firmware: HW NAT only" "$calls $tried" "preflight;set downstream on;set wifi on;enable 900;keep;tried kept; 0"
mk; npu 1 1 5; go; is "NPU used in this boot: HW NAT only" "$calls" "preflight;set downstream on;set wifi on;enable 900;keep;tried kept;"
mk; echo "set wed on" > "$T/fail"; go; is "WED fails: HW NAT only" "$calls" "preflight;arm 900;set wed on;disable;set downstream on;set wifi on;enable 900;keep;tried kept;"
mk; echo "enable 900" > "$T/fail"; go; is "HW NAT refused: software" "$calls $tried" "${ALL}disable; 0"
mk; echo preflight > "$T/fail"; go; is "never ready: nothing is touched" "$(echo "$calls" | tr ';' '\n' | sort -u | tr -d '\n') $tried" "preflight 0"
mk; touch "$ROOT/etc/accel-auto.tried"; go; is "last start was cut off: nothing" "$calls $tried" " 1"
mk; echo "$grow"'; [ "$1" != 600 ] || sed -i "s/dead 0/dead 1/" '$T'/r/sys/kernel/debug/airoha_npu/status' > "$T/onsleep"; go; is "the NPU dies: software" "$calls" "${ALL}disable;"
mk; printf '#!/bin/sh\necho "$1" >> %s/old\n' "$T" > "$ROOT/etc/init.d/hwnat-auto"; chmod +x "$ROOT/etc/init.d/hwnat-auto"
# the init script needs rc.common, here only its text is looked at
cp "$S" "$T/a.sh"; $SH "$T/a.sh" install > "$T/out" 2>&1
is "install: the older service is off" "$(tr '\n' ' ' < "$T/old")" "disable stop "
is "install: files" "$(cmp "$S" "$ROOT/etc/accel-auto.sh" && grep -c 'accel-auto.sh run' "$ROOT/etc/init.d/accel-auto")" 1
echo "RESULT: $bad failed"; [ "$bad" = 0 ]
