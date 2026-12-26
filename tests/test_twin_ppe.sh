#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# EN7523 PPE digital-twin deliverables: reference model vectors are up to
# date and safe per profile, the hardware-profile model check passes, and
# the dual-target runner (tests/twin/run_ppe_vectors.sh) judges a fake
# device correctly - including never turning hardware offload on.
set -u
cd "$(dirname "$0")/.."
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fails=0
ok() { echo "ok   $*"; }
ko() { echo "FAIL $*"; fails=$((fails + 1)); }
SH=sh
command -v busybox >/dev/null 2>&1 && SH="busybox sh"

python3 tests/twin/ppe_ref_model.py --check tests/twin/ppe_vectors.json >"$T/m" 2>&1 \
	&& ok "reference model: vectors current, gate safe per profile" \
	|| { cat "$T/m"; ko "reference model"; }
python3 scripts/gen-twin-stats.py --check >"$T/g" 2>&1 \
	&& ok "twin-handoff counts and SHA-256 are current" \
	|| { cat "$T/g"; ko "twin-handoff stats stale"; }
python3 -c 'import json,sys; json.load(open("tests/twin/en7523-ppe-twin.json"))' \
	&& ok "twin JSON parses" || ko "twin JSON"
python3 - <<'EOF' && ok "profile names agree (twin JSON, reference model)" || ko "profile names differ"
import json, sys
sys.path.insert(0, "tests/twin")
import ppe_ref_model as m
j = json.load(open("tests/twin/en7523-ppe-twin.json"))
sys.exit(0 if sorted(j["hardware_profiles"]["profiles"]) == sorted(m.PROFILES) else 1)
EOF

mkdev() {	# offload ready engine quiesced fault bound selftest_fail dmesg tbcfg
	d=$T/dev; rm -rf "$d"; mkdir -p "$d/params"
	echo "$1" >"$d/params/en7523_hw_offload"
	cat >"$d/dbg" <<EOF
ready $2
engine $3
quiesced $4
fault $5
bound $6
late_writeback 0
wipe_retry 0
sram_selftest_fail $7
engine_busy_timeout 0
flush_verify_fail 0
flush_runs 2
gdm_redirected ${GR:-0} gdm1_fwd 0x00004444 gdm2_fwd 0x00004444
EOF
	printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$8" >"$d/dmesg"
	printf '#!/bin/sh\ncase "$1" in 0x1fb50e1c) echo %s;; *) echo 0x00000000;; esac\n' "$9" >"$d/devmem"
	printf '#!/bin/sh\necho "$1" >>%s/accel.calls\n' "$d" >"$d/accel"
	chmod +x "$d/dmesg" "$d/devmem" "$d/accel"
}
run() {
	PPE_DBG=$T/dev/dbg PPE_PARAMS=$T/dev/params PPE_DMESG=$T/dev/dmesg \
	PPE_DEVMEM=$T/dev/devmem PPE_ACCEL=$T/dev/accel \
		$SH tests/twin/run_ppe_vectors.sh --target device "$@" >"$T/out" 2>&1
}
GOOD_LOG="airoha_eth: Flushing 512 SRAM entries"

mkdev 0 1 0 1 0 0 0 "$GOOD_LOG" 0xe0000430
run && grep -q "RESULT PASS" "$T/out" && grep -q "self-test passed with the engine on" "$T/out" \
	&& ok "device: healthy, offload off" || { cat "$T/out"; ko "device healthy"; }

mkdev 0 1 0 1 1 0 0 "$GOOD_LOG" 0xe0000430
run; grep -q "FAIL D1 fault latched" "$T/out" && ok "device: latched fault reported" || ko "fault"

mkdev 0 1 1 0 0 3 0 "$GOOD_LOG" 0xe0000430
run; grep -q "FAIL D1 offload off but engine=1 bound=3" "$T/out" && ok "device: engine running while off is a failure" || ko "engine off check"

mkdev 0 1 0 1 0 0 1 "$GOOD_LOG" 0xe0000430
run; grep -q "EVIDENCE SRAM self-test failed although the engine was on" "$T/out" && ok "device: a failed self-test is reported" || ko "selftest evidence"

GR=1 mkdev 1 1 1 0 0 0 0 "$GOOD_LOG" 0xe0000430
run; grep -q "FAIL D1 GDM ingress still redirected" "$T/out" && ok "device: GDM left redirected while not quiesced" || { cat "$T/out"; ko "gdm redirected check"; }

mkdev 0 1 0 1 0 0 0 "$GOOD_LOG
Timeout committing SRAM entry hash 4" 0xe0000430
run; grep -q "FAIL D2" "$T/out" && ok "device: SRAM port timeout in dmesg" || ko "dmesg SRAM timeout"

mkdev 0 1 0 1 0 0 0 "$GOOD_LOG" 0xe0000438
run; grep -q "FAIL D3 TB_CFG BIT(3)=1" "$T/out" && ok "device: 80-byte TB_CFG flagged" || ko "TB_CFG bit3"

mkdev 0 1 0 1 0 0 0 "$GOOD_LOG" 0xe0000430
run --cycle; if [ ! -e "$T/dev/accel.calls" ] && grep -q "never turns it on" "$T/out"; then
	ok "device --cycle: offload off -> accel never called"
else ko "cycle must not enable"; fi

mkdev 1 1 1 0 0 0 0 "$GOOD_LOG" 0xe0000430
run --cycle; [ "$(cat "$T/dev/accel.calls" 2>/dev/null | tr '\n' ' ')" = "disable enable " ] \
	&& ok "device --cycle: offload on -> disable, then enable through gw040ns-accel" || { cat "$T/out"; ko "cycle order"; }

mkdev 0 1 0 1 0 0 0 "$GOOD_LOG" 0xe0000430
rm -f "$T/dev/dbg"
run || true
if grep -q "RESULT FAIL" "$T/out" && grep -q "cannot be verified" "$T/out"; then
	ok "device: missing debugfs is a FAIL (was an INFO and PASS)"
else cat "$T/out"; ko "missing debugfs must fail"; fi

[ "$fails" = 0 ] && echo "PASS test_twin_ppe" || echo "FAIL test_twin_ppe ($fails)"
exit "$fails"
