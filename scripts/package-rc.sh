#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Collect a release candidate from a finished scripts/build.sh run: images,
# manifest, kernel and build configuration, patch archive, provenance and
# checksums. Verifies the images and scans them for data that must not leave
# the house. Publishes nothing.
# usage: package-rc.sh OPENWRT_DIR IMAGE_DIR OUT_DIR VERSION
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"
OW=$1 IN=$2 OUT=$3 VER=$4
[ -z "$(git -C "$R" status --porcelain)" ] || { echo "REFUSE: uncommitted changes, the package would not match a commit" >&2; exit 1; }
while IFS= read -r f; do
	cmp -s "$R/overlay/$f" "$OW/$f" || { echo "REFUSE: $f in the build tree differs from the commit" >&2; exit 1; }
done < <(cd "$R/overlay" && find . -type f)
rm -rf "$OUT"; mkdir -p "$OUT"
P=openwrt-airoha-en7523-vnpt_gw040-ns
cp "$IN/$P-squashfs-sysupgrade.bin" "$IN/$P-initramfs-kernel.bin" "$IN/$P.manifest" "$OUT/"
python3 "$R/scripts/verify-hdr2-fit.py" "$OUT/$P-squashfs-sysupgrade.bin"
python3 "$R/scripts/verify-hdr2-fit.py" --initramfs "$OUT/$P-initramfs-kernel.bin"
cp "$R/configs/gw040ns-full.config" "$OUT/openwrt.config"
K=$(ls -d "$OW"/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-6.*/ | head -1)
cp "$K/.config" "$OUT/kernel.config"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$(git -C "$R" log -1 --format=%ct)" \
	-C "$R/overlay/target/linux/airoha" -czf "$OUT/gw040ns-$VER-patches-6.18.tar.gz" patches-6.18
M=$(ls -d "$OW"/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/mt76-*/ | head -1)
cp "$M/firmware/LICENSE" "$OUT/LICENSE.mediatek-firmware"
cp "$R/tests/hw/h01-measure.sh" "$R/tests/hw/h01-arms.sh" "$OUT/"
{
	echo "version   $VER"
	echo "commit    $(git -C "$R" rev-parse HEAD)"
	echo "openwrt   $(git -C "$OW" rev-parse HEAD)"
	grep '^src-git' "$R/configs/feeds.conf" | awk '{print "feed      " $2, $3}'
	echo "kernel    $(basename "$K")"
	echo "status    release candidate, not run on hardware"
} >"$OUT/BUILDINFO"
# nothing personal or proprietary may be inside
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
RD="$OW/build_dir/target-arm_cortex-a7_musl_eabi/root-airoha"
if find "$RD" \( -name 'npu_rv32*' -o -name 'hw_nat.ko' -o -name 'mt_whnat.ko' -o -name 'mt7916_ap.ko' \) | grep .; then
	echo "REFUSE: vendor binary in the root filesystem" >&2; exit 1
fi
if grep -rEl 'BEGIN (RSA|OPENSSH|EC|DSA) PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{30}' "$RD/etc" "$RD/root" 2>/dev/null | grep .; then
	echo "REFUSE: private key or token in the root filesystem" >&2; exit 1
fi
if grep -rEhoi 'VNPT[0-9a-f]{8}' "$RD/etc" 2>/dev/null | grep -vi 'VNPT00000000\|VNPTxxxxxxxx' | grep .; then
	echo "REFUSE: GPON serial number in the root filesystem" >&2; exit 1
fi
bash "$R/scripts/package-release.sh" "$OUT"
echo "=== $OUT"; cat "$OUT/BUILDINFO" "$OUT/SHA256SUMS"
