#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# v1.3.0-exp2: behavioural tests of gw040ns-accel against a fake device
# (omcictl, EN7571 diag, sysfs net/params, PPE debugfs). Every enable
# pre-check must fail CLOSED, and disable must only report success when
# the kernel confirms the PPE engine stopped and nothing is bound.
set -euo pipefail
cd "$(dirname "$0")/.."

# ACCEL: another version of the script, as a negative control
ACCEL=${ACCEL:-overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-accel}
. tests/ash.sh
# Fake tools are passed by absolute path: a busybox built with standalone
# shell would otherwise run its own applet (tc, logger) instead of PATH.

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
pass=0
fail=0

# ---- fake device ---------------------------------------------------------
reset_dev() {
	rm -rf "$T/d"
	mkdir -p "$T/d/params" "$T/d/bin" "$T/d/net" "$T/d/vlan" "$T/d/etc"
	D=$T/d
	echo N > "$D/params/en7523_hw_offload"
	echo 1 > "$D/params/en7523_offload"
	echo 1 > "$D/params/en7523_gpon_dir"
	echo 0 > "$D/fw_hw"
	cat > "$D/omci" <<-'EOF'
	device: 0
	ifindex: 7
	state: 5
	agent-enabled: 1
	agent-operational: 1
	permissive: 1
	fake-omci: 0
	bosa-alarms: 0
	EOF
	echo 'ready:       1 (tx_enabled=1 tx_fault=0 i2c_failed=0)' > "$D/diag"
	cat > "$D/dbg" <<-'EOF'
	ready 1
	engine 0
	running 0
	sw_path 1
	quiesced 1
	fault 0
	fault_reason none
	last_stale 0
	last_unreadable 0
	bound 0
	bound_gpon_upstream 0
	flush_verify_fail 0
	retired_writeback 0
	retired_dirty_entries 0
	orphan_bind 0
	EOF
	mknet pon0 7 1 ''
	mknet eth0 2 1 ''
	cat > "$D/bin/omcictl" <<-EOF
	#!/bin/sh
	[ -f "$D/omci_fail" ] && exit 1
	[ "\$1" = status ] && cat "$D/omci"
	EOF
	cat > "$D/bin/uci" <<-EOF
	#!/bin/sh
	[ "\$1" = -q ] && shift
	case "\$1" in
		get) case "\$2" in *flow_offloading_hw) cat "$D/fw_staged" 2>/dev/null || cat "$D/fw_hw";; *ipv6_*) echo 0;; *) echo 1;; esac ;;
		set) case "\$2" in *flow_offloading_hw=*) echo "\${2#*=}" > "$D/fw_staged";; esac ;;
		commit) [ ! -e "$D/fw_staged" ] || mv "$D/fw_staged" "$D/fw_hw" ;;
	esac
	EOF
	printf '#!/bin/sh\nexit 0\n' > "$D/bin/logger"
	printf '#!/bin/sh\nexit 0\n' > "$D/bin/tc"
	printf '#!/bin/sh\nexit 0\n' > "$D/bin/fwinit"
	printf '#!/bin/sh\n[ -e %s/nft_fail ] || echo "flags offload;"\n' "$D" > "$D/bin/nft"
	# what procd does for gw040ns-trial: starts the watcher again whenever it dies
	cat > "$D/bin/watchinit" <<-EOF
	#!/bin/sh
	[ ! -e "$D/no_procd" ] || exit 0
	(while [ -e "$D/run/watch" ]; do GW040NS_ACCEL_ONCE=1 $SH "$ACCEL" watch & echo \$! > "$D/watcher"; wait \$!; done) </dev/null >/dev/null 2>&1 &
	EOF
	# Wi-Fi driver: WED and NPU are what the switches were when it was loaded
	echo 0 > "$D/params/en7523_wed"; mkdir -p "$D/sysmod"; : > "$D/calls"
	cat > "$D/bin/rmmod" <<-EOF
	#!/bin/sh
	[ ! -e "$D/rmmod_fail" ] || exit 1
	echo "rmmod \$1" >> "$D/calls"; rm -rf "$D/sysmod/\$1" "$D/wed_attached"
	EOF
	# as in OpenWrt: modprobe takes no options, insmod does
	printf '#!/bin/sh\nexec "%s/bin/insmod" "$1"\n' "$D" > "$D/bin/modprobe"
	cat > "$D/bin/insmod" <<-EOF
	#!/bin/sh
	echo "insmod \$*" >> "$D/calls"; mkdir -p "$D/sysmod/\$1/parameters"
	case "\$2" in npu_enable=1) echo Y ;; *) echo N ;; esac > "$D/sysmod/\$1/parameters/npu_enable"
	[ "\$(cat "$D/params/en7523_wed")" = 0 ] || : > "$D/wed_attached"
	EOF
	printf '#!/bin/sh\nexit 0\n' > "$D/bin/wifi"
	cat > "$D/bin/ethtool" <<-EOF
	#!/bin/sh
	case "\$1" in
	-k) echo "rx-gro-hw: \$(cat "$D/lro_\$2" 2>/dev/null || echo off)" ;;
	-K) [ -e "$D/lro_stuck" ] || echo "\$4" > "$D/lro_\$2" ;;
	esac
	EOF
	chmod +x "$D/bin/"*
}

mknet() {	# name ifindex carrier devtype
	mkdir -p "$D/net/$1"
	echo "$2" > "$D/net/$1/ifindex"
	echo "$3" > "$D/net/$1/carrier"
	if [ -n "$4" ]; then
		printf 'DEVTYPE=%s\nINTERFACE=%s\n' "$4" "$1" > "$D/net/$1/uevent"
	else
		printf 'INTERFACE=%s\n' "$1" > "$D/net/$1/uevent"
	fi
}

run() {
	env PATH="$D/bin:$PATH" \
		GW040NS_ACCEL_PARAMS="$D/params" GW040NS_ACCEL_DBG="$D/dbg" \
		GW040NS_ACCEL_OMCICTL="$D/bin/omcictl" GW040NS_ACCEL_BOB_DIAG="$D/diag" \
		GW040NS_ACCEL_SYSNET="$D/net" GW040NS_ACCEL_PROCVLAN="$D/vlan" \
		GW040NS_ACCEL_ETCDIR="$D/etc" GW040NS_ACCEL_TC="$D/bin/tc" \
		GW040NS_ACCEL_RUN="$D/run" GW040NS_ACCEL_FWINIT="$D/bin/fwinit" GW040NS_ACCEL_TICK=0.05 \
		GW040NS_ACCEL_WATCHINIT="$D/bin/watchinit" GW040NS_ACCEL_SYSMOD="$D/sysmod" GW040NS_ACCEL_ETHTOOL="$D/bin/ethtool" \
		$SH "$ACCEL" "$@" 2>&1
}

