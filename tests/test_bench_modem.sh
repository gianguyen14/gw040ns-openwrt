#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# gw040ns-bench against made-up /proc and /sys: right arithmetic, no address in the result, honest comparison.
# The numbers are invented. They are no benchmark.
set -u; cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; B=$PWD/overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-bench; fail=0
is() { if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1: '$2', wanted '$3'"; fail=$((fail + 1)); fi; }
mkdir -p "$T/p/net" "$T/s/kernel/debug/ppe" "$T/s/class/thermal/thermal_zone0" "$T/s/module/airoha_eth/parameters" "$T/bin"; echo 61000 > "$T/s/class/thermal/thermal_zone0/temp"; echo Y > "$T/s/module/airoha_eth/parameters/en7523_hw_offload"
# every "sleep 2": 200 ticks per CPU of which BUSY in softirq, MB million bytes in on eth1
cat > "$T/tick" <<X
k=\$((\$(cat $T/k 2>/dev/null || echo 0) + 1)); echo \$k > $T/k; . $T/load
echo "\$((k * 2)).00 1" > $T/p/uptime
printf 'cpu 0 0 0 0 0 0 0 0\ncpu0 0 0 0 %d 0 0 %d 0\ncpu1 0 0 0 %d 0 0 0 0\nctxt %d\nprocesses %d\n' \$((k * (200 - BUSY))) \$((k * BUSY)) \$((k * 200)) \$((k * 400)) \$((k * 6)) > $T/p/stat
printf ' CPU0 CPU1\n 20: %d 0 GIC eth@1fb50000\n' \$((k * 2000)) > $T/p/interrupts
printf ' CPU0 CPU1\n NET_RX: %d %d\n' \$((k * 100)) \$((k * 100)) > $T/p/softirqs
printf 'x\ny\n lo: 9999999999 0 0 0 0 0 0 0 9999999999 0 0 0\n eth1: %d 0 0 0 0 0 0 0 1000 0 0 0\n' \$((k * MB * 1000000)) > $T/p/net/dev
[ ! -d $T/s ] || printf 'fault 0\nbound 7\ntable_switches %d\nfe_lan_mac 02:00:00:00:00:01\n' \$((k / 8)) > $T/s/kernel/debug/ppe/en7523_accel
X
printf '#!/bin/sh\nsh %s/tick\n' "$T" > "$T/bin/sleep"
printf '#!/bin/sh\n[ "$2" != eth1 ] || printf "  hw_tx_ok_pkts: %%d\\n  xpon_tx_qdma_enq: %%d\\n  xpon_tx_oam: 0\\n" $(($(cat %s/k) * 10000)) $(($(cat %s/k) * 200))\n' "$T" "$T" > "$T/bin/ethtool"
printf '#!/bin/sh\necho "30 packets transmitted, 30 packets received, 0%% packet loss"; echo "round-trip min/avg/max = 1.5/2.5/9.5 ms"\n' > "$T/bin/ping"
chmod +x "$T/bin/"*
run() { env PATH="$T/bin:$PATH" GW_PROC="$T/p" GW_SYS="$T/s" GW_OUT="$T" ${WSH:-sh} "$B" "$@" 2>&1; }
get() { awk -v k="$2" '$1 == k {print $2}' "$T/gw-bench-$1.txt"; }
go() { echo "BUSY=$2 MB=$3" > "$T/load"; rm -f "$T/k"; sh "$T/tick"; run run "$1" 20 192.0.2.1 > "$T/log"; }
go soft 100 100; is "load" "$(get soft load.load_mbit)" 400.0
is "peak" "$(get soft load.peak_mbit)" 400
is "CPU, mean of both" "$(get soft load.cpu_percent)" 25.0
is "CPU0 softirq" "$(get soft load.cpu0.softirq_percent)" 50.0
is "CPU per 100 Mbit/s" "$(get soft load.cpu_per_100mbit)" 6.2
is "interrupts a second" "$(get soft load.irq.20:eth_1fb50000_per_s)" 1000
is "forks a second" "$(get soft load.forks_per_s)" 3.0
is "packets past the CPU" "$(get soft load.upload_past_cpu_percent)" 98.0
is "ping" "$(get soft load.ping_loss) $(get soft load.ping_avg_ms) $(get soft load.ping_max_ms)" "0% 2.5 9.5"
is "temperature, switch" "$(get soft load.temp_c) $(get soft set.hw_offload)" "61 Y"
is "no address in the result" "$(grep -cE '192\.0\.2|([0-9a-f]{2}:){5}' "$T/gw-bench-soft.txt")" 0
is "nothing left in /tmp" "$(find /tmp -maxdepth 1 -name 'gwb.*' | wc -l)" 0
go hard 20 105; go slow 20 50; go none 1 1
is "the same load" "$(run compare soft hard | grep -c 'COMPARABLE\|differ by')" 0
is "another load is said" "$(run compare soft slow | grep -c 'differ by more')" 1
is "no load is said" "$(run compare soft none | grep -c 'NOT COMPARABLE')" 1
# the stock firmware has neither debugfs nor ethtool counters
rm -rf "$T/s"; printf '#!/bin/sh\nexit 127\n' > "$T/bin/ethtool"; go stock 60 100
is "without our counters" "$(get stock load.cpu_percent) $(grep -c 'ppe_\|past_cpu' "$T/gw-bench-stock.txt")" "15.0 0"
run run 'a;b' > /dev/null; is "bad name refused" $? 2
run run x 5 > /dev/null; is "too short refused" $? 2
run compare soft nix > /dev/null; is "missing run refused" $? 1
echo "RESULT: $fail failed"; [ $fail = 0 ]
