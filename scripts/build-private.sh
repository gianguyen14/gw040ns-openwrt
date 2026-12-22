#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Clean build of a commit on this machine. Nothing is uploaded; the result stays in
# a directory only the user can read.
#
#   build-private.sh [-r COMMIT] [-w WORK_DIR] [-o OUT_DIR] [-d DL_DIR] [-c OTHER_OUT]
#
#   -r  commit to build (default HEAD; it is exported, uncommitted changes and
#       untracked files never get in)
#   -w  build directory, must not exist (default ./build-<commit>)
#   -o  results (default WORK_DIR-out)
#   -d  directory with downloaded sources, copied, never changed. OpenWrt
#       checks the hash of every file it takes from there
#   -c  results of an earlier build: compare afterwards
#   -k  keep the build directory (about 20 GB)
#   -p  version: also make the package for hand-over in OUT_DIR/package
set -euo pipefail
usage() { sed -n '3,16p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
R=HEAD W= OUT= DL= CMP= KEEP= VER=
while getopts r:w:o:d:c:p:kh f; do case $f in
	r) R=$OPTARG;; w) W=$OPTARG;; o) OUT=$OPTARG;; d) DL=$(realpath "$OPTARG");;
	c) CMP=$(realpath "$OPTARG");; k) KEEP=1;; p) VER=$OPTARG;; *) usage;; esac; done
REPO=$(cd "$(dirname "$0")/.." && pwd)
REV=$(git -C "$REPO" rev-parse --verify "$R^{commit}")
W=${W:-$PWD/build-${REV:0:12}}; OUT=${OUT:-$W-out}
[ ! -e "$W" ] || { echo "$W exists: a clean build needs a new directory" >&2; exit 1; }
free=$(df -Pk "$(dirname "$W")" | awk 'NR==2{print int($4/1048576)}')
[ "$free" -ge 25 ] || { echo "only $free GiB free, 25 needed" >&2; exit 1; }
umask 077
mkdir -p "$W/src" "$OUT"; W=$(realpath "$W"); OUT=$(realpath "$OUT")
umask 022
export LC_ALL=C TZ=UTC
[ "$(id -u)" != 0 ] || export FORCE_UNSAFE_CONFIGURE=1

git -C "$REPO" archive "$REV" | tar -x -C "$W/src"
PIN=$(sed -n 's/^OPENWRT_REV="\([0-9a-f]*\)"$/\1/p' "$W/src/scripts/apply-overlay.sh")
date -u +"start %FT%TZ" >"$OUT/build.txt"
{
	echo "commit $REV"; echo "openwrt $PIN"
	echo "host $(uname -srm), gcc $(gcc -dumpfullversion), $(nproc) CPUs"
	echo "directory length ${#W}"
} >>"$OUT/build.txt"

step() { echo "== $1"; shift; "$@" >>"$OUT/build.log" 2>&1 || { tail -40 "$OUT/build.log" >&2; echo "FAILED, see $OUT/build.log" >&2; exit 1; }; }
step "OpenWrt $PIN" git clone https://github.com/openwrt/openwrt.git "$W/openwrt"
step "checkout" git -C "$W/openwrt" checkout -q --detach "$PIN"
[ -z "$DL" ] || { mkdir "$W/openwrt/dl"; cp "$DL"/* "$W/openwrt/dl/" 2>/dev/null || true; }
step "overlay, feeds" bash "$W/src/scripts/apply-overlay.sh" "$W/openwrt"
[ "$(git -C "$W/openwrt" rev-parse HEAD)" = "$PIN" ] || { echo "OpenWrt is not at the pinned commit" >&2; exit 1; }
while read -r _ name url; do
	[ "$(git -C "$W/openwrt/feeds/$name" rev-parse HEAD)" = "${url#*^}" ] ||
		{ echo "feed $name is not at the pinned commit" >&2; exit 1; }
done < <(grep '^src-git' "$W/src/configs/feeds.conf")
step "both images" bash "$W/src/scripts/build.sh" "$W/openwrt" "$W/images"
K=$(ls -d "$W"/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-6.*/ | head -1); K=${K%/}
step "patches on the built kernel" env LINUX_SRC="$K" bash "$W/src/tests/test_patch_series.sh"
step "driver tests on the built kernel" env LINUX_SRC="$K" bash "$W/src/tests/test_ppe_gate_source.sh"
cp "$W"/images/* "$OUT/"
bash "$W/src/scripts/build-evidence.sh" "$W/openwrt" "$W/images" "$OUT/evidence"
if [ -n "$VER" ]; then
	# it records the commit and refuses changed files: give it a checkout of its own
	git clone -q -n "$REPO" "$W/repo"; git -C "$W/repo" checkout -q --detach "$REV"
	step "package $VER" bash "$W/repo/scripts/package-rc.sh" "$W/openwrt" "$W/images" "$OUT/package" "$VER"
fi
date -u +"end %FT%TZ" >>"$OUT/build.txt"
chmod -R go-rwx "$OUT"
[ -n "$KEEP" ] || rm -rf "$W"
cat "$OUT/evidence/SHA256SUMS"

[ -n "$CMP" ] || exit 0
bad=0
for f in SHA256SUMS openwrt.rev feeds.rev config kernel.config rootfs-full.sha256 rootfs.sha256 rootfs.links; do
	if cmp -s "$CMP/evidence/$f" "$OUT/evidence/$f"; then echo "same      $f"
	else echo "DIFFERENT $f"; diff "$CMP/evidence/$f" "$OUT/evidence/$f" | head -20; bad=1; fi
done | tee "$OUT/compare.txt"
! grep -q DIFFERENT "$OUT/compare.txt" && echo "both builds are identical, bit for bit"
