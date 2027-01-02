#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# 99_gw040ns_defaults also runs at the first boot after a sysupgrade. It must give a
# new system its defaults and leave alone what was taken over from the old one.
set -euo pipefail
# "! command" does not stop a script with set -e
no() { if "$@"; then echo "[FAIL] ${BASH_SOURCE[0]}:${BASH_LINENO[0]}: $*" >&2; exit 1; fi; }
cd "$(dirname "$0")/.."
F=overlay/target/linux/airoha/en7523/base-files/etc/uci-defaults/99_gw040ns_defaults
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir "$T/bin" "$T/lib"
cat >"$T/bin/uci" <<'E2'
#!/bin/bash
# key=value lines in $DB; enough of uci for the script
[ "$1" = -q ] && shift
set_() { local k=${1%%=*} v=${1#*=}; v=${v#\'}; v=${v%\'}
	{ grep -vF "$k=" "$DB" || true; } >"$DB.n"; echo "$k=$v" >>"$DB.n"; mv "$DB.n" "$DB"; }
case $1 in
get) while IFS= read -r l; do [ "${l%%=*}" = "$2" ] && { echo "${l#*=}"; exit 0; }; done <"$DB"; exit 1;;
set) set_ "$2";;
batch) while read -r c a; do [ "$c" = set ] && set_ "$a"; done; true;;
commit) ;;
*) echo "uci $*?" >&2; exit 2;;
esac
E2
chmod +x "$T/bin/uci"
echo 'board_name() { echo vnpt,gw040-ns; }; macaddr_add() { echo "$1+$2"; }' >"$T/lib/functions.sh"
echo "console=ttyS0 ethaddr=02:00:00:00:00:10 x=1" >"$T/cmdline"
sed "s#^\. /lib/functions/system.sh##; s#^\. /lib/#. $T/lib/#; s#/proc/cmdline#$T/cmdline#; s#/sysupgrade.tgz#$T/s.tgz#; s#/tmp/sysupgrade.tar#$T/s.tar#; s#/etc/init.d/gw040ns-gpon#true#" "$F" >"$T/run"

run() { DB=$T/db PATH="$T/bin:$PATH" sh "$T/run"; }
has() { grep -qxF -- "$1" "$T/db" || { echo "[FAIL] $what: no $1"; sort "$T/db"; exit 1; }; }
base() { cat >"$T/db" <<'E2'
system.@system[0]=system
system.@system[0].hostname=OpenWrt
omci.main=agent
omci.main.olt_profile=auto
firewall.@defaults[0]=defaults
network.globals=globals
wireless.default_radio0=wifi-iface
E2
}
user() { cat >"$T/db" <<'E2'
system.@system[0]=system
system.@system[0].hostname=mine
system.@system[0].timezone=CET-1
omci.main=agent
omci.main.olt_profile=huawei
omci.main.olt_profile_force=zte
firewall.@defaults[0]=defaults
firewall.@defaults[0].flow_offloading=0
firewall.@defaults[0].flow_offloading_hw=1
network.globals=globals
network.globals.packet_steering=0
network.gpon_wan_dev=device
network.gpon_wan_dev.name=eth1
network.gpon_wan_dev.macaddr=02:aa:aa:aa:aa:aa
wireless.default_radio0=wifi-iface
wireless.default_radio0.macaddr=02:bb:bb:bb:bb:bb
E2
}
archive() { rm -rf "$T/a" "$T/s.tgz" "$T/s.tar"; mkdir -p "$T/a/etc/config"
	for c in $1; do : >"$T/a/etc/config/$c"; done
	if [ "$2" = tar ]; then tar -C "$T/a" -cf "$T/s.tar" ./etc; else tar -C "$T/a" -czf "$T/s.tgz" etc; fi; }

what="new system"; base; run
for l in system.@system[0].{hostname=GW040-NS,timezone=ICT-7} omci.main.olt_profile{=generic,_force=unspecified} \
	firewall.@defaults[0].flow_offloading{=1,_hw=0} network.globals.packet_steering=1 \
	firewall.web_not_from_wan{=rule,.src=wan,.target=REJECT} \
	network.gpon_wan_dev{=device,.name=eth1,.macaddr=02:00:00:00:00:10} network.lan_conduit_dev{=device,.name=eth0,.macaddr=02:00:00:00:00:10} wireless.default_radio0.macaddr=02:00:00:00:00:10+1; do has "$l"; done
no grep -q default_radio1 "$T/db"

for kind in tgz tar; do
	what="after sysupgrade ($kind)"; user
	# eth0 needs the MAC of the board for HW NAT: given to a system from before that, kept if the user has one
	C="network.lan_conduit_dev=device network.lan_conduit_dev.name=eth0 network.lan_conduit_dev.macaddr="
	[ $kind = tgz ] || printf '%s\n' ${C}02:cc:cc:cc:cc:cc >>"$T/db"
	cp "$T/db" "$T/want"; [ $kind = tar ] || printf '%s\n' ${C}02:00:00:00:00:10 >>"$T/want"
	archive "system omci firewall network wireless" $kind; run
	sed -i 's/flow_offloading_hw=1/flow_offloading_hw=0/' "$T/want"	# must be asked for again
	diff <(sort "$T/want") <(sort "$T/db") || { echo "[FAIL] $what: settings changed"; exit 1; }
done

# v1.2.0 often had no /etc/config/system to take over
what="archive without system"; user; sed -i 's/hostname=mine/hostname=OpenWrt/' "$T/db"; archive "omci firewall network" tgz; run
has system.@system[0].hostname=GW040-NS; has omci.main.olt_profile=huawei
echo "[PASS] First-boot defaults: set on a new system, user settings kept after sysupgrade"
