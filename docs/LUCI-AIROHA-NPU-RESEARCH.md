# Research: rchen14b/luci-app-airoha-npu vs EN7523 / GW040-NS

Research only. Nothing integrated, no overclock code taken. Repo examined at
`561263e` (cloned into a scratch dir, never executed). Labels: `VERIFIED-SRC`
(read in that repo or our tree), `VERIFIED-STOCK-RE` (stock EN7523 modules,
see `en7523-hw-acceleration.md`), `INFERRED`, `UNVERIFIED`. No `VERIFIED-HW`.

## 1. What the project is

LuCI dashboard for **AN7581 / AN7583** (README, `soc` detect in
`root/usr/libexec/rpcd/luci.airoha_npu`: compatible `airoha,an7583|en7583|an7581|en7581`
or HIR 0x0e/0x10 at `0x1fb00064`). Pieces: a 632-line POSIX-sh rpcd backend,
a 553-line `status.js` view, ACL and menu JSON. No kernel code.
EN7523 is not recognised: `airoha_soc()` returns `unknown`, and the PLL code
refuses to write there.

## 2. Backend data sources and EN7523 fit

| Source in the backend | What it reads | EN7523 / GW040-NS | Class |
|---|---|---|---|
| `/sys/bus/platform/drivers/airoha-npu`, DT `soc/npu@1e900000/firmware-name` (`rv32` entry), `strings` for a `TLB…` version, `/sys/kernel/debug/clk/npu`, `/proc/interrupts` `airoha-npu-wdt`, dmesg `reserved mem.*npu` | NPU load state, firmware, clock, cores | Stock EN7523 has `npu.ko` and `npu_rv32.bin`, but the firmware is Wi-Fi-only (RX/BA reorder), no PPE function (VERIFIED-STOCK-RE). Our v1.3 does not boot the NPU and has no `airoha-npu` driver or node `npu@1e900000`: the panel would show "not loaded" permanently. Stock DT node is `npu@1e800000` (`econet,ecnt-npu`). | Not compatible (always off). Could be hidden. |
| `/sys/kernel/debug/ppe/bind`, `/entries` (counts lines starting with hex) | bound/total flows | Our `airoha_ppe_debugfs.c` creates `entries`, `entries.json`, `bind` in `ppe->debugfs_dir` with line format `"%05x %s %7s … orig=… new=… eth=…"` (VERIFIED-SRC). The awk parser keys on `orig=`, `new=`, `eth=`: matches. Only caveat: the directory name must be `ppe`; the EN7523 build exposes the same upstream code path. Counts are only meaningful with HW NAT enabled. | Compatible, read-only. Best reuse candidate. |
| `/sys/kernel/debug/ieee80211/phy0/mt76/token_info`, `iw station dump` | WED/NPU token pool, per-band stats | Needs mt76 WED token debugfs. EN7523 has no WED path in v1.3 (`en7523-hw-acceleration.md` §4: stock DTS has `wed`/`wdma` at `0x1fa02000/0x1fa03000/0x1fa06000`, not implemented); MT7916 on this board is a PCIe card driven by mt76 without WED. | Not compatible now. |
| `devmem` of FE registers `0x1fb50xxx..0x1fb52xxx` | PSE queues, GDM1/2/4, CDM1/2 counters | Same FE base as ours (`0x1fb50000`). GDM counters follow the upstream layout used by our tree: `GDM_BASE(n)+0x104` (TX_OK) and `+0x148` (RX_OK), so GDM1 = `0x604`, GDM2 = `0x1604` (VERIFIED-SRC, `airoha_regs.h`). Most PSE-queue, CDM1/2 and GDM1/2 addresses also appear in the stock module register list used in section 4; GDM4 (`0x2604…`) is not used on EN7523 and part of the PSE-drop block `0x120..0x144` was not found. Field meaning on EN7523 is `UNVERIFIED`. | Partly compatible, needs per-register verification. |
| `devmem` PLL block `0x1fa201e0..0x1fa202b8`, `0x1efbe640/7c0` | CPU PLL / overclock | Different SoC map (AN7581/7583 ARMPLL via BL31). EN7523 is Cortex-A7 at its own PLL; none of these addresses are known for it. The kernel here has no cpufreq (`CONFIG_CPU_FREQ` not set) and no `/dev/mem`. | Not compatible. Not touched. |
| cpufreq sysfs (`policy0`) | governor, max freq | No cpufreq on our kernel. | Not compatible. |

