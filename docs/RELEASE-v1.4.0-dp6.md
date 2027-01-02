# v1.4.0-dp6: test firmware for the GW040-NS

**Experimental. It has run in the emulator only, on no modem.** It is no replacement for v1.3.0, and it
makes no claim to be faster than the stock firmware: nobody has measured that yet.

| New | State |
|---|---|
| STP can block a cable loop between LAN ports (955-01) | emulator: blocked, the old driver did not. On the modem: to be seen |
| A Wi-Fi client that leaves does not wipe the hardware flows of the others (955-02) | tests with the real driver code |
| Wi-Fi uploads in hardware after every boot, as an option | the path itself ran on a modem with DP5, the option is new |
| `gw040ns-bench`: the same measurement on stock and OpenWrt | tested with made-up input |
| Programs on `/mnt/ext` start after it is mounted | unit test |

Hardware acceleration is off after the first boot of this firmware. Tick "Hardware flow offloading" on
the firewall page to get it back. The NPU firmware is the vendor's and is not included.

It has the partition table of DP5.6 with the optional `/mnt/ext`. The stock slot, the bootloader and the
factory data are not touched. Going back: flash v1.3.0 or your earlier image with sysupgrade.

What is known to be open: the storm meter of the switch has no effect on the modem, CPU at rest is higher
with everything on, and there are no stock numbers. See [STOCK-COMPARISON.md](STOCK-COMPARISON.md).
