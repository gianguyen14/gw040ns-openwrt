# DP6-CRYPTO: EN7523 CPU SIMD, Hardware Crypto, TRNG, and AArch64 Audit

Baseline: `feat/v1.4.0-dp6` (`5719107f8eb35afe922700894bf4b84694f049a152ab1f617f592df5834566ac`).
Target device: VNPT iGate GW040-NS (Airoha/EcoNet EN7523, dual Cortex-A53 r0p4, `MIDR 0x410fd034`, Linux `6.18.54` AArch32).

Evidence labels follow [EVIDENCE.md](../EVIDENCE.md): **SOURCE-VERIFIED** (source/Kconfig/binary disassembly), **MODEL-VERIFIED** (QEMU/offline test), **SILICON-VERIFIED** (observed on physical GW040-NS), and **EXTERNAL-BLOCKER** (cannot complete safely offline or without physical modem probe).

---

## Summary of Findings

| Objective | Finding | Evidence |
|---|---|---|
| 1. Why `VFP`/`NEON` are missing | `# CONFIG_VFP is not set` in `target/linux/airoha/en7523/config-6.18:306`. Because `NEON` depends on `VFPv3 && CPU_V7` and `KERNEL_MODE_NEON` depends on `NEON && AEABI`, all ARM32 VFP/NEON hwcap bits and kernel SIMD crypto drivers were compiled out. Bootloader `BL2` (`mtd0.bin`) **explicitly unlocks** `cp10`/`cp11`, `D32`, and `NEON` in both `NSACR` and `CPACR` on both cores, and `BL31` contains zero writes to `CPTR_EL3`. | SOURCE-VERIFIED |
| 1b. Why `CRC32` appears but `AES`/`PMULL`/`SHA1`/`SHA2` do not | `arch/arm/kernel/setup.c:464-482` reads `ID_ISAR5` **unconditionally** (even when `CONFIG_VFP` is disabled). `CRC32` being present while `AES`/`PMULL`/`SHA1`/`SHA2` are absent indicates EN7523 Cortex-A53 silicon omits the optional ARMv8 Cryptographic Extensions while keeping CRC32 (standard for cost-reduced A53 SoCs). | SOURCE-VERIFIED (silicon `ID_ISAR5` value readback pending) |
| 2. Stock VNPT `4.4.115` vs OpenWrt `6.18.54` | Stock `g040e5` kernel (`4.4.115`) also omitted `vfp_init` / `kernel_neon_begin` (`hwcap_str` strings exist unconditionally in `setup.c`). Stock used `crypto_k.ko` (EIP-93v2) for IPsec ESP passthrough and `ecnt_trng.ko` for `/proc/tc3162/7523_trng`. OpenWrt already compiles `CONFIG_HW_RANDOM_AIROHA=y` and `CONFIG_OPENSSL_WITH_ASM=y` + `CONFIG_OPENSSL_PREFER_CHACHA_OVER_GCM=y`. | SOURCE-VERIFIED |
| 3. Linux `6.18` ARM32 crypto & SIMD | Enabling `CONFIG_VFP=y`, `CONFIG_VFPv3=y`, `CONFIG_NEON=y`, `CONFIG_KERNEL_MODE_NEON=y` unlocks `chacha-neon-core.S`, `poly1305-core.S` (ARMv7 NEON), `curve25519-core.S`, `sha1-armv7-neon.S`, `aes-neonbs`, and `ghash-ce` (automatic NEON `vmull.p8` fallback without `HWCAP2_PMULL`). `CONFIG_CRYPTO_AES_ARM=y` provides fast preload-table single-block AES. | SOURCE-VERIFIED |
| 4. Dedicated crypto engine & TRNG | EN7523 **has both**: (a) Inside Secure **SafeXcel EIP-93v2** at `0x1fb70000`, `GIC_SPI 44` (`econet,ecnt-crypto_k`, `crypto_k.ko`), and (b) **TRNG** at `0x1faa1000`, `GIC_SPI 35` (`econet,ecnt-trng`, `ecnt_trng.ko`). OpenWrt `en7523.dtsi` was missing both nodes (explaining why `/dev/hwrng` exists with `rng_available = none`). | SOURCE-VERIFIED |
| 5. Stock/upstream driver match | `crypto_k.ko` matches Linux `6.18` `drivers/crypto/inside-secure/eip93/` (`OPTION_0=0x1f8`, `OPTION_1=0x1f4`, `REVISION=0x1fc == 0x5d`, `INT_CFG=0x20c`, `CLOCK_CTRL=0x1e8`, `PRNG 0x304..0x33c`, zero `SCU` clk/reset deps). Stock `trng` offsets (`0x800/0x804/0x808/0x818/0x824/0x828`) match `drivers/char/hw_random/airoha-trng.c`. | SOURCE-VERIFIED (register quirks require silicon probe before enabling) |
| 6. GPON AES & NPU crypto | `xpon.ko` registers `0x4060..0x4084` (active/shadow AES keys, super-frame counter, SW key switch) are **strictly tied to GPON GEM/PLOAM downstream encryption** — no general-purpose cipher/DMA interface. `npu.ko` exposes only `WIFI_MAIL_API_*` Wi-Fi offload/mailbox APIs — no crypto opcode. Do not touch GPON AES. | SOURCE-VERIFIED |
| 7. Changes implemented on `feat/dp6-crypto` | Enabled `CONFIG_VFP=y`, `CONFIG_VFPv3=y`, `CONFIG_NEON=y`, `CONFIG_KERNEL_MODE_NEON=y`, `CONFIG_CRYPTO_AES_ARM=y`, `CONFIG_CRYPTO_AES_ARM_BS=y`, `CONFIG_CRYPTO_GHASH_ARM_CE=y` (soft-float `musl_eabi` ABI unchanged). Built `CONFIG_PACKAGE_kmod-crypto-hw-eip93=m`. Added `crypto@1fb70000` and `rng@1faa1000` in `en7523.dtsi` with **`status = "disabled"`** until silicon verification. Added read-only `gw040ns-crypto-bench`. | MODEL-VERIFIED (kernel build + QEMU boot passed; silicon verification pending) |
| 8. AArch64 feasibility | `BL31` in `mtd0.bin` (`0x21400`, decompressed `32,896 B`) is **AArch64 EL3 TF-A**, **not** AArch32. However, `BL33` (`0x24c00`, decompressed `262,488 B`) is **AArch32 U-Boot `2014.04-rc1`** (`arch=arm`, `cpu=armv7`, `bootcmd=flash imgread 2048;bootm`). Switching to AArch64 requires replacing the bootloader/FIP chain and porting drivers to `arm64`, unsafe without UART recovery. | EXTERNAL-BLOCKER |

