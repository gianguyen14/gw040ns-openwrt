#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Offline checks for DP6-CRYPTO Kconfig, DTS nodes (disabled by default), and benchmark script.
set -euo pipefail
cd "$(dirname "$0")/.."

CFG="overlay/target/linux/airoha/en7523/config-6.18"
DTS="overlay/target/linux/airoha/dts/en7523.dtsi"
BENCH="overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-crypto-bench"

echo "=== Kconfig assertions ==="
for sym in \
	CONFIG_VFP=y \
	CONFIG_VFPv3=y \
	CONFIG_NEON=y \
	CONFIG_KERNEL_MODE_NEON=y \
	CONFIG_CRYPTO_AES_ARM=y \
	CONFIG_CRYPTO_AES_ARM_BS=y \
	CONFIG_CRYPTO_GHASH_ARM_CE=y \
	CONFIG_HW_RANDOM=y \
	CONFIG_HW_RANDOM_AIROHA=y; do
	grep -qxF "$sym" "$CFG" || { echo "[FAIL] missing $sym in $CFG" >&2; exit 1; }
	echo "  ok $sym"
done
! grep -qxF '# CONFIG_VFP is not set' "$CFG" || { echo "[FAIL] CONFIG_VFP still disabled" >&2; exit 1; }

echo "=== DTS node safety assertions (must stay disabled until silicon probe) ==="
grep -q 'crypto: crypto@1fb70000' "$DTS" || { echo "[FAIL] missing crypto@1fb70000" >&2; exit 1; }
grep -q 'compatible = "inside-secure,safexcel-eip93ies";' "$DTS" || { echo "[FAIL] wrong eip93 compatible" >&2; exit 1; }
grep -q 'trng: rng@1faa1000' "$DTS" || { echo "[FAIL] missing rng@1faa1000" >&2; exit 1; }
grep -q 'compatible = "airoha,en7581-trng";' "$DTS" || { echo "[FAIL] wrong trng compatible" >&2; exit 1; }
grep -A5 'crypto: crypto@1fb70000' "$DTS" | grep -q 'status = "disabled";' || { echo "[FAIL] crypto@1fb70000 must be disabled by default" >&2; exit 1; }
grep -A5 'trng: rng@1faa1000' "$DTS" | grep -q 'status = "disabled";' || { echo "[FAIL] rng@1faa1000 must be disabled by default" >&2; exit 1; }
echo "  ok crypto@1fb70000 and rng@1faa1000 present and disabled by default"

echo "=== Benchmark script assertions ==="
[ -x "$BENCH" ] || { echo "[FAIL] $BENCH is not executable" >&2; exit 1; }
sh -n "$BENCH"
! grep -qE 'devmem|/dev/mem' "$BENCH" || { echo "[FAIL] $BENCH must not touch /dev/mem or devmem" >&2; exit 1; }
echo "  ok $BENCH syntax clean and read-only"

echo "[PASS] DP6-CRYPTO config, DTS safety, and benchmark script checks"
