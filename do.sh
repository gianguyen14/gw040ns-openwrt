#!/bin/sh
# Waits until HW NAT, WED and NPU run, saying what it waits for, then measures (fe.sh).
U=https://raw.githubusercontent.com/gianguyen14/gw040ns-openwrt/download/v1.3.0-rc4; cd /tmp || exit 1
wget -q -T 20 -O fe.sh $U/fe.sh || { echo "LOI: khong tai duoc fe.sh"; exit 1; }
P=/sys/kernel/debug/ppe/en7523_accel; i=0
end() { logread | grep -E 'hwnat|gw040ns-accel' | tail -15; grep -E '^(running|fault|bound)' $P; exit; }
while :; do
	s=$(gw040ns-accel status | sed -n 's/^switches on *: *//p')
	case "$s" in *wdma*) grep -q '^running 1' $P && break ;; esac
	[ $i -lt 42 ] || { echo "CHUA BAT, khoi speedtest"; end; }
	echo "dang cho $((i * 10)) s, da bat: $s"; i=$((i + 1)); sleep 10
done
echo "DA BAT DU: $s"; sleep 10; sh fe.sh; end