---

## Detailed Binary Evidence

### 1. Bootloader `mtd0.bin` (`BL2`, `BL31`, `BL33`)

FIP TOC at `0x800` (`aa640001`):

- `0x400` (`0x1d5aa` B) — `BL2` (AArch32). Both primary (`0x7c..0xa8`) and secondary (`0xc4c..0xc78`) CPU bring-up paths execute:
  - `SCR = 0x200` (`mcr p15, 0, r0, cr1, cr1, {0}`)
  - `NSACR = (NSACR & 0x70000) | 0xc00` (sets `cp11=1, cp10=1`; clears `NSASEDIS` bit 15 and `NSD32DIS` bit 14)
  - `CPACR = 0x00f00000` (sets `cp11=0b11, cp10=0b11`; clears `ASEDIS` bit 31 and `D32DIS` bit 30)
- `0x21400` (`0x36b7` B LZMA -> `32,896` B) — `BL31` (AArch64 EL3 TF-A). Starts with `f40300aa f50301aa f60302aa f70303aa` (`mov x20..x23, x0..x3`), `msr vbar_el3, x0`. Strings: `BL31: %s`, `Unhandled External Abort received on 0x%lx at EL3!`, `EL1 supports AArch64-only. Please set build flag CTX_INCLUDE_AARCH32_REGS = 0`. Zero `MSR CPTR_EL3` instructions found.
- `0x24c00` (`0x18a37` B LZMA -> `262,488` B) — `BL33` (AArch32 U-Boot `2014.04-rc1`). Environment sets `arch=arm`, `cpu=armv7`, `board=en7523_evb`, `soc=en7523`, `loadaddr=0x81800000`, `bootcmd=flash imgread 2048;bootm`.

### 2. Stock DTS (`G040E5` and `42X6`)

Both `dtb_0xfc.dtb.dts` images define:

