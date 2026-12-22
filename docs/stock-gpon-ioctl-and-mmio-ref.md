> [!NOTE]
> **Scope & Limitations (Static Ghidra Candidates - Unverified on Hardware):**
> - **Source:** Statically extracted via Ghidra from stock VNPT GW040-NS **ARMv7 ELF32** kernel modules (`xpon.ko`, `phy.ko`, `fe_core.ko`, `eth.ko`, etc.). Exact full stock firmware version string is **unverified** (only partial `G040E5...` strings observed).
> - **Reconstructed UAPI:** `ecnt_pon_ioctl.h` below is a **reconstructed header** derived from static ioctl dispatch constants, not an official vendor header.
> - **Address Candidates:** Constants such as `0xbfxxxxxx` (e.g. `0xbfffffff`, `0xbfd33333`, or legacy MIPS KSEG1-style literals) and `0x1fxxxxxx` values listed below are **static decompilation candidates** - not all are confirmed MMIO registers on ARMv7 EN7523, and direct register access is not implied or recommended without hardware verification.

# GW040-NS GPON/XPON Hardware Register & Hook Map

Extracted automatically from Ghidra decompiled C pseudocode (`extracted/decompiled/*.c`).

## `phy_ko.c` (399 named functions)

- **MMIO Registers (96 unique):**
  *(See grouped physical MMIO map by hardware block below)*
- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x19, 0)`
- **Proc/Debug Entries:** `MAC set xpon_mode=%d, do nothing`, `[%lu0ms][%s:%d] error input : gpon_gsync_prot. `, `[%lu0ms][%s:%d] error input : gpon_m1_lmt. `, `[%lu0ms][%s:%d] error input : gpon_m2_lmt. `, `create los_proc proc fail.`, `pon_phy`, `pon_phy_init`, `pon_phy_status`, `tc3162/los_status`, `xpon_phy`, `xpon_phy %s`

## `xpon_ko.c` (667 named functions)

- **MMIO Registers (7 unique):**
  `0xbfaf0144`, `0xbfb00834`, `0xbfb51514`, `0xbfb51890`, `0xbfb57130`, `0xbfb57134`, `0xbfb59640`
- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x11, 0)`, `(0x12, 0)`, `(0x13, 0)`, `(0x1a, 0)`, `(0x1b, 0)`, `(0x24, 0)`, `(0x36, 0)`, `(0x3b, 0)`
- **Proc/Debug Entries:** `%d:ONU activation failed. The gpon tx packet is %llu.`, `%d:ONU activation successful. The gpon tx packet is %llu.`, `%s:%d call gpon disable.`, `%s:%d trafficup_dbg:[%s] [%d] gpon_traffic_status = %d!`, `&gpPonSysData->xpon_daemon.wq`, `@%s>>%d--xpon_daemon init failed`, `Error: can't allocate buffer for xpon_regs_p.`, `Finish to test the gpon ONU connection.`, `Finish to test the gpon ONU hotplug connection.`, `SW call xpon_dying_gasp_interrupt `, `[%lu0ms]After gponDevSetNewTod: sec = %x, nanosec = %x`, `[%lu0ms]Before gponDevSetNewTod sec = %x, nanosec = %x`, `[%lu0ms]GPON IRQ: gpon detect los lof.`, `[%lu0ms]GPON IRQ: gpon detect phy ready.`, `[%lu0ms]gpon isr clear dying gasp status`

## `xpon_int_ko.c` (14 named functions)

- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x19, 0)`
- **Proc/Debug Entries:** `xpon irq initialization failed`, `xpon_isr`

## `gpon_flow_ko.c` (149 named functions)

- **Proc/Debug Entries:** `%s [%d]: gpon_pkt_downstream_ani Fail`, `%s [%d]: gpon_pkt_handle_after_fwd_done Fail`, `%s [%d]: gpon_pkt_init_fwd_info Fail`, `%s [%d]: gpon_pkt_upstream_ani Fail`, `%s [%d]: gpon_pkt_upstream_uni Fail`, `ERROR!Create proc directory gpon_flow fail!`, `ERROR!Create proc entry debug fail!`, `ERROR!gpon_flow_ioctl_init,create chrdev gpon_flow fail`, `Enter gpon_flow_init_me_map classId=%d greater %d`, `[%s][%d] gpon_hash_destroy_table Fail`, `[%s][%d] gpon_hash_inflate_table Fail`, `[%s][%d]: gpon_flow_me_general_update fail,index = %d.`, `[%s][%d]: gpon_queue_mapping_hook invalid!`, `change gpon flow switch from [%s] to [%s]`, `gpon flow is [%s]!`

## `xponmap_ko.c` (117 named functions)

- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x1b, 0)`
- **Proc/Debug Entries:** `/dev/xponmap`, ` Not do gpon downstream mapping option`, `gpon_ds_mapping_assign_queue`, `gpon_mapping_hook:`, `gponmap`, `gponmap/gponmap_debug`, `gponmap_ioctl: cmd = %x!`, `xponmap`, `xponmap: can't get major %d`

## `ponvlan_ko.c` (102 named functions)

- **Proc/Debug Entries:** `[%s:%d]: gponAniMap Disable`, `[%s:%d]: gpon_ani_map_get_by_gem fail`, `gpon_ani_map_get_by_gem`

## `fe_core_ko.c` (372 named functions)

- **MMIO Registers (393 unique):**
  *(See grouped physical MMIO map by hardware block below)*
- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x11, 0)`, `(0x12, 0)`, `(0x14, 0)`, `(0x17, 0)`, `(0x19, 0)`, `(0x34, 0)`
- **Proc/Debug Entries:** `echo aging [0~3] > /proc/tc3162/mbi_unlock`, `echo retire [0~32] > /proc/tc3162/mbi_unlock`, `echo set sptagtpid [tpid(hex)]  >/proc/tc3162/gdm3_sptag `, `echo terminate > /proc/tc3162/mbi_unlock`, `tc3162/channel_retire`, `tc3162/cwmp_port_config`, `tc3162/down_stream_traffic_ratelimit`, `tc3162/dyn_qdma_txq_cngst_threshold`, `tc3162/fe_acnt0_mapping`, `tc3162/fe_acnt1_mapping`, `tc3162/fe_acnt2_mapping`, `tc3162/fe_debug_reg`, `tc3162/fe_default_wan_itf`, `tc3162/fe_dyn_qdma_wan_txq_cngst`, `tc3162/fe_oq_cnt`

## `eth_ko.c` (582 named functions)

- **MMIO Registers (96 unique):**
  *(See grouped physical MMIO map by hardware block below)*
- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x11, 0)`, `(0x12, 0)`, `(0x13, 0)`, `(0x14, 0)`, `(0x18, 0)`, `(0x1d, 0)`, `(0x1d, 1)`, `(0x1d, 2)`, `(0x1d, 3)`, `(0x1d, 4)`, `(0x1d, 5)`, `(0x1d, 6)`, `(0x1e, 0)`, `(0x24, 0)`, `(0x3c, 0)`, `(0x42, 1)`
- **Proc/Debug Entries:** `/proc/tcconsole.tmp`, `tc3162/7516bt_init`, `tc3162/acl_rule`, `tc3162/dyn_qdma1_txq_cngst_threshold`, `tc3162/eth1_qoswrr`, `tc3162/eth1_tcqos_disc`, `tc3162/eth_force_destq`, `tc3162/eth_link_st`, `tc3162/eth_mac_default_queuemask`, `tc3162/eth_pausetime_for_test`, `tc3162/eth_port_status`, `tc3162/eth_portmap`, `tc3162/eth_rx_packet_number`, `tc3162/eth_stats`, `tc3162/eth_sync_mactable`

## `eth_ephy_ko.c` (137 named functions)

- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x17, 0)`

## `qdma_lan_ko.c` (463 named functions)

- **MMIO Registers (5 unique):**
  `0x1fb54000`, `0xbfb00070`, `0xbfb50e00`, `0xbfb50f18`, `0xbfb5a610`
- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x13, 0)`, `(0x17, 0)`, `(0x34, 0)`
- **Proc/Debug Entries:** ` > /proc/%s`, `echo [1~5] > /proc/%s`, `echo [chnlId:0~31] sp > /proc/%s`, `echo [chnlId:0~31] wrr w0 w1 w2 w3 w4 w5 w6 w7 > /proc/%s`, `echo [chnlId:0~31] wrr2 w0 w1 > /proc/%s`, `echo [chnlId:0~31] wrr3 w0 w1 w2 > /proc/%s`, `echo [chnlId:0~31] wrr4 w0 w1 w2 w3 > /proc/%s`, `echo [chnlId:0~31] wrr5 w0 w1 w2 w3 w4 > /proc/%s`, `echo [chnlId:0~31] wrr6 w0 w1 w2 w3 w4 w5 > /proc/%s`, `echo [chnlId:0~31] wrr7 w0 w1 w2 w3 w4 w5 w6 > /proc/%s`, `echo mode [tx_mode] [fport] [wifi_bit] > /proc/%s`, `tc3162/lan_tx`

## `qdma_wan_ko.c` (438 named functions)

- **MMIO Registers (3 unique):**
  `0x1fb56000`, `0xbfb00070`, `0xbfb50e00`
- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x13, 0)`, `(0x17, 0)`
- **Proc/Debug Entries:** ` > /proc/%s`, `echo [chnlId:0~31] sp > /proc/%s`, `echo [chnlId:0~31] wrr w0 w1 w2 w3 w4 w5 w6 w7 > /proc/%s`, `echo [chnlId:0~31] wrr2 w0 w1 > /proc/%s`, `echo [chnlId:0~31] wrr3 w0 w1 w2 > /proc/%s`, `echo [chnlId:0~31] wrr4 w0 w1 w2 w3 > /proc/%s`, `echo [chnlId:0~31] wrr5 w0 w1 w2 w3 w4 > /proc/%s`, `echo [chnlId:0~31] wrr6 w0 w1 w2 w3 w4 w5 > /proc/%s`, `echo [chnlId:0~31] wrr7 w0 w1 w2 w3 w4 w5 w6 > /proc/%s`

## `xpon_igmp_ko.c` (284 named functions)

- **ECNT Hooks (`__ECNT_HOOK(group, id)`):** `(0x17, 0)`, `(0x1d, 0)`, `(0x1d, 1)`, `(0x1d, 2)`, `(0x1d, 3)`, `(0x1d, 4)`, `(0x1d, 5)`, `(0x1d, 6)`, `(0x2b, 0)`
- **Proc/Debug Entries:** `Debug info, func: %s, line:%d\t  xpon_hwnat_learn_flow.`, `ERROR! xpon_init_dev,create chrdev xpon_igmp fail`, ` <========xpon_ani_incoming_handle: free skb`, ` <========xpon_uni_incoming_handle`, ` <========xpon_uni_incoming_handle: free skb`, ` ========>xpon_hwnat_add_drop(): tpye = %x`, ` ========>xpon_igmp_ioctl():cmd = %d`, ` ========>xpon_uni_incoming_handle`, ` initilize xpon igmp module....`, ` xpon_igmp_add_fwdentry(): %d %d %d`, ` xpon_igmp_add_whitelist():list = %d`, ` xpon_igmp_del_fwdentry(): %d %d %d`, ` xpon_igmp_set_ioctl:port = %d,val = %d`, ` xpon_pass_rate_limit(): maxrate = %d port = %d diff = %d`, ` xpon_switch_add_vid(): port = %d, idx = %d, vid = %d`

## `ecnthook_ko.c` (18 named functions)

- **Proc/Debug Entries:** `ecnt_hook_register_init, create ecnt_hook proc fail`

## `sif_ko.c` (80 named functions)

- **Proc/Debug Entries:** `tc3162/sifm_log_lever`



## MMIO Register Map by Hardware Block (Physical `0x1fxxxxxx`)

### xPON PHY (0x1fafxxxx) (94 registers)
0x1faf0104, 0x1faf0108, 0x1faf010c, 0x1faf0110, 0x1faf0114, 0x1faf0118, 0x1faf011c, 0x1faf0124, 0x1faf0128, 0x1faf012c, 0x1faf0130, 0x1faf0138, 0x1faf013c, 0x1faf0140, 0x1faf0144, 0x1faf0148, 0x1faf014c, 0x1faf0150, 0x1faf0164, 0x1faf01a0, 0x1faf01f4, 0x1faf01f8, 0x1faf0200, 0x1faf020c, 0x1faf021c, 0x1faf0228, 0x1faf0230, 0x1faf0234, 0x1faf0238, 0x1faf023c, 0x1faf0240, 0x1faf0244, 0x1faf0248, 0x1faf024c, 0x1faf0250, 0x1faf0254, 0x1faf0258, 0x1faf0268, 0x1faf0298, 0x1faf02a0, 0x1faf02a4, 0x1faf02c0, 0x1faf02c4, 0x1faf02d4, 0x1faf03a0, 0x1faf0400, 0x1faf0404, 0x1faf0408, 0x1faf040c, 0x1faf0424, 0x1faf042c, 0x1faf0430, 0x1faf0434, 0x1faf0438, 0x1faf04a0, 0x1faf04a4, 0x1faf0510, 0x1faf0520, 0x1faf0534, 0x1faf05e0, 0x1faf05f0, 0x1faf05f4, 0x1faf05f8, 0x1faf300c, 0x1faf3028, 0x1faf4100, 0x1faf4110, 0x1faf4120, 0x1faf4124, 0x1faf412c, 0x1faf4130, 0x1faf4134, 0x1faf413c, 0x1faf415c, 0x1faf4200, 0x1faf4204, 0x1faf4214, 0x1faf4244, 0x1faf4248, 0x1faf424c, 0x1faf4304, 0x1faf433c, 0x1faf4344, 0x1faf4530, 0x1faf4600, 0x1faf4608, 0x1faf4614, 0x1faf4620, 0x1faf4710, 0x1faf4800, 0x1faf4804, 0x1faf4808, 0x1faf480c, 0x1faf4810

### xPON MAC (0x1fb6xxxx) (18 registers)
0x1fb640a8, 0x1fb640bc, 0x1fb64228, 0x1fb6422c, 0x1fb64260, 0x1fb64264, 0x1fb64300, 0x1fb64304, 0x1fb64308, 0x1fb6430c, 0x1fb64310, 0x1fb64330, 0x1fb64334, 0x1fb64338, 0x1fb64358, 0x1fb660d4, 0x1fb66120, 0x1fb66124

### FE - Frame Engine (0x1fb50xxx-0x1fb53xxx) (388 registers)
0x1fb50000, 0x1fb50004, 0x1fb50008, 0x1fb5000c, 0x1fb50010, 0x1fb50014, 0x1fb50018, 0x1fb5001c, 0x1fb50024, 0x1fb50030, 0x1fb50034, 0x1fb50038, 0x1fb50040, 0x1fb50044, 0x1fb50048, 0x1fb50050, 0x1fb50054, 0x1fb50058, 0x1fb5005c, 0x1fb50070, 0x1fb50080, 0x1fb50084, 0x1fb50088, 0x1fb5008c, 0x1fb50090, 0x1fb50094, 0x1fb50098, 0x1fb5009c, 0x1fb50100, 0x1fb50104, 0x1fb50108, 0x1fb5010c, 0x1fb50110, 0x1fb50114, 0x1fb50118, 0x1fb5011c, 0x1fb50134, 0x1fb50138, 0x1fb50148, 0x1fb50150, 0x1fb50154, 0x1fb50158, 0x1fb5015c, 0x1fb50160, 0x1fb50164, 0x1fb50168, 0x1fb5016c, 0x1fb50170, 0x1fb50174, 0x1fb50194, 0x1fb501a0, 0x1fb501a4, 0x1fb50200, 0x1fb50280, 0x1fb50284, 0x1fb50308, 0x1fb50310, 0x1fb50318, 0x1fb5031c, 0x1fb50320, 0x1fb50324, 0x1fb50330, 0x1fb50334, 0x1fb50338, 0x1fb5033c, 0x1fb50340, 0x1fb50344, 0x1fb50348, 0x1fb5034c, 0x1fb50350, 0x1fb50354, 0x1fb50358, 0x1fb5035c, 0x1fb50360, 0x1fb50364, 0x1fb50368, 0x1fb50370, 0x1fb50378, 0x1fb50380, 0x1fb50388, 0x1fb5038c, 0x1fb50390, 0x1fb50394, 0x1fb50398, 0x1fb5039c, 0x1fb503a0, 0x1fb503a4, 0x1fb503a8, 0x1fb503ac, 0x1fb503b0, 0x1fb503b4, 0x1fb503b8, 0x1fb503bc, 0x1fb503c0, 0x1fb503c4, 0x1fb503c8, 0x1fb503cc, 0x1fb503d0, 0x1fb503d4, 0x1fb503f0, 0x1fb503f4, 0x1fb503f8, 0x1fb503fc, 0x1fb50400, 0x1fb50404, 0x1fb50408, 0x1fb5040c, 0x1fb50410, 0x1fb50414, 0x1fb50418, 0x1fb5041c, 0x1fb50500, 0x1fb50504, 0x1fb50508, 0x1fb5050c, 0x1fb50510, 0x1fb50514, 0x1fb50518, 0x1fb5051c, 0x1fb50520, 0x1fb50524, 0x1fb50528, 0x1fb5052c, 0x1fb50540, 0x1fb50544, 0x1fb50548, 0x1fb50570, 0x1fb50574, 0x1fb50580, 0x1fb5058c, 0x1fb50590, 0x1fb50594, 0x1fb50598, 0x1fb505a0, 0x1fb505a4, 0x1fb505a8, 0x1fb505b0, 0x1fb505b4, 0x1fb505c4, 0x1fb505c8, 0x1fb505cc, 0x1fb505d0, 0x1fb505d4, 0x1fb505f0, 0x1fb50600, 0x1fb50604, 0x1fb50608, 0x1fb5060c, 0x1fb50648, 0x1fb5064c, 0x1fb50650, 0x1fb50654, 0x1fb50658, 0x1fb5065c, 0x1fb5073c, 0x1fb50740, 0x1fb50744, 0x1fb50748, 0x1fb5074c, 0x1fb50750, 0x1fb50754, 0x1fb50758, 0x1fb5075c, 0x1fb50760, 0x1fb50764, 0x1fb50768, 0x1fb5076c, 0x1fb50780, 0x1fb50e00, 0x1fb50f18, 0x1fb51100, 0x1fb51104, 0x1fb51114, 0x1fb511c4, 0x1fb511c8, 0x1fb511cc, 0x1fb511f4, 0x1fb51200, 0x1fb51204, 0x1fb51208, 0x1fb5120c, 0x1fb51210, 0x1fb51214, 0x1fb51218, 0x1fb5121c, 0x1fb51220, 0x1fb51224, 0x1fb51228, 0x1fb5122c, 0x1fb51230, 0x1fb51234, 0x1fb51238, 0x1fb5123c, 0x1fb51240, 0x1fb51244, 0x1fb51248, 0x1fb5124c, 0x1fb51250, 0x1fb51254, 0x1fb51258, 0x1fb5125c, 0x1fb51260, 0x1fb51264, 0x1fb51268, 0x1fb5126c, 0x1fb51270, 0x1fb51274, 0x1fb51278, 0x1fb5127c, 0x1fb51280, 0x1fb51284, 0x1fb51288, 0x1fb5128c, 0x1fb51290, 0x1fb51294, 0x1fb51298, 0x1fb5129c, 0x1fb512a0, 0x1fb512a4, 0x1fb5133c, 0x1fb51340, 0x1fb51344, 0x1fb51348, 0x1fb5134c, 0x1fb51350, 0x1fb51354, 0x1fb51358, 0x1fb5135c, 0x1fb51360, 0x1fb51364, 0x1fb51368, 0x1fb5136c, 0x1fb51380, 0x1fb51384, 0x1fb51388, 0x1fb5138c, 0x1fb51390, 0x1fb51394, 0x1fb51398, 0x1fb5139c, 0x1fb513a0, 0x1fb513a4, 0x1fb513a8, 0x1fb513ac, 0x1fb513b0, 0x1fb513b4, 0x1fb513b8, 0x1fb513bc, 0x1fb513c0, 0x1fb513c4, 0x1fb513c8, 0x1fb513cc, 0x1fb513d0, 0x1fb513d4, 0x1fb513d8, 0x1fb513dc, 0x1fb513e0, 0x1fb513e4, 0x1fb513e8, 0x1fb513ec, 0x1fb513f0, 0x1fb513f4, 0x1fb513f8, 0x1fb513fc, 0x1fb51400, 0x1fb51404, 0x1fb51408, 0x1fb5140c, 0x1fb51410, 0x1fb51414, 0x1fb51418, 0x1fb5141c, 0x1fb514fc, 0x1fb51500, 0x1fb51504, 0x1fb51508, 0x1fb5150c, 0x1fb51510, 0x1fb51514, 0x1fb51518, 0x1fb5151c, 0x1fb51520, 0x1fb51524, 0x1fb51528, 0x1fb51530, 0x1fb51534, 0x1fb51538, 0x1fb5153c, 0x1fb5154c, 0x1fb5156c, 0x1fb51570, 0x1fb51574, 0x1fb51580, 0x1fb5158c, 0x1fb51590, 0x1fb51594, 0x1fb51598, 0x1fb515a0, 0x1fb515a4, 0x1fb515a8, 0x1fb515b0, 0x1fb515b4, 0x1fb515c4, 0x1fb515c8, 0x1fb515cc, 0x1fb515d0, 0x1fb515d4, 0x1fb515f0, 0x1fb51600, 0x1fb51604, 0x1fb51608, 0x1fb5160c, 0x1fb51610, 0x1fb51614, 0x1fb51618, 0x1fb5161c, 0x1fb51620, 0x1fb51624, 0x1fb51628, 0x1fb5162c, 0x1fb51630, 0x1fb51634, 0x1fb51638, 0x1fb5163c, 0x1fb51640, 0x1fb51648, 0x1fb5164c, 0x1fb51650, 0x1fb51654, 0x1fb51658, 0x1fb5165c, 0x1fb51660, 0x1fb51664, 0x1fb51668, 0x1fb5166c, 0x1fb51670, 0x1fb51674, 0x1fb51678, 0x1fb5167c, 0x1fb51680, 0x1fb51684, 0x1fb51688, 0x1fb5168c, 0x1fb51690, 0x1fb51694, 0x1fb51698, 0x1fb5169c, 0x1fb516b0, 0x1fb516b4, 0x1fb5173c, 0x1fb51740, 0x1fb51744, 0x1fb51748, 0x1fb5174c, 0x1fb51750, 0x1fb51754, 0x1fb51758, 0x1fb5175c, 0x1fb51760, 0x1fb51764, 0x1fb51768, 0x1fb5176c, 0x1fb51780, 0x1fb51788, 0x1fb5178c, 0x1fb51790, 0x1fb51794, 0x1fb51798, 0x1fb5179c, 0x1fb517b8, 0x1fb517bc, 0x1fb517c0, 0x1fb517c4, 0x1fb517c8, 0x1fb517cc, 0x1fb517e8, 0x1fb517ec, 0x1fb517f0, 0x1fb517f4, 0x1fb517f8, 0x1fb517fc, 0x1fb51890, 0x1fb51ab0, 0x1fb51ab4, 0x1fb52100, 0x1fb52104, 0x1fb52108, 0x1fb52388

### QDMA LAN/WAN (0x1fb54xxx-0x1fb57xxx) (8 registers)
0x1fb54000, 0x1fb540ac, 0x1fb540f0, 0x1fb55004, 0x1fb550f0, 0x1fb56000, 0x1fb57130, 0x1fb57134

### MT7530 GSW Switch (0x1fb58xxx-0x1fb59xxx) (38 registers)
0x1fb58000, 0x1fb5800c, 0x1fb58010, 0x1fb5801c, 0x1fb58020, 0x1fb58024, 0x1fb58044, 0x1fb58048, 0x1fb5804c, 0x1fb58050, 0x1fb58054, 0x1fb58074, 0x1fb58078, 0x1fb5807c, 0x1fb58080, 0x1fb58084, 0x1fb58088, 0x1fb5808c, 0x1fb58090, 0x1fb58094, 0x1fb58098, 0x1fb580a0, 0x1fb580a4, 0x1fb590e0, 0x1fb59640, 0x1fb59f60, 0x1fb59f68, 0x1fb59f70, 0x1fb59f78, 0x1fb59f90, 0x1fb59f98, 0x1fb59f9c, 0x1fb59fa0, 0x1fb59fa8, 0x1fb59fac, 0x1fb59fe0, 0x1fb59fe4, 0x1fb59ff0

### PPE / HW NAT (0x1fb5axxx-0x1fb5fxxx) (49 registers)
0x1fb5a004, 0x1fb5a010, 0x1fb5a504, 0x1fb5a50c, 0x1fb5a510, 0x1fb5a604, 0x1fb5a60c, 0x1fb5a610, 0x1fb5b000, 0x1fb5b008, 0x1fb5b0e0, 0x1fb5b0ec, 0x1fb5b0f0, 0x1fb5b404, 0x1fb5b500, 0x1fb5b600, 0x1fb5c000, 0x1fb5c008, 0x1fb5c00c, 0x1fb5c014, 0x1fb5c048, 0x1fb5c060, 0x1fb5c068, 0x1fb5c06c, 0x1fb5c074, 0x1fb5c078, 0x1fb5c07c, 0x1fb5c080, 0x1fb5c084, 0x1fb5c0a8, 0x1fb5c648, 0x1fb5c64c, 0x1fb5c66c, 0x1fb5c6a8, 0x1fb5c6ac, 0x1fb5cfe0, 0x1fb5f018, 0x1fb5f01c, 0x1fb5f804, 0x1fb5f808, 0x1fb5f830, 0x1fb5f840, 0x1fb5fa00, 0x1fb5fa40, 0x1fb5fd04, 0x1fb5fd10, 0x1fb5fd14, 0x1fb5fd18, 0x1fb5fffc

### SCU / System / Other (0x1fb0xxxx, etc.) (13 registers)
0x1f000000, 0x1fa04000, 0x1fa2015c, 0x1fb00064, 0x1fb00070, 0x1fb000f8, 0x1fb00834, 0x1fb00954, 0x1fbf0204, 0x1fbf0300, 0x1fd33333, 0x1fff0000, 0x1fffffff

## `/dev/pon` 133-Ioctl UAPI (`ecnt_pon_ioctl.h`)

```c
/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Auto-extracted from GW040-NS xpon.ko (EcoNet EN7523) */
#ifndef _ECNT_PON_IOCTL_H_
#define _ECNT_PON_IOCTL_H_

