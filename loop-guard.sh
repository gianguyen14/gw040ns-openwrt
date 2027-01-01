#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# A cable loop between LAN ports: take one port down, in software. STP and the storm meter
# of the switch do not stop a loop on this modem yet.
#   sh loop-guard.sh install | remove
# A port that receives more than MAX broadcast and multicast frames a second, two looks in
# a row, goes down for HOLD seconds, then it is tried again. One port at a time: with two
# ports in a loop, one down is enough and the other goes on working.
R=${ROOT:-} MAX=${MAX:-5000} HOLD=${HOLD:-120} ME=$R/etc/loop-guard.sh I=$R/etc/init.d/loop-guard
say() { logger -t loop-guard "$*"; echo "$*"; }
# The switch has no broadcast counter that the image can read, so nft counts what reaches
# the CPU: a flood does, it goes to all ports of the bridge.
T=loop_guard
hook() {
	nft delete table netdev $T 2>/dev/null
	{ echo "table netdev $T {"
	for p in lan1 lan2 lan3 lan4; do
		echo "chain $p { type filter hook ingress device $p priority -500; ether daddr & 01:00:00:00:00:00 == 01:00:00:00:00:00 counter; }"
	done; echo "}"; } | nft -f -
}
# "port frames" for all ports
grp() { nft list table netdev $T 2>/dev/null | awk '$1 == "chain" {c = $2} {for (i = 1; i < NF; i++) if ($i == "packets") print c, $(i + 1)}'; }
now() { read -r u _ < /proc/uptime; u=${u%%.*}; }

run() {
	down= until=0
	trap '[ -z "$down" ] || ip link set "$down" up; nft delete table netdev $T; exit 0' TERM INT
	hook || { say "nft refuses the counters"; return 1; }
	for p in lan4 lan3 lan2 lan1; do eval "c_$p=0 h_$p=0"; done
	now; t=$u
	while :; do
		sleep 1
		now; dt=$((u - t)); [ $dt -gt 0 ] || dt=1; t=$u
		if [ -n "$down" ] && [ "$u" -ge "$until" ]; then
			say "$down is tried again"; ip link set "$down" up; down=
		fi
		g=$(grp)
		if [ -z "$g" ]; then
			hook; for p in lan4 lan3 lan2 lan1; do eval "c_$p=0"; done; continue
		fi
		for p in lan4 lan3 lan2 lan1; do
			n=0; set -- $g
			while [ $# -ge 2 ]; do [ "$1" != $p ] || n=$2; shift 2; done; eval "o=\$c_$p h=\$h_$p"; rate=$(((n - o) / dt))
			if [ $rate -gt $MAX ]; then h=$((h + 1)); else h=0; fi
			eval "c_$p=$n h_$p=$h"
			if [ $h -ge 2 ] && [ -z "$down" ]; then
				say "storm on $p, $rate group frames/s: down for $HOLD s. Is there a loop in the cables?"
				ip link set $p down; down=$p until=$((u + HOLD))
				h_lan1=0 h_lan2=0 h_lan3=0 h_lan4=0
			fi
		done
		[ -z "$ROUNDS" ] || { ROUNDS=$((ROUNDS - 1)); [ $ROUNDS -gt 0 ] || return 0; }
	done
}

case "$1" in
run) run ;;
install)
	[ "$0" -ef "$ME" ] || cp "$0" "$ME" || exit 1
	cat > "$I" <<'X'
#!/bin/sh /etc/rc.common
START=98
USE_PROCD=1
start_service() {
	procd_open_instance
	procd_set_param command /bin/sh /etc/loop-guard.sh run
	procd_set_param respawn
	procd_close_instance
}
X
	chmod +x "$I" && "$I" enable && "$I" restart && sync || exit 1
	for f in /etc/loop-guard.sh /etc/init.d/loop-guard /etc/rc.d/S98loop-guard; do
		grep -qxF "$f" "$R/etc/sysupgrade.conf" 2>/dev/null || echo "$f" >> "$R/etc/sysupgrade.conf"
	done
	echo "INSTALLED and running" ;;
remove) "$I" stop; "$I" disable; rm -f "$I" "$ME"; sed -i '/loop-guard/d' "$R/etc/sysupgrade.conf"; echo "REMOVED" ;;
*) sed -n '3,9p' "$0"; exit 1 ;;
esac
