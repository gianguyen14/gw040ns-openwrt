# Wi-Fi hardware offload on EN7523: design and gates

Status: design only. No driver code for WED/NPU has been written, because the
facts below that a driver needs are not all known and nothing can be run on
silicon. Labels as elsewhere: VERIFIED-STOCK-RE, VERIFIED-SRC, INFERRED,
UNVERIFIED, BLOCKED.

## 1. What stock does (VERIFIED-STOCK-RE)

For the GW040 profile (`en7523-hw-nat-re.md` §13) three engines run together:

1. `hw_nat` (PPE) for Ethernet flows, with hooks that Wi-Fi code calls.
2. `mt_whnat` (WED/WDMA) for MT7916 **TX** offload (`WLAN_MT7916_TXOFFLOAD`).
3. `npu` + `hostadpt` (RV32 NPU) for Wi-Fi **RX** offload: MT7916 RX rings,
   Block-Ack reordering, station table (`NPU-PROTOCOL-SPEC.md`), switched per
   radio by `NpuOffloadEn` -> `/proc/npu_offload_5G`.

## 2. What can be reused from upstream

| Part | Reuse | Basis |
|---|---|---|
| WED reset order and bits (RESET, GLO_CFG, WDMA_GLO_CFG, WDMA RESET_IDX, CTRL enables) | mainline `mtk_wed` logic | stock reset path matches bit for bit (`EN7523-WED-WDMA-REGMAP.md`) |
| WED/WDMA register offsets | 11/72 and 3/20 names equal, 23/72 offsets present | partial: stock has registers Linux does not name |
| MT7916 mac80211 driver (`mt76`, `mt7915` family) | yes, as the radio driver | upstream |
| `mtk_wed` core itself | no, not directly | it is tied to `mtk_eth_soc` (device, PPE, reset) and has no Airoha compatible in 6.18 |
| NPU firmware loader/mailbox | no | proprietary firmware; only the host interface is decoded |

## 3. What is missing (each blocks implementation)

| Item | State |
|---|---|
| WED and WDMA MMIO base addresses and IRQs on EN7523 | UNVERIFIED (not yet taken from the stock DT / `whnat` probe) |
| WED token/buffer-manager layout (TX BM, TXD/TXP format for MT7916 on this SoC) | UNDECODED |
| PCIe window/coherency handling of the WDMA rings on this SoC | UNVERIFIED |
| NPU response format, IRQ, DMA rings | UNDECODED |
| Any silicon observation | none (S0/S1 in `SILICON-SESSION-RUNBOOK.md`) |

## 4. Plan once the blockers move

1. Read-only first: S0 on a stock unit gives WED/WDMA/NPU register readbacks
   and the DT nodes; no code before that.
2. Step A (WED only, TX): an Airoha front end that provides the
   `mtk_wed`-style device (base addresses, reset, IRQ) and reuses the reset
   and ring code. Feature gate: a module parameter and a Kconfig symbol,
   default off; with the gate off the MT7916 uses the plain PCIe datapath
   exactly as in v1.2.0 (no WED node probed).
3. Step B (NPU RX): only after the NPU response format is decoded; same gate
   discipline; the NPU is never started unless the gate is set, and the boot
   path keeps the existing "never start cores without firmware" refusal.
4. Teardown: gate off or module remove must reset WED with the sequence of
   `EN7523-WED-WDMA-REGMAP.md` (WDMA RX reset, WED reset bits, then free rings)
   before any DMA memory is released, and never free a ring whose reset did
   not complete (same rule as the PPE FOE table: keep or leak, never free).
5. Tests: W=1 build, static checks, a twin model of the WED reset sequence
   (MODEL-TESTED), then the silicon steps. A benchmark result is not an
   acceptance criterion; absence of oops, leak and stale DMA is.

## 5. Not doing

No NPU firmware redistribution, no code derived from the vendor driver, no
default-on offload, and no claim that Wi-Fi offload works until it has run on
a modem.
