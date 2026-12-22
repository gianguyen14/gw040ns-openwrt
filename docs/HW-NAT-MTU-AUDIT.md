# PPE egress MTU: audit of "Setting PPE 0 MTU for index 2 to 18"

Labels: `VERIFIED-SRC` (read in the tree), `VERIFIED-STOCK-RE` (stock
`hw_nat.ko` instructions), `MODEL-TESTED`, `UNVERIFIED`. Nothing here is
`VERIFIED-HW`.

## 1. What writes the register

`REG_PPE_MTU(ppe, n)` = PPE base + 0x304 + (n/2)*4, two 14-bit fields per word
(`FP_EGRESS_MTU_MASK(n)`). Writer: `airoha_ppe_set_mtu(dev)` only
(`VERIFIED-SRC`). Call sites:

| Call site | When | Running-netdev state |
|---|---|---|
| `airoha_dev_set_mtu()` <- `airoha_dev_open()` | port brought up | the device being opened is counted (users/up) |
| `airoha_dev_set_mtu()` <- `airoha_dev_change_mtu()` | only `if (port->users)` | running |
| `airoha_dev_set_mtu()` <- `airoha_enable_qos_for_gdm34()` / `airoha_disable_qos_for_gdm34()` | GDM3/GDM4 QoS channel setup (not the GDM2 WAN) | n/a for GW040-NS |
| `airoha_dev_stop()` | other users remain | remaining running devices |
| `airoha_ppe_hw_init()` | **first offload request** (`airoha_ppe_offload_setup`, lazy on EN7523), loops over every device of every port | whatever it is at that moment |

Not call sites: PPPoE reconnect, VLAN changes, GPON O5/O7 transitions, and
the flow-offload enable itself. They never touch this register
(`VERIFIED-SRC`; the gate stops the engine on them, it does not reprogram MTU).

## 2. The defect

`len` starts at 0, adds only `netif_running()` devices, then
`len += VLAN_ETH_HLEN (18)`. A port with no running netdev therefore gets
**18**. `hw_init` is the only path that reaches it for a port that is down
(the HIL log: eth1 down when the diag initialised the PPE). The twin's analysis
agrees with this reading (`VERIFIED-SRC`).

Does 18 exist when HW NAT is really active? Only if the first offload request
arrives while the WAN port is down, and the port is not re-programmed before
the first bound flow. Flows to a down egress device are not created, and
`airoha_dev_open()` reprograms the port, so in the normal order (WAN up,
GPON O5, then enable) the value is correct. It is still a latent defect: a
stale 18 on a port that later carries offloaded traffic would make every
bound frame "exceed MTU" (stock string "Hit bind and exceed MTU"), i.e. the
hardware would punt to the CPU and HW NAT would silently do nothing. That is a
loss of function, not stale forwarding.

`airoha_eth_xpon_control_start()` does not call `airoha_ppe_set_mtu()`. If
the GDM2 netdev is only ever driven through the xPON control path and never
opened, the register keeps what `hw_init` wrote: 18 before the fix, the
configured MTU after it. That is the case where the defect could survive into
a running system (`VERIFIED-SRC`; whether the production setup ever leaves eth1
unopened is not known from the source).

## 3. What the register means (what is and is not known)

Stock `hw_nat.ko`:

- `PpeSetMtu(mtu)` (`0x7c0`) writes PPE+0x30c = `mtu | (mtu+4)<<16`,
  +0x310 = `(mtu+8) | (mtu+12)<<16`, +0x314 = `mtu+16`.
- `PpeSetLargePktSupport` (`0x818`) writes the same registers with
  2000, 2004, ... 2016; on HIR 12 it writes +0x304..+0x310 (2000..2028).
- The dump names are `PPE_MTU_DRP`, `PPE_MTU_VLYR_0..3`.
- Correction (exp6b): EN7523 is HIR 12 (`en7523-hw-nat-re.md` §4), so
  `PpeSetLargePktSupport` does write +0x304..+0x310 there (nine fields,
  2000 + 4*index), the same start as upstream's array. `PpeSetMtu` alone
  (always the +0x30c.. block) never touches +0x304/+0x308. Those writes are
  effective: the `sub 0x81000000` form is a load-time-patched
  `__phys_to_virt()` (RE doc §9), so the earlier reading H-C is refuted.
- Step of 4 between fields matches one VLAN tag per field ("VLYR" = VLAN
  layers), not one field per output port.

Upstream (`airoha_ppe_set_mtu`) indexes the fields by GDM port number
(index 1, 2, 7) and programs `mtu + VLAN_ETH_HLEN`. For EN7523 the port
mapping is therefore **UNVERIFIED**: upstream writes fields 1 and 2 (words
+0x304 and +0x308), stock programs fields 4..8 (+0x30c..+0x314) and
describes them as per-VLAN-layer limits. Which of them the EN7523 PPE
consults, and whether the value counts the FCS, is not established. This is
why no constant (1500, 1518) is written by the fix.

L2 overhead notes (`VERIFIED-SRC` for the driver, `INFERRED` for hardware):
`REG_WAN_MTU0` is set separately in `airoha_dev_set_mtu()` for non-LAN ports
from `mtu + ETH_HLEN + 2*VLAN_HLEN + 8 (PPPoE) + ETH_FCS_LEN`, so the WAN
path already accounts for two VLAN tags and PPPoE. The GEM/xPON header is
added by the xPON MAC after QDMA and is not part of the PPE limit
(`INFERRED`).

## 4. Fix (950-40, item 15) and what it does not claim

- `airoha_ppe_set_mtu()` on EN7523: if no device of the port is running, use
  the configured `netdev->mtu` of its devices (still `+ VLAN_ETH_HLEN`, as
  upstream); if the port has no device, write nothing. No literal 1500/1518.
- Open, change_mtu (while up) and stop are unchanged and keep
  the value current as the port changes state.
- debugfs `en7523_accel` dumps the five registers (`ppe_mtu_regs`) so the
  RAM-boot/lab run records the reset defaults and what the driver wrote.
- Not claimed: that fields 1/2 are the ones EN7523 uses. If the dump shows the
  hardware only reacts to +0x30c..+0x314, the next step is a driver change
  following stock's layout; that needs the measurement first.

## 5. Tests

`PPE-MTU-01` documents the old behaviour (18 at init with eth1 down);
`PPE-MTU-02` (`MODEL-TESTED`) replays: init with eth1 down, UP, MTU change,
down + change (no write), reopen, PPPoE frame fit. They model the driver
lifecycle only, not what the hardware does with the value.

## 4. Two readings of the register block (exp5c)

See `docs/en7523-hw-nat-re.md` §10. H-A (per VLAN layer, +4 per tag) and H-B
(per egress fport, upstream indexing) both fit what stock writes; the code
does not separate them. The driver follows H-B. A silicon test that writes
distinct values per field and sends 0/1/2-tag frames through a bound flow
would decide. `UNVERIFIED`.
