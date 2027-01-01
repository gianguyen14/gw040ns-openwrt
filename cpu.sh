#!/bin/sh
# CPU and new processes while nothing is going on: before the patch, after it, and after usteer starts over.
U=https://raw.githubusercontent.com/gianguyen14/gw040ns-openwrt/download/v1.3.0-rc4; cd /tmp || exit 1
s() { awk '/^cpu /{b = $2+$3+$4+$7+$8; i = $5+$6} /^processes/{p = $2} END {print b, i, p}' /proc/stat; }
m() { a=$(s); sleep 12; echo "$1: $(echo "$a $(s)" | awk '{b = $4-$1; i = $5-$2; printf "CPU %.0f%%, %.0f tien trinh moi giay", 100*b/(b+i), ($6-$3)/12}')"; }
wget -q -T 20 -O tick.sh $U/tick.sh || { echo "LOI: khong tai duoc"; exit 1; }
m "1 truoc khi va  "
sh tick.sh || exit 1
sleep 4; m "2 sau khi va    "
[ ! -x /etc/init.d/usteer ] || { /etc/init.d/usteer restart; sleep 4; m "3 usteer chay lai"; }
gw040ns-accel status | grep 'switches on'; grep -E '^(running|fault|bound)' /sys/kernel/debug/ppe/en7523_accel
ps w | grep -E '[g]w040ns-accel watch|[l]oop-guard.sh run'; logread | grep -E 'hwnat|gw040ns-accel|loop-guard' | tail -5
