#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# After "make defconfig": is this still the image we asked for? defconfig drops
# unknown symbols without an error, for example the whole device.
# usage: check-config.sh .config WANTED.config
set -euo pipefail
bad=0
while IFS= read -r l; do
	grep -qxF "$l" "$1" || { echo "check-config: lost '$l'" >&2; bad=1; }
done < <(grep -E '^CONFIG_[A-Za-z0-9_.-]+=(y|m)$' "$2")
if grep -q 'CONFIG_PACKAGE_kmod-airoha-xpon=y' "$2"; then	# full image: Wi-Fi comes from the device
	for p in kmod-mt7915e kmod-mt7916-firmware; do
		grep -qx "CONFIG_PACKAGE_$p=y" "$1" || { echo "check-config: $p is not selected" >&2; bad=1; }
	done
fi
[ "$bad" = 0 ] && echo "check-config: configuration as requested" || exit 1
