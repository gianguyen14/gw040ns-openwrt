#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Write what is needed to compare two builds, and nothing that could be flashed.
# usage: build-evidence.sh OPENWRT_DIR IMAGE_DIR OUT_DIR
set -euo pipefail
O=$1; I=$2; OUT=$3
B=$O/build_dir/target-arm_cortex-a7_musl_eabi
mkdir -p "$OUT"
(cd "$I" && sha256sum *.bin *.manifest) >"$OUT/SHA256SUMS"
cp "$I"/*.manifest "$OUT/"
git -C "$O" rev-parse HEAD >"$OUT/openwrt.rev"
cp "$O/feeds.conf" "$OUT/feeds.conf"
for f in "$O"/feeds/*/; do
	[ ! -d "$f/.git" ] || printf '%s %s\n' "$(basename "$f")" "$(git -C "$f" rev-parse HEAD)"
done | LC_ALL=C sort >"$OUT/feeds.rev"
cp "$O/.config" "$OUT/config"
cp "$B"/linux-airoha_en7523/linux-6.*/.config "$OUT/kernel.config"
# every file of both root file systems, modules included
[ ! -f "$O/rootfs-full.sha256" ] || cp "$O/rootfs-full.sha256" "$OUT/"
(cd "$B/root-airoha" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) >"$OUT/rootfs.sha256"
(cd "$B/root-airoha" && find . -type l -printf '%p -> %l\n' | LC_ALL=C sort) >"$OUT/rootfs.links"
(cd "$O/dl" && find . -maxdepth 1 -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) >"$OUT/sources.sha256"
