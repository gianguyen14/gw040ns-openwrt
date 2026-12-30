#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
#
# Sysupgrade support for the Airoha EN7523 family.
#
# Storage model
# -------------
# The bootloader loads a FIT image (kernel, optionally + squashfs rootfs) from the
# "tclinux_slave" partition.  That partition is declared in the board DTS with
#
#	compatible = "denx,fit";
#
# so the kernel's mtdsplit_fit parser (CONFIG_MTD_SPLIT_FIT_FW) splits it at boot
# into "kernel", "rootfs" and - via CONFIG_MTD_SPLIT_SQUASHFS_ROOT - "rootfs_data".
#
# Consequence for the upgrade: the split child partitions are *derived*, they must
# never be written directly.  The whole sysupgrade image is written over the parent
# partition ("tclinux_slave"), exactly like the vendor A/B scheme does for slot B.
#
# Verified on hardware (Econet vGP-42X6V1, EN7523, Winbond W25N01K):
#   mtd erase /dev/mtd3                       -> 1.02 s, partition reads back 0xff
#   mtd write <7.7 MB payload> /dev/mtd3      -> 2.90 s
#   read-back + mtd verify                    -> identical, "Success"
# Note: writing over non-erased NAND pages silently stores (old AND new) and
# corrupts ECC, so the erase step is mandatory.  "mtd write" erases by default;
# never use plain "dd" against /dev/mtdN for firmware.

# ---------------------------------------------------------------------------
# sysupgrade -n  ("do not keep configuration" == clean install)
#
# /overlay is a UBIFS volume on its own MTD partition ("data"), so the image
# write into "tclinux_slave" never touches it: a "clean install" would still
# boot with the previous configuration.  Worse, /bin/config_generate only runs
# /bin/board_detect when /etc/board.json is missing
#	[ -s $CFG ] || /bin/board_detect || exit 1
# so the stale /etc/board.json also stops the board.d scripts from ever running
# again -- observed on hardware: a freshly flashed image kept the old
# conduit-only bridge and ignored the new 02_network.  Do the reset ourselves
# and let the next boot rebuild the config from board.d.
#
# How "-n" is detected, and where the reset runs (both read out of the sources
# that shipped in the image, procd-2026.09.27~675942be + base-files):
#
#   * SAVE_CONFIG is *not* usable here.  It is set in /sbin/sysupgrade's own
#     shell (line 37 default, line 41 for -n), but it is never exported into
#     stage 2 nor forwarded in the ubus payload; $R/lib/upgrade/stage2 only
#     exports IMAGE/COMMAND/INTERACTIVE/VERBOSE/CONFFILES.
#   * The signal that *does* survive is UPGRADE_BACKUP:
#       /sbin/sysupgrade:445   json_add_string backup "$CONF_TAR"   # only if SAVE_CONFIG=1
#       procd sysupgrade.c     if (backup) setenv("UPGRADE_BACKUP", backup, 1);
#       -> non-empty = keep the config, empty/unset = "-n" = clean install.
#   * stage 2 runs in the REAL root, not in a scratch chroot: procd chroots to
#     prefix=/tmp/root before exec'ing /sbin/upgraded, but upgraded.c escapes it
#     immediately ( open("/") ; chroot(".")  <- cwd is still the real "/" ;
#     fchdir(fd) ) and only then execs /lib/upgrade/stage2.  So the hook below
#     sees the live /overlay mounted read-write.
#   * The reset itself deletes the OLD system's files directly in the overlay
#     upperdir (/overlay/upper), not through the merged view, so that the
#     conffiles shipped by the NEW image stay visible (see platform_wipe_config).
#   * platform_pre_upgrade() is the only hook stage 2 calls before
#     switch_to_ramfs (lib/upgrade/stage2:165).  It must not be put into
#     platform_check_image(): that one also runs for "sysupgrade -T", which
#     validates the image and then exits without upgrading anything.
# ---------------------------------------------------------------------------

WIPE_LOG=/root/sysupgrade-wipe.log

