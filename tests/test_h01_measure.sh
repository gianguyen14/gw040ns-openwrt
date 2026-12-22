#!/bin/bash
# Fake-device checks for tests/hw/h01-measure.sh. No hardware is touched.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fails=0; ok() { echo "ok   $*"; }; ko() { echo "FAIL $*"; fails=$((fails+1)); }

mk() {	# stale(0|1) fault engine
	d=$T/d; rm -rf "$d"; mkdir -p "$d/params"
	echo 1 >"$d/params/en7523_hw_offload"; echo 0 >"$d/params/en7523_drain"; echo 0 >"$d/params/en7523_age_off"
	cat >"$d/dbg" <<EOT
fault ${2:-0}
engine ${3:-1}
bound 1
quiesced 0
flush_runs 7
late_writeback 0
retired_writeback 0
retired_dirty_entries 0
EOT
	echo 0 >"$d/cnt"; echo "$1" >"$d/stale"
	cat >"$d/nft" <<'EOT'
#!/bin/sh
D=$(dirname "$0")
case "$*" in
  insert*) echo 1 >"$D/rule" ;;
  "-a list"*) [ -e "$D/rule" ] && echo '  counter packets 0 bytes 0 drop comment "h01" # handle 42' ;;
  list*) if [ -e "$D/rule" ]; then
           c=$(cat "$D/cnt"); [ "$(cat "$D/stale")" = 0 ] && c=$((c + 3000)); echo "$c" >"$D/cnt"
           echo "  counter packets $c bytes 0 drop comment \"h01\""; fi ;;
  delete*) rm -f "$D/rule"; echo "$*" >>"$D/deleted" ;;
esac
EOT
	printf '#!/bin/sh\nexit 0\n' >"$d/ct"; printf '#!/bin/sh\necho "$1" >>%s/accel.calls\n' "$d" >"$d/accel"
	chmod +x "$d/nft" "$d/ct" "$d/accel"
}
run() {
	GW040NS_H01_TEST_VLAN=${VLAN-1} H01_DBG=$T/d/dbg H01_PARAMS=$T/d/params H01_NFT=$T/d/nft H01_CONNTRACK=$T/d/ct \
	H01_ACCEL=$T/d/accel H01_SLEEP=true H01_WINDOW=3 sh tests/hw/h01-measure.sh "$@" >"$T/out" 2>&1
}

mk 0; run --match 'udp dport 5001' --rate 1000 --drain 1 --age-off 1 --cycles 2 \
	&& grep -q "age_off=1" "$T/out" && [ "$(cat $T/d/params/en7523_age_off)" = 0 ] \
	&& ok "age-off arm: parameter set for the run and restored" || { cat "$T/out"; ko "age-off arm"; }
mk 0; run --match 'udp dport 5001' --rate 1000 --drain 1 --cycles 2 \
	&& grep -q "RESULT PASS" "$T/out" && [ "$(cat $T/d/params/en7523_drain)" = 0 ] && [ ! -e "$T/d/rule" ] \
	&& ok "healthy: PASS, drain param and nft rule restored" || { cat "$T/out"; ko "healthy"; }
mk 1; run --match 'udp dport 5001' --rate 1000 --cycles 1
grep -q "FAIL(stale" "$T/out" && grep -q "RESULT FAIL" "$T/out" && ok "stale forwarding (no cpu-path drops) is a FAIL" || { cat "$T/out"; ko "stale"; }
mk 0 1; run --match 'udp dport 5001' --rate 1000; [ $? = 2 ] && ok "latched fault: refuse" || ko "fault refuse"
mk 0; VLAN=0 run --match 'udp dport 5001' --rate 1000; [ $? = 2 ] && ok "no lab confirmation: refuse" || ko "lab flag"
mk 0; run --match 'udp dport 5001; flush ruleset' --rate 1000; [ $? = 2 ] && ok "injection in --match refused" || ko "match injection"
mk 0; run --match 'udp dport 5001' --rate 1000 --trigger disable --cycles 1
[ "$(tr '\n' ' ' <$T/d/accel.calls)" = "disable enable " ] && ok "disable trigger: disable then enable" || { cat "$T/out"; ko "disable trigger"; }
arms() {
	GW040NS_H01_TEST_VLAN=${VLAN-1} H01_DBG=$T/d/dbg H01_PARAMS=$T/d/params H01_NFT=$T/d/nft H01_CONNTRACK=$T/d/ct \
	H01_ACCEL=$T/d/accel H01_SLEEP=true H01_WINDOW=3 H01_LOG=$T/arms.log sh tests/hw/h01-arms.sh "$@" >"$T/out" 2>&1
}
mk 0; arms 'udp dport 5001' 1000 1 && [ "$(grep -c PASS "$T/out")" = 4 ] && [ "$(cat $T/d/params/en7523_drain)$(cat $T/d/params/en7523_age_off)" = 00 ] \
	&& ok "arms: four arms, parameters restored" || { cat "$T/out"; ko "arms"; }
mk 1; arms 'udp dport 5001' 1000 1; [ $? = 1 ] && grep -q "A0 *FAIL" "$T/out" && ok "arms: stale forwarding is a FAIL" || { cat "$T/out"; ko "arms stale"; }
mk 0; sed -i 's/^retired_dirty_entries 0/retired_dirty_entries 1/' "$T/d/dbg"; arms 'udp dport 5001' 1000 1; [ $? = 1 ] && ok "arms: late write-back is a FAIL" || ko "arms retired"
mk 0; VLAN=0 arms 'udp dport 5001' 1000 1; [ $? = 2 ] && ok "arms: no lab confirmation, refused" || ko "arms lab flag"
[ "$fails" = 0 ] && echo "PASS test_h01_measure" || echo "FAIL test_h01_measure ($fails)"
exit "$fails"
