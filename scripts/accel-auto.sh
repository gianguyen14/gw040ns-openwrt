#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# HW NAT, WED and NPU after every boot. For a modem where a trial by hand went well.
#   sh accel-auto.sh install     copies itself to /etc, starts with every boot
#   sh accel-auto.sh remove
# Without the NPU firmware, or when the Wi-Fi part fails, only HW NAT is started. A modem
# that dies while this starts keeps $T: nothing is started any more until it is deleted.
R=${ROOT:-} A=${ACCEL:-gw040ns-accel} U=${UNIT:-1}
ME=$R/etc/accel-auto.sh I=$R/etc/init.d/accel-auto T=$R/etc/accel-auto.tried
NPU=$R/sys/kernel/debug/airoha_npu/status F=$R/lib/firmware/airoha/en7523_npu
say() { logger -t accel-auto "$*"; echo "$*"; }
val() { awk -v k="$1" '$1 == k {print $2}' "$NPU" 2>/dev/null; }
rx() { echo $(($(val band0_rx_packets) + $(val band1_rx_packets))); }
npu_ok() { [ "$(val running)" = 1 ] && [ "$(val dead)" = 0 ]; }

run() {
	[ ! -e "$T" ] || { say "the last start was cut off: all stays off. To try again: rm $T"; return 0; }
	sleep $((90 * U))
	n=0
	until r=$($A preflight 2>&1); do
		n=$((n + 1)); [ "$n" -lt 90 ] || { say "not ready: $r"; return 0; }
		sleep $((10 * U))
	done
	: > "$T"; sync
	wed=0
	if [ -s "${F}_rv32.bin" ] && [ -s "${F}_data.bin" ] && [ "$(val used)" != 1 ]; then
		$A arm 900 && $A set wed on && sleep $((20 * U)) && npu_ok && wed=1
		[ "$wed" = 1 ] || { say "no WED and NPU, HW NAT only"; $A disable || { say "not verified: nothing is started"; return 1; }; }
	fi
	if [ "$wed" = 1 ]; then set -- wdma; else set -- wifi; fi
	if $A set downstream on && $A set "$1" on && $A enable 900; then
		a=$(rx 2>/dev/null); sleep $((600 * U)); b=$(rx 2>/dev/null)
		# an access point that hears nobody must not stay
		if [ "$wed" = 1 ] && { ! npu_ok || [ "$b" -le "$a" ]; }; then
			say "nothing received through the NPU: back to software"; $A disable; rm -f "$T"; sync; return 1
		fi
		if $A keep; then say "on until the next boot: HW NAT$([ "$wed" = 0 ] || echo ", WED, NPU")"
		else say "the trial had ended: software"; wed=0; fi
	else
		say "HW NAT refused: software"; $A disable; wed=0
	fi
	rm -f "$T"; sync
	while [ "$wed" = 1 ]; do
		npu_ok || { say "the NPU stopped: back to software"; $A disable; return 1; }
		[ -z "$ONCE" ] || return 0
		sleep 5
	done
}

case "$1" in
run) run ;;
install)
	[ "$0" -ef "$ME" ] || cp "$0" "$ME" || exit 1
	# the older one does HW NAT only, both at once would get in each other's way
	[ ! -e "$R/etc/init.d/hwnat-auto" ] || { "$R/etc/init.d/hwnat-auto" disable; "$R/etc/init.d/hwnat-auto" stop; } >/dev/null 2>&1
	cat > "$I" <<'X'
#!/bin/sh /etc/rc.common
START=99
USE_PROCD=1
start_service() {
	procd_open_instance
	procd_set_param command /bin/sh /etc/accel-auto.sh run
	procd_close_instance
}
stop_service() { gw040ns-accel disable; }
X
	chmod +x "$I" && "$I" enable && sync || exit 1
	for f in /etc/accel-auto.sh /etc/init.d/accel-auto /etc/rc.d/S99accel-auto /lib/firmware/airoha/en7523_npu_rv32.bin /lib/firmware/airoha/en7523_npu_data.bin; do
		grep -qxF "$f" "$R/etc/sysupgrade.conf" 2>/dev/null || echo "$f" >> "$R/etc/sysupgrade.conf"
	done
	echo "INSTALLED, starts with the next boot" ;;
remove)
	"$I" stop; "$I" disable; rm -f "$I" "$ME" "$T"
	sed -i '/accel-auto/d' "$R/etc/sysupgrade.conf"
	echo "REMOVED" ;;
*) sed -n '3,8p' "$0"; exit 1 ;;
esac
