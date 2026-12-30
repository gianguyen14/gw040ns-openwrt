#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# check-security.sh has to refuse what is vulnerable, and the package here has to be the fixed one
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; C=scripts/check-security.sh
m() { printf 'busybox - 1.38.0-r5\n%b' "$1" >"$T/m"; bash $C "$T/m" >/dev/null 2>&1; }
yes_() { m "$1" || { echo "[FAIL] refused: $1"; exit 1; }; }
no_() { if m "$1"; then echo "[FAIL] accepted: $1"; exit 1; fi; }
yes_ 'uhttpd - 2026.11.05~93b05e0b-r1\nuhttpd-mod-ubus - 2026.11.05~93b05e0b-r1\n'
yes_ 'uhttpd - 2027.01.02~aaaaaaaa-r1\n'
yes_ ''
no_ 'uhttpd - 2026.08.03~60f64bec-r1\nuhttpd-mod-ubus - 2026.08.03~60f64bec-r1\n'	# v1.3.0-rc3
no_ 'uhttpd - 2026.10.19~ca796d7d-r1\n'
no_ 'uhttpd - 2026.11.05~93b05e0b-r1\nuhttpd-mod-ubus - 2026.10.19~ca796d7d-r1\n'
no_ 'uhttpd - 9-r1\n'
yes_ 'dnsmasq - 2.93-r7\n'; yes_ 'dnsmasq - 2.94-r1\n'; no_ 'dnsmasq - 2.93-r3\n'
yes_ 'libmbedtls21 - 3.6.10-r1\n'; no_ 'libmbedtls21 - 3.6.7-r1\n'
no_ 'dropbear - 2026.94-r2\n'; no_ 'procd - 2026.09.27~675942be-r1\n'; yes_ 'procd - 2026.12.14~e9c33ebe-r1\n'
no_ 'libopenssl3 - 3.5.8-r3\n'; no_ 'rpcd - 2026.09.25~a6c6b63b-r1\n'
P=overlay/package/network/services/uhttpd
grep -q '^PKG_SOURCE_DATE:=2026-11-05$' $P/Makefile; grep -q '^PKG_SOURCE_VERSION:=93b05e0b65d91c23c5aa8fdde378df1f174ec71d$' $P/Makefile
grep -q 'max_requests_per_source "-W"' $P/files/uhttpd.init
[ "$(grep -c check-security.sh scripts/build.sh)" = 2 ]
echo "[PASS] images with a vulnerable package are refused"