expect() {	# name want(ok|refuse) [pattern]
	local out rc
	set +e
	out=$(run preflight)
	rc=$?
	set -e
	if { [ "$2" = ok ] && [ $rc -eq 0 ]; } ||
	   { [ "$2" = refuse ] && [ $rc -ne 0 ] && { [ -z "${3:-}" ] || echo "$out" | grep -q -- "$3"; }; }; then
		pass=$((pass + 1)); echo "  ok   preflight: $1"
	else
		fail=$((fail + 1)); echo "  FAIL preflight: $1 (rc=$rc) -> $out"
	fi
}

setkey() { sed -i "s/^$1: .*/$1: $2/" "$D/omci"; }
delkey() { sed -i "/^$1: /d" "$D/omci"; }

echo "== preflight (fail-closed) =="
reset_dev; expect "healthy O5 device" ok
reset_dev; rm "$D/bin/omcictl"; expect "omcictl missing" refuse "omcictl not available"
reset_dev; touch "$D/omci_fail"; expect "omcictl status fails" refuse "omcictl status failed"
reset_dev; setkey state 4; expect "GPON O4" refuse "GPON state"
reset_dev; delkey state; expect "state field missing" refuse "GPON state"
reset_dev; setkey agent-operational 0; expect "OMCI agent not operational" refuse "agent-operational"
reset_dev; setkey fake-omci 1; expect "fake OMCI responder" refuse "fake-omci"
reset_dev; delkey fake-omci; expect "fake-omci field missing" refuse "fake-omci"
reset_dev; setkey bosa-alarms 4; expect "optical alarm active" refuse "bosa-alarms"
reset_dev; delkey bosa-alarms; expect "bosa-alarms missing (was fail-open in exp1)" refuse "bosa-alarms"
reset_dev; printf '#!/bin/sh\n[ -e %s/asked ] && cat %s/omci || grep -v bosa %s/omci; : > %s/asked\n' "$D" "$D" "$D" "$D" > "$D/bin/omcictl"; expect "bosa-alarms missing once, there the next time" ok
reset_dev; setkey bosa-alarms unavailable; expect "bosa-alarms unavailable" refuse "bosa-alarms"
reset_dev; delkey ifindex; expect "no GPON ifindex" refuse "ifindex"
reset_dev; rm "$D/diag"; expect "EN7571 diag unreadable" refuse "EN7571 diag"
reset_dev; echo 'ready:       1 (tx_enabled=1 tx_fault=1 i2c_failed=0)' > "$D/diag"; expect "EN7571 tx_fault latched" refuse "tx_fault"
reset_dev; echo 'ready:       1 (tx_enabled=0 tx_fault=0 i2c_failed=0)' > "$D/diag"; expect "laser TX gate closed" refuse "EN7571"
reset_dev; echo 'ready:       1 (tx_enabled=1 tx_fault=0 i2c_failed=1)' > "$D/diag"; expect "EN7571 I2C failed" refuse "EN7571"
reset_dev; : > "$D/diag"; expect "EN7571 state never readable" refuse "could not be read"
reset_dev; : > "$D/diag"; (sleep 2; echo 'ready:       1 (tx_enabled=1 tx_fault=0 i2c_failed=0)' > "$D/diag") & expect "EN7571 busy, then good" ok; wait
reset_dev; : > "$D/diag"; (sleep 2; echo 'ready:       1 (tx_enabled=1 tx_fault=1 i2c_failed=0)' > "$D/diag") & expect "EN7571 busy, then tx_fault" refuse "tx_fault"; wait
reset_dev; echo 0 > "$D/net/pon0/carrier"; expect "GPON netdev no carrier" refuse "carrier"
reset_dev; rm -r "$D/net/pon0"; expect "GPON netdev missing" refuse "not found"
reset_dev; touch "$D/etc/gw040ns-gpon-safe-mode"; expect "GPON guard safe mode" refuse "safe mode"
reset_dev; touch "$D/etc/gw040ns-gpon-pending"; expect "GPON crash sentinel" refuse "safe mode"
reset_dev; sed -i 's/^fault 0/fault 1/' "$D/dbg"; expect "PPE fault latched" refuse "fault"
reset_dev; rm "$D/dbg"; expect "PPE debugfs missing (was fail-open)" refuse "debugfs"
reset_dev; sed -i '/^fault /d' "$D/dbg"; expect "PPE fault key missing (was fail-open)" refuse "fault"
reset_dev; mknet pon0.35 9 1 vlan
printf 'pon0.35  VID: 35\nINGRESS priority mappings: 0:0 1:0\n EGRESS priority mappings: \n' > "$D/vlan/pon0.35"
expect "WAN VLAN, no egress PCP map" ok
reset_dev; mknet pon0.35 9 1 vlan
printf 'pon0.35  VID: 35\n EGRESS priority mappings: 0:5 \n' > "$D/vlan/pon0.35"
expect "WAN VLAN egress PCP 5" refuse "802.1p"
reset_dev; mknet pon0.35 9 1 vlan; expect "VLAN not inspectable (was fail-open in exp1)" refuse "cannot be inspected"
reset_dev; printf '#!/bin/sh\n[ "$4" = pon0 ] && echo "qdisc cake 8001: root bandwidth 100Mbit"\nexit 0\n' > "$D/bin/tc"; chmod +x "$D/bin/tc"
expect "SQM/cake on WAN" refuse "shaping"
reset_dev; rm "$D/params/en7523_hw_offload"; expect "not a v1.3.0 kernel" refuse "no en7523_hw_offload"
reset_dev; printf '#!/bin/sh\nexit 1\n' > "$D/bin/tc"; chmod +x "$D/bin/tc"
expect "tc fails (was ignored)" refuse "tc qdisc show failed"
# mktc QDISC [HOOK FILTER [RC]]: qdisc on pon0, filters in HOOK
mktc() {
	printf '%s\n' "$1" > "$D/tc_q"; printf '%s\n' "${3:-}" > "$D/tc_f"
	cat > "$D/bin/tc" <<-EOF
	#!/bin/sh
	[ "\$4" = pon0 ] || exit 0
	case "\$1" in
	qdisc) cat "$D/tc_q" ;;
	filter) [ "\$5" != "${2:-none}" ] || { cat "$D/tc_f"; exit ${4:-0}; } ;;
	esac
	EOF
	chmod +x "$D/bin/tc"
}
CLSACT='qdisc clsact ffff: parent ffff:fff1'
reset_dev; mktc "$CLSACT"; expect "empty clsact, as bridger leaves it (was refused)" ok
reset_dev; mktc 'qdisc ingress ffff: parent ffff:fff1 ----------------'; expect "empty ingress qdisc" ok
reset_dev; mktc "$CLSACT" ingress 'filter protocol all pref 1 matchall chain 0'; expect "clsact with an ingress filter" refuse "tc filters on pon0 ingress"
reset_dev; mktc "$CLSACT" egress 'filter protocol ip pref 1 bpf chain 0'; expect "clsact with an egress filter" refuse "tc filters on pon0 egress"
reset_dev; mktc 'qdisc ingress ffff: parent ffff:fff1' ingress 'filter protocol all pref 10 u32 action mirred egress redirect dev ifb4pon0'; expect "SQM ingress redirect to an ifb" refuse "tc filters"
reset_dev; mktc "$CLSACT" ingress 'RTNETLINK answers: Operation not supported' 2; expect "filters cannot be listed" refuse "tc filter show failed"
reset_dev; mktc "$CLSACT ingress_block 1"; expect "filters in a shared block" refuse "shared tc block"
# as printed by tc-tiny 6.18 of the image, with the trailing blanks
BH='filter protocol all pref 47872 bpf chain 0 '
BF='filter protocol all pref 47872 bpf chain 0 handle 0x1 bridger_input:[5] direct-action not_in_hw id 5 name bridger_input tag 9776a6b9eb951ad6 jited '
br() {	# HOOK WHAT expectation FILTERS [brport|bridge]
	reset_dev; mktc "$CLSACT" "$1" "$4"; [ -z "${5:-}" ] || mkdir "$D/net/pon0/$5"
	if [ "$3" = ok ]; then expect "$2" ok; else expect "$2" refuse "tc filters on pon0 $1"; fi
}
NL='
'
br ingress "filter of bridger on a bridge port, as on the modem (was refused)" ok "$BH$NL$BF" brport
br egress "filter of bridger on a bridge" ok "$BH$NL$BF" bridge
br ingress "filter of bridger, but not on a bridge port" refuse "$BH$NL$BF"
br egress "filter of bridger on the egress of a bridge port" refuse "$BH$NL$BF" brport
br ingress "a second filter next to that of bridger" refuse "$BH$NL$BF${NL}filter protocol all pref 1 matchall chain 0" brport
br ingress "a second program at the same priority" refuse "$BH$NL$BF$NL${BF/0x1/0x2}" brport
br ingress "that of bridger twice" refuse "$BH$NL$BF$NL$BF" brport
br ingress "a flower offload rule of bridger" refuse "$BH$NL$BF${NL}filter protocol ip pref 47873 flower chain 0 handle 0x1" brport
br ingress "another program at the priority of bridger" refuse "$BH$NL${BF//bridger_input/sqm}" brport
br ingress "bridger_output, which drops" refuse "$BH$NL${BF//bridger_input/bridger_output}" brport
br ingress "program of bridger at another priority" refuse "${BF/47872/1}" brport
br ingress "program of bridger with an action behind it" refuse "$BH$NL$BF${NL}	action order 1:  police 0x1 rate 1Mbit" brport
br ingress "header without a program" refuse "$BH" brport
for q in cake htb hfsc tbf ets prio; do
	reset_dev; mktc "qdisc $q 1: root
