# Changelog

All notable changes to **VNPT iGate GW040-NS OpenWrt** are documented in this file.

## [v1.4.0-dp6] - experimental

Nothing in this entry has run on a modem yet.

- **A cable loop between LAN ports:** the Ethernet driver took the whole switch tag as the port number, so a BPDU with another bit set got lost and STP could not block the loop. Now it takes the port bits only, as the vendor driver does (955-01). In the emulator the looped port is blocked. Needs STP on the bridge: `uci set network.@device[0].stp=1` for `br-lan`, off by default.
- **A Wi-Fi client that leaves** no longer wipes the hardware flows of everybody, only its own are removed (955-02). Full wipe as before when that is not safe.
- **Wi-Fi uploads in hardware after every boot:** option `gw040ns_accel.main.wifi_up`, also on the hardware acceleration page. Off by default, needs the NPU firmware.
- `gw040ns-bench` measures rate, CPU, interrupts, latency and what went past the CPU. It runs on the stock firmware too, and compares runs.
- Services with their program on `/mnt/ext` start once it is mounted. Before, they came up too early and failed. The setting of `/mnt/ext` is kept over an upgrade.
- The hardware acceleration page said that it is never persistent and that Wi-Fi is not included. Both were out of date.
- Four checks of `test_accel_preflight.sh` read the kernel log of the computer they ran on. They have their own now, and one more case.
- Two more checks of it waited 0.3 s for a reload of the Wi-Fi driver and failed on a busy computer. They wait for it now, up to 10 s. `test_first_boot_defaults.sh` did not know the MAC of eth0 that DP5 added; it now checks that it is set when missing and kept when the user has one.
- docs/STOCK-COMPARISON.md: stock firmware and OpenWrt side by side, with what is not known.

## [v1.3.0] - 2027-01-01

The files of v1.3.0-rc4, unchanged. One modem was upgraded to them from dp4.5.1: `gw040ns-validate` gave PASS=13 WARN=0 FAIL=0. The rest of the hardware run (C3 to C7) was skipped; docs/RELEASE-v1.3.0.md lists what nobody has tried.

- **"Hardware flow offloading" on the firewall page switches HW NAT, WED and NPU on and off**, and they start again after every boot while it is ticked. Off in a new firmware, and off again after an upgrade. WED and NPU need the two firmware files of the vendor, which are not included; without them it is HW NAT only. The NPU starts once for each boot, so off and on again gives HW NAT only until the next one. Replaces `scripts/accel-auto.sh`, which an upgrade removes.
- **GPON could stay off after a boot:** the guard read the laser state a second time after the good answer, and the file is empty while the sensors are being read. Since v1.2.0.
- `gw040ns-accel` makes one change at a time: an "enable" that had begun can no longer undo a "disable".
- After a tick it takes a few seconds to minutes, and Wi-Fi goes away for a moment. If the start fails the option goes back to off.

- **On a modem: neither the storm meter nor STP stops a cable loop between two LAN ports.** The switch takes the limit of `gw040ns-storm` and the storm goes on; BPDUs do not get to the LAN ports. Details in docs/HARDWARE-CAPABILITIES.md. Both still to be fixed in the driver.
- `scripts/loop-guard.sh`: until then, takes one port of a loop down in software, for two minutes at a time. Not in the image. One run on a modem: a real loop was cut after about 8 s.
- `scripts/accel-auto.sh`: starts HW NAT, WED and NPU after every boot, for a modem where a trial by hand went well. Not in the image. Falls back to HW NAT only or to software, and does not try again after a start that was cut off. On a modem it started all three after a restart and kept them after its 10 minute trial. 280 s after the start the GPON port had received 780 MB, the CPU had seen 2.3 MB of it.

## [v1.3.0-dp4.5.1] - experimental, script only

- **On a modem: HW NAT hands downloads to the WED.** 63 flows bound, 0 refused, 0 frames dropped by the NPU. One speed test on a phone gave 559/256 Mbit/s at 59 % CPU (15 s window). Earlier runs on the same modem: 478 Mbit/s at 79 % in software, up to 482 at 79 to 88 % with HW NAT alone. Single runs, not a controlled comparison.
- **`enable` no longer fails when the optics file is busy.** The kernel gives up after 100 ms while it reads the sensors, the file is empty then, and the check took that for a fault. Now it reads again, up to 7 times, only when there is no state at all. A state that reads bad is still refused at once.

## [v1.3.0-dp4.5] - experimental

