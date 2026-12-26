#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# The FOE life cycle of the real driver code (table ring, wipe, audit, flow
# removal) against a register model with late write-backs, under ASan/UBSan.
# tests/ppe/driver.inc is cut out of the patched kernel source. With LINUX_SRC
# set to such a tree the copy is checked against it first.
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
if [ -n "${LINUX_SRC:-}" ]; then
	python3 tests/ppe/extract.py "$LINUX_SRC" >"$T/driver.inc"
	cmp -s "$T/driver.inc" tests/ppe/driver.inc ||
		{ echo "FAIL tests/ppe/driver.inc is stale: run tests/ppe/extract.py LINUX_SRC"; exit 1; }
	echo "ok   driver.inc matches the source"
else
	echo "note LINUX_SRC not set: driver.inc not compared with the source"
fi
# the functions must at least be the ones the last patch adds
P=overlay/target/linux/airoha/patches-6.18/950-90-airoha-ppe-en7523-sram-port-software-path.patch
awk '/^\+static bool airoha_ppe_en7523_sram_port_usable/{p=1} p{print substr($0,2)} p&&/^\+}/{exit}' "$P" >"$T/fn"
[ -s "$T/fn" ]
python3 - "$T/fn" <<'EOF'
import sys
sys.exit(0 if open(sys.argv[1]).read() in open("tests/ppe/driver.inc").read() else "FAIL driver.inc differs from 950-90")
EOF
build() {	# output, flags
	local out=$1; shift
	${CC:-gcc} -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=all -Wall -Wno-unused \
		-Wno-format -Wno-misleading-indentation "$@" -Itests/ppe tests/ppe/harness.c -o "$out"
}
# Negative control: driver-rc3.inc is the driver of v1.3.0-rc3, unchanged. It must
# end in the state that was read on hardware, and the test must notice.
mkdir "$T/rc3"; cp tests/ppe/harness.c tests/ppe/shim.h "$T/rc3/"; cp tests/ppe/driver-rc3.inc "$T/rc3/driver.inc"
${CC:-gcc} -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=all -Wall -Wno-unused -Wno-format \
	-Wno-misleading-indentation -DOLD_PORT -I"$T/rc3" "$T/rc3/harness.c" -o "$T/old"
rc=0; ASAN_OPTIONS=detect_leaks=0 "$T/old" 1 </dev/null >"$T/old.log" 2>&1 || rc=$?
[ "$rc" != 0 ] && grep -q "^FAIL state seen on hardware" "$T/old.log" &&
	grep -q "engine 0 quiesced 1 fault 1 last_stale 512 bound 512 gpon 0 flushed 0 verify_fail 1 wipe_retry 2" "$T/old.log" ||
	{ echo "FAIL the driver of rc3 does not show the state seen on hardware"; tail -5 "$T/old.log"; exit 1; }
echo "ok   negative control: the driver of rc3 ends with engine 0, fault 1 and 512 \"stale\" entries"
# The same for v1.3.0-ppe-test2: it only moved an ingress register that was 0x4444 as a
# whole, and did not read it back. These cases must fail there, and nothing else.
mkdir "$T/test2"; cp tests/ppe/harness.c tests/ppe/shim.h "$T/test2/"; cp tests/ppe/driver-test2.inc "$T/test2/driver.inc"
${CC:-gcc} -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=all -Wall -Wno-unused -Wno-format \
	-Wno-misleading-indentation -I"$T/test2" "$T/test2/harness.c" -o "$T/t2"
rc=0; ASAN_OPTIONS=detect_leaks=0 "$T/t2" 1 </dev/null >"$T/t2.log" 2>&1 || rc=$?
want="FAIL GDM2 closed and opened around a stop
FAIL ingress register does not take the value
FAIL packet classes with different ports
FAIL path: two registers, for 3 s"
[ "$rc" != 0 ] && [ "$(grep ^FAIL "$T/t2.log" | sort -u)" = "$want" ] ||
	{ echo "FAIL the driver of test2 does not fail as it should"; grep ^FAIL "$T/t2.log"; exit 1; }
echo "ok   negative control: the driver of test2 leaves classes on a stopped PPE and does not notice"
build "$T/harness"
ASAN_OPTIONS=detect_leaks=0 "$T/harness" "${RUNS:-200}"
echo "[PASS] PPE gate, real driver code"
