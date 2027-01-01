#!/bin/sh
# Reads frame engine settings and the drop counters around one speed test. Writes no register.
# It loads a small kernel module for a moment, which always has some risk: a fault in it
# would restart the modem.
cd /tmp; U=https://raw.githubusercontent.com/gianguyen14/gw040ns-openwrt/download/v1.3.0-rc4
K=gw040ns_fe_read.ko S=b52d1913742be6ff9ed870224b0bc1f36b5da7ddd1f22c216d66b16f545efa10
[ "$(uname -r)" = 6.18.54 ] || { echo "sai kernel"; exit 1; }
good() { echo "$S  $K" | sha256sum -c >/dev/null 2>&1; }
good || { rm -f $K; wget -q -T 20 -O $K $U/$K; good; } || { rm -f $K; echo "LOI: tai module khong duoc, chay lai"; exit 1; }
snap() { for d in eth0 eth1; do ethtool -S $d 2>/dev/null | awk -v d=$d '/drop|busy|stop|max_batch|watermark|qdma_enq/ {gsub(":", ""); print d, $1, $2}'; done
 n=0; while read -r a b c r; do echo "softnet$n drop $((0x$b))"; echo "softnet$n squeeze $((0x$c))"; n=$((n + 1)); done < ${SOFTNET:-/proc/net/softnet_stat}
 awk '/^cpu[01]/ {print $1, "busy_ticks", $2+$3+$4+$7+$8; print $1, "idle_ticks", $5+$6}' /proc/stat
 for d in $(ls /sys/class/net | grep -E "^(eth[01]|pppoe-wan|phy.*)$"); do for f in rx_bytes tx_bytes rx_dropped tx_dropped; do [ -r /sys/class/net/$d/statistics/$f ] && echo "$d $f $(cat /sys/class/net/$d/statistics/$f)"; done; done; }
I=$$-$(cut -d. -f1 /proc/uptime)
insmod ./$K id=$I || { echo "LOI: module khong nap duoc, khong co so lieu"; exit 1; }
rmmod gw040ns_fe_read || { echo "LOI: khong go duoc module"; exit 1; }
dmesg | grep "fe-read $I: " | sed 's/.*fe-read [^ ]*: //' > fe.txt
[ -s fe.txt ] || { echo "LOI: khong thay ket qua cua lan chay nay"; exit 1; }
cat fe.txt
echo "tang toc: $(cat /sys/module/airoha_eth/parameters/en7523_hw_offload)"; cat /sys/class/thermal/thermal_zone*/temp
snap > s1; echo ">>> CHAY SPEEDTEST NGAY (${1:-45} giay)"; 
line() { echo "$(cut -d' ' -f1 /proc/uptime) $(cat $N/rx_bytes) $(cat $N/tx_bytes) $(awk '/^cpu /{print $2+$3+$4+$7+$8, $5+$6}' /proc/stat)"; }
N=/sys/class/net/eth1/statistics; line > s3; i=0; while [ $i -lt ${1:-45} ]; do sleep 3; line >> s3; i=$((i + 3)); done; snap > s2
echo "--- moi 3 giay: xuong len (Mbps) cpu"
awk 'NR > 1 {t = $1 - a; d = ($2 - b) * 8e-6 / t; u = ($3 - c) * 8e-6 / t; w = $4 - e; p = 100 * w / (w + $5 - f + .01)
 printf "%.0f %.0f %.0f%%\n", d, u, p; if (d > D) {D = d; DP = p} if (u > U) {U = u; UP = p}}
 {a = $1; b = $2; c = $3; e = $4; f = $5} END {printf "cao nhat: xuong %.0f Mbps (cpu %.0f%%), len %.0f Mbps (cpu %.0f%%)\n", D, DP, U, UP}' s3
echo "--- thay doi trong luc do"; awk 'NR == FNR {a[$1 " " $2] = $3; next} $3 != a[$1 " " $2] {printf "%s %s +%.0f\n", $1, $2, $3 - a[$1 " " $2]}' s1 s2; echo XONG
