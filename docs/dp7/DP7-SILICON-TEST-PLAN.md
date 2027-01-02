# DP7 — Silicon Test Plan (GW040-NS)

Every test below specifies **preconditions**, **command/method**, **PASS**, **FAIL**, and **rollback**. Always verify `OMCI state: 5`, `bosa-alarms: 0`, `pppoe-wan` UP, and `Wi-Fi` clients healthy before and after each step.

| Test ID | Target Block | Precondition | Method (Read-Only First) | PASS Criteria | FAIL Criteria | Rollback |
|---|---|---|---|---|---|---|
| **T01** | CPU VFPv4 / NEON & `ID_ISAR5` | Image built from `feat/dp6-crypto` | `gw040ns-crypto-bench --info-only && gw040ns-crypto-bench --seconds 3` | `/proc/cpuinfo` contains `vfp vfpv3 vfpv4 vfpd32 neon`; SHA-256 & AES-128-CBC KAT `PASS`; `/proc/crypto` shows `aes-neonbs`, `aes-arm`, `ghash-ce` `selftest=passed`; throughput > `aes-generic` baseline | Missing `neon`, kernel oops/und-instr, KAT FAIL, or GPON/Wi-Fi regression | Boot previous Slot / flash DP5.6+Layout H |
| **T02** | PMU (`perf`) | Wave 1 PMU DT enabled | `perf stat -e cycles,instructions,cache-misses,bus-cycles sleep 5` (after checking `dmesg \| grep pmu`) | PMU binds cleanly, non-zero realistic counts, no IRQ storm | Probe failure, 0 counts, or spurious PPI 7 storm | Remove `pmu` node |
| **T03** | DRAMC / DDRPHY | Wave 1 DRAMC enabled | Read sysfs/debugfs DDR type, rank config, rank size, PLL data rate | Matches physical RAM size and BL2 DDR1600/1866/2133 | Wrong size, hang, or unexpected MMIO fault | Disable `dramc`/`ddrphy` nodes |
| **T04** | Package ID & CPU clock | Read-only SCU/sysfs | Read `GET_PACKAGE_ID` / `clk_summary` (`cpu`, `bus`, `emi`, `npu`, `crypto`, `spi`) | Identifies exact SKU (`EN7523GU/DU/DT/DTM/SU/GTH/GTS`) and current freq | Unknown pkgid or clock mismatch | Keep CPUFreq disabled |
| **T05** | Hardware Watchdog | Wave 2 `airoha_wdt` enabled (`nowayout=0`) | 1) Normal pet test (`ubus`/`procd` 5 min); 2) Verify clean close (`V`); 3) Controlled `sysrq-c` or stop petting in isolated test | System stays up when petted; auto-reboots within ~28 s when unpetted; returns to O5 + PPPoE | Spurious reboot while healthy, or fails to reset after 35 s | Disable `watchdog` node / stop service |
| **T06** | TRNG (`0x1faa1000`) | Timeout bounded to `<= 1 s` | Enable `rng@1faa1000` in test image; read 1 MiB from `/dev/hwrng`; run `rngtest` / byte-entropy check | `rng_available` lists `1faa1000.rng`; zero timeouts; passes FIPS 140-2 statistical checks | Timeout waiting for health-check IRQ, stuck bytes, or all-0/all-FF | Revert `status = "disabled"` |
| **T07** | EIP-93v2 (`0x1fb70000`) | Read-only reg check first | Verify `0x1fc & 0xff == 0x5d`, read `0x1f4`/`0x1f8`/`0x1cc`; then load `crypto-hw-eip93.ko` + `tcrypt mode=200` + IPsec/OpenVPN test | All KATs PASS; zero ring/DMA errors; CPU drops vs SW on packets > 512 B | Revision != `0x5d`, endian mismatch, KAT FAIL, or DMA error/hang | `rmmod crypto-hw-eip93`, revert `status = "disabled"` |
| **T08** | GDMA (`ch2..ch7`) + NPU coexistence | NPU + `wifi_up` active | Verify `ch0` & `ch1` skipped, global reset skipped; run `dmatest` on `ch2..ch7` while running Wi-Fi speedtest | `dmatest` 0 errors; `airoha_npu` `dead=0`, `mbox_timeout=0`, `wifi_up` bypass unaffected | Any NPU timeout, packet corruption, or `dmatest` fail | Remove `gdma` node / `rmmod` |
| **T09** | HSDMA (`ch0..ch1`) | Normal idle + Wi-Fi load | Run `dmatest` on `hsdma` ch0/ch1; measure concurrent PPE/Wi-Fi throughput | 0 errors; no sustained throughput drop | Bus stall, DMA error, or >5% throughput loss | Remove `hsdma` node / `rmmod` |
| **T10** | HW LRO (LAN first) | Default OFF; enabled via ethtool | `iperf3` TCP v4/v6 to modem LAN endpoint; verify OMCI `state: 5` + `rx-dropped: 0` | Lower CPU/pkt on local TCP RX; 0 corruption; OMCI unaffected | Packet drop, O5 flap, or OMCI error | `ethtool -K ... gro-hw off` |
| **T11** | HW TSO v2 (`tdma` reset) | DTS has `"tdma"` = `EN7523_TDMA_RST` | `iperf3` TX from modem; toggle `link down/up` on WAN/LAN 5 times | 0 LAN queue lockups; TX ring drains cleanly | LAN drops after link bounce (= wrong reset!) | Disable `CONFIG_NET_AIROHA_TSO` |
| **T12** | Switch MAC limit | Opt-in on single LAN port | Set limit=2 on test port, send 5 src MACs, check FDB count & ping | FDB caps at 2; existing hosts stay reachable; other ports unaffected | Blocks CPU/other ports or drops ARP/DHCP | Set limit=0 (`0xfff`) |
| **T13** | CPUFreq (pkgid-capped) | **Only after T04 confirms SKU** | Test `ondemand`/`schedutil` within stock/rated bounds (no overclock); 15-min soak + thermal check | Freq scales cleanly, temp drops at idle, zero hangs, O5 intact | Freeze, reboot, thermal spike, or timer/WDT drift | Fix freq at BL2 boot rate, disable `cpufreq` |
| **T14** | Stock vs OpenWrt A/B | Both slots healthy | `gw040ns-bench run` order A-B-B-A (same client/band/server/duration) | Reproducible numbers saved for throughput, CPU%, IRQ%, temp, latency | Incomplete or mismatched conditions | N/A (measurement only) |

## Stop / Abort Conditions
Abort immediately and roll back to the previous image/setting if **any** occur:
- `OMCI state != 5` or `bosa-alarms != 0`
- `PPE fault != 0` or `npu dead != 0`
- Kernel `BUG:`, `WARNING:`, `Oops`, or unexplained reboot
- `bad_blocks > 0` or `ecc_failures > 0` on NAND
- SoC temperature > `85°C` sustained during test
