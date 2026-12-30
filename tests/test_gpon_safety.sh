#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# GPON optical safety, boot-safety, flowtable deadlock & overlay protection regression suite
set -euo pipefail
# "! command" does not stop a script with set -e
no() { if "$@"; then echo "[FAIL] ${BASH_SOURCE[0]}:${BASH_LINENO[0]}: $*" >&2; exit 1; fi; }

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PDIR="$REPO_DIR/overlay/target/linux/airoha/patches-6.18"
BDIR="$REPO_DIR/overlay/target/linux/airoha/en7523/base-files"

# 1. 0x0408 extended preamble MUST default to false (zero-init static) and use 0600 permissions
grep -q '^\+static bool en7523_allow_ext_preamble;' "$PDIR/950-22-airoha-xpon-phy-runtime-gate-en7523-ext-preamble-0408.patch"
no grep -q 'en7523_allow_ext_preamble.*=.*true' "$PDIR/950-22-airoha-xpon-phy-runtime-gate-en7523-ext-preamble-0408.patch"
grep -q 'module_param(en7523_allow_ext_preamble, bool, 0600)' "$PDIR/950-22-airoha-xpon-phy-runtime-gate-en7523-ext-preamble-0408.patch"
echo "[PASS] 950-22: en7523_allow_ext_preamble defaults to false with 0600 permissions"

# 2. R10 optical & fail-closed safety patches MUST be present
for req in \
	950-12-airoha-xpon-r2-fail-closed-o7-and-optical-cal-gate.patch \
	950-15-airoha-lddla-en7571-tx-safety-i2c-shutdown.patch \
	950-16-airoha-xpon-phy-centralized-tx-gate-and-shutdown.patch \
	950-17-net-xpon-omci-no-fake-unsupported-success.patch \
	950-18-airoha-xpon-r10-gpon-safety-tx-gate-rogue-accounting.patch \
	950-31-airoha-eth-xpon-block-hw-flowtable-and-quiet-service-log.patch; do
	[ -f "$PDIR/$req" ] || { echo "[FAIL] Missing mandatory safety patch: $req" >&2; exit 1; }
done
echo "[PASS] All mandatory R2/R10 optical & flowtable safety patches present"

# 3. 950-31 MUST reject HW flowtable on xPON GDM2 (-EOPNOTSUPP)
grep -q 'EOPNOTSUPP' "$PDIR/950-31-airoha-eth-xpon-block-hw-flowtable-and-quiet-service-log.patch"
echo "[PASS] 950-31: xPON GDM2 HW flowtable deadlock protection verified"

# 4. Boot-safe START=99 activator with crash-sentinel & stop_service cleanup
grep -q '^START=99$' "$BDIR/etc/init.d/gw040ns-gpon"
grep -q 'rm -f /etc/gw040ns-gpon-pending' "$BDIR/etc/init.d/gw040ns-gpon"
grep -q 'SENTINEL="/etc/gw040ns-gpon-pending"' "$BDIR/usr/sbin/gw040ns-gpon-guard"
grep -q 'ready:.*1.*tx_fault=0' "$BDIR/usr/sbin/gw040ns-gpon-guard"
echo "[PASS] Boot-safe START=99 activator, EN7571 ready/tx_fault gate & crash-sentinel verified"

# 5. Non-destructive /overlay preinit guard MUST NEVER call jffs2reset / firstboot / mtd erase
grep -q 'ramoverlay' "$BDIR/lib/preinit/81_gw040ns_overlay_guard"
if grep -qE 'jffs2reset|firstboot|mtd erase' "$BDIR/lib/preinit/81_gw040ns_overlay_guard"; then
	echo "[FAIL] 81_gw040ns_overlay_guard must NEVER erase /overlay automatically!" >&2
	exit 1
fi
echo "[PASS] 81_gw040ns_overlay_guard is strictly non-destructive"

# 6. Default firewall MUST keep flow_offloading_hw='0' and generic OLT profile
grep -q "flow_offloading_hw='0'" "$BDIR/etc/uci-defaults/99_gw040ns_defaults"
grep -q "olt_profile='generic'" "$BDIR/etc/uci-defaults/99_gw040ns_defaults"
echo "[PASS] First-boot defaults enforce flow_offloading_hw='0' and olt_profile='generic'"