$CLSACT"; expect "$q next to an empty clsact" refuse "shaping"
done
reset_dev; printf '#!/bin/sh\n[ -e "%s/net/$4" ] || { echo "Cannot find device \\"$4\\"" >&2; exit 1; }\ncase "$4" in pon0) echo "qdisc noqueue 0: dev pon0 root refcnt 2";; *) echo "qdisc fq_codel 0: dev $4 root refcnt 2 limit 10240p flows 1024";; esac\nexit 0\n' "$D" > "$D/bin/tc"; chmod +x "$D/bin/tc"
: > "$D/net/bonding_masters"
expect "stock qdisc output (noqueue/fq_codel); a non-device entry in /sys/class/net is not queried" ok
reset_dev; printf '#!/bin/sh\nexit 0\n' > "$D/bin/tc"; chmod +x "$D/bin/tc"
out=$(env PATH="$D/bin:/usr/bin:/bin" GW040NS_ACCEL_PARAMS="$D/params" GW040NS_ACCEL_DBG="$D/dbg" GW040NS_ACCEL_OMCICTL="$D/bin/omcictl" GW040NS_ACCEL_BOB_DIAG="$D/diag" GW040NS_ACCEL_SYSNET="$D/net" GW040NS_ACCEL_PROCVLAN="$D/vlan" GW040NS_ACCEL_ETCDIR="$D/etc" GW040NS_ACCEL_TC="$D/bin/no-such-tc" $SH "$ACCEL" preflight 2>&1) && rc=0 || rc=$?
if [ "$rc" != 0 ] && echo "$out" | grep -q "tc not available"; then
	pass=$((pass + 1)); echo "  ok   preflight: tc missing (was skipped, fail-open)"
else
	fail=$((fail + 1)); echo "  FAIL preflight: tc missing (rc=$rc) -> $out"
fi

