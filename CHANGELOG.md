# Changelog

All notable changes to **VNPT iGate GW040-NS OpenWrt** are documented in this file.

## [Unreleased, for v1.2.1]

### Security
- **uhttpd 2026.11.05~93b05e0b:** code execution as root without a login through `/ubus` (GHSA-788h-w5m4-j5xv), blocked LuCI and CGI (GHSA-p2hf-3hpj-hfpc).
- dnsmasq, dropbear, mbedtls, openssl, procd, rpcd, odhcpd, busybox, hostapd, usteer, libiwinfo and ustream-ssl: the security fixes of OpenWrt up to 30 December 2026. See [docs/SECURITY-2026-12.md](docs/SECURITY-2026-12.md) for each of them and for what was left out.
- **Web interface:** a new installation refuses ports 80 and 443 from the WAN even when the WAN zone is opened.
- **Build:** `scripts/check-security.sh` refuses an image with one of these packages in an older version.

### Fixed
- **Settings lost at the next reboot, `jffs2: cannot read OOB ... error -74` (`960`, `961`):** JFFS2 put its clean marker into spare bytes of the W25N01KV that share an ECC codeword with the first page of the block (datasheet 7.2.4). It now uses the eight bytes without ECC, and one unreadable marker no longer makes the whole overlay unusable.
- **Settings of the first boot lost:** the overlay guard put a second RAM overlay on top of the normal one.
- **Settings lost after a power cut (fstools `900`, `901`):** an overlay that only lost a marker is no longer taken for empty; an overlay that cannot be mounted is left alone and reported.
- **Every upgrade reset the OLT profile, host name, time zone, flow offloading, packet steering and changed MAC addresses.** The first-boot script also runs after a sysupgrade; it now leaves alone what was taken over from the old system. An upgrade *to* v1.2.0 or older still resets them.
- **An inode leaked by every whiteout rename on JFFS2 (`962`).**
- **Bad blocks found at run time (`963`):** one block in sixteen that was marked bad while the system ran was still taken for good until the next boot.
- **`sysupgrade` while the overlay is in RAM** is refused.
- **Build:** the overlay now contains the mt76 changes the released images were built with, `configs/feeds.conf` pins the feeds, and a build that lost the device or its packages stops.

Tested on the QEMU twin with the v1.3.0 branch, not on hardware.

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
