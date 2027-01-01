# Wi-Fi hardware offload on EN7523: state and gates

Transmit offload through the WED is implemented and **off by default**. It has
been built, statically checked and compared with the vendor's register writes.
It has **not** run on a modem. Receive through the NPU is written, needs the vendor
firmware and has not run either (section 6).

Labels as elsewhere: VERIFIED-STOCK-RE, VERIFIED-SRC, INFERRED, BLOCKED.

## 1. What stock does (VERIFIED-STOCK-RE)

1. `hw_nat` (PPE) for Ethernet flows, with hooks for the Wi-Fi driver.
2. `mt_whnat` (WED/WDMA) for MT7916 **transmit**.
3. `npu` + `hostadpt` (RV32 NPU) for MT7916 **receive**, switched per radio by
   `NpuOffloadEn`.

## 2. What is in the tree

| Part | Where | Basis |
|---|---|---|
| WED v1 driver | `files/drivers/net/ethernet/airoha/airoha_wed.c` | `airoha_all` driver, EN7523 vendor values (`EN7523-WED-WDMA-REGMAP.md`) |
| Common WED glue, PPE to WDMA entries | patch `950-43` | mainline `mtk_wed` header and ops |
| mt76 build and station flush | mt76 patch `103` | the driver tested the MediaTek Kconfig symbol only |
| MT7916 behind a WED version 1: CTXD, TX flow control, 8-bit station number | mt76 patch `105`, kernel patch `950-53` | `hif_init_WFDMA` of the stock driver; seen to be needed on the GN630V |
| WED nodes | `en7523-vnpt-gw040ns.dts` | stock device tree; disabled in the RAM-boot tree |

Steps, each needs the one before:

| `airoha_eth.en7523_wed` | Effect |
|---|---|
| 0 (default) | mt76 cannot attach; same datapath as v1.2.0; no WED register is touched |
| 1 | with `mt7915e wed_enable=1`: the two data TX rings go through the WED, frames still come from the CPU |
| 2 | also lets the PPE bind routed LAN flows to a Wi-Fi station; needs `en7523_hw_offload=1` |

```sh
echo 1 > /sys/module/airoha_eth/parameters/en7523_wed
rmmod mt7915e; insmod mt7915e wed_enable=1     # Wi-Fi restarts
cat /sys/kernel/debug/wed1/txinfo                # rings and status
```

With the script: `gw040ns-accel set wed on` for step 1, then `set downstream on`, `set wdma on`
and `enable` for step 2. HW NAT has to be off while the Wi-Fi driver is loaded.

Back: `echo 0` to the parameter, reload `mt7915e` without the option. A reboot
does the same; nothing is stored.

## 3. Safety rules in the code

- A WED that fails to register is a warning. Ethernet and Wi-Fi come up anyway.
- Before stop, reset or detach, and when a station leaves, the flows to that WED
  are taken off the software lists, the PPE is stopped and the table wiped
  before it restarts. A reused station index never receives an old flow.
- A flow is only written to hardware while the WED allows it, checked again at
  the moment of the write.
- Rings and buffers are freed only when every WED and WDMA engine reports idle
  and the reset completes. Otherwise they are leaked and the WED is locked until
  reboot.
- Flows that leave bridged, with a VLAN tag or PPPoE, and every flow that enters from
  Wi-Fi, stay on the CPU. Flows from GPON need `en7523_gpon_dir` bit 1.

## 4. Open points

| Item | State |
|---|---|
| Everything above on silicon | BLOCKED |
| Interrupts with the WED in use | the GN630V saw 115,000 per second from RX bits left on in the WED mask; patch 104 takes the rings of the NPU out of both masks (VERIFIED-SRC); to be watched in runbook step W2 |
| `mt7915e` with WED on a 32-bit ARM kernel | builds; the WED driver runs in the twin with a stand-in for mt7915e (`hil_wed.py`) |
| GPON to Wi-Fi flows (the case that matters most) | not offered: the PPE accepts LAN ingress only (H-08) |
| Receive path (NPU) | see section 6; never run on hardware, the firmware is proprietary |

## 5. Not doing

No NPU firmware redistribution, no code from the vendor driver, no default-on
offload, no claim that Wi-Fi offload works until it has run on a modem.

## 6. Receive through the NPU

State: written and tested against a stand-in NPU (`tests/test_npu_driver.sh`), off,
`UNVERIFIED` on hardware. Three switches must be set on purpose: the `npu` node in the
device tree (`disabled`), the firmware files from the owner's own unit as
`/lib/firmware/airoha/en7523_npu_{rv32,data}.bin`, and `mt7915e npu_enable=1`.

- `airoha_npu_en7523.c` boots the four cores, sends the decoded Wi-Fi commands
  (`NPU-PROTOCOL-SPEC.md` §2.3) and drains the two host rings with NAPI.
- mt76 patch 104: the NPU gets the RX data rings of both bands of a MT7916. Stations,
  block ack sessions and BAR frames are passed on; station numbers stay below 256 because the
  block ack command has 8 bits for them. The rings of mt76 stay allocated: any reset
  of the DMA stops the NPU and goes back to them.
- The command numbers, the PCIe port type (3 on this board) and the two buffers follow
  the handlers in the firmware (`NPU-PROTOCOL-SPEC.md` §2.3). The first version of the
  driver used the numbers of the GPL enum and would have failed on hardware.
- The firmware owns TX ring 6 of the LAN QDMA. With the NPU node enabled the Ethernet
  driver does not queue to that ring (`950-52`); without it nothing changes.
- Every frame goes to the host (set 3, for both groups of interfaces). The PPE takes LAN ingress only
  (H-08), and frames must not reach it past the firewall through the NPU. The gain
  is limited to what the NPU does before that: ring handling and reordering.
- A mailbox timeout means the NPU is out of control: it is not used again before a
  reboot, nothing it has seen is freed, and mt76 does a full reset.

Open: that clearing the core enable bits ends every
access to memory is `UNVERIFIED` (hence nothing is freed); the frame format in the
host ring (MT7916 RX descriptor first) is `INFERRED`.