echo "== disable / boot (kernel-verified) =="
check() {	# name cmd want_rc pattern
	local out rc
	set +e; out=$(run $2); rc=$?; set -e
	if [ "$rc" = "$3" ] && { [ -z "$4" ] || echo "$out" | grep -q -- "$4"; } &&
	   [ "$(cat "$D/params/en7523_hw_offload")" = 0 ] && [ "$(cat "$D/fw_hw")" = 0 ]; then
		pass=$((pass + 1)); echo "  ok   $1"
	else
		fail=$((fail + 1)); echo "  FAIL $1 (rc=$rc) -> $out"
	fi
}
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"
check "disable verified (engine 0, bound 0)" disable 0 "verified"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; sed -i 's/^engine 0/engine 1/' "$D/dbg"
check "disable: engine still on -> FAIL-CLOSED, rc!=0" disable 1 "FAIL-CLOSED"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; sed -i 's/^bound 0/bound 3/' "$D/dbg"
check "disable: entries still bound -> FAIL-CLOSED" disable 1 "still bound"
reset_dev; echo 1 > "$D/fw_hw"; sed -i 's/^ready 1/ready 0/' "$D/dbg"
check "disable before PPE init (v1.2.0 state)" disable 0 ""
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; sed -i 's/^ready 1/ready 0/;s/^engine 0/engine 1/' "$D/dbg"
check "disable: engine on while PPE not ready is inconsistent -> FAIL-CLOSED" disable 1 "cannot be verified"
# as read on the modem: the engine runs from the boot on, HW NAT has never been on
boot_en() { sed -i 's/^engine 0/engine 1/' "$D/dbg"; echo "engine_at_boot 1" >> "$D/dbg"; }
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; boot_en; sed -i 's/^ready 1/ready 0/' "$D/dbg"
check "disable: engine on since the boot, PPE never set up" disable 0 "verified"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; boot_en
check "disable: engine back to running as at boot" disable 0 "verified"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; boot_en; sed -i 's/^running 0/running 1/' "$D/dbg"
check "disable: still running for HW NAT -> FAIL-CLOSED" disable 1 "still running"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; echo "engine_at_boot 1" >> "$D/dbg"
check "disable: engine ran at boot, is stopped now -> FAIL-CLOSED" disable 1 "FAIL-CLOSED"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; sed -i 's/^sw_path 1/sw_path 0/' "$D/dbg"
check "disable: registers not put back -> FAIL-CLOSED" disable 1 "software path not proven"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; sed -i 's/^fault 0/fault 1/;s/^fault_reason .*/fault_reason sram-port/' "$D/dbg"
check "disable: latched fault -> FAIL-CLOSED, names the reason" disable 1 "sram-port"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; rm "$D/dbg"
check "disable: PPE debugfs missing -> FAIL-CLOSED (was reported as success)" disable 1 "debugfs"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; sed -i '/^ready /d' "$D/dbg"
check "disable: 'ready' key missing -> FAIL-CLOSED" disable 1 "cannot be verified"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"; sed -i '/^bound 0/d' "$D/dbg"
check "disable: 'bound' key missing is not 0 -> FAIL-CLOSED" disable 1 "unknown"
reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"
check "apply boot forces off" "apply boot" 0 ""
reset_dev; echo 1 > "$D/fw_hw"; rm "$D/dbg"
check "apply boot: the firewall flag goes also when the kernel cannot be checked" "apply boot" 0 ""

echo "== enable: only a running engine counts =="
engine_on() { sed -i 's/^engine 0/engine 1/;s/^running 0/running 1/;s/^sw_path 1/sw_path 0/;s/^quiesced 1/quiesced 0/' "$D/dbg"; }
echeck() {	# name want_rc pattern [seconds]
	local out rc
	set +e; out=$(run enable ${4:-60}); rc=$?; set -e
	if [ "$rc" = "$2" ] && echo "$out" | grep -q -- "$3"; then
		pass=$((pass + 1)); echo "  ok   enable: $1"
	else
		fail=$((fail + 1)); echo "  FAIL enable: $1 (rc=$rc) -> $out"
	fi
}
is() { if [ "$2" = "$3" ]; then pass=$((pass + 1)); echo "  ok   $1"; else fail=$((fail + 1)); echo "  FAIL $1: '$2', not '$3'"; fi; }
fw_now() { cat "$D/fw_staged" 2>/dev/null || cat "$D/fw_hw"; }
off_now() { is "  switch and firewall are both off" "$(cat "$D/params/en7523_hw_offload") $(fw_now) $(cat "$D/fw_hw")" "0 0 0"; }
gone() { for _ in $(seq 60); do [ -e "$D/run/watch" ] || break; sleep 0.1; done; sleep 0.3; }
# two calls more than N: that comes after the watch file is gone, later on a busy computer
reloaded() { for _ in $(seq 100); do [ "$(($(wc -l < "$D/calls") - n))" -lt 2 ] || { echo reloaded; return; }; sleep 0.1; done; }
# the state read on hardware with v1.3.0-rc3
silicon() { printf '%s\n' 'ready 1' 'engine 0' 'running 0' 'sw_path 1' 'quiesced 1' 'fault 1' 'fault_reason sram-port' 'last_stale 512' 'last_unreadable 0' 'bound 512' 'bound_gpon_upstream 0' 'flush_verify_fail 1' 'wipe_retry 2' 'flushed_entries 0'; }
reset_dev; echeck "the write is accepted, the engine stays off" 1 "PPE not running"; off_now
reset_dev; engine_on; silicon > "$D/on"
printf '#!/bin/sh\n[ "$(cat %s/fw_staged 2>/dev/null)" != 1 ] || cat %s/on > %s/dbg\n' "$D" "$D" "$D" > "$D/bin/fwinit"
echeck "state read on hardware, after the first flow" 1 "sram-port"; off_now
reset_dev; engine_on; touch "$D/nft_fail"; echeck "no offload flowtable" 1 "did not accept"; off_now
reset_dev; engine_on; echeck "junk as trial time" 1 "must be" abc
reset_dev; engine_on; echeck "running engine" 0 "trial for 60 s"
is "  hw=1 is only staged: a reboot forgets it" "$(cat "$D/fw_hw") $(cat "$D/fw_staged" 2>/dev/null)" "0 1"
run keep >/dev/null || true; is "  keep ends the trial" "$(ls "$D/run" 2>/dev/null | tr '\n' ' ')" "alive ppe watch "
silicon > "$D/dbg"; gone; is "  the PPE faults while it runs: the watcher ends" "$(ls "$D/run")" alive; off_now
reset_dev; engine_on; run enable 10 >/dev/null || true; echo 1 > "$D/run/deadline" 2>/dev/null || true; gone
is "  nobody said keep: the watcher ends" "$(ls "$D/run")" alive; off_now

reset_dev; engine_on; run enable 10 >/dev/null || true; w=$(cat "$D/watcher"); kill -9 "$w"; sleep 0.5
is "  the watcher is killed: another one runs" "$([ "$(cat "$D/watcher")" != "$w" ] && kill -0 "$(cat "$D/watcher")" && echo yes)" yes
echo 1 > "$D/run/deadline"; gone; is "  and it still ends the trial" "$(ls "$D/run")" alive; off_now
reset_dev; engine_on; touch "$D/no_procd"; echeck "no watcher: refused, the switch is not touched" 1 "watcher does not run"
is "  switch" "$(cat "$D/params/en7523_hw_offload")" N