## 3. HW NAT / PPE and H-01 relevance

- The repo is **read-only on the PPE**: it parses `entries`/`bind` and reads
  FE counters. It never touches `PPE_GLO_CFG`, FOE, GDM forwarding config or
  any flush path (VERIFIED-SRC: only `devmem addr` reads for FE; the only
  `devmem … 32` writes are in `clk_src_switch`, `pll_write_protect`,
  `configure_armpll`). So it cannot answer H-01 (late write-back, EN/BUSY,
  steering).
- It does offer useful **observability for the H-01 A/B** if ported:
  `CDM rx_hwf` vs `rx_cpu` counters show whether traffic goes through the
  PPE or the CPU path. For the H-01 measurement this is a second, independent
  view next to `tests/hw/h01-measure.sh`, which currently uses nft counters.
  On EN7523 the CDM counters live in the stock lists; whether `0x580..` has
  the same meaning as in AN7581 is `UNVERIFIED`.
- Risk: `devmem` reads of FE counters are side-effect-free only if the
  registers are not read-to-clear. Stock `fe_core` and upstream treat some
  GDM counters as clear-on-read in a few SoCs (`UNVERIFIED` on EN7523);
  a poller every 5 s could disturb a measurement. We would use the kernel
  debugfs (`en7523_accel`) instead, which is also what the safety tests
  cover.
- The dashboard has no concept of our fail-closed states (`fault`, `quiesced`,
  `init_err`, `gdm_redirected`, `late_writeback`, `ppe_mtu_regs`). Those would
  be new fields.

## 4. Evidence for the FE register comparison

Method (scratch only): extracted every `0x1f…` constant from the backend
(plus the loop-generated PSE queue/drop addresses) and matched it against a
list of register addresses collected from stock-module disassembly in an
earlier session (not re-derived for this note, so treat the match as a
hint, not a proof). Result: all
PSE-queue, CDM1/2 and GDM1/2 counter addresses present in the backend were
found; GDM4 and the PSE-drop block `0x120..0x144` mostly not. "Found" means
the stock modules touch the same address, not that the field layout is equal
(INFERRED).

## 5. Classification

| Class | Items |
|---|---|
| Compatible (read-only reuse) | RPC/ACL/menu skeleton; PPE `entries`/`bind` table view and bound/total count; FE counters for GDM1/GDM2/CDM1/CDM2 and PSE queues (after verification); theme-neutral view code (CSS variables, 5 s refresh). |
| Needs porting | SoC detection (`airoha,en7523`); drop NPU, WED token, WiFi band cards; replace `devmem` by a debugfs file (a kernel-side counter dump keeps `/dev/mem` off, which our image does not have); add GW040-NS items (GPON state, HW NAT mode from `gw040ns-accel`, engine/fault/quiesce, init_err, MTU regs); GDM naming (GDM1 LAN switch, GDM2 xPON/WAN); POSIX-sh to our busybox ash (no `strings`, `awk` is busybox). |
| Not compatible | NPU panel (firmware-name, TLB version, reserved mem, `airoha-npu-wdt`); WiFi token pool and per-band NPU/DMA badge; CPU frequency/governor/overclock (different SoC, no cpufreq, no `/dev/mem`, PLL addresses not known for EN7523); GDM4/USXGMII 10G cards. |

## 6. Recommendation

1. Do not install or merge the package. Overclock writes are out of scope and
   the backend would write PLL registers if it ever detected a match.
2. If a dashboard is wanted, write a small EN7523-specific read-only view
   fed by our debugfs (`en7523_accel`, `entries`, `bind`) and a kernel-side
   FE counter dump; reuse only layout ideas. License is Apache-2.0
   (LICENSE in repo), so copying structure needs attribution; nothing was
   copied here.
3. For H-01, the useful borrowed idea is "CDM HW-forwarded vs CPU path"
   counters as a second observable. Before relying on it, verify on silicon
   that those counters are not clear-on-read on EN7523 and what `0x580..`
   counts.
