#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# gw040ns-hwnat against stand-ins for gw040ns-accel and uci: it follows the option of the
# firewall, what it starts, when it gives up, and that a boot that was cut off is not repeated.
set -u; cd "$(dirname "$0")/.."; . tests/ash.sh
B=$PWD/overlay/target/linux/airoha/en7523/base-files; S=$B/usr/sbin/gw040ns-hwnat; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0
is() { if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1: '$2', not '$3'"; bad=$((bad + 1)); fi; }
mk() {
	rm -rf "$T/r" "$T/bin"; export ROOT=$T/r; mkdir -p "$T/bin" "$ROOT"/etc/init.d "$ROOT"/var/run/gw040ns-accel "$ROOT"/lib/firmware/airoha "$ROOT"/sys/kernel/debug/airoha_npu
	echo x > "$ROOT/lib/firmware/airoha/en7523_npu_rv32.bin"; echo x > "$ROOT/lib/firmware/airoha/en7523_npu_data.bin"; : > "$T/calls"
	npu 0 0 0
	printf '#!/bin/sh\n:\n' > "$T/bin/logger"; printf '#!/bin/sh\n[ "$1" = 0 ] || echo "sleep $1" >> %s/calls\n[ ! -e %s/onsleep ] || . %s/onsleep\n' "$T" "$T" "$T" > "$T/bin/sleep"
	cat > "$T/bin/accel" <<X
#!/bin/sh
echo "\$*" >> $T/calls
case "\$*" in "\$(cat $T/fail 2>/dev/null)") exit 1 ;; "set wed on") printf 'used 1\nrunning 1\ndead 0\nband0_rx_packets 5\nband1_rx_packets 5\n' > $T/r/sys/kernel/debug/airoha_npu/status ;;
keep) [ ! -e $T/r/etc/gw040ns-hwnat.tried ] || echo "tried kept" >> $T/calls ;; esac
X
	# enable and disable leave behind what the real one does
	cat >> "$T/bin/accel" <<'X'
case "$1" in enable) : > $ROOT/var/run/gw040ns-accel/ppe ;; disable) rm -f $ROOT/var/run/gw040ns-accel/ppe; echo 0 > $ROOT/../hw ;; esac
X
	echo 0 > "$T/hw"; echo 0 > "$T/auto"; echo 0 > "$T/up"
	cat > "$T/bin/uci" <<X
#!/bin/sh
case "\$3" in *offloading_hw*) f=$T/hw ;; *auto*) f=$T/auto ;; *wifi_up*) f=$T/up ;; esac
case "\$2" in get) cat \$f ;; set) echo "\${3#*=}" > \$f ;; esac
X
	chmod +x "$T"/bin/*; rm -f "$T/fail" "$T/onsleep"
}
npu() { printf 'used %s\nrunning %s\ndead 0\nband0_rx_packets %s\nband1_rx_packets 5\n' "$1" "$2" "$3" > "$ROOT/sys/kernel/debug/airoha_npu/status"; }
go() { env PATH="$T/bin:$PATH" ACCEL="$T/bin/accel" ONCE=1 $SH "$S" run > "$T/out" 2>&1; rc=$?; calls=$(grep -v '^sleep' "$T/calls" | tr '\n' ';'); tried=$(ls "$ROOT/etc" | grep -c tried); }
grow='case "$1" in 600) sed -i "s/band0_rx_packets .*/band0_rx_packets 99/" '$T'/r/sys/kernel/debug/airoha_npu/status ;; esac'
ALL="preflight;arm 900;set wed on;set downstream on;set wdma on;enable 900;"