echo "== WED, NPU and LRO: off means out of the datapath =="
wifi_on() { echo "$1" > "$D/params/en7523_wed"; PATH="$D/bin:$PATH" insmod mt7915e "npu_enable=$2"; }
reset_dev; run arm 10 >/dev/null; wifi_on 1 0; echo on > "$D/lro_eth0"
is "  WED is attached, LRO on" "$(ls "$D/wed_attached" 2>/dev/null | wc -l) $(cat "$D/lro_eth0")" "1 on"
echo 1 > "$D/run/deadline"; gone
is "  time over: the driver was loaded again without WED" "$([ -e "$D/wed_attached" ] || echo out) $(cat "$D/params/en7523_wed") $(cat "$D/lro_eth0")" "out 0 off"
reset_dev; wifi_on 0 1; run disable >/dev/null
is "  NPU: loaded again without it" "$(cat "$D/sysmod/mt7915e/parameters/npu_enable")" N
reset_dev; wifi_on 0 0; : > "$D/calls"; run disable >/dev/null
is "  nothing was on: Wi-Fi is left alone" "$(cat "$D/calls")" ""
reset_dev; wifi_on 1 0; touch "$D/rmmod_fail"; set +e; out=$(run disable); rc=$?; set -e
is "  the driver cannot be unloaded: not reported as off" "$rc $(echo "$out" | grep -c FAIL-CLOSED)" "1 1"
rm "$D/rmmod_fail"; set +e; run disable >/dev/null; rc=$?; set -e
is "  and tried again, although en7523_wed reads 0 by now" "$rc $([ -e "$D/wed_attached" ] || echo out)" "0 out"
reset_dev; echo on > "$D/lro_eth1"; touch "$D/lro_stuck"; set +e; run disable >/dev/null; rc=$?; set -e
is "  LRO that stays on is a failure" "$rc" 1

