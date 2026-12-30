#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# No image with a package that has a known hole.
# usage: check-security.sh MANIFEST [ROOTFS]
#
# uhttpd before 2026.11.05~93b05e0b:
#   GHSA-788h-w5m4-j5xv  heap corruption in "ubus list", code execution without login (9.8)
#   GHSA-p2hf-3hpj-hfpc  abandoned request bodies block LuCI (7.5)
#   GHSA-8m22-f4hp-hpp4  over-read in "ubus list" (fixed in 2026.10.19~ca796d7d)
set -euo pipefail
M=$1 ROOT=${2:-} MIN=2026.11.05
bad() { echo "[FAIL] $*" >&2; exit 1; }
[ -s "$M" ] || bad "no manifest $M"
ver() { sed -n "s/^$1 - //p" "$M"; }
n=0
for p in uhttpd uhttpd-mod-ubus uhttpd-mod-lua uhttpd-mod-ucode; do
	v=$(ver "$p"); [ -n "$v" ] || continue
	d=${v%%[~-]*}
	[[ $d =~ ^[0-9]{4}\.[0-9]{2}\.[0-9]{2}$ ]] || bad "$p: version $v not understood"
	[[ ! $d < $MIN ]] || bad "$p $v is vulnerable, needs $MIN~93b05e0b or later"
	[ "$v" = "$(ver uhttpd)" ] || bad "$p $v does not match uhttpd $(ver uhttpd)"
	echo "[PASS] $p $v"; n=$((n + 1))
done
[ $n -gt 0 ] || { echo "[PASS] no uhttpd in this image"; exit 0; }
# the manifest is a list of names: look at the program as well
if [ -n "$ROOT" ]; then
	grep -aq 'script requests per source address' "$ROOT/usr/sbin/uhttpd" || bad "the uhttpd in $ROOT is not the fixed one"
	(cd "$ROOT" && sha256sum usr/sbin/uhttpd usr/lib/uhttpd_*.so)
fi