- **On a modem: NPU and WED ran together** for the 90 s seen so far: 363121 frames (362 MB) received through the NPU, none dropped, both transmit rings of the WED emptied. HW NAT to the WED did not start, see dp4.5.1. No speed or CPU figure yet.

- **NPU and WED together.** The Wi-Fi driver refused the NPU as soon as the WED was attached. The WED of this chip only sends, so the two do not share a ring. `gw040ns-accel set wed on` now loads the Wi-Fi driver once with both, when the NPU firmware is there.
- **New switch `set wdma on`:** HW NAT may hand downloads to the WED without the CPU. The driver had this path, no command reached it. Needs `set wed on`, `set downstream on` and then `enable`.
- **Refused now:** loading the Wi-Fi driver again while HW NAT runs (a modem restarted by itself when this was done), and a second start of the NPU in the same boot. The switch itself does nothing then, the Wi-Fi stays up.
- `/etc/gw040ns-npu.log` also gets CPU time, traffic, PPE and WED state, up to 280 s after the start.
- One assertion of the script test was replaced: it expected `set wed on` after `set npu on` to load the driver with both, which cannot work on the chip.

## [v1.3.0-dp4.4] - experimental

- **NPU, no answer to the first message: found.** The log of dp4.3 from a modem shows that the firmware had started completely and core 0 had taken the message, and then stood in its own print function. Core 0 waits for the host's receive rings and prints a line as soon as it sees them; the driver set the rings and sent the message in the same moment. The message handler prints, too, and waited for the lock that its own core held. The messages are now sent before the rings are set, as the vendor's system does.
- **NPU, receive rings:** the host index now starts at 0 and points to the next descriptor, as in the vendor's system. Before, it was always one behind, so the two indices were never equal and the interrupt might not have gone quiet. The unit test expected the old value and was corrected.
- **NPU, messages:** one second instead of 50 ms for an answer. Some commands print about 250 characters on a slow serial port before they answer.
- **NPU log:** `/etc/gw040ns-npu.log` also gets the counters, the state of the firmware and the ring indices of the Wi-Fi chip after 30, 90 and 170 s.
- **First run on a modem:** the firmware answered every message, and both bands received through the NPU (230988 frames, 180 MB in 170 s, none dropped).
- Known: NPU and WED cannot be on together yet, the Wi-Fi driver refuses the NPU while the WED is attached.

## [v1.3.0-dp4.3] - experimental

- **NPU, first real start on a modem:** the four cores were started, the firmware did not answer the first message, the modem went back to software and stayed up. One fault found: two values for the firmware were read from the chip SCU (`0x1fa20000`) and not from the SCU (`0x1fb00000`), so the firmware was told that it runs on an FPGA board, and it takes its delays and timers from that. Fixed; whether this was the reason is not known. The first answer may now take 5 s, and if there is none the log says where each core is.
- **`gw040ns-accel set npu on` and `set wed on` never reached the Wi-Fi driver.** They passed `npu_enable=1` and `wed_enable=1` to `modprobe`, and the one of OpenWrt ignores options on its command line. Now `insmod` is used, and the option is read back. So the NPU was not started in either trial on a modem, and what dp4.2 says below about the reason of the failure is wrong. The waiting for the marker is a real fault of the driver, but nobody had got that far. The restart in the first trial came while the Wi-Fi driver was loaded again with HW NAT on; its cause is not known.

## [v1.3.0-dp4.2] - experimental

- **NPU:** on a modem the first start with the vendor's firmware failed and the modem restarted by itself. The start failed because of this driver: it waited for a ready marker that only OpenNPU writes, so it could never work with the vendor's firmware. It now sends its first message as the vendor's driver does and goes by the answer. Why the modem restarted is not known; after a failed start the cores were left running, now they are switched off. Every step of a start is logged, and `gw040ns-accel set npu on` keeps that log in `/etc/gw040ns-npu.log`, where it survives a restart. **Do not try the NPU or WED without being next to the modem.**
- **`gw040ns-accel status`** said that no flow was bound when only downloads were, which is the normal case with Wi-Fi clients.

## [v1.3.0-dp4.1] - experimental, HW NAT of Wi-Fi downloads seen working on a modem