mk; echo "$grow" > "$T/onsleep"; go; is "all three" "$calls $tried $rc" "${ALL}keep;tried kept; 0 0"
UP="preflight;arm 900;set wed on;set downstream on;set wdma on;set wifi_up on;enable 900;"
mk; echo 1 > "$T/up"; echo "$grow" > "$T/onsleep"; go; is "uploads asked for: all four" "$calls $tried $rc" "${UP}keep;tried kept; 0 0"
mk; echo 1 > "$T/up"; echo "set wifi_up on" > "$T/fail"; echo "$grow" > "$T/onsleep"; go; is "uploads refused: the rest starts" "$calls $tried $rc" "${UP}keep;tried kept; 0 0"
mk; echo 1 > "$T/up"; rm "$ROOT"/lib/firmware/airoha/*data.bin; go; is "uploads asked for, no NPU firmware: not tried" "$calls" "preflight;set downstream on;set wifi on;enable 900;keep;tried kept;"
mk; go; is "Wi-Fi hears nobody: software" "$calls $tried $rc" "${ALL}disable; 0 1"
mk; rm "$ROOT"/lib/firmware/airoha/*data.bin; go; is "no firmware: HW NAT only" "$calls $tried" "preflight;set downstream on;set wifi on;enable 900;keep;tried kept; 0"
mk; npu 1 1 5; go; is "NPU used in this boot: HW NAT only" "$calls" "preflight;set downstream on;set wifi on;enable 900;keep;tried kept;"
mk; npu 1 1 5; touch "$ROOT"/var/run/gw040ns-accel/set.wed "$ROOT"/var/run/gw040ns-accel/set.npu; echo "$grow" > "$T/onsleep"; go; is "ticked again, WED and NPU still run: all three" "$calls $rc" "preflight;arm 900;set downstream on;set wdma on;enable 900;keep;tried kept; 0"
mk; npu 1 0 5; touch "$ROOT"/var/run/gw040ns-accel/set.wed "$ROOT"/var/run/gw040ns-accel/set.npu; go; is "ticked again, NPU stopped: HW NAT only" "$calls" "preflight;set downstream on;set wifi on;enable 900;keep;tried kept;"
mk; echo "set wed on" > "$T/fail"; go; is "WED fails: HW NAT only" "$calls" "preflight;arm 900;set wed on;disable;set downstream on;set wifi on;enable 900;keep;tried kept;"
mk; echo "enable 900" > "$T/fail"; go; is "HW NAT refused: software" "$calls $tried" "${ALL}disable; 0"
mk; echo preflight > "$T/fail"; go; is "never ready: nothing is touched" "$(echo "$calls" | tr ';' '\n' | sort -u | tr -d '\n') $tried" "preflight 0"
mk; touch "$ROOT/etc/gw040ns-hwnat.tried"; go; is "last start was cut off: nothing" "$calls $tried" " 1"
mk; echo "$grow"'; [ "$1" != 600 ] || sed -i "s/dead 0/dead 1/" '$T'/r/sys/kernel/debug/airoha_npu/status' > "$T/onsleep"; go; is "the NPU dies: software" "$calls" "${ALL}disable;"
run=$ROOT/var/run; box() { ls "$run" | grep -c box; }
ask() { a=$(env PATH="$T/bin:$PATH" ACCEL="$T/bin/accel" $SH "$S" ask); echo "$a auto=$(cat "$T/auto") box=$(box)"; }
mk; is "never asked for: nothing" "$(ask)" " auto=0 box=0"
echo 1 > "$T/hw"; touch "$ROOT/etc/gw040ns-hwnat.tried"; is "switched on in the firewall: start" "$(ask)" "start auto=1 box=1"
is "and a start that was cut off is forgiven" "$(ls "$ROOT/etc" | grep -c tried)" 0
is "the firewall is saved again: nothing" "$(ask)" " auto=1 box=1"
echo "$grow" > "$T/onsleep"; go; is "asked for just now: waits for LuCI only" "$(head -1 "$T/calls") $(cat "$T/hw") $(box)" "sleep 20 1 1"
echo 0 > "$T/hw"; is "switched off: stop, also for the next boot" "$(ask)" "stop auto=0 box=0"
mk; echo 1 > "$T/auto"; is "after a boot the option is 0: not taken for the user" "$(ask)" " auto=1 box=0"
echo "$grow" > "$T/onsleep"; go; is "started after the boot: the option shows it" "$(head -1 "$T/calls") $(cat "$T/hw") $(box)" "sleep 90 1 1"
echo 0 > "$T/hw"; is "and can be switched off there" "$(ask)" "stop auto=0 box=0"
mk; echo 1 > "$T/auto"; echo "enable 900" > "$T/fail"; go; is "refused: the option goes back, asked for stays" "$(cat "$T/hw" "$T/auto" | tr '\n' ' ')$(box)" "0 1 0"
mk; echo 1 > "$T/hw"; : > "$run/gw040ns-accel/ppe"; is "HW NAT runs by hand: left alone" "$(ask)" " auto=0 box=0"
mk; echo 1 > "$T/hw"; ask > /dev/null; echo preflight > "$T/fail"; go; is "never ready: the option goes back" "$(cat "$T/hw") $(box)" "0 0"
for f in usr/sbin/gw040ns-hwnat etc/init.d/gw040ns-hwnat etc/uci-defaults/97_gw040ns_hwnat; do $SH -n "$B/$f" || bad=$((bad + 1)); done
echo "RESULT: $bad failed"; [ "$bad" = 0 ]
