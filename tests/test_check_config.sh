#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# check-config.sh must notice when defconfig fell back to another device.
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
W=configs/gw040ns-full.config
{ cat $W; printf 'CONFIG_PACKAGE_kmod-mt7915e=y\nCONFIG_PACKAGE_kmod-mt7916-firmware=y\n'; } >"$T/good"
bash scripts/check-config.sh "$T/good" $W
grep -v DEVICE_vnpt_gw040-ns "$T/good" >"$T/evb"; echo CONFIG_TARGET_airoha_en7523_DEVICE_airoha_en7523-evb=y >>"$T/evb"
grep -v kmod-mt7915e "$T/good" >"$T/nowifi"
for c in evb nowifi; do ! bash scripts/check-config.sh "$T/$c" $W 2>/dev/null; echo "ok $c refused"; done
[ "$(grep -n 'rm -rf "$OWRT_DIR/tmp"' scripts/apply-overlay.sh | cut -d: -f1)" -gt "$(grep -n '^cp -a "$REPO_DIR/overlay/\.' scripts/apply-overlay.sh | cut -d: -f1)" ]
[ "$(grep -c 'check-config.sh' scripts/build.sh)" = 2 ]
echo "[PASS] build configuration check"
