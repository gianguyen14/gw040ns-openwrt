#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# v1.3.0-exp3: invariants of the experimental EN7523 PPE offload (950-40).
# HW NAT must be off by default, never persistent across boot, upstream only.
set -euo pipefail
# "! command" does not stop a script with set -e
no() { if "$@"; then echo "[FAIL] ${BASH_SOURCE[0]}:${BASH_LINENO[0]}: $*" >&2; exit 1; fi; }
cd "$(dirname "$0")/.."

B=overlay/target/linux/airoha/en7523/base-files
P=overlay/target/linux/airoha/patches-6.18/950-40-airoha-ppe-en7523-host-offload-gpon-gem-tcont.patch

# 1. Kernel defaults: master switch off, upstream-only direction parameter
grep -q '^+static bool en7523_hw_offload;$' "$P"
grep -q '^+static unsigned int en7523_gpon_dir = 1;$' "$P"
grep -q '^+	if (v & ~1U)$' "$P"
# 2. Downstream impossible: LAN ingress allow-list in replace()
grep -q 'airoha_eth_netdev_is_lan_gdm(eth, ndev)' "$P"
# 3. No binding without O5 / carrier; flush on link loss
grep -q 'return -ENETDOWN;' "$P"
grep -q 'if (was_up && !new_state.link)' "$P"
# 4. 64-byte FOE stride pinned
grep -q 'PPE_ENTRY_SIZE == 80' "$P"
grep -q 'static_assert(PPE_ENTRY_SIZE == 64);' "$P"
# 4b. Fail-closed engine gate (exp2): stop PPE_GLO_CFG_EN in atomic context,
#     synchronous verified wipe on disable, latched fault, re-wipe on enable
grep -q '^+static void airoha_ppe_en7523_quiesce(struct airoha_ppe \*ppe)$' "$P"
grep -q 'airoha_fe_clear(eth, REG_PPE_GLO_CFG(i),' "$P"
grep -q '^+		return airoha_ppe_en7523_sync_flush();$' "$P"
grep -q 'WRITE_ONCE(ppe->en7523_fault, true);' "$P"
grep -q 'READ_ONCE(ppe->en7523_quiesced)' "$P"
grep -q 'airoha_ppe_en7523_count_live(ppe)' "$P"
grep -q '^+		airoha_ppe_en7523_quiesce(ppe);$' "$P"
no grep -q 'airoha_ppe_en7523_schedule_flush' "$P"
# 4c. exp3 gate hardening: first start through the verified gate (hw_init
#     leaves EN off on EN7523), settle + re-verify, SRAM port self-test,
#     no flush work queued after deinit.
grep -q '^+		if (!airoha_is(eth, en7523))$' "$P"
grep -q '^+static bool airoha_ppe_en7523_sram_selftest(struct airoha_ppe \*ppe)$' "$P"
grep -q 'msleep(EN7523_PPE_SETTLE_MS);' "$P"
grep -q 'atomic64_inc(&ppe->en7523_stats.sram_selftest_fail);' "$P"
grep -q '^+	if (!ppe->en7523_dead)$' "$P"
grep -q '^+	eth->ppe->en7523_dead = true;$' "$P"
grep -q '^+		err = airoha_ppe_en7523_flush(ppe);$' "$P"
# 4d. exp4: PPPoE/VLAN/MAC netdev gate; global PPE pointer published only
#     after init cannot fail; notifier unregistered before the pointer clears
grep -q '^+static int airoha_ppe_en7523_netdev_event(struct notifier_block \*nb,$' "$P"
grep -q 'dev->type == ARPHRD_PPP || is_vlan_dev(dev)' "$P"
grep -q 'case NETDEV_GOING_DOWN:' "$P"
grep -q 'register_netdevice_notifier(&en7523_netdev_nb)' "$P"
grep -q 'unregister_netdevice_notifier(&en7523_netdev_nb);' "$P"
# the pointer is published after (not before) the notifier registration
r=$(grep -n 'register_netdevice_notifier(&en7523_netdev_nb)' "$P" | head -1 | cut -d: -f1)
w=$(grep -n '^+		WRITE_ONCE(en7523_ppe, ppe);$' "$P" | head -1 | cut -d: -f1)
[ -n "$r" ] && [ -n "$w" ] && [ "$r" -lt "$w" ]
# 4e. exp4: deinit stops the engine before the coherent table is freed;
#     a BUSY that is still set after the settle gap blocks the restart
grep -q 'airoha_ppe_en7523_engine_write(eth->ppe, false);' "$P"
grep -q '^+static bool airoha_ppe_en7523_busy(struct airoha_ppe \*ppe)$' "$P"
grep -q 'if (!live && airoha_ppe_en7523_busy(ppe)) {' "$P"
# 4f. exp4b: DESTROY of a bound flow stops the engine; the FOE table is freed
#     only when quiescence was proven (else leaked); diag trigger is guarded
grep -q '^+	airoha_ppe_en7523_flow_destroyed(eth, e);$' "$P"
grep -q '^+		quiesce(eth->ppe);$\|airoha_ppe_en7523_quiesce(eth->ppe);' "$P"
grep -q 'en7523_foe_buf.leak = true;' "$P"
grep -q 'if (en7523_foe_buf.leak)$' "$P"
# H-01: a proven stop keeps the table (never freed), a leaked one is refused
grep -q 'kept for reuse, not freed' "$P"
no grep -q '^+	dma_free_coherent(dev, en7523_foe_buf.size' "$P"
grep -q 'memset(en7523_foe_buf.cpu, 0, size);' "$P"
grep -q 'en7523_age_off' "$P"
no grep -q '^+	ppe->foe = dmam_alloc_coherent' "$P"
grep -q 'if (airoha_ppe_en7523_xpon_dev(eth))' "$P"
grep -q 'if (READ_ONCE(en7523_hw_offload))' "$P"
grep -q '"en7523_diag", 0600' "$P"
# the image configs carry tc (the preflight refuses without it)
grep -q '^CONFIG_PACKAGE_tc-tiny=y$' configs/gw040ns-full.config configs/gw040ns-ramboot.config
# 4g. exp5: the stop-sequence A/B knob is opt-in (default 0, never persistent),
#     the ingress is restored when the engine is left off, only a port still
#     holding our value is restored, and a leaked table is not re-allocated
grep -q '^+static unsigned int en7523_drain;$' "$P"
grep -q '^+static unsigned int en7523_drain_port = EN7523_DRAIN_PORT_AUTO;$' "$P"
grep -q 'if (!on && READ_ONCE(en7523_drain) == 1)' "$P"
grep -q 'engine left off: back to the v1.2.0 state' "$P"
grep -q 'EN7523_GDM_FQ_ALL(ppe->en7523_gdm_target\[i\])) {' "$P"
grep -q 'refusing to probe again, reboot needed' "$P"
no bash -c 'grep -rn '\''en7523_drain'\'' overlay/target/linux/airoha/en7523/base-files/etc/config/ 2>/dev/null | grep -q .'
# 4h. exp5: a PPE init failure must not take Ethernet down, but only when
#     the engine is proven stopped; the MTU lifecycle never programs 18
grep -q 'static bool airoha_ppe_en7523_isolate(struct airoha_ppe \*ppe)' "$P"
grep -q 'ppe->en7523_init_err = err;' "$P"
grep -q 'could not be proven stopped; probe fails, FOE table leaked' "$P"
grep -q 'err = -EOPNOTSUPP;	/\* PPE unavailable: CPU path \*/' "$P"
grep -q 'leave the$\|leave the register alone rather than invent a value' "$P"
no grep -q 'len = ETH_DATA_LEN' "$P"
# 4i. 950-41: every wipe switches PPE_TB_BASE with the engine off and reads it
#     back; a late write into the retired table latches the fault
D=overlay/target/linux/airoha/patches-6.18
P41=$(ls $D/950-41-*.patch); P42=$(ls $D/950-42-*.patch); P43=$(ls $D/950-43-*.patch); P44=$(ls $D/950-44-*.patch)
grep -q '^+	switch_err = airoha_ppe_en7523_switch_table(ppe);$' "$P41"
grep -q '^+		if (airoha_fe_rr(eth, REG_PPE_TB_BASE(i)) != base)$' "$P41"
grep -q '^+	if (switch_err)$' "$P41"
grep -q 'no memory for FOE table %d, HW NAT locked, Ethernet continues' "$P41"
no grep -q '^+.*dma_free_coherent' "$P41"
# 4j. 950-42: learned (UNBIND) slots bind, wiped flows are requeued
grep -q '^+		e = airoha_ppe_find_pending_flow_by_skb(ppe, skb);$' "$P42"
grep -q '^+		airoha_ppe_en7523_requeue_all(ppe);$' "$P42"
# 4k. WED: off by default, optional for Ethernet, EN7523 vendor values, no
#     free while DMA is not proven idle, no bind after detach, flush on
#     station removal, disabled in the RAM-boot device tree
F=overlay/target/linux/airoha/files/drivers/net/ethernet/airoha/airoha_wed.c
grep -q '^static unsigned int en7523_wed;$' "$F"
grep -q '!READ_ONCE(en7523_wed) || !try_module_get(THIS_MODULE)' "$F"
grep -q '^#define AIROHA_WED_EXT_INT_MASK_VENDOR	0x006f0013$' "$F"
for v in 0x66046620 0x62046220 0x65006400 0x61006000; do grep -q "$v" "$F"; done
grep -q 'wed_dead\[hw->index\] = true;' "$F"
[ "$(grep -c 'mtk_wed_free_tx_rings(dev);' "$F")" = 1 ]
awk '/^airoha_wed_op_stop/{f=1} f&&/airoha_wed_stop_flows/{a=NR} f&&/mtk_wed_stop\(dev\)/{exit !(a&&a<NR)}' "$F"
grep -q 'airoha_wed_flow_allowed(ring / 2)' "$P43"
no grep -q '^+.*goto error_wed_exit' "$P43"
grep -q 'mtk_wed_device_flow_flush(&mdev->mmio.wed, msta->wcid.idx);' overlay/package/kernel/mt76/patches/103-*.patch
[ "$(grep -A1 '^&wed[01] {' overlay/target/linux/airoha/dts/en7523-vnpt-gw040ns-ramboot.dts | grep -c 'status = "disabled"')" = 2 ]
no grep -rqE 'en7523_wed|wed_enable' "$B/etc"
# 4l. 950-44: all eight limit fields, from the smallest port MTU
grep -q '^+	for (i = 0; i < 8; i += 2)$' "$P44"
grep -q '^+				up = min(up, READ_ONCE(netdev->mtu));$' "$P44"
# the new patches leave optics, PLOAM and OMCI alone too
no grep -hqE '^\+\+\+ b/drivers/net/(ethernet/airoha/airoha_(xpon|ploam|gpon_omci)|optical)' "$P41" "$P42" "$P43" "$P44"

