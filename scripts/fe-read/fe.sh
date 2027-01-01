#!/bin/sh
# Reads frame engine settings and the drop counters around one speed test. Changes no setting.
cd /tmp; U=https://raw.githubusercontent.com/gianguyen14/gw040ns-openwrt/download/v1.3.0-rc4
K=gw040ns_fe_read.ko S=674e18a8d545a3c5389e7d85258da89d87eb16edfbf414ce25e11fd583711958
[ "$(uname -r)" = 6.18.54 ] || { echo "sai kernel"; exit 1; }
[ -s $K ] || wget -q -T 20 -O $K $U/$K
echo "$S  $K" | sha256sum -c >/dev/null 2>&1 || { rm -f $K; echo "tai module loi, chay lai"; exit 1; }
snap() { for d in eth0 eth1; do ethtool -S $d 2>/dev/null | awk -v d=$d '/drop|busy|stop|max_batch|watermark|qdma_enq/ {gsub(":", ""); print d, $1, $2}'; done
 awk '{print "softnet" NR-1, "drop", $2; print "softnet" NR-1, "squeeze", $3}' /proc/net/softnet_stat
 awk '/^cpu[01]/ {print $1, "busy_ticks", $2+$3+$4+$7+$8; print $1, "idle_ticks", $5+$6}' /proc/stat
 for d in eth0 eth1 phy0-ap0 phy1-ap0; do for f in rx_bytes tx_bytes rx_dropped tx_dropped; do [ -r /sys/class/net/$d/statistics/$f ] && echo "$d $f $(cat /sys/class/net/$d/statistics/$f)"; done; done; }
insmod ./$K && rmmod gw040ns_fe_read; dmesg | grep -E 'fe-read' | tail -52 | sed 's/.*fe-read: //'
echo "tang toc: $(cat /sys/module/airoha_eth/parameters/en7523_hw_offload)"; cat /sys/class/thermal/thermal_zone*/temp
snap > s1; echo ">>> CHAY SPEEDTEST NGAY (${1:-45} giay)"; sleep ${1:-45}; snap > s2
echo "--- thay doi trong luc do"; awk 'NR == FNR {a[$1 " " $2] = $3; next} $3 != a[$1 " " $2] {printf "%s %s +%.0f\n", $1, $2, $3 - a[$1 " " $2]}' s1 s2; echo XONG