- **No flow was offloaded on a real line (`953-08`):** the OLT of the provider chooses the GEM port by 802.1p priority, and the driver refused every flow of such a VLAN. The PPE sends with priority 0, as the CPU path does, so it now uses the service of priority 0. A VLAN device with an egress map is still refused.
- **`gw040ns-wifi-check`** says why nothing went through the PPE.
- **`gw040ns-storm`:** a changed rate could be reported as set while the old one stayed in force, because the kernel frees the old meter late. The script now waits for that.
- **Tests:** `olt_mapper.py`, an OLT with an 802.1p mapper. The simulated OLT had one GEM port for everything, which is why dp4 passed.

## [v1.3.0-dp4] - experimental, on a modem HW NAT started and stopped cleanly but offloaded nothing

Every engine of the chip that the driver can reach, each with a switch of its own, all off at boot. Table of what is proven and how: [docs/DP4-ACCELERATION.md](docs/DP4-ACCELERATION.md).

- **HW NAT for downloads (`953-01`, `953-07`):** GPON to LAN. The reason for refusing it so far was wrong: nothing about the GEM port is checked on receive in software either. A flow is bound only for packets of its own port and VLAN, which now goes for uploads too. The kernel did not tell the driver the VLAN of a flow; without that no download would have been offloaded.
- **HW NAT for Wi-Fi downloads without WED (`953-02`):** the PPE rewrites the packet and hands it to the CPU, which only has to put it on the air. After the work of Mehmet Salih and laserbirdx on two other boards.
- **IPv6 (`953-06`):** flows left with a wrong source MAC address.
- **NPU (`953-03`):** the block is not touched before it is switched on, so its node is on in the device tree now. It takes over a TX ring only after a check that the ring is unused. The firmware is not included.
- **QDMA (`953-04`, `953-05`):** flow control from the PSE, pacing to the switch, interrupt deferral.
- **`gw040ns-accel set NAME on|off`** for each of them, under the same time limit; `disable`, the end of the trial and every boot put all of them back.
- **`gw040ns-wifi-check`:** compares software and hardware over Wi-Fi alone, for modems without a cable nearby.

## [v1.3.0-dp3] - experimental, not run on hardware

For testers. Built on rc3 with the PPE and datapath work since then. HW NAT, WED, NPU and LRO stay off; `gw040ns-accel enable` starts a trial that ends by itself.

- **Security:** uhttpd 2026.11.05 (GHSA-788h-w5m4-j5xv: root for anyone who reaches the web interface) and the other OpenWrt fixes up to 30 December 2026, the same as in v1.2.1-security1. The build stops at an older package.
- **HW NAT trial locked itself out (`952-05`):** a write-back of the PPE that came early was taken for a late one and the driver refused to start again. Not a matter of load on the machine that ran the test, as was thought first.
- **Laser (`952-01`):** a work item could switch the transmitter on again between shutdown and reset. The flag and the pin now change under one lock.
- **Transmit (`951-04`, `952-02`, `952-04`):** the hardware is told about every packet, also when a burst ends with one that is dropped or with a full ring. A dropped OAM frame no longer touches the state of another queue without its lock.
- **Receive (`951-02`, `951-05`):** room for the headers in front of each packet; a ring that ran dry for lack of memory is filled again.
- **Broadcast storms (`951-01`):** a limit in the switch, for what is the same in either reading of the register.
- **`gw040ns-accel`:** the trial also ends when the shell or its watcher dies, and takes WED, NPU and LRO out of the path. Counters show whether NPU and LRO did anything.
- **Known:** when the packet engine stops for ten seconds, pppd gives the session up and dials again, which takes a few seconds more. Every new PPPoE session loses one packet some seconds after it starts, in the model, also without any offload; the cause is not known yet. When the kernel itself stops, nothing in software helps; there is no watchdog device.
- Test the speed between two computers, one on each side. A test that runs on the modem says nothing about HW NAT.

## [v1.3.0-rc3] - prerelease, not run on hardware

rc2 with the fixes below. HW NAT, WED and NPU stay off by default.

