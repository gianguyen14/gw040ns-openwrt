#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Unit tests for optional Layout H /mnt/ext data partition (gw040ns-extdata)
set -eu

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
INIT="$REPO_DIR/overlay/target/linux/airoha/en7523/base-files/etc/init.d/gw040ns-extdata"
CLI="$REPO_DIR/overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-extdata"

sh -n "$INIT"
sh -n "$CLI"

# Invariants: default off, late userspace START=95, no preinit/extroot/pivot,
# exact 28 MiB size guard, fail-soft boot behavior
grep -q '^START=95$' "$INIT"
grep -q 'gw040ns-extdata.enabled' "$INIT"
grep -q 'continuing boot normally without /mnt/ext' "$INIT"
grep -q 'EXPECTED_SZ=29360128' "$CLI"
grep -q 'MNT="/mnt/ext"' "$CLI"
! grep -q 'pivot_root\|fopivot\|extroot' "$INIT" "$CLI"

# Verify no preinit extroot hook remains
[ ! -e "$REPO_DIR/overlay/target/linux/airoha/en7523/base-files/lib/preinit/82_gw040ns_extroot" ]

echo "[PASS] Layout H /mnt/ext data partition safety invariants verified"