#include <linux/ioctl.h>

/* PHY commands (magic 0xd7) - 7 ioctls */
#define ECNT_PHY_IOW_0x01_4  0x4004d701  /* dir=IOW, type=0xd7, nr=0x01, size=4B */
#define ECNT_PHY_IOW_0x03_4  0x4004d703  /* dir=IOW, type=0xd7, nr=0x03, size=4B */
#define ECNT_PHY_IOW_0x04_4  0x4004d704  /* dir=IOW, type=0xd7, nr=0x04, size=4B */
#define ECNT_PHY_IOR_0x01_4  0x8004d701  /* dir=IOR, type=0xd7, nr=0x01, size=4B */ /* FUN_0003f800 */
#define ECNT_PHY_IOR_0x02_4  0x8004d702  /* dir=IOR, type=0xd7, nr=0x02, size=4B */
#define ECNT_PHY_IOR_0x04_4  0x8004d704  /* dir=IOR, type=0xd7, nr=0x04, size=4B */ /* __ECNT_HOOK */
#define ECNT_PHY_IOR_0x07_4  0x8004d707  /* dir=IOR, type=0xd7, nr=0x07, size=4B */ /* FUN_0003fa50 */

/* EPON commands (magic 0xd8) - 0 ioctls */

/* GPON commands (magic 0xd9) - 97 ioctls */
#define ECNT_GPON_IOW_0x23_1  0x4001d923  /* dir=IOW, type=0xd9, nr=0x23, size=1B */
#define ECNT_GPON_IOW_0x24_1  0x4001d924  /* dir=IOW, type=0xd9, nr=0x24, size=1B */
#define ECNT_GPON_IOW_0x25_1  0x4001d925  /* dir=IOW, type=0xd9, nr=0x25, size=1B */ /* gpon_dvt_eqd_adjustment */
#define ECNT_GPON_IOW_0x35_1  0x4001d935  /* dir=IOW, type=0xd9, nr=0x35, size=1B */ /* gponDevSetInternalDelayFineTune */
#define ECNT_GPON_IOW_0x0C_2  0x4002d90c  /* dir=IOW, type=0xd9, nr=0x0c, size=2B */ /* gponDevSetIdleGemThreshold */
#define ECNT_GPON_IOW_0x11_2  0x4002d911  /* dir=IOW, type=0xd9, nr=0x11, size=2B */ /* gponDevSetDBABlockSize */
#define ECNT_GPON_IOW_0x30_2  0x4002d930  /* dir=IOW, type=0xd9, nr=0x30, size=2B */ /* gponDevClearGemPortCounter */
#define ECNT_GPON_IOW_0x34_2  0x4002d934  /* dir=IOW, type=0xd9, nr=0x34, size=2B */ /* gponDevSetResponseTime */
#define ECNT_GPON_IOW_0x46_2  0x4002d946  /* dir=IOW, type=0xd9, nr=0x46, size=2B */ /* gponDevSetDbaSlightModifyTotal */
#define ECNT_GPON_IOW_0x47_2  0x4002d947  /* dir=IOW, type=0xd9, nr=0x47, size=2B */ /* gponDevClearGemPortCounter */
#define ECNT_GPON_IOW_0x48_2  0x4002d948  /* dir=IOW, type=0xd9, nr=0x48, size=2B */ /* gponDevSetDbaSlightModifyYellow */
#define ECNT_GPON_IOW_0x01_4  0x4004d901  /* dir=IOW, type=0xd9, nr=0x01, size=4B */
#define ECNT_GPON_IOW_0x02_4  0x4004d902  /* dir=IOW, type=0xd9, nr=0x02, size=4B */ /* gponDevSetDBABlockSize */
#define ECNT_GPON_IOW_0x03_4  0x4004d903  /* dir=IOW, type=0xd9, nr=0x03, size=4B */
#define ECNT_GPON_IOW_0x04_4  0x4004d904  /* dir=IOW, type=0xd9, nr=0x04, size=4B */ /* gpon_act_change_gpon_state */
#define ECNT_GPON_IOW_0x05_4  0x4004d905  /* dir=IOW, type=0xd9, nr=0x05, size=4B */
#define ECNT_GPON_IOW_0x06_4  0x4004d906  /* dir=IOW, type=0xd9, nr=0x06, size=4B */
#define ECNT_GPON_IOW_0x07_4  0x4004d907  /* dir=IOW, type=0xd9, nr=0x07, size=4B */
#define ECNT_GPON_IOW_0x12_4  0x4004d912  /* dir=IOW, type=0xd9, nr=0x12, size=4B */
#define ECNT_GPON_IOW_0x13_4  0x4004d913  /* dir=IOW, type=0xd9, nr=0x13, size=4B */
#define ECNT_GPON_IOW_0x15_4  0x4004d915  /* dir=IOW, type=0xd9, nr=0x15, size=4B */
#define ECNT_GPON_IOW_0x16_4  0x4004d916  /* dir=IOW, type=0xd9, nr=0x16, size=4B */
#define ECNT_GPON_IOW_0x20_4  0x4004d920  /* dir=IOW, type=0xd9, nr=0x20, size=4B */
#define ECNT_GPON_IOW_0x33_4  0x4004d933  /* dir=IOW, type=0xd9, nr=0x33, size=4B */ /* gponDevSetCounterType */
#define ECNT_GPON_IOW_0x36_4  0x4004d936  /* dir=IOW, type=0xd9, nr=0x36, size=4B */
#define ECNT_GPON_IOW_0x37_4  0x4004d937  /* dir=IOW, type=0xd9, nr=0x37, size=4B */
#define ECNT_GPON_IOW_0x38_4  0x4004d938  /* dir=IOW, type=0xd9, nr=0x38, size=4B */ /* gponDevSetKeySwithTime */
#define ECNT_GPON_IOW_0x39_4  0x4004d939  /* dir=IOW, type=0xd9, nr=0x39, size=4B */
#define ECNT_GPON_IOW_0x3A_4  0x4004d93a  /* dir=IOW, type=0xd9, nr=0x3a, size=4B */ /* gponDevClearHwCounter */
#define ECNT_GPON_IOW_0x3B_4  0x4004d93b  /* dir=IOW, type=0xd9, nr=0x3b, size=4B */ /* gponDevSetDyingGaspNum */
#define ECNT_GPON_IOW_0x3C_4  0x4004d93c  /* dir=IOW, type=0xd9, nr=0x3c, size=4B */
#define ECNT_GPON_IOW_0x3D_4  0x4004d93d  /* dir=IOW, type=0xd9, nr=0x3d, size=4B */
#define ECNT_GPON_IOW_0x3E_4  0x4004d93e  /* dir=IOW, type=0xd9, nr=0x3e, size=4B */ /* gponDevSetFilterExtBurstLengthPLOAM */
#define ECNT_GPON_IOW_0x3F_4  0x4004d93f  /* dir=IOW, type=0xd9, nr=0x3f, size=4B */ /* gponDevSetFilterUpstreamOverheadPLOAM */
#define ECNT_GPON_IOW_0x40_4  0x4004d940  /* dir=IOW, type=0xd9, nr=0x40, size=4B */
#define ECNT_GPON_IOW_0x41_4  0x4004d941  /* dir=IOW, type=0xd9, nr=0x41, size=4B */ /* gponDevSetDbaBackdoor */
#define ECNT_GPON_IOW_0x42_4  0x4004d942  /* dir=IOW, type=0xd9, nr=0x42, size=4B */ /* gponDevSetDbaBackdoorTotal */
#define ECNT_GPON_IOW_0x43_4  0x4004d943  /* dir=IOW, type=0xd9, nr=0x43, size=4B */
#define ECNT_GPON_IOW_0x44_4  0x4004d944  /* dir=IOW, type=0xd9, nr=0x44, size=4B */ /* gponDevSetDbaBackdoorYellow */
#define ECNT_GPON_IOW_0x45_4  0x4004d945  /* dir=IOW, type=0xd9, nr=0x45, size=4B */ /* gponDevSetDbaSlightModify */
#define ECNT_GPON_IOW_0x49_4  0x4004d949  /* dir=IOW, type=0xd9, nr=0x49, size=4B */ /* gponDevSetO3O4PloamCtrl */
#define ECNT_GPON_IOW_0x4B_4  0x4004d94b  /* dir=IOW, type=0xd9, nr=0x4b, size=4B */ /* gpon_dvt_aes_key_switch_by_sw */
#define ECNT_GPON_IOW_0x4C_4  0x4004d94c  /* dir=IOW, type=0xd9, nr=0x4c, size=4B */ /* gpon_dvt_sw_reset */
#define ECNT_GPON_IOW_0x4D_4  0x4004d94d  /* dir=IOW, type=0xd9, nr=0x4d, size=4B */ /* gponDevSetDbaSlightModify */
#define ECNT_GPON_IOW_0x4E_4  0x4004d94e  /* dir=IOW, type=0xd9, nr=0x4e, size=4B */ /* while */
#define ECNT_GPON_IOW_0x50_4  0x4004d950  /* dir=IOW, type=0xd9, nr=0x50, size=4B */ /* ploam_send_sleep_request_msg */
#define ECNT_GPON_IOW_0x52_4  0x4004d952  /* dir=IOW, type=0xd9, nr=0x52, size=4B */ /* ploam_send_dying_gasp */
#define ECNT_GPON_IOW_0x53_4  0x4004d953  /* dir=IOW, type=0xd9, nr=0x53, size=4B */ /* gpon_dvt_tod */
#define ECNT_GPON_IOW_0x57_4  0x4004d957  /* dir=IOW, type=0xd9, nr=0x57, size=4B */
#define ECNT_GPON_IOW_0x5A_4  0x4004d95a  /* dir=IOW, type=0xd9, nr=0x5a, size=4B */ /* stop_omci_oam_monitor */
#define ECNT_GPON_IOW_0x60_4  0x4004d960  /* dir=IOW, type=0xd9, nr=0x60, size=4B */ /* GET_HIR */
#define ECNT_GPON_IOW_0x62_4  0x4004d962  /* dir=IOW, type=0xd9, nr=0x62, size=4B */ /* GET_HIR */
#define ECNT_GPON_IOW_0x64_4  0x4004d964  /* dir=IOW, type=0xd9, nr=0x64, size=4B */ /* gponDevSetDbaShiftModify */
#define ECNT_GPON_IOW_0x65_4  0x4004d965  /* dir=IOW, type=0xd9, nr=0x65, size=4B */
#define ECNT_GPON_IOW_0x66_4  0x4004d966  /* dir=IOW, type=0xd9, nr=0x66, size=4B */
#define ECNT_GPON_IOW_0x67_4  0x4004d967  /* dir=IOW, type=0xd9, nr=0x67, size=4B */ /* GET_HIR */
#define ECNT_GPON_IOW_0x6A_4  0x4004d96a  /* dir=IOW, type=0xd9, nr=0x6a, size=4B */ /* gponDevSetDyingGaspIntvl */
#define ECNT_GPON_IOW_0x6B_4  0x4004d96b  /* dir=IOW, type=0xd9, nr=0x6b, size=4B */
#define ECNT_GPON_IOR_0x08_4  0x8004d908  /* dir=IOR, type=0xd9, nr=0x08, size=4B */ /* gponDevDumpCsr */
#define ECNT_GPON_IOR_0x09_4  0x8004d909  /* dir=IOR, type=0xd9, nr=0x09, size=4B */ /* gponDevGetIntMask */
#define ECNT_GPON_IOR_0x0A_4  0x8004d90a  /* dir=IOR, type=0xd9, nr=0x0a, size=4B */ /* gponDevDumpGemInfo */
#define ECNT_GPON_IOR_0x0B_4  0x8004d90b  /* dir=IOR, type=0xd9, nr=0x0b, size=4B */
#define ECNT_GPON_IOR_0x0D_4  0x8004d90d  /* dir=IOR, type=0xd9, nr=0x0d, size=4B */
#define ECNT_GPON_IOR_0x10_4  0x8004d910  /* dir=IOR, type=0xd9, nr=0x10, size=4B */ /* memset */
#define ECNT_GPON_IOR_0x11_4  0x8004d911  /* dir=IOR, type=0xd9, nr=0x11, size=4B */ /* gponDevDumpTcontInfo */
#define ECNT_GPON_IOR_0x14_4  0x8004d914  /* dir=IOR, type=0xd9, nr=0x14, size=4B */
#define ECNT_GPON_IOR_0x15_4  0x8004d915  /* dir=IOR, type=0xd9, nr=0x15, size=4B */
#define ECNT_GPON_IOR_0x17_4  0x8004d917  /* dir=IOR, type=0xd9, nr=0x17, size=4B */
#define ECNT_GPON_IOR_0x20_4  0x8004d920  /* dir=IOR, type=0xd9, nr=0x20, size=4B */
#define ECNT_GPON_IOR_0x21_4  0x8004d921  /* dir=IOR, type=0xd9, nr=0x21, size=4B */
#define ECNT_GPON_IOR_0x23_4  0x8004d923  /* dir=IOR, type=0xd9, nr=0x23, size=4B */
#define ECNT_GPON_IOR_0x30_4  0x8004d930  /* dir=IOR, type=0xd9, nr=0x30, size=4B */
#define ECNT_GPON_IOR_0x31_4  0x8004d931  /* dir=IOR, type=0xd9, nr=0x31, size=4B */
#define ECNT_GPON_IOR_0x32_4  0x8004d932  /* dir=IOR, type=0xd9, nr=0x32, size=4B */ /* gponDevDumpGemInfo */
#define ECNT_GPON_IOR_0x33_4  0x8004d933  /* dir=IOR, type=0xd9, nr=0x33, size=4B */ /* gponDevGetCounterType */
#define ECNT_GPON_IOR_0x34_4  0x8004d934  /* dir=IOR, type=0xd9, nr=0x34, size=4B */ /* gponDevGetResponseTime */
#define ECNT_GPON_IOR_0x35_4  0x8004d935  /* dir=IOR, type=0xd9, nr=0x35, size=4B */ /* gponDevGetSuperframe */
#define ECNT_GPON_IOR_0x36_4  0x8004d936  /* dir=IOR, type=0xd9, nr=0x36, size=4B */
#define ECNT_GPON_IOR_0x39_4  0x8004d939  /* dir=IOR, type=0xd9, nr=0x39, size=4B */
#define ECNT_GPON_IOR_0x3A_4  0x8004d93a  /* dir=IOR, type=0xd9, nr=0x3a, size=4B */ /* gponDevGetResponseTime */
#define ECNT_GPON_IOR_0x3B_4  0x8004d93b  /* dir=IOR, type=0xd9, nr=0x3b, size=4B */ /* gponDevGetDyingGaspNum */
#define ECNT_GPON_IOR_0x3C_4  0x8004d93c  /* dir=IOR, type=0xd9, nr=0x3c, size=4B */
#define ECNT_GPON_IOR_0x3D_4  0x8004d93d  /* dir=IOR, type=0xd9, nr=0x3d, size=4B */ /* gponDevGetDyingGaspMode */
#define ECNT_GPON_IOR_0x3E_4  0x8004d93e  /* dir=IOR, type=0xd9, nr=0x3e, size=4B */ /* gponDevGetFilterExtBurstLengthPLOAM */
#define ECNT_GPON_IOR_0x3F_4  0x8004d93f  /* dir=IOR, type=0xd9, nr=0x3f, size=4B */ /* gponDevGetFilterUpstreamOverheadPLOAM */
#define ECNT_GPON_IOR_0x40_4  0x8004d940  /* dir=IOR, type=0xd9, nr=0x40, size=4B */
#define ECNT_GPON_IOR_0x41_4  0x8004d941  /* dir=IOR, type=0xd9, nr=0x41, size=4B */
#define ECNT_GPON_IOR_0x45_4  0x8004d945  /* dir=IOR, type=0xd9, nr=0x45, size=4B */
#define ECNT_GPON_IOR_0x49_4  0x8004d949  /* dir=IOR, type=0xd9, nr=0x49, size=4B */ /* gponDevGetO3O4PloamCtrl */
#define ECNT_GPON_IOR_0x4A_4  0x8004d94a  /* dir=IOR, type=0xd9, nr=0x4a, size=4B */ /* gponDevGetTxSyncOffset */
#define ECNT_GPON_IOR_0x54_4  0x8004d954  /* dir=IOR, type=0xd9, nr=0x54, size=4B */
#define ECNT_GPON_IOR_0x55_4  0x8004d955  /* dir=IOR, type=0xd9, nr=0x55, size=4B */
#define ECNT_GPON_IOR_0x61_4  0x8004d961  /* dir=IOR, type=0xd9, nr=0x61, size=4B */ /* GET_HIR */
#define ECNT_GPON_IOR_0x63_4  0x8004d963  /* dir=IOR, type=0xd9, nr=0x63, size=4B */ /* GET_HIR */
#define ECNT_GPON_IOR_0x6A_4  0x8004d96a  /* dir=IOR, type=0xd9, nr=0x6a, size=4B */ /* gponDevGetDyingGaspIntvl */
#define ECNT_GPON_IOR_0x6C_4  0x8004d96c  /* dir=IOR, type=0xd9, nr=0x6c, size=4B */
#define ECNT_GPON_IOR_0x6D_4  0x8004d96d  /* dir=IOR, type=0xd9, nr=0x6d, size=4B */