# Delete what the OLD system created on top of the read-only rootfs, working
# directly inside the overlay upperdir instead of going through the merged view.
# The difference matters, and it was measured on the image with unsquashfs:
#
#   * the new image ships /etc/config/dhcp, /etc/config/dropbear and
#     /etc/config/firewall inside the squashfs;
#   * "rm -rf /etc/config; mkdir /etc/config" through the merged view leaves an
#     empty upper directory, i.e. it HIDES those three conffiles - dnsmasq,
#     dropbear and the firewall would then start without their defaults, which
#     is a good way to lose the network after the reboot;
#   * removing only the upper copies reproduces a fresh installation exactly,
#     because a fresh installation is "image + empty overlay": the shipped
#     conffiles become visible again, while /etc/board.json (which is NOT part of
#     the image) disappears, so /bin/board_detect regenerates it on the next boot
#     and /etc/board.d/02_network finally runs.
#
# The upper directory is recreated with a plain mkdir (not rmdir+mkdir through
# the merged view) so overlayfs never marks it opaque, and /etc/dropbear is
# deliberately left alone: /etc/dropbear/authorized_keys is the way back in if
# the flashed image does not come up.
platform_wipe_config() {
	local ovl=/overlay/upper

	{
		echo "--- $(date) wipe (sysupgrade -n) ---"
		echo "mounts:"; /bin/mount
		echo "/etc/config before:"; ls -la /etc/config 2>&1
		echo "/etc/board.json before:"; ls -l /etc/board.json 2>&1
		echo "$ovl/etc before:"; ls -la $ovl/etc 2>&1
	} >> $WIPE_LOG 2>&1

	if [ -d "$ovl/etc" ]; then
		rm -rf "$ovl/etc/config" "$ovl/etc/board.json"
		mkdir -p "$ovl/etc/config"
		chmod 0755 "$ovl/etc/config"
		echo "wiped upperdir: $ovl/etc/{config,board.json}" >> $WIPE_LOG
	else
		# No overlay upperdir found: fall back to the merged view. Less
		# exact, but still better than doing nothing.
		rm -rf /etc/config /etc/board.json
		mkdir -p /etc/config
		echo "wiped merged view (no $ovl/etc)" >> $WIPE_LOG
	fi
	sync

	{
		echo "result:"
		echo "/etc/config after (conffiles of the new image must show up):"
		ls -la /etc/config 2>&1
		echo "$ovl/etc after:"; ls -la $ovl/etc 2>&1
		echo "/etc/board.json after:"; ls -l /etc/board.json 2>&1
	} >> $WIPE_LOG 2>&1
}

# Called by /lib/upgrade/stage2 before it switches to the ramfs, i.e. while the
# running system (and its /overlay) is still fully available.
platform_pre_upgrade() {
	[ -n "$UPGRADE_BACKUP" ] && return 0	# user asked to keep the config

	platform_wipe_config

	# Mirror the decision onto the console for a serial capture.
	echo "platform_pre_upgrade: clean install (no UPGRADE_BACKUP), config wiped" \
		> /dev/kmsg 2>/dev/null

	return 0
}