- **Image check before an upgrade** uses the `crc32` of busybox instead of compressing the whole image to get at its checksum. Same check, about a fortieth of the work.
- **GPON down until the next reboot after the driver was loaded again (`950-50`):** the ONU got a new device number, and `omcictl` and the web interface went on asking for the old one. The serial number was not applied.
- **GPON stuck in O2 after a burst of PLOAM messages during a restart (`950-51`):** old messages stayed in the FIFO without an interrupt, or a part of one shifted all later ones. A session now starts with an empty FIFO. Seen in the twin; whether the hardware can get there is not known.
- **Bad blocks found at run time (`963`):** one block in sixteen that was marked bad while the system ran was still taken for good until the next boot, because the old status was not cleared where an entry crosses a 32-bit word. The mark on the flash itself was always written. The code is from mainline; rc2 and v1.2.0 have it.
- Build: `wpad-mbedtls` is no longer built next to `wpad-openssl`. Both made a `hostapd-utils` package and it was chance which one got into the image.
- **`gw040ns-validate`** in the image was still the one of v1.2.0. The new one also checks that settings are on flash and that the kernel log is clean.
- **NPU driver (experimental, off):** used the command numbers of the GPL enum, which are not those of the EN7523 firmware. It would have failed on hardware, and frames could have reached the PPE. Now follows the firmware's own table: packet buffer, block ack nodes, PCIe port type, force to CPU; each band through its own PCIe function (`mt76 104`). With the NPU node enabled, the LAN QDMA leaves TX ring 6 to the NPU (`950-52`).
- **WED (experimental, off):** the MT7916 needs CTXD and TX flow control for a WED version 1 (`mt76 105`), and the WED takes 8-bit station numbers, not `0x3ff` (`950-53`). From the stock driver, and seen on another board with the same chips.
- **`gw040ns-omci-autoseed` (contributed, opt-in):** fills empty OMCI identity fields from the `reservearea` of the unit. Reads only, never runs by itself, stops on a conflict with what is set.
- `docs/NPU-EXTERNAL-SOURCES.md`: what other EN7523 NPU projects show and what they do not. `docs/OPENNPU-PLAN.md`: plan and provenance rules for a free firmware.

## [v1.3.0-rc2] - not released, not run on hardware

HW NAT of rc1 must not be used: see the first two entries.

### Fixed
- **Flows stayed in hardware after a firewall reload (`950-46`)** and passed traffic the new rules forbid, as long as they carried traffic. Off by default, so v1.2.0 and a default rc1 are not affected.
- **No flow towards GPON was ever bound (`950-46`).**
- **FOE table life cycle (`950-46`):** late writes are found whatever their delay, the settle check covers all retired tables, SRAM entries are not used, closed and idle connections no longer wipe the table, no restart after the driver is removed, no long sleep while networking waits.
- **Settings lost at the next reboot, `jffs2: cannot read OOB ... error -74` (`960`, `961`):** JFFS2 put its clean marker into spare bytes of the W25N01KV that share an ECC codeword with the first page of the block and must not be written separately (datasheet 7.2.4). It now uses the eight bytes without ECC, and one unreadable marker no longer makes the whole overlay unusable. v1.2.0 has this defect.
- **Settings of the first boot lost (`81_gw040ns_overlay_guard`):** the guard took the normal RAM overlay of a first boot for a failure and put a second one on top. v1.2.0 has this defect.
- **Settings lost after a power cut (fstools `901`):** an overlay whose first NAND block was just erased, or whose state link was lost, was taken for empty and overwritten with defaults.
- **Every upgrade reset the OLT profile, host name, time zone, flow offloading, packet steering and changed MAC addresses** to the defaults of the image, because the first-boot script also runs after a sysupgrade. With a profile other than `generic` GPON could stay down after an upgrade. Settings taken over from the old system are now left alone; only hardware offload is still switched off. An upgrade *to* v1.2.0 or older still resets them.
- **Locking between the GPON driver and the network core (`950-49`):** the user count of the WAN QDMA and the egress meter table were changed without the locks that opening an interface and tc use.
- **Flow lookup without the RCU read lock (`950-48`), inode leaked by every whiteout rename on JFFS2 (`962`).** Found with a debug kernel.
- **Upgrade with the overlay in RAM** is refused: it would have replaced the settings on flash with the ones in RAM.

### Experimental (off by default)
- **Wi-Fi receive through the NPU:** host driver and mt76 patch (`mt7915e npu_enable`). Needs the vendor firmware from your own unit and a device tree with the NPU enabled; neither is in the image.

### Added
- `scripts/build-private.sh`: clean local build of a commit, compared with another one. The GitHub firmware workflow uploads hashes only.
- `tests/twin/hil_flow.py`, `hil_gpon_flow.py`: the real driver with real connections, in the twin or on a board with one cable and a serial console.
- `tests/twin/hil_sysupgrade.py`: from one image to another with the tools of the running one; settings kept, nothing written outside slot B.
- The twin tests fail on any warning of the kernel.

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
