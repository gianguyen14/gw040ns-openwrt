# Changelog

All notable changes to **VNPT iGate GW040-NS OpenWrt** are documented in this file.

## [v1.3.0-rc1] - not released, not run on hardware

### Fixed
- **GPON, short signal loss (`950-45`):** the duplicate filter could drop every Popup copy, and the ONU went through a full activation instead of returning to O5.
- **Overlay read errors:** fstools falls back to a RAM overlay when JFFS2 cannot be mounted (for example `-74`), never erases NAND, and the fallback is reported.
- **Build:** the overlay now contains the mt76 LED and EEPROM changes the released images were built with, and `configs/feeds.conf` pins the feeds.

### Experimental (off by default, off after every boot)
- **PPE hardware NAT, LAN to GPON (`950-40` to `950-44`):** fail-closed engine gate, a ring of FOE tables against late write-back, flows bind to learned slots and come back after a wipe, MTU limits that hold for both readings of the registers.
- **Wi-Fi transmit through the WED (`950-43`):** `airoha_eth.en7523_wed` and `mt7915e wed_enable`, both 0.

### Added
- `gw040ns-silicon`: one read-mostly evidence run with stop conditions; MAC addresses and serial numbers are masked.

## [v1.2.0-gw040ns]

### Added
- **RCU O(1) GPON Service Classifier (`950-37`):** Replaced `spin_lock_bh(&xpon_service_lock)` + 256-slot linear scan on TX with an immutable RCU `vid_map[0..4095]` lookup table, compact active slow-path, and locked OOM fallback.
- **Per-CPU Lockless xPON Stats (`950-38`):** Migrated 25 hot-path TX counters to `devm_netdev_alloc_pcpu_stats()` (`u64_stats_sync`), eliminating `atomic64_t` contention on 32-bit ARMv7.
- **Exact-Length QDMA RX DMA Sync (`950-39`):** Syncs only the actual received packet length in `dma_sync_single_for_cpu()`, cutting ~90% unnecessary cache invalidations on small packets/TCP ACKs.
- **Dynamic SMP IRQ Affinity:** `gw040ns-gpon-guard` pins `airoha_eth.0` / `airoha_eth.4` IRQs to CPU1, separated from `mt7915e` Wi-Fi on CPU0.

## [v1.1.3-exp1-gw040ns]

### Fixed
- **WAN BQL Minimum 32 KiB (`950-35`):** Set `limit_min = 32768` across all 8 GPON WAN TX subqueues (fixing DQL collapsing to `3036 B` and throttling Wi-Fi upload at ~130 Mbps), isolated OMCI frames with `skip_bql`, fixed `airoha_qdma_wake_netdev_txqs()` not to bypass `STACK_XOFF`, and added `dma_wmb()` before doorbell writes.
- **Per-Subqueue TX Completion Batching (`950-36`):** Batches `netdev_tx_completed_queue()` per Linux TX subqueue per NAPI poll and moves `napi_consume_skb()` outside `q->lock`.

## [v1.1.2-gw040ns]

### Fixed
- **GPON S1 Sleep Window (`950-32`):** Initialized `GPON_SLEEP_CNT=0xffffffff` and `GPON_SLEEP_GLB_CFG BIT(30)` to match stock firmware.
- **WAN Egress trTCM (`950-33`):** Fixed EN7523 token bucket shift units (`1024 << shift`: `CBS=5`, `PBS=6`).
- **QDMA/PSE Diagnostics (`950-34`):** Exposed 6 read-only QDMA congestion & PSE buffer registers via `ethtool -S eth1`.
- **Hardware Flowtable Deadlock (`950-31`):** Rejected `TC_SETUP_BLOCK` / `TC_SETUP_FT` (`-EOPNOTSUPP`) on `eth1` (GPON WAN) to prevent `nft` D-state deadlocks.
- **OMCI Class 171 VLAN Isolation (`950-29`, `950-30`):** Disabled HW GRO by default on QDMA1 EN7523 and prevented VLAN mapping leaks across GEM ports.

## [v1.0.x]

### Added
- **Initial EN7523 + EN7571 OpenWrt Port:** Dual-Slot A/B MTD layout (`tclinux` read-only, Slot B `30 MiB` `HDR2`+FIT), `mt7916` AX3000 DBDC Wi-Fi 6 (`+0x4c000` EEPROM), `mt7530` GbE DSA, `gw040ns-gpon-guard` (`START=99` with 15s crash-sentinel), R9/R10 fail-closed optical safety, and `gw040ns-validate` (`PASS=9, WARN=0, FAIL=0`).
