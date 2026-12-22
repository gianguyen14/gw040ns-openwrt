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
# the functions must at least be the ones the patches add
P=overlay/target/linux/airoha/patches-6.18/950-46-airoha-ppe-en7523-audit-fixes.patch
awk '/^\+static void airoha_ppe_en7523_audit_work/{p=1} p{print substr($0,2)} p&&/^\+}/{exit}' "$P" >"$T/fn"
[ -s "$T/fn" ]
python3 - "$T/fn" <<'EOF'
import sys
sys.exit(0 if open(sys.argv[1]).read() in open("tests/ppe/driver.inc").read() else "FAIL driver.inc differs from 950-46")
EOF
${CC:-gcc} -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=all -Wall -Wno-unused \
	-Wno-misleading-indentation -Itests/ppe tests/ppe/harness.c -o "$T/harness"
ASAN_OPTIONS=detect_leaks=0 "$T/harness" "${RUNS:-200}"
echo "[PASS] PPE gate, real driver code"
