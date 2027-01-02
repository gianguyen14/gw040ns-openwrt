# DP7.3 — NPU Datapath & Full EN7523 Acceleration Interaction Audit

Sources: `npu_rv32.bin` (`0x840002f4..0x84005d98`), `OpenNPU` (`src/platform/en7523/{wifi_rx.c,wifi_ba.c,qdma.c,host.c,ppe.c,rx_schedule.c}`), `airoha_npu_en7523.c`, and DP5/DP7.2 silicon evidence.

---

## 1. End-to-End Wi-Fi Upload vs Download Architecture (`STOCK-VERIFIED`, `SILICON-VERIFIED`)

```
[WIFI -> WAN UPLOAD — NPU IN PATH (SILICON-VERIFIED IN DP5)]
  MT7916 RX DMA
    --(PCIe inbound SRAM window 0x1fa90030..3c -> 0x1e800000..0x1e80c020)-->
  NPU Harts 1 (5G) & 2 (2.4G): RXD parse + 802.11 BA reorder (5,600 buf IDs in 22 MiB 0x85000000 + 2 MiB BA 0x86600000)
    --[Fast path: translated 802.3 & !force_to_cpu]-->
      NPU Hart 3 -> QDMA0 TX Ring 6 (0x1fb541c0) -> PPE (FOE bind) -> QDMA1 -> GPON MAC (GEM/TCONT/VLAN/PPPoE)
    --[Slow path: untranslated / 4-addr mesh / PPE punt / force_to_cpu]-->
      NPU Hart 3 -> Host Adaptor RX ring (0x1ec0d180, 512 x 16B desc, 3500 B page_pool bufs) -> ARM CPU mt7915e/NAPI

[GPON WAN -> WIFI DOWNLOAD — NPU NOT IN PATH (STOCK-VERIFIED, SILICON-VERIFIED)]
  GPON MAC -> QDMA1 -> PPE (FOE bound_gpon_downstream) -> WED0/WED1 (0x1fa02000/0x1fa03000)
    -> WDMA0/WDMA1 (0x1fa06000/0x1fa06400) -> MT7916 TX DMA (direct PCIe)
```

---

## 2. Descriptor Formats & Buffer Ownership (`STOCK-VERIFIED`, `SOURCE-VERIFIED`)

1. **QDMA0 TX Ring 6 Descriptor (`32 B`, `struct qdesc` in `qdma.c:12` & `npu_rv32.bin` @ `0x84002f88`):**
   - `1,024` descriptors (`ring[0..1023]`, `active` tail reserved, `1,023` free slots).
   - Fields: `{r0, ctrl, addr, next, msg0, msg1, r6, r7}`; `ctrl` bit 31 = `DONE` (1 = CPU/NPU owns), bit 30 = `DROP/LAST`.
   - Completion returns via **QDMA0 TX IRQ queue 1** (`0x1fb54048/4c/68/6c`, `1,024` entries); PPE buffer recycling uses FE `0x1fb50190 = 0x40`, `0x1fb50fe4` (FIFO count), `0x1fb50fe8` (`0x1b190100` return config).
2. **Host Adaptor Delivery Descriptor (`16 B`, `struct npu_rx_desc` in `airoha_npu_en7523.c:132-143`):**
   - `512` descriptors per band (`NPU_RX_RING_SIZE = 512`), `3,500 B` buffer (`NPU_RX_BUF_LEN`) + `64 B` headroom (`<= 4,096 B` page).
   - Fields: `ctrl` (`BIT(0)` = DONE, `BITS[13:1]` = seg len, `BITS[26:14]` = total len, `BIT(27)` = LAST), `info` (`BITS[27:25]` = fragment number `1..8`, low bits = PPE FOE hash/CRSN metadata), `addr` (DMA buf phys), `cookie`.
3. **Wi-Fi RX Descriptor Ring (MT7916 -> NPU Packet SRAM):**
   - `1,536` descriptors per band (`KITE_RX_RING_LAST = 1535`), `16 B` each = `24 KiB` (`0x6000`) per band, placed inside `0x1e800000..0x1e806000` and `0x1e806020..0x1e80c020` and exposed to MT7916 via `0x1fa90030..0x1fa9003c`.
   - Buffers come from the `22 MiB` DRAM pool (`0x85000000..0x865fffff`, `5,600` slots × `4 KiB` = `21.875 MiB`!).

---

## 3. Can GPON-to-Wi-Fi Download Acceleration Be Improved via Existing NPU Capabilities? (`STOCK-VERIFIED` Answer: **NO**)

- **Direct binary proof:** `npu_rv32.bin` (`60,552 B`, `179` functions) contains **ZERO** references to WED (`0x1fa02000`/`0x1fa03000`), WDMA (`0x1fa06000`/`0x1fa06400`), or Wi-Fi TX rings (`HOSTADPT_IN_*` is unused on EN7523).
- **Why:** On EN7523, GPON -> Wi-Fi download is **already hardware-offloaded directly by PPE + WED v1 + WDMA** (measured at **564 Mbps** on GW040-NS DP5.6). Putting RV32 NPU software in front of WED/WDMA would **add latency and reduce throughput**, not improve it.
- **Where download *can* still be improved (outside NPU):**
  - Non-offloaded CPU->Wi-Fi traffic (e.g., VPN/WireGuard/mesh/IPv6): **VFPv4/NEON (`feat/dp6-crypto`) + EIP-93v2 + HW TSO v2 + HW LRO (LAN-first)** (see DP6/DP7.1).

---

## 4. Does Stock `npu_rv32.bin` Expose Any Unused Acceleration Functions? (`STOCK-VERIFIED`)

Comparing all 12 `SET` and 4 `GET` commands in stock `npu_rv32.bin` (`rv32_andes_study.py:26-46`) against `airoha_npu_en7523.c:101-113`:

| Stock Command | Used by `airoha_npu_en7523.c`? | Utility Assessment |
|---|---|---|
| `SET 0, 1, 3, 4, 5, 6, 8, 9, 12, 14` & `GET 4` | **Yes** | Full active Wi-Fi RX + BA + PPE upload path |
| `SET 11` (`PCIE_LINK_STATE`) & `SET 13` (`ERROR_RETRY_TIMES`) | No | Link-down notification / retry tuning only; no new offload path |
| `GET 2` (`COUNTER`), `GET 3` (`DBG_COUNTER`), `GET 5` (`WCID_DBG_COUNTER`) | No | **Read-only diagnostic counters** (per-band & per-WCID NPU stats) — useful for debugfs telemetry, not new datapath acceleration |
| PPE Slot 5 (`0x1fb50f1c`/`0x1fb50f20` SRAM sync) | Host handles directly | EN7523 host driver already manages PPE DRAM/SRAM directly |
| Tunnel / IPsec / Crypto / TR471 / DBA / L4S | **Absent in stock `npu_rv32.bin`** | **0 strings/handlers** in `npu_rv32.bin` |

**Conclusion:** OpenWrt (`airoha_npu_en7523.c` + DP5 `wifi_up`) **already exercises 100% of the datapath acceleration present in stock `npu_rv32.bin`**. The only unused host-callable functionality in stock firmware is read-only diagnostic counters (`GET 2/3/5`).
