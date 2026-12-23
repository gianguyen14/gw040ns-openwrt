# TR-069 / CWMP Compatibility Research Notes (Untested, Disabled by Default)

> [!WARNING]
> **Research Note Only — Untested on GW040-NS:** TR-069 / CWMP is **disabled and excluded** from default `gw040ns-openwrt` builds. Connecting to an ISP ACS grants remote read/write access to device configuration (PPPoE, Wi-Fi SSID/passphrase, reboot) and exposes sensitive identifiers (GPON Serial, MAC, credentials) to the ACS. Do not enable without auditing your specific client build.

---

## 1. Open Research Areas Before Any Opt-in Integration

1. **Firmware Upgrade Protection Beyond `RPC Download`:**
   - Stock VNPT `userfs/bin/tr69` contains `Download` / firmware-upgrade string references (runtime handling unverified). Simply rejecting `RPC Download` (`FileType = 1 Firmware Upgrade Image`, e.g. CWMP fault `9001 Request denied`) is **not sufficient** by itself.
   - Any opt-in CWMP client (`easycwmp`, `icwmp`, `bbfd`, etc.) must also be audited for all other remote upgrade or execution paths—such as vendor-specific `X_*` RPCs, `SetParameterValues` hooks, `ScheduleInform` / `TransferComplete` triggers, or `sysupgrade` helper scripts—and verified to return `9001` in live tests with the exact client version.
2. **Data Model Compatibility (`TR-098` / `TR-181` vs Vendor `X_*`):**
   - Stock firmware exposes EcoNet/VNPT vendor-specific parameters (`X_*` / Proline-backed fields). Generic OpenWrt CWMP data models only cover standard objects and will return `9005 Invalid Parameter Name` for unmapped vendor queries.
3. **Package Manager & Client Config Verification:**
   - Exact package installation commands (`opkg` vs `apk` on newer OpenWrt snapshots), UCI schema keys, and RPC handler paths vary by OpenWrt release and CWMP client version, and must be verified against the target build before writing an installation guide.
4. **Protected MTD Partitions:**
   - Regardless of userspace management agents, keep `mtd0` (`bootloader`), `mtd1` (`romfile`), `tclinux`, and `reservearea` `read-only` in DTS.

---

## 2. Static Observations from Stock `userfs/bin/tr69` (Sanitized)

Static string inspection of the stock `userfs/bin/tr69` binary (`ELF32 ARM`, `1,621,268` bytes; exact full firmware version unverified, partial `G040E5...` strings) shows **candidate references only**—static strings do not by themselves prove runtime execution paths, permissions, ACS reachability, or effective protection on hardware:

- **Dual Data Model & Vendor Extensions:** Contains `219` `Device.*` / `InternetGatewayDevice.*` string references, including vendor-specific `X_CT-COM_*` strings alongside `Download` (`cwmpDownloadResponse()` / `cwmpDownloadContinue()`), `AddObject`, `DeleteObject`, and `GetRPCMethods` strings.
- **Direct MTD & `romfile` String References:** Contains candidate command/path strings such as `/userfs/bin/mtd writeflash ...`, `/userfs/bin/mtd erasesector ...`, `/userfs/bin/mtd write %s romfile`, AES-related `romfile` strings (`/tmp/var/romfile.cfg`, `/tmp/ct_store_romfile.conf`), and `tcapi` references.
- **Proline String Reference:** Contains `/usr/bin/prolinecmd xponpwd set %s` as a static string reference (runtime invocation unverified), underscoring why keeping `reservearea` and `romfile` `read-only` in OpenWrt DTS is a prudent safeguard.
