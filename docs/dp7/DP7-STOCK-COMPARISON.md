# DP7 — Stock VNPT G040E5 vs OpenWrt (DP6 + Proposed DP7)

> **No benchmark claim:** Neither firmware is claimed faster overall until A/B measurements are collected on the same modem, line, client, and server using `gw040ns-bench` (see [STOCK-COMPARISON.md](../STOCK-COMPARISON.md)).

| Subsystem / Feature | Stock VNPT `G040E5` (`4.4.115`) | OpenWrt DP6 (`6.18.54`) | DP7 Target Capability | Potential Advantage Over Stock | Evidence |
|---|---|---|---|---|---|
| **CPU SIMD (`VFPv4`/`NEON`)** | Disabled (`vfp_init` absent) | Disabled in `dp6`; **enabled in `feat/dp6-crypto` (`540ae071`)** | Enabled (`CONFIG_VFP`, `VFPv3`, `NEON`, `KERNEL_MODE_NEON`) | **Huge** for WireGuard, ChaCha20-Poly1305, AES-BS, GHASH-p8, OpenSSL | STOCK-VERIFIED, MODEL-VERIFIED |
| **HW Crypto (EIP-93v2)** | `crypto_k.ko` (IPsec ESP passthrough only) | Not mapped | `crypto-hw-eip93.ko` + DT (staged disabled on DP6-CRYPTO) | Upstream Crypto API (IPsec, OpenVPN CBC/SHA, TLS HMAC) with SW fallback | STOCK-VERIFIED, SOURCE-VERIFIED |
| **HW TRNG** | `ecnt_trng.ko` (`/proc/tc3162/7523_trng` debug only) | `airoha-trng.c` compiled in, DT node missing | `/dev/hwrng` live feed to kernel CRNG (after silicon IRQ verify) | Real continuous entropy for SSH/TLS/VPN vs stock debug-only proc | STOCK-VERIFIED, SOURCE-VERIFIED |
| **Hardware Watchdog** | `tcwdog` + `tc3162_watchdog_init` | **None enabled** (hang requires power-cycle) | `airoha_wdt.c` (max ~28 s, opt-in) | Parity + safe kernel hang recovery | STOCK-VERIFIED, SOURCE-VERIFIED |
| **PMU / `perf`** | DTS node `arm,cortex-a15-pmu` (no `perf` tools) | Missing in `en7523.dtsi` | Accurate PMU DT node + `perf` profiling | Better bottleneck visibility (cycles, cache misses, stalls) | STOCK-VERIFIED, HYPOTHESIS |
| **CPUFreq / AVS** | `CpuPower.ko` (manual `/proc/cpupower 0~3`, SMC AVS) | Fixed clock from BL2 | `airoha-cpufreq.c` (**no overclock**, pkgid-capped) | Dynamic idle power/heat savings (and safe rated max clock if below pkgid rating) | STOCK-VERIFIED, SOURCE-VERIFIED |
| **DRAMC Telemetry** | Bootloader `EN7523DRAMC V0.6` prints only | None | `airoha-dramc.c` read-only debugfs | Visibility into DDR type, rank config, real PLL data rate | STOCK-VERIFIED, SOURCE-VERIFIED |
| **Thermal Sensor** | `thermal.ko` CLI debug only (no throttling) | **Read-only `402-08`** (`95°C` hot trip) | Keep `402-08` (do **not** take buggy `airoha-linux` probe) | Already cleaner/safer than stock | SILICON-VERIFIED |
| **HSDMA (2 ch)** | `ecnt-hsdma.c` (`tc3162/hsdma_reg_dump`) | Not present | `airoha-hsdma.c` (optional DMA engine) | Potential async copy offload (low priority) | STOCK-VERIFIED, SOURCE-VERIFIED |
| **GDMA (8 ch)** | `GET_GDMA_*` / `SET_GDMA_CONFIG` (NPU ch0) | Not present | `airoha-gdma.c` (ch0/ch1 reserved for NPU, ch2–ch7 free) | Safe sharing with NPU + async copy | STOCK-VERIFIED, SOURCE-VERIFIED |
| **HW LRO** | `lro_lan.ko` + `lro_wan.ko` (used by `speedtest.ko`) | Partial LAN only | `airoha-linux` `NETIF_F_GRO_HW` (IPv4+IPv6 TCP, rings 11–14) | Lower CPU for local TCP endpoints/VPN/SMB/iperf3 | STOCK-VERIFIED, SOURCE-VERIFIED |
| **HW TSO v2 (PDMA)** | `tso2.ko` (`tso_v2.c`) | QDMA TX csum/SG/GSO | Optional `CONFIG_NET_AIROHA_TSO` (`EN7523_TDMA_RST`!) | Parity for local TCP TX (routed traffic bypassed by PPE) | STOCK-VERIFIED, SOURCE-VERIFIED |
| **IFC (Flow Classification)** | `ifc.ko` (LUT0/LUT1/VIP/UDF/DSCP/PBIT/IGMP/L4) | Not used | Minimal ARP/control-plane VIP + LRO steering | Protects ARP/DHCP/PPPoE/OMCI under flood | STOCK-VERIFIED, SOURCE-VERIFIED |
| **Switch MAC Limit & QoS** | `eth.ko` (`macMT7530SetPortMacLimit`, `SetQos*`, undecoded ACL) | Storm meter ineffective on silicon; `loop-guard.sh` SW | `0x200c+p*0x100` MAC limit + STP fix (`955-01`) | Prevents MAC table exhaustion; loop protection (stock has STP off!) | STOCK-VERIFIED, SILICON-VERIFIED |
| **Wi-Fi Upload Offload** | NPU + QDMA0 ring 6 + PPE | `wifi_up` (opt-in, 94.3–98.6% CPU bypass on silicon) | Keep & harden | Parity with stock on modern `6.18` kernel | SILICON-VERIFIED |
| **USB 3.0 xHCI** | `xhci@1fab0000` + `usb_phy@1fad0000` (if PCB wired) | Disabled | Enable **only** if PCB has connector/VBUS | Potential USB storage/modem if populated | STOCK-VERIFIED, EXTERNAL-BLOCKER |
| **UART2 / PWM** | `uart2@1fbf0300`, GPIO/LED control | UART2 disabled; no PWM | `8250_en7523.c` / `pwm-airoha.c` (low priority) | Hardware LED dimming / extra serial | SOURCE-VERIFIED |
| **PCM / ZSI / ISI / I2S / I2C Slave** | `ecnt-pcm`, `ecnt-i2s`, `ecnt_i2c_slave.ko` | Missing | Out of scope on GW040-NS (no SLIC/codec/slave wired) | N/A | STOCK-VERIFIED, EXTERNAL-BLOCKER |
| **Storage / `/mnt/ext`** | Single layout, no user packages | Two slots + Layout H `/mnt/ext` (`20.5 MiB` UBIFS) | Keep | Already exceeds stock | SILICON-VERIFIED |
| **Kernel & Security** | `4.4.115` (EOL, known CVEs, OOM panic) | `6.18.54` (patched `uhttpd`/`dnsmasq`/`mbedtls`/`procd`) | `6.18.x` | Already exceeds stock | SOURCE-VERIFIED |
