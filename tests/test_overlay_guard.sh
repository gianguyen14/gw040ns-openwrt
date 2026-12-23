#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# 81_gw040ns_overlay_guard: reports a RAM overlay however it came about, never
# touches flash, stays quiet on a healthy boot.
set -euo pipefail
# "! command" does not stop a script with set -e
no() { if "$@"; then echo "[FAIL] ${BASH_SOURCE[0]}:${BASH_LINENO[0]}: $*" >&2; exit 1; fi; }
cd "$(dirname "$0")/.."
G=overlay/target/linux/airoha/en7523/base-files/lib/preinit/81_gw040ns_overlay_guard
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
sed "s#/tmp/#$T/tmp/#g; s#/dev/kmsg#$T/kmsg#g; s#/proc/mounts#$T/mounts#g" "$G" >"$T/guard"
run() {	# mounts-line, marker (0|1)
	rm -rf "$T/tmp" "$T/kmsg" "$T/calls"; mkdir "$T/tmp"; : >"$T/calls"; : >"$T/kmsg"
	echo "$1" >"$T/mounts"; [ "$2" = 0 ] || : >"$T/tmp/.fstools-overlay-recovery"
	sh -c "boot_hook_add() { :; }; ramoverlay() { echo ramoverlay >>'$T/calls'; }
	       mount() { echo mount >>'$T/calls'; }; INITRAMFS=; . '$T/guard'; gw040ns_overlay_guard"
}
f=$T/tmp/.gw040ns-overlay-fallback
run "/dev/mtdblock6 /overlay jffs2 rw 0 0" 0; [ ! -e "$f" ] && [ ! -s "$T/calls" ]
echo "ok healthy overlay: silent"
run "tmpfs /overlay tmpfs rw 0 0" 1; [ -e "$f" ] && [ ! -s "$T/calls" ] && grep -q untouched "$T/kmsg"
echo "ok fstools recovery: reported, not mounted twice"
run "/dev/root / squashfs ro 0 0" 0; [ -e "$f" ] && grep -q ramoverlay "$T/calls"
echo "ok no overlay at all: RAM fallback"
run "tmpfs /tmp/root tmpfs rw 0 0
overlayfs:/tmp/root / overlay rw 0 0" 0; [ ! -e "$f" ] && [ ! -s "$T/calls" ] && [ ! -s "$T/kmsg" ]
echo "ok first boot, overlay in RAM until JFFS2 is ready: left alone"
P=overlay/target/linux/airoha/base-files/lib/upgrade/platform.sh
sed "s#/tmp/\.#$T/tmp/.#g" "$P" >"$T/platform.sh"
check() { sh -c ". '$T/platform.sh'; board_name() { echo vnpt,gw040-ns; }; gw040ns_check_hdr2_image() { return 0; }
	platform_check_image x" 2>"$T/err"; }
rm -f "$T"/tmp/.??*; check
echo "ok upgrade allowed with a persistent overlay"
for m in .gw040ns-overlay-fallback .fstools-overlay-recovery; do
	: >"$T/tmp/$m"; no check; grep -q "in RAM" "$T/err"; rm "$T/tmp/$m"
done
echo "ok upgrade refused while the overlay is in RAM"
no grep -qE 'erase|firstboot|jffs2reset|mtd ' <(grep -vE '^[[:space:]]*#' "$G")
echo "[PASS] overlay guard"