echo "== set: every block has a switch of its own, and all go off together =="
KN="en7523_wifi_cpu en7523_tx_fc en7523_lan_pace napi_defer_hard_irqs napi_gro_flush_timeout"
# a watcher of the case before would answer for the new one
knobs_dev() { rm -f "$D/run/watch"; [ ! -e "$D/watcher" ] || kill "$(cat "$D/watcher")" 2>/dev/null || true; sleep 0.2; reset_dev; engine_on; for k in $KN; do echo 0 > "$D/params/$k"; done; }
knobs() { for k in en7523_gpon_dir $KN; do cat "$D/params/$k"; done | tr '\n' ' '; }
knobs_dev; for k in downstream wifi txfc pace coalesce lro; do run set $k on >/dev/null; done
is "  downstream and wifi wait for enable, the others are on" "$(knobs)$(cat "$D/lro_eth0")" "1 0 1 1 2 50000 on"
is "  the first one started the time limit" "$([ -e "$D/run/watch" ] && [ -s "$D/run/deadline" ] && echo yes)" yes
echeck "with both directions" 0 "both directions"
is "  and Wi-Fi" "$(knobs)" "3 1 1 1 2 50000 "
is "  status names them" "$(run status | grep -c '^switches on *: downstream wifi txfc pace coalesce lro$')" 1
cp "$D/dbg" "$D/dbg.keep"; sed -i '/^running\|^bound/d' "$D/dbg"; printf 'running 1\nbound 12\nbound_gpon_upstream 0\nbound_gpon_downstream 12\n' >> "$D/dbg"
is "  only downloads bound: status counts them" "$(run status | grep '^hardware NAT')" "hardware NAT     : 0 upstream flows bound, 12 downstream"
sed -i 's/^bound_gpon_downstream 12/bound_gpon_downstream 0/' "$D/dbg"; is "  and none is none" "$(run status | grep -c 'NO flow bound')" 1; cp "$D/dbg.keep" "$D/dbg"
run set wifi off >/dev/null; run set downstream off >/dev/null; is "  two off again while HW NAT runs" "$(knobs)" "1 0 1 1 2 50000 "
run set ipv6 on >/dev/null; is "  IPv6 on while it runs" "$(cat "$D/params/en7523_offload")" 15
run set ipv6 off >/dev/null; is "  and off" "$(cat "$D/params/en7523_offload")" 3
run set downstream on >/dev/null; is "  and one on" "$(knobs)" "3 0 1 1 2 50000 "
echo 1 > "$D/run/deadline"; gone; is "  time over: all at their defaults" "$(knobs)$(cat "$D/lro_eth0") $(ls "$D/run")" "1 0 0 0 0 0 off alive"; off_now
knobs_dev; run enable 60 >/dev/null; is "  enable alone is upstream only" "$(knobs)" "1 0 0 0 0 0 "
run disable >/dev/null || true
knobs_dev; rm "$D/params/en7523_tx_fc"; set +e; out=$(run set txfc on); rc=$?; set -e
is "  a kernel without it: refused, all off" "$rc $(ls "$D/run" 2>/dev/null | grep -v alive)" "1 "
knobs_dev; rm "$D/params/en7523_lan_pace"; mkdir "$D/params/en7523_lan_pace"; mkdir -p "$D/run"; set +e; out=$(run disable); rc=$?; set -e
is "  one that cannot be read back is not reported as off" "$rc $(echo "$out" | grep -c 'FAIL-CLOSED.*en7523_lan_pace')" "1 1"
knobs_dev; for x in "bogus on" "wifi" "wifi maybe"; do set +e; run set $x >/dev/null; rc=$?; set -e; is "  'set $x' is refused" "$rc $(ls "$D/run" 2>/dev/null)" "1 "; done
knobs_dev; touch "$D/no_procd"; set +e; run set pace on >/dev/null; rc=$?; set -e; is "  no watcher: refused, nothing written" "$rc $(knobs)" "1 1 0 0 0 0 0 "
export GW040NS_ACCEL_NPUFW=$T/fw GW040NS_ACCEL_NPUDBG=$T/npu GW040NS_ACCEL_NPULOG=$T/npu.log; mkdir -p "$T/fw"
knobs_dev; set +e; out=$(run set npu on); rc=$?; set -e; is "  npu without its firmware: the Wi-Fi is not touched" "$rc $(cat "$D/calls")" "1 "
echo x > "$T/fw/en7523_npu_rv32.bin"; echo x > "$T/fw/en7523_npu_data.bin"; printf 'running 1\ndead 0\n' > "$T/npu"
wifi_on 0 0; printf '#!/bin/sh\necho "[ 1.0] airoha-en7523-npu: core 0 started"; echo "[ 2.0] something else"\n' > "$D/bin/dmesg"; chmod +x "$D/bin/dmesg"
run set npu on >/dev/null; sleep 0.3; is "  the next switch does not wait for the one that keeps the log" "$(flock -n "$D/run.lock" echo free)" free
is "  what the kernel said about it is on flash" "$(grep -c 'core 0 started' "$T/npu.log") $(grep -c 'something else' "$T/npu.log")" "1 0"
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do grep -q 'status after' "$T/npu.log" && break; sleep 0.5; done
is "  and later the counters of the NPU" "$(grep -c 'status after' "$T/npu.log") $(grep -c '^running' "$T/npu.log")" "1 1"
is "  npu on" "$(cat "$D/sysmod/mt7915e/parameters/npu_enable")" Y
printf 'used 1\nrunning 1\ndead 0\n' > "$T/npu"; n=$(wc -l < "$D/calls"); set +e; out=$(run set wed on 2>&1); rc=$?; set -e
is "  wed after it: the NPU starts only once, the Wi-Fi is left alone" "$rc $(($(wc -l < "$D/calls") - n)) $(echo "$out" | grep -c 'restart the modem')" "1 0 1"
set +e; run set wdma on >/dev/null 2>&1; rc=$?; set -e; is "  wdma without wed: refused" "$rc $(cat "$D/params/en7523_wed")" "1 0"
out=$(run disable) || echo "  disable: $out"; printf 'used 0\nrunning 1\ndead 0\n' > "$T/npu"
run set wed on >/dev/null; is "  wed brings the NPU along, in one load" "$(tail -1 "$D/calls")" "insmod mt7915e npu_enable=1 wed_enable=1"
run set wdma on >/dev/null; is "  wdma: flows to the WED allowed" "$(cat "$D/params/en7523_wed")" 2
run set wdma off >/dev/null; is "  and off again, WED stays" "$(cat "$D/params/en7523_wed") $(ls "$D/run" | grep -c 'set.w')" "1 1"
run set wdma on >/dev/null; : > "$D/run/ppe"; n=$(wc -l < "$D/calls"); set +e; out=$(run set wed off 2>&1); rc=$?; set -e; rm "$D/run/ppe"
is "  the Wi-Fi driver is not loaded next to HW NAT" "$rc $(($(wc -l < "$D/calls") - n)) $(echo "$out" | grep -c 'HW NAT runs')" "1 0 1"
out=$(run disable) || echo "  disable: $out"; is "  both off, the driver loaded without them" "$(tail -1 "$D/calls") $(cat "$D/params/en7523_wed") $(ls "$D/run")" "insmod mt7915e npu_enable=0 0 alive"
# the tick is taken away: WED and NPU stay, but only when they work
idle() { knobs_dev; sed -i 's/^\(engine\|running\|bound\) .*/\1 0/; s/^sw_path .*/sw_path 1/' "$D/dbg"; wifi_on 0 0; printf 'used 0\nrunning 1\ndead 0\n' > "$T/npu"; run set wed on >/dev/null; run set wdma on >/dev/null; printf "$1" > "$T/npu"; n=$(wc -l < "$D/calls"); set +e; out=$(GW040NS_KEEP_WIFI=$2 run disable 2>&1); rc=$?; set -e; r="$rc $(($(wc -l < "$D/calls") - n)) $(cat "$D/params/en7523_wed") $(ls "$D/run" | sed -n '/^set\./p' | tr '\n' ' ')"; }
good='used 1\nrunning 1\ndead 0\nband0_rx_packets 5\nband1_rx_packets 7\n'
idle "$good" 1; is "  tick taken away: HW NAT off, the Wi-Fi is not touched" "$r" "0 0 1 set.npu set.wed "
run set wdma on >/dev/null; is "  and flows to the WED can be allowed again" "$(cat "$D/params/en7523_wed")" 2
run disable >/dev/null; is "  a plain disable still takes them out" "$(tail -1 "$D/calls") $(cat "$D/params/en7523_wed")" "insmod mt7915e npu_enable=0 0"
idle "$good" ""; is "  not asked to keep them: out" "$r" "0 2 0 "
idle "${good/dead 0/dead 1}" 1; is "  the NPU is dead: out" "$r" "0 2 0 "
idle "${good/band1_rx_packets 7/band1_rx_packets 0}" 1; is "  one band was never heard: out" "$r" "0 2 0 "
# PPE-only fault (e.g. fault: busy, sw_path 0) during watch must NOT unload healthy WED+NPU
knobs_dev; wifi_on 0 0; printf 'used 0\nrunning 1\ndead 0\n' > "$T/npu"
run set wed on >/dev/null; run set wdma on >/dev/null; run enable 60 >/dev/null; run keep >/dev/null
printf 'used 1\nrunning 1\ndead 0\nband0_rx_packets 12\nband1_rx_packets 19\nforce_to_cpu 1\n' > "$T/npu"
n=$(wc -l < "$D/calls")
printf 'ready 1\nengine 0\nrunning 0\nsw_path 0\nquiesced 1\nfault 1\nfault_reason busy\nlast_stale 0\nlast_unreadable 0\nbound 0\nbound_gpon_upstream 0\nflush_verify_fail 1\n' > "$D/dbg"
echo N > "$D/params/en7523_hw_offload"
gone
is "  PPE fault with healthy WED+NPU: HW NAT off, Wi-Fi NOT reloaded" "$(($(wc -l < "$D/calls") - n)) $(cat "$D/params/en7523_wed") $(cat "$D/fw_hw") $(ls "$D/run" | sed -n '/^set\./p' | tr '\n' ' ')" "0 1 0 set.npu set.wed "
# Negative control: PPE fault with force_to_cpu=0 MUST unload Wi-Fi so NPU does not blackhole into stopped PPE1
knobs_dev; wifi_on 0 0; printf 'used 0\nrunning 1\ndead 0\n' > "$T/npu"
run set wed on >/dev/null; run set wdma on >/dev/null; run enable 60 >/dev/null; run keep >/dev/null
printf 'used 1\nrunning 1\ndead 0\nband0_rx_packets 12\nband1_rx_packets 19\nforce_to_cpu 0\n' > "$T/npu"
n=$(wc -l < "$D/calls")
printf 'ready 1\nengine 0\nrunning 0\nsw_path 0\nquiesced 1\nfault 1\nfault_reason busy\nlast_stale 0\nlast_unreadable 0\nbound 0\nbound_gpon_upstream 0\nflush_verify_fail 1\n' > "$D/dbg"
echo N > "$D/params/en7523_hw_offload"
gone
is "  PPE fault with force_to_cpu=0: Wi-Fi IS reloaded (fail-closed)" "$(reloaded) $(cat "$D/params/en7523_wed")" "reloaded 0"
# Negative control: PPE fault when NPU is dead MUST unload Wi-Fi
knobs_dev; wifi_on 0 0; printf 'used 0\nrunning 1\ndead 0\n' > "$T/npu"
run set wed on >/dev/null; run set wdma on >/dev/null; run enable 60 >/dev/null; run keep >/dev/null
printf 'used 1\nrunning 1\ndead 1\nband0_rx_packets 12\nband1_rx_packets 19\nforce_to_cpu 1\n' > "$T/npu"
n=$(wc -l < "$D/calls")
printf 'ready 1\nengine 0\nrunning 0\nsw_path 0\nquiesced 1\nfault 1\nfault_reason busy\nlast_stale 0\nlast_unreadable 0\nbound 0\nbound_gpon_upstream 0\nflush_verify_fail 1\n' > "$D/dbg"
echo N > "$D/params/en7523_hw_offload"
gone
is "  PPE fault with dead NPU: Wi-Fi IS reloaded" "$(reloaded) $(cat "$D/params/en7523_wed")" "reloaded 0"
knobs_dev; wifi_on 0 0; printf 'running 1\ndead 1\n' > "$T/npu"; set +e; run set npu on >/dev/null; rc=$?; set -e
is "  an NPU that dies: back to software at once" "$rc $(cat "$D/sysmod/mt7915e/parameters/npu_enable")" "1 N"