# 5. 950-40 must not touch optical / PLOAM / OMCI sources
no grep -qE '^\+\+\+ b/drivers/net/ethernet/airoha/airoha_(xpon|ploam|gpon_omci)\.c' "$P"

# 6. Userspace: no persistent enable, forced off at every boot before firewall
no grep -qE "option (enabled|gpon_downstream)" "$B/etc/config/gw040ns_accel"
grep -q '^START=18$' "$B/etc/init.d/gw040ns-accel"
# rc.common takes any value for "yes", also 0: procd then replaces start() and the
# script does nothing (v1.3.0-rc3: hw=1 stayed on after a reboot)
! grep -n '^USE_PROCD=0' "$B"/etc/init.d/* || { echo "FAIL USE_PROCD=0 turns procd on"; exit 1; }
grep -q 'gw040ns-accel apply boot' "$B/etc/init.d/gw040ns-accel"
no grep -q 'uget enabled' "$B/usr/sbin/gw040ns-accel"
grep -q 'wparam en7523_gpon_dir 1' "$B/usr/sbin/gw040ns-accel"
no grep -q 'en7523_gpon_dir [23]' "$B/usr/sbin/gw040ns-accel"
sh -n "$B/usr/sbin/gw040ns-accel"

# 7. Sandbox: "apply boot" forces the kernel switch and firewall offload off
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/params" "$T/bin"
echo Y > "$T/params/en7523_hw_offload"
echo 1 > "$T/fw_hw"
cat > "$T/bin/uci" <<'UCI'
#!/bin/sh
[ "$1" = -q ] && shift
case "$1" in
	get) case "$2" in *flow_offloading_hw) cat "$FW";; *) echo 1;; esac ;;
	set) case "$2" in *flow_offloading_hw=*) echo "${2#*=}" > "$FW";; esac ;;
esac
UCI
printf '#!/bin/sh\nexit 0\n' > "$T/bin/logger"
chmod +x "$T/bin/uci" "$T/bin/logger"
sed "s#^PARAMS=.*#PARAMS=$T/params#" "$B/usr/sbin/gw040ns-accel" > "$T/accel"
printf 'ready 0\nengine 0\nbound 0\nfault 0\n' > "$T/dbg"
FW="$T/fw_hw" GW040NS_ACCEL_DBG="$T/dbg" PATH="$T/bin:$PATH" sh "$T/accel" apply boot >/dev/null
[ "$(cat "$T/params/en7523_hw_offload")" = 0 ]
[ "$(cat "$T/fw_hw")" = 0 ]

echo "[PASS] EN7523 HW NAT: default off, non-persistent, upstream-only, O5-gated, fail-closed engine gate, 64-byte FOE, optical code untouched"