/* IF commands (magic 0xda) - 25 ioctls */
#define ECNT_IF_IOW_0x2B_1  0x4001da2b  /* dir=IOW, type=0xda, nr=0x2b, size=1B */ /* xmcs_set_rogue_state */
#define ECNT_IF_IOW_0x50_2  0x4002da50  /* dir=IOW, type=0xda, nr=0x50, size=2B */ /* xmcs_check_allocid_exist */
#define ECNT_IF_IOW_0x01_4  0x4004da01  /* dir=IOW, type=0xda, nr=0x01, size=4B */
#define ECNT_IF_IOW_0x03_4  0x4004da03  /* dir=IOW, type=0xda, nr=0x03, size=4B */
#define ECNT_IF_IOW_0x05_4  0x4004da05  /* dir=IOW, type=0xda, nr=0x05, size=4B */
#define ECNT_IF_IOW_0x06_4  0x4004da06  /* dir=IOW, type=0xda, nr=0x06, size=4B */
#define ECNT_IF_IOW_0x08_4  0x4004da08  /* dir=IOW, type=0xda, nr=0x08, size=4B */
#define ECNT_IF_IOW_0x0A_4  0x4004da0a  /* dir=IOW, type=0xda, nr=0x0a, size=4B */
#define ECNT_IF_IOW_0x0B_4  0x4004da0b  /* dir=IOW, type=0xda, nr=0x0b, size=4B */
#define ECNT_IF_IOW_0x0C_4  0x4004da0c  /* dir=IOW, type=0xda, nr=0x0c, size=4B */
#define ECNT_IF_IOW_0x20_4  0x4004da20  /* dir=IOW, type=0xda, nr=0x20, size=4B */ /* FUN_0003b7b4 */
#define ECNT_IF_IOW_0x21_4  0x4004da21  /* dir=IOW, type=0xda, nr=0x21, size=4B */ /* xmcs_set_link_detection */
#define ECNT_IF_IOW_0x24_4  0x4004da24  /* dir=IOW, type=0xda, nr=0x24, size=4B */ /* xmcs_set_wan_cnt_stats */
#define ECNT_IF_IOW_0x25_4  0x4004da25  /* dir=IOW, type=0xda, nr=0x25, size=4B */
#define ECNT_IF_IOW_0x29_4  0x4004da29  /* dir=IOW, type=0xda, nr=0x29, size=4B */
#define ECNT_IF_IOW_0x42_4  0x4004da42  /* dir=IOW, type=0xda, nr=0x42, size=4B */
#define ECNT_IF_IOW_0x43_4  0x4004da43  /* dir=IOW, type=0xda, nr=0x43, size=4B */
#define ECNT_IF_IOW_0x45_4  0x4004da45  /* dir=IOW, type=0xda, nr=0x45, size=4B */
#define ECNT_IF_IOW_0x47_4  0x4004da47  /* dir=IOW, type=0xda, nr=0x47, size=4B */
#define ECNT_IF_IOW_0x4A_4  0x4004da4a  /* dir=IOW, type=0xda, nr=0x4a, size=4B */
#define ECNT_IF_IOW_0x4B_4  0x4004da4b  /* dir=IOW, type=0xda, nr=0x4b, size=4B */ /* xmcs_remove_tcont_info */
#define ECNT_IF_IOW_0x4F_4  0x4004da4f  /* dir=IOW, type=0xda, nr=0x4f, size=4B */ /* gpon_stop_silence */
#define ECNT_IF_IOW_0x81_4  0x4004da81  /* dir=IOW, type=0xda, nr=0x81, size=4B */
#define ECNT_IF_IOW_0x83_4  0x4004da83  /* dir=IOW, type=0xda, nr=0x83, size=4B */
#define ECNT_IF_IOW_0x84_4  0x4004da84  /* dir=IOW, type=0xda, nr=0x84, size=4B */

/* FDET commands (magic 0xdb) - 4 ioctls */
#define ECNT_FDET_IOW_0x03_4  0x4004db03  /* dir=IOW, type=0xdb, nr=0x03, size=4B */
#define ECNT_FDET_IOR_0x01_4  0x8004db01  /* dir=IOR, type=0xdb, nr=0x01, size=4B */ /* FUN_0003f324 */
#define ECNT_FDET_IOR_0x02_4  0x8004db02  /* dir=IOR, type=0xdb, nr=0x02, size=4B */
#define ECNT_FDET_IOR_0x03_4  0x8004db03  /* dir=IOR, type=0xdb, nr=0x03, size=4B */ /* _raw_spin_lock_irqsave */

#endif /* _ECNT_PON_IOCTL_H_ */

```