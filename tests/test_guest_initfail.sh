#!/bin/bash
# Fake-guest checks for tests/twin/guest_ppe_initfail_check.sh.
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fails=0; ok() { echo "ok   $*"; }; ko() { echo "FAIL $*"; fails=$((fails+1)); }
mk() {	# eth(0|1) dmesg fault engine ready init_err
	rm -rf "$T/g"; mkdir -p "$T/g/net" "$T/g/params"
	[ "$1" = 1 ] && mkdir "$T/g/net/eth0"
	printf '%s\n' "$2" >"$T/g/log"; printf '#!/bin/sh\ncat %s/g/log\n' "$T" >"$T/g/dmesg"
	printf 'fault %s\nengine %s\nready %s\ninit_err %s\nbound 0\n' "$3" "$4" "$5" "$6" >"$T/g/dbg"
	mkdir "$T/g/params/en7523_hw_offload"   # a write to a directory fails, as a refused param does
	printf '#!/bin/sh\necho "fault latched" >&2\nexit 1\n' >"$T/g/accel"; chmod +x "$T/g/dmesg" "$T/g/accel"
}
run() { GI_SYSNET=$T/g/net GI_DBG=$T/g/dbg GI_PARAMS=$T/g/params GI_DMESG=$T/g/dmesg GI_ACCEL=$T/g/accel \
	sh tests/twin/guest_ppe_initfail_check.sh "$@" >"$T/out" 2>&1; }

mk 1 "airoha_eth: PPE Initialization completed successfully" 0 0 0 0
run --expect works && ok "works: Ethernet up, no init error" || { cat "$T/out"; ko works; }
mk 1 "airoha_eth: EN7523 PPE unavailable (SRAM flush err -110): engine proven stopped" 1 0 0 -110
run --expect sram_timeout && ok "sram_timeout: probe survives, PPE locked, HW NAT refused" || { cat "$T/out"; ko sram_timeout; }
mk 0 "airoha_eth: probe with driver airoha_eth failed with error -110" 1 0 0 -110
run --expect sram_timeout; grep -q "FAIL airoha_eth probe failed" "$T/out" && ok "regression caught: probe failed for a PPE fault" || { cat "$T/out"; ko "probe fail not caught"; }
mk 1 "EN7523 PPE unavailable" 0 0 0 -110
run --expect sram_timeout; grep -q "FAIL fault must be 1" "$T/out" && ok "unlatched fault caught" || ko "fault check"
mk 0 "probe with driver airoha_eth failed
EN7523 PPE: SRAM flush failed (err -110) and the engine could not be proven stopped; probe fails, FOE table leaked" 0 0 0 0
run --expect isolation_unproven && ok "isolation_unproven: probe must fail, table leaked" || { cat "$T/out"; ko isolation_unproven; }
mk 1 "PPE Initialization completed successfully" 0 0 0 0
run --expect isolation_unproven; [ $? = 1 ] && ok "probe that continued without proof is caught" || ko "unproven continue"
[ "$fails" = 0 ] && echo "PASS test_guest_initfail" || echo "FAIL test_guest_initfail ($fails)"
exit "$fails"
