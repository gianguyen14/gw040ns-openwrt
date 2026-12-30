#!/usr/bin/env bash
# Clean 2-pass build for VNPT iGate GW040-NS:
#   Pass 1: Full R1-R6 squashfs-sysupgrade.bin
#           (HDR2 + stock-compatible FIT + SquashFS + fwtool; prplMesh 6.2.0 included;
#            kernel@1 decomp ~12.55 MiB < 21.97 MiB limit at loadaddr=0x81800000)
#   Pass 2: Safe R7/R8 Diagnostic RAM-boot initramfs-kernel.bin
#           (XZ cpio < 21.97 MiB decomp, ALL 10 SPI-NAND partitions incl. bmt_pool read-only,
#            GPON/optical & Wi-Fi drivers NOT auto-loaded on boot — manual modprobe for R9/R10)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OWRT_DIR="${1:-$REPO_DIR/openwrt}"
OUT_DIR="${2:-$REPO_DIR/releases/gw040-ns}"
IMG_DIR="$OWRT_DIR/bin/targets/airoha/en7523"
ROOT_DIR="$OWRT_DIR/build_dir/target-arm_cortex-a7_musl_eabi/root-airoha"

mkdir -p "$OUT_DIR"
cd "$OWRT_DIR"

echo "=== Pass 1: Building full R1-R6 sysupgrade image ==="
cp "$REPO_DIR/configs/gw040ns-full.config" .config
make defconfig >/dev/null
bash "$REPO_DIR/scripts/check-config.sh" .config "$REPO_DIR/configs/gw040ns-full.config"
make package/base-files/clean
make -j"$(nproc)"

cp -f "$IMG_DIR/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin" "$OUT_DIR/"
cp -f "$IMG_DIR/openwrt-airoha-en7523-vnpt_gw040-ns.manifest" "$OUT_DIR/"
bash "$REPO_DIR/scripts/check-security.sh" "$OUT_DIR/openwrt-airoha-en7523-vnpt_gw040-ns.manifest" "$ROOT_DIR"
# pass 2 replaces the root file system: note what this one held
(cd "$ROOT_DIR" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) >"$OWRT_DIR/rootfs-full.sha256"

echo "=== Pass 2: Building R7/R8 safe diagnostic RAM-boot initramfs ==="
cp "$REPO_DIR/configs/gw040ns-ramboot.config" .config
make defconfig >/dev/null
bash "$REPO_DIR/scripts/check-config.sh" .config "$REPO_DIR/configs/gw040ns-ramboot.config"
make target/compile package/compile package/install -j"$(nproc)"

# Hard gate: ZERO GPON/optical or Wi-Fi .ko modules may exist in R7 diagnostic initramfs
if find "$ROOT_DIR/lib/modules" -name '*.ko' -printf '%f\n' | \
	grep -E '^(airoha[-_]xpon|airoha[-_]lddla|phy-airoha-xpon|optical[_-]frontend|xpon|omci|mt7915|mt76|mac80211|cfg80211)'; then
	echo "ERROR: forbidden GPON/Wi-Fi .ko module found in R7 diagnostic initramfs!" >&2
	exit 1
fi

bash "$REPO_DIR/scripts/check-security.sh" "$IMG_DIR/openwrt-airoha-en7523-vnpt_gw040-ns.manifest" "$ROOT_DIR"

make target/linux/install -j"$(nproc)"
cp -f "$IMG_DIR/openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin" "$OUT_DIR/"

# Restore full .config cleanly
cp "$REPO_DIR/configs/gw040ns-full.config" .config
make defconfig >/dev/null

(
	cd "$OUT_DIR"
	sha256sum \
		openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin \
		openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin \
		openwrt-airoha-en7523-vnpt_gw040-ns.manifest > SHA256SUMS
)

echo "=== Verifying BOTH images (HDR2, FIT, RAM bounds < 0x81800000, DTB read-only) ==="
python3 "$REPO_DIR/scripts/verify-hdr2-fit.py" \
	"$OUT_DIR/openwrt-airoha-en7523-vnpt_gw040-ns-squashfs-sysupgrade.bin"
python3 "$REPO_DIR/scripts/verify-hdr2-fit.py" --initramfs \
	"$OUT_DIR/openwrt-airoha-en7523-vnpt_gw040-ns-initramfs-kernel.bin"

echo "=== Build complete ==="
ls -lh "$OUT_DIR"
cat "$OUT_DIR/SHA256SUMS"