echo "== gw040ns-wifi-check =="
WC=overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-wifi-check
air() { mkdir -p "$D/air/ap0/statistics" "$D/air/lan1/statistics"; : > "$D/air/ap0/phy80211"; echo 0 > "$D/air/ap0/statistics/tx_dropped"; echo 'cpu 0 0 0 0 0 0 0 0' > "$D/stat"; echo 0 > "$D/air/ap0/statistics/tx_packets"; echo 0 > "$D/air/ap0/statistics/tx_bytes"
	printf '#!/bin/sh\necho "$*" >> %s/acalls\ncase "$1" in enable) [ ! -e %s/refuse ] ;; esac\n' "$D" "$D" > "$D/bin/accel"
	# every "5 s": 100 MB and 1000 packets, and as many of them through the PPE as asked for
	cat > "$D/bin/sleep" <<-EOF
	#!/bin/sh
	S="$D/air/ap0/statistics"; [ "\$1" = 5 ] || exit 0
	echo \$((\$(cat \$S/tx_bytes) + $1)) > \$S/tx_bytes; echo \$((\$(cat \$S/tx_packets) + 1000)) > \$S/tx_packets
	x=\$(awk '\$1 == "wifi_cpu_xmit" {print \$2}' "$D/dbg"); sed -i "/^wifi_cpu_xmit/d" "$D/dbg"; echo "wifi_cpu_xmit \$((\${x:-0} + $2))" >> "$D/dbg"
	EOF
	# the kernel log of the modem, not of the computer the test runs on
	printf '#!/bin/sh\necho "[ 1.0] airoha_eth: fine"\ncat %s/klog 2>/dev/null\nexit 0\n' "$D" > "$D/bin/dmesg"; rm -f "$D/klog"
	chmod +x "$D/bin/"*; }
wc_run() { set +e; out=$(env PATH="$D/bin:$PATH" GW040NS_WIFICHECK_OUT="$D/out.txt" GW040NS_WIFICHECK_ACCEL="$D/bin/accel" GW040NS_WIFICHECK_NET="$D/air" GW040NS_WIFICHECK_STAT="$D/stat" GW040NS_ACCEL_DBG="$D/dbg" ${WSH:-sh} $WC 10 2>&1); rc=$?; set -e; }
last() { echo "$rc $(echo "$out" | grep -o 'RESULT: [A-Z ]*[A-Z]' | tail -1) $(tail -1 "$D/acalls")"; }
knobs_dev; air 100000000 1000; wc_run; is "  all through the PPE" "$(last)" "0 RESULT: PASS disable"
is "  order" "$(tr '\n' ',' < "$D/acalls")" "set downstream on,set wifi on,enable 100,disable,"
is "  100 MB in 5 s" "$(echo "$out" | grep -c '^software: mean 15[0-9] Mbit/s')" 1
knobs_dev; air 100000000 100; wc_run; is "  a tenth of the packets" "$(last)" "1 RESULT: NOT PROVEN disable"
is "  and what the driver counted" "$(echo "$out" | grep -c '^RESULT: NOT PROVEN.*The driver counted: ')" 1
knobs_dev; air 1000 0; wc_run; is "  nobody downloads" "$(last)" "1 RESULT: NOTHING PROVEN disable"
knobs_dev; air 100000000 1000; touch "$D/refuse"; wc_run; is "  HW NAT refused" "$(last)" "1 RESULT: HW NAT disable"
knobs_dev; air 100000000 1000; sed -i 's/^fault 0/fault 1/' "$D/dbg"; wc_run; is "  PPE fault" "$(last)" "1 RESULT: FAIL disable"
knobs_dev; air 100000000 1000; echo "[ 2.0] WARNING: CPU: 0 PID: 1 at net" > "$D/klog"; wc_run; is "  a warning in the kernel log" "$(last)" "1 RESULT: FAIL disable"

# a kernel that rejects the write (fault latched, -EIO) must not look like success
reset_dev; echo 1 > "$D/fw_hw"; mkdir "$D/params/ro"; rm "$D/params/en7523_hw_offload"
mkdir "$D/params/en7523_hw_offload"	# writing to a directory fails like -EIO
set +e; out=$(run disable); rc=$?; set -e
if [ "$rc" != 0 ] && echo "$out" | grep -q "FAIL-CLOSED" && [ "$(cat "$D/fw_hw")" = 0 ]; then
	pass=$((pass + 1)); echo "  ok   disable: kernel write error -> FAIL-CLOSED, firewall hw offload still reset"
else
	fail=$((fail + 1)); echo "  FAIL disable on kernel write error (rc=$rc) -> $out"
fi

