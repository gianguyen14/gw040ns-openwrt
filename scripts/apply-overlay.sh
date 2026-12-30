#!/usr/bin/env bash
# Apply the gw040ns-openwrt overlay onto an OpenWrt checkout.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OWRT_DIR="${1:-$REPO_DIR/openwrt}"
OPENWRT_REV="9b95be917b2804cf877ca05c078175b37a3a95bf"

if [ ! -d "$OWRT_DIR/.git" ]; then
	echo "Cloning OpenWrt into $OWRT_DIR ..."
	git clone https://github.com/openwrt/openwrt.git "$OWRT_DIR"
	git -C "$OWRT_DIR" checkout "$OPENWRT_REV"
fi

echo "Updating & installing feeds (pinned in configs/feeds.conf) ..."
cp "$REPO_DIR/configs/feeds.conf" "$OWRT_DIR/feeds.conf"
# the overlay replaces files of a feed: give it its own ones back before the update
[ ! -d "$OWRT_DIR/feeds/packages/.git" ] || git -C "$OWRT_DIR/feeds/packages" checkout -q -- net/usteer
(
	cd "$OWRT_DIR"
	./scripts/feeds update -a
	./scripts/feeds install -a
)

echo "Applying overlay from $REPO_DIR/overlay -> $OWRT_DIR ..."
cp -a "$REPO_DIR/overlay/." "$OWRT_DIR/"
# is part of mbedtls 3.6.8
rm -f "$OWRT_DIR/package/libs/mbedtls/patches/100-fix-gcc14-build.patch"
# The feeds step has already scanned targets and packages. cp -a keeps old
# timestamps, so without this the new device is not seen and defconfig falls
# back to the EVB.
rm -rf "$OWRT_DIR/tmp"

chmod +x \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/etc/init.d/gw040ns-gpon" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/sbin/gw040ns-bmt-inspect" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/sbin/gw040ns-bootflag" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/sbin/gw040ns-wanport" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-gpon-guard" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-validate" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-accel" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-ppe-diag" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-silicon" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/etc/init.d/gw040ns-accel" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/etc/init.d/gw040ns-trial" \
	"$OWRT_DIR/target/linux/airoha/en7523/base-files/etc/uci-defaults/98_gw040ns_accel"

echo "Installing config: configs/gw040ns-full.config ..."
cp "$REPO_DIR/configs/gw040ns-full.config" "$OWRT_DIR/.config"
(cd "$OWRT_DIR" && make defconfig)
bash "$REPO_DIR/scripts/check-config.sh" "$OWRT_DIR/.config" "$REPO_DIR/configs/gw040ns-full.config"

echo "Done! Next run: ./scripts/build.sh $OWRT_DIR"
