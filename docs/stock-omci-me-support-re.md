# Stock OMCI Libraries (`libapi_omci_lib.so` / `libapi_omci_adpt.so`) Static Observations (Sanitized)

> [!NOTE]
> **Scope & Limitations:** Static symbol/string observations extracted from stock VNPT GW040-NS userspace OMCI shared libraries (`ELF32 ARM`; exact full firmware version unverified, partial `G040E5...` strings; **untested at runtime**). Contains **no** proprietary binaries, GPON serials, or personal identifiers.

## 1. Library Inventory

| File | Arch | Size | Observed OMCI/Adapter Symbols |
| :--- | :--- | ---: | ---: |
| `lib/libapi_omci_lib.so.2.2.2` | ELF32 ARM | 33,340 B | 114 |
| `lib/libapi_omci_adpt.so.1.0.0` | ELF32 ARM | 750,760 B | 714 |

## 2. Key Managed Entity (ME) & Provisioning Capabilities

- **Extended & Vendor MEs (`libapi_omci_adpt.so`):**
  - `omciMeInitFor384ME`, `omciMeInitForRsvME` (reserved/vendor-specific MEs)
  - `omciMeInitForExtendMulticastProfile` (IPTV / extended multicast)
  - `omciMeInitForOnuLoopDetection` (`omci_adpt_init_Loop_Detection`)
  - `omciMeInitForLoidAuthen`, `omciMeInitForOnuCapability`, `omciMeInitForCucOnuCapability`, `omciMeInitForCucOnuTransInfo`
- **Service, WAN & UNI Mapping:**
  - `omci_802_1p_map_service_attr` (802.1p mapper), `omci_PPPoE_wan_cfg_attr_attr` (OMCI-pushed PPPoE WAN config)
  - `omci_adpt_init_ip_host_wan_interface`, `omci_adpt_init_pptp_ether_uni`, `omci_adpt_pon_up_wake_up_wan`
  - `omci_adpt_set_gpon_phy_status`, `omci_adpt_set_emergency`, `OMCI_SoftWare_Image_State`, `OMCI_ALARM_HAPPEND` / `OMCI_ALARM_CLEAR`
- **Capability & Config Getters (`libapi_omci_lib.so`):**
  - `omci_lib_get_connectivity_cap`, `omci_lib_get_omcc_version`, `omci_lib_get_extended_tclayer`, `omci_lib_get_gem_block_length`
  - `omci_lib_get_qos_conf_flex`, `omci_lib_get_security_cap`, `omci_lib_get_enhanced_psk`, `omci_lib_get_pptp_video_ani_cfg`
  - `omci_lib_get_mib_data_sync_init_val`, `omci_lib_get_onu_response_time`, `omci_lib_get_olt_type`

## 3. Relevance for OpenWrt (`omci-agent`)

The presence of these symbols/strings indicates named candidate functions exist in the stock libraries; it **does not verify** that each ME is registered, queried by the OLT, or active at runtime on the device. The list is intended solely as a research reference (e.g. `connectivity_cap`, `omcc_version`, `802.1p` mapper, `Extended Multicast`, `IP Host`, `PPTP Ethernet UNI`, and `PPPoE` WAN attributes) when investigating non-`generic` OLT profiles or IPTV/multicast provisioning.