# enable must stop at a failing preflight without touching the kernel switch
reset_dev; setkey state 3
set +e; out=$(run enable); rc=$?; set -e
if [ "$rc" != 0 ] && [ "$(cat "$D/params/en7523_hw_offload")" = N ] && [ "$(cat "$D/fw_hw")" = 0 ]; then
	pass=$((pass + 1)); echo "  ok   enable refused before touching kernel/firewall"
else
	fail=$((fail + 1)); echo "  FAIL enable with bad preflight (rc=$rc) -> $out"
fi

echo "== validate: counters and exit codes =="
vcheck() {	# name dbgsed want_rc pattern
	local out rc
	reset_dev; echo Y > "$D/params/en7523_hw_offload"; echo 1 > "$D/fw_hw"
	cat > "$D/dbg" <<-'EOF'
	ready 1
	engine 1
	running 1
	sw_path 0
	quiesced 0
	fault 0
	fault_reason none
	last_stale 0
	last_unreadable 0
	bound 2
	bound_gpon_upstream 2
	gpon_revalidate_drop 0
	flush_verify_fail 0
	retired_writeback 0
	retired_dirty_entries 0
	orphan_bind 0
	EOF
	[ -z "$2" ] || sed -i "$2" "$D/dbg"
	printf '#!/bin/sh\necho "flowtable ft { flags offload; }"\n' > "$D/bin/nft"; chmod +x "$D/bin/nft"
	set +e; out=$(run validate); rc=$?; set -e
	# stale entries must never be listed as flows
	[ "$3" = 0 ] || ! echo "$out" | grep -q "PASS.*Bound HW flows: 512" || rc=0
	if { [ "$3" = 0 ] && ! echo "$out" | grep -q '^\[FAIL\]'; } ||
	   { [ "$3" != 0 ] && [ "$rc" != 0 ] && echo "$out" | grep -q -- "$4"; }; then
		pass=$((pass + 1)); echo "  ok   validate: $1"
	else
		fail=$((fail + 1)); echo "  FAIL validate: $1 (rc=$rc) -> $(echo "$out" | grep -E 'FAIL|RESULT')"
	fi
}
vcheck "complete counters, no FAIL line" "" 0 ""
vcheck "flush_verify_fail missing is a FAIL" '/^flush_verify_fail/d' 1 "flush_verify_fail counter missing"
vcheck "flush_verify_fail > 0 is a FAIL" 's/^flush_verify_fail 0/flush_verify_fail 2/' 1 "flush_verify_fail=2"
vcheck "late write-back into the retired table is a FAIL" 's/^\(.*\)retired_dirty_entries 0/\1retired_dirty_entries 4/' 1 "late PPE write-back seen"
vcheck "retired_writeback > 0 is a FAIL" 's/^\(.*\)retired_writeback 0/\1retired_writeback 1/' 1 "late PPE write-back seen"
vcheck "orphan_bind > 0 is a FAIL" 's/^\(.*\)orphan_bind 0/\1orphan_bind 1/' 1 "stale PPE entries found"
vcheck "orphan_bind missing is a FAIL" '/orphan_bind/d' 1 "orphan_bind counter missing"
vcheck "retired table counters missing is a FAIL" '/retired_/d' 1 "retired table counters missing"
vcheck "gpon_revalidate_drop missing is a FAIL" '/^gpon_revalidate_drop/d' 1 "gpon_revalidate_drop counter missing"
vcheck "bound missing is a FAIL" '/^bound /d' 1 "bound"
vcheck "state read on hardware: 512 entries are not HW flows" 's/^engine 1/engine 0/;s/^running 1/running 0/;s/^quiesced 0/quiesced 1/;s/^fault 0/fault 1/;s/^last_stale 0/last_stale 512/;s/^bound 2/bound 512/;s/^bound_gpon_upstream 2/bound_gpon_upstream 0/;s/^flush_verify_fail 0/flush_verify_fail 1/' 1 "512 bound entries are not valid HW flows"
vcheck "bound entries with the engine off" 's/^engine 1/engine 0/;s/^running 1/running 0/;s/^bound 2/bound 512/' 1 "HW offload is on but PPE not running"
vcheck "bound entries, none towards GPON" 's/^bound_gpon_upstream 2/bound_gpon_upstream 0/' 1 "none towards GPON"
vcheck "entries left by the last wipe" 's/^last_stale 0/last_stale 3/' 1 "not valid HW flows"
vcheck "bound_gpon_upstream missing" '/^bound_gpon_upstream/d' 1 "bound_gpon_upstream"
reset_dev; echo 1 > "$D/fw_hw"; set +e; out=$(run validate); set -e
is "validate: firewall hw=1 with the switch off is a FAIL" "$(echo "$out" | grep -c 'FAIL.*flow_offloading_hw=1 but the kernel switch is off')" 1

echo "== wifi_up: off by default, needs NPU, cleared on disable =="
knobs_dev; echo 0 > "$D/params/en7523_wifi_up"
set +e; out=$(run set wifi_up on); rc=$?; set -e
is "wifi_up refused without NPU" "$rc $(echo "$out" | grep -c 'set npu on')" "1 1"
mkdir -p "$D/run"; : > "$D/run/set.npu"
run set wifi_up on >/dev/null
is "wifi_up staged before enable" "$([ -e "$D/run/set.wifi_up" ] && echo yes) $(cat "$D/params/en7523_wifi_up")" "yes 0"
run enable 60 >/dev/null
is "wifi_up written to kernel after enable" "$(cat "$D/params/en7523_wifi_up")" 1
sed -i 's/^\(engine\|running\|bound\) .*/\1 0/; s/^sw_path .*/sw_path 1/' "$D/dbg"
run disable >/dev/null
is "wifi_up zeroed on disable" "$(cat "$D/params/en7523_wifi_up") $([ -e "$D/run/set.wifi_up" ] && echo yes || echo no)" "0 no"

echo "== no pipeline may decide an if/&& exit status =="
# ash has no pipefail: 'if cmd | sed ...' reports sed's status
if grep -nE '^[[:space:]]*(if|while|until) [^;]*[|][[:space:]]*(sed|tee|cat)\b' \
	scripts/gw040ns-validate-*.sh overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-* \
	overlay/target/linux/airoha/en7523/base-files/etc/init.d/gw040ns-* 2>/dev/null; then
	fail=$((fail + 1)); echo "  FAIL pipeline masks an exit status (above)"
else
	pass=$((pass + 1)); echo "  ok   no 'if cmd | sed' pipelines in validate/accel scripts"
fi

echo "RESULT: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