```dts
crypto_k@1fb70000 {
    compatible = "econet,ecnt-crypto_k";
    reg = <0x1fb70000 0x804>;
    interrupts = <0x00 0x2c 0x04>; /* GIC_SPI 44 IRQ_TYPE_LEVEL_HIGH */
};

trng@1faa1000 {
    compatible = "econet,ecnt-trng";
    reg = <0x1faa1000 0xc04>;
    interrupts = <0x00 0x23 0x04>; /* GIC_SPI 35 IRQ_TYPE_LEVEL_HIGH */
};
```

These match `an7581.dtsi` (`rng@1faa1000` `GIC_SPI 35`, `crypto@1fb70000` `GIC_SPI 44`) identically.

### 3. Stock `crypto_k.ko` vs Linux `6.18` `eip93`

- `EIP93_HWRevision_Get`: reads `0x1f4` (`PE_OPTION_1`), `0x1f8` (`PE_OPTION_0`), `0x1fc` (`PE_REVISION`).
- `EIP93_Initialize`: writes `0x100 = 0x3` (`RST_PE | RST_RING`), checks `(*(0x1fc) & 0xff) == 0x5d`, seeds PRNG (`0x308..0x324`, `0x338=0xdeadc0de`, `0x33c=0xbeeff00d`, `0x304=0x2`), writes `0x1cc = 0x00020222` (`ENDIAN_CONFIG`), `0x20c = 0` (`INT_CFG`), `0x1e8 = 1` (`CLOCK_CTRL`).
- `EIP93_ARM_Activate`: writes `0x80` (`CDR_BASE`), `0x84` (`RDR_BASE`), `0x88` (`RING_CONFIG`, note `offset << 16` in vendor code vs omitted in upstream `eip93-main.c` for newer revs), `0x8c` (`RING_THRESH`), `0x10c` (`BUF_THRESH`).
- Undefined symbols in `crypto_k.ko` contain **no** `clk_*`, `reset_*`, or `SCU` calls.
- Because `0x1cc` (`ENDIAN_CONFIG`) and `0x88` (`RING_OFFSET`) differ slightly between legacy `EIP-93v2` vendor code and mainline `eip93-main.c`, `crypto@1fb70000` stays **`status = "disabled"`** until a read-only silicon check inspects `0x1f4`, `0x1f8`, `0x1fc`, and `0x1cc`.
- **Note for WireGuard:** EIP-93 only accelerates DES/3DES/AES (ECB/CBC/CTR/RFC3686), MD5/SHA1/SHA224/SHA256, HMAC, and `authenc(...)` (IPsec ESP, OpenVPN CBC/SHA, TLS CBC/HMAC). It does **not** accelerate ChaCha20-Poly1305, Curve25519, or BLAKE2s — **ARM32 NEON** accelerates WireGuard and OpenSSL ChaCha20-Poly1305.

### 4. Stock `ecnt_trng` vs Linux `6.18` `airoha-trng.c`

From decompressed `G040E5` `kernel_fit.bin` (`0x20b50..0x20e2c`, `0x234c0..0x23700`):

- `0x800` (`TRNG_IP_RDY`): polls bit 0 (`SAMPLE_RDY`).
- `0x804` (`TRNG_NS_SEK_AND_DAT_EN`): writes `0x80000002` (raw) or `0x80010002` (DRBG). Notice `BIT(1)` is set by stock whereas `airoha-trng.c` sets only `RNG_EN (BIT(31)) | RAW_DATA_EN (BIT(16))`.
- `0x808` (`TRNG_HEALTH_TEST_SW_RST`): writes `0x00010001` during module init.
- `0x818` (`TRNG_INTR_EN`): `airoha-trng.c` waits up to `BUSY_LOOP_TIMEOUT` (`100000` jiffies!) on IRQ `RST_STARTUP_INITR_EN (BIT(0))` after clearing `SW_RST`.
- `0x824` (`TRNG_HEALTH_TEST_STATUS`): polls bit 7 (`RAW_DATA_VALID`).
- `0x828` (`TRNG_RAW_DATA_OUT`): reads 32-bit random word.

Because of the `BIT(1)` and startup health-test IRQ difference (and `100000`-jiffy timeout in `airoha-trng.c`), `rng@1faa1000` stays **`status = "disabled"`** until tested on silicon.

---

## Verification Evidence (`MODEL-VERIFIED`)