gw040ns_check_hdr2_image() {
	local img="$1"
	local max_size=31457280 # 30 MiB (0x1e00000, tclinux_slave slot size)

	if [ -z "$img" ] || [ ! -r "$img" ]; then
		echo "ERROR: sysupgrade image '${img:-}' is not readable" >&2
		return 1
	fi

	local file_size
	file_size=$(wc -c < "$img" 2>/dev/null || echo 0)
	if [ "$file_size" -le 264 ]; then
		echo "ERROR: image too small ($file_size B)" >&2
		return 1
	fi
	if [ "$file_size" -gt "$max_size" ]; then
		echo "ERROR: image size $file_size B exceeds 30 MiB tclinux_slave slot ($max_size B)" >&2
		return 1
	fi

	# 1. Verify 4-byte HDR2 magic at +0x00
	local magic
	magic=$(dd if="$img" bs=4 count=1 2>/dev/null | hexdump -v -e '4/1 "%02x"')
	if [ "$magic" != "48445232" ]; then
		echo "ERROR: missing HDR2 magic at +0x00 (got 0x${magic:-empty}; refusing non-HDR2/initramfs/raw FIT image)" >&2
		return 1
	fi

	# 2. Parse hdr_len (+0x04), img_len (+0x08), crc_hdr (+0x0c) as LE u32
	local hdr_len img_len crc_hdr
	set -- $(dd if="$img" bs=4 skip=1 count=3 2>/dev/null | hexdump -v -e '1/4 "%u "')
	hdr_len="${1:-0}"
	img_len="${2:-0}"
	crc_hdr="${3:-0}"

	if [ "$hdr_len" -ne 256 ]; then
		echo "ERROR: unexpected HDR2 hdr_len=$hdr_len (expected 256)" >&2
		return 1
	fi
	if [ "$img_len" -le 264 ] || [ "$img_len" -gt "$file_size" ] || [ "$img_len" -gt "$max_size" ]; then
		echo "ERROR: invalid HDR2 img_len=$img_len (file_size=$file_size, max=$max_size)" >&2
		return 1
	fi

	# 3. Verify FIT FDT magic 0xd00dfeed (big-endian) at +0x100
	local fit_magic
	fit_magic=$(dd if="$img" bs=256 skip=1 count=1 2>/dev/null | dd bs=4 count=1 2>/dev/null | hexdump -v -e '4/1 "%02x"')
	if [ "$fit_magic" != "d00dfeed" ]; then
		echo "ERROR: missing FIT magic 0xd00dfeed at +0x100 (got 0x${fit_magic:-empty})" >&2
		return 1
	fi

	# 4. Verify HDR2 inverted CRC32 over [0x100 .. img_len) via gzip trailer
	local body_len=$((img_len - 256))
	local gz_crc gz_isize
	set -- $(tail -c +257 "$img" 2>/dev/null | head -c "$body_len" | gzip -1 -c 2>/dev/null | tail -c 8 | hexdump -v -e '2/4 "%u "')
	gz_crc="${1:-}"
	gz_isize="${2:-}"

	if [ -z "$gz_crc" ] || [ -z "$gz_isize" ]; then
		echo "ERROR: failed to compute HDR2 CRC32" >&2
		return 1
	fi
	if [ "$gz_isize" -ne "$body_len" ]; then
		echo "ERROR: HDR2 CRC32 stream length mismatch (hashed $gz_isize B != expected $body_len B)" >&2
		return 1
	fi

	local calc_crc=$((4294967295 - gz_crc))
	if [ "$calc_crc" -ne "$crc_hdr" ]; then
		printf 'ERROR: HDR2 inverted CRC32 mismatch (header=0x%08x, computed=0x%08x)\n' "$crc_hdr" "$calc_crc" >&2
		return 1
	fi

	return 0
}

# With /overlay in RAM (rootfs_data could not be mounted) the running
# configuration is not the one on flash. An upgrade would save the former and
# erase the latter. "sysupgrade -F" overrides this.
gw040ns_check_overlay() {
	[ -e /tmp/.gw040ns-overlay-fallback ] ||
		[ -e /tmp/.fstools-overlay-recovery ] || return 0

	local num
	num=$(sed -n 's/^mtd\([0-9]*\):.*"rootfs_data".*/\1/p' /proc/mtd)
	echo "ERROR: /overlay is in RAM, the configuration on flash could not be mounted." >&2
	if [ -n "$num" ]; then
		echo "An upgrade would erase it for good. Save it first: dd if=/dev/mtdblock$num of=/tmp/rootfs_data.bin," >&2
		echo "copy that file away, then upgrade with -F (and -n to start with defaults)." >&2
	else
		echo "There is no rootfs_data partition: the root file system in the slot was not recognised." >&2
		echo "To replace it, upgrade with -F (and -n to start with defaults)." >&2
	fi
	return 1
}

platform_check_image() {
	local board=$(board_name)

	case "$board" in
	econet,vgp-42x6v1)
		return 0
		;;
	vnpt,gw040-ns)
		gw040ns_check_hdr2_image "$1" || return 1
		gw040ns_check_overlay
		return $?
		;;
	esac

	return 1
}

platform_do_upgrade() {
	local board=$(board_name)

	case "$board" in
	econet,vgp-42x6v1|\
	vnpt,gw040-ns)
		# Parent partition holding the FIT; mtdsplit_fit re-derives
		# kernel/rootfs/rootfs_data from it after the next boot.
		PART_NAME="tclinux_slave"
		;;
	*)
		return 1
		;;
	esac

	# The config reset happens in platform_pre_upgrade(), see the header.
	default_do_upgrade "$1"
}