1. **Offline suite (`8/8 PASS`):** `test_crypto_config.sh`, `test_dts_compile.sh`, `test_dt_bindings.py`, `test_check_config.sh`, `test_check_security.sh`, `test_shell_scripts.sh`, `test_markdown_links.py`, `test_secret_scan.sh`.
2. **Linux `6.18.54` compile (`box.sh -T dp6crypto`):**
   - Resolved Kconfig: `CONFIG_VFP=y`, `CONFIG_VFPv3=y`, `CONFIG_NEON=y`, `CONFIG_KERNEL_MODE_NEON=y`, `CONFIG_HW_RANDOM_AIROHA=y`, `CONFIG_CRYPTO_AES_ARM=y`, `CONFIG_CRYPTO_AES_ARM_BS=y`, `CONFIG_CRYPTO_GHASH_ARM_CE=y`, `CONFIG_CRYPTO_DEV_EIP93=m` (`GENERIC_SW_MAX_LEN=256`, `AES_128_SW_MAX_LEN=512`), `CONFIG_CRYPTO_LIB_CHACHA_ARCH=y`, `CONFIG_CRYPTO_LIB_POLY1305_ARCH=y`.
   - Linked symbols verified: `vfp_init`, `kernel_neon_begin`, `aes_arm_encrypt`, `aesbs_ctr_encrypt`, `pmull_ghash_update_p8`, `chacha_block_xor_neon`, `chacha_4block_xor_neon`, `hchacha_block_neon`, `poly1305_init_neon`, `poly1305_blocks_neon`.
   - `drivers/crypto/inside-secure/eip93/crypto-hw-eip93.ko` (260 KiB) linked cleanly via `make modules` (zero errors).
3. **QEMU boot (`en7523-gw040ns,pdidr=2`, `-smp 2`, new `Image` + `dp6c.dtb`):**
   - `VFP support v0.3: implementor 41 architecture 4 part 30 variant f rev 0`
   - `/proc/cpuinfo` `Features`: `half thumb fastmult vfp edsp neon vfpv3 tls vfpv4 idiva idivt vfpd32 lpae evtstrm`
   - `/proc/crypto` selftests: `aes-arm` (prio 200), `aes-generic` (prio 100), `cbc-aes-neonbs` (prio 250), `ctr-aes-neonbs` (prio 250), `ecb-aes-neonbs` (prio 250), `xts-aes-neonbs` (prio 250), `ghash-ce` (prio 300) — all `selftest=passed`.
   - DT nodes confirmed disabled: `crypto@1fb70000 status=disabled`, `rng@1faa1000 status=disabled`; `hw_random` `avail=none cur=none`.
   - IRQ audit confirmed no collision: `xmac@1fb60000` uses `GIC_SPI 42`/`34` (mapped to virtual IRQs 35/36 in Linux), `rng@1faa1000` uses `GIC_SPI 35`, `crypto@1fb70000` uses `GIC_SPI 44`.
   - Zero `BUG:`, `WARNING:`, `panic`, or `Unhandled` lines in boot log.
   - Note: QEMU emulated `CPU part 0xc0f` (Cortex-A15) rather than physical `0xd03` (Cortex-A53); final VFP/NEON and `ID_ISAR5` confirmation requires the real GW040-NS (`SILICON-VERIFIED` pending).

---

## Silicon Verification Checklist (Read-Only)

Run on the physical GW040-NS after flashing a DP6-CRYPTO image:

```sh
gw040ns-crypto-bench --info-only
gw040ns-crypto-bench --seconds 3
```

Confirm:

1. `/proc/cpuinfo` `Features` includes `vfp`, `vfpv3`, `vfpv4`, `vfpd32`, `neon` (and verify whether `aes`, `pmull`, `sha1`, `sha2` remain absent).
2. `/proc/crypto` lists `aes-neonbs` / `cbc-aes-neonbs` / `ctr-aes-neonbs`, `aes-arm`, `ghash-ce` (NEON `p8` path), and (if WireGuard/ChaCha modules are loaded) NEON ChaCha20/Poly1305/Curve25519.
3. OpenSSL SHA-256 and AES-128-CBC KATs report `PASS`.
4. Single-core and 2-core throughput improve relative to baseline `v1.3.1-layout-h` without GPON/OMCI/PPE/NPU/Wi-Fi regression.
5. Do **not** flip `crypto@1fb70000` or `rng@1faa1000` to `status = "okay"` until their registers/IRQs are verified on a test device with safe recovery.
