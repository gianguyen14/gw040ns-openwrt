// SPDX-License-Identifier: GPL-2.0-only
/* Drives the WED driver the way mt7915e does, without a Wi-Fi chip behind it: for
 * the QEMU twin only (wed-base=0x1fa02000, memory at 0x22000000). It puts a PCI
 * device of its own on the empty bus of the second PCIe port. Each "echo N >
 * /sys/module/wed_selftest/parameters/run" does N rounds of attach, ring setup,
 * start, station flush, chip reset, detach. Never for a real board. */
#include <linux/io.h>
#include <linux/module.h>
#include <linux/pci.h>
#include <linux/soc/mediatek/mtk_wed.h>

static struct mtk_wed_device wed;
static struct pci_dev *ep;
static void __iomem *bar;
static int resets;

static u32 st_init_buf(void *ptr, dma_addr_t phys, int token)
{
	memset(ptr, 0, 72);
	return 72;	/* MT_TXD_SIZE + struct mt76_connac_fw_txp */
}
static int st_offload_enable(struct mtk_wed_device *w) { return 0; }
static void st_offload_disable(struct mtk_wed_device *w) { }
static int st_reset(struct mtk_wed_device *w) { resets++; return 0; }
static void st_reset_complete(struct mtk_wed_device *w) { }

static int one_round(int n)
{
	u32 base = 0x22000000;
	int i, err;

	memset(&wed, 0, sizeof(wed));
	wed.wlan.pci_dev = ep;
	wed.wlan.bus_type = MTK_WED_BUS_PCIE;
	wed.wlan.base = bar;
	wed.wlan.phy_base = base;
	wed.wlan.wpdma_int = base + 0xd7010;
	wed.wlan.wpdma_mask = base + 0xd7014;
	wed.wlan.wpdma_phys = base + 0xd7000;
	wed.wlan.wpdma_tx = base + 0xd4300;
	wed.wlan.wpdma_txfree = base + 0xd4500;
	wed.wlan.nbuf = 7168;
	wed.wlan.token_start = 8192 - 7168;
	wed.wlan.tx_tbit[0] = 30;
	wed.wlan.tx_tbit[1] = 31;
	wed.wlan.txfree_tbit = 1;
	wed.wlan.wcid_512 = true;
	wed.wlan.init_buf = st_init_buf;
	wed.wlan.offload_enable = st_offload_enable;
	wed.wlan.offload_disable = st_offload_disable;
	wed.wlan.reset = st_reset;
	wed.wlan.reset_complete = st_reset_complete;

	err = mtk_wed_device_attach(&wed);
	if (err)
		return err;
	for (i = 0; i < 2 && !err; i++)
		err = mtk_wed_device_tx_ring_setup(&wed, i, bar + 0xd4300 + i * 16, false);
	if (!err)
		err = mtk_wed_device_txfree_ring_setup(&wed, bar + 0xd4500);
	if (!err) {
		mtk_wed_device_start(&wed, BIT(30) | BIT(31) | BIT(1));
		mtk_wed_device_irq_set_mask(&wed, BIT(1));
		mtk_wed_device_irq_get(&wed, ~0);
		for (i = 0; i < 4; i++)
			mtk_wed_device_flow_flush(&wed, i ? i : 0x3ff);
		if (n & 1) {	/* what mt7915_dma_reset() does */
			mtk_wed_device_stop(&wed);
			mtk_wed_device_dma_reset(&wed);
			for (i = 0; i < 2 && !err; i++)
				err = mtk_wed_device_tx_ring_setup(&wed, i, bar + 0xd4300 + i * 16, true);
			mtk_wed_device_start(&wed, BIT(1));
		}
	}
	mtk_wed_device_detach(&wed);
	return err;
}

static int run_set(const char *val, const struct kernel_param *kp)
{
	int n, i, err;

	err = kstrtoint(val, 0, &n);
	if (err || !ep)
		return err ?: -ENODEV;
	for (i = 0; i < n; i++) {
		err = one_round(i);
		if (err) {
			pr_err("wed_selftest: round %d: %d\n", i, err);
			return err;
		}
	}
	pr_info("wed_selftest: %d rounds ok\n", n);
	return 0;
}
static const struct kernel_param_ops run_ops = { .set = run_set };
module_param_cb(run, &run_ops, NULL, 0200);

/* config space of the only device, 0001:00:03.0: no BARs, no capabilities */
#define ST_DEVFN PCI_DEVFN(3, 0)
static int cfg_read(struct pci_bus *b, unsigned int devfn, int where, int size, u32 *val)
{
	u32 v = 0;

	if (devfn != ST_DEVFN) {
		*val = ~0;
		return PCIBIOS_DEVICE_NOT_FOUND;
	}
	switch (where & ~3) {
	case PCI_VENDOR_ID: v = 0x790614c3; break;
	case PCI_CLASS_REVISION: v = 0x02800000; break;
	}
	v >>= (where & 3) * 8;
	*val = size == 4 ? v : v & ((1 << (size * 8)) - 1);
	return PCIBIOS_SUCCESSFUL;
}
static int cfg_write(struct pci_bus *b, unsigned int devfn, int where, int size, u32 val)
{
	return PCIBIOS_SUCCESSFUL;
}
static struct pci_ops cfg_ops = { .read = cfg_read, .write = cfg_write };
static struct pci_ops *old_ops;
static struct pci_bus *bus;

static int __init st_init(void)
{
	bus = pci_find_bus(1, 0);
	if (!bus || !list_empty(&bus->devices)) {
		pr_err("wed_selftest: no empty bus 0001:00\n");
		return -ENODEV;
	}
	bar = ioremap(0x22000000, 0x100000);
	if (!bar)
		return -ENOMEM;
	pci_lock_rescan_remove();
	old_ops = pci_bus_set_ops(bus, &cfg_ops);
	ep = pci_scan_single_device(bus, ST_DEVFN);
	if (ep)
		pci_bus_add_device(ep);
	pci_unlock_rescan_remove();
	if (!ep) {
		pr_err("wed_selftest: no device\n");
		pci_bus_set_ops(bus, old_ops);
		iounmap(bar);
		return -EIO;
	}
	pr_info("wed_selftest: device %s\n", pci_name(ep));
	return 0;
}
static void __exit st_exit(void)
{
	pci_stop_and_remove_bus_device_locked(ep);
	pci_bus_set_ops(bus, old_ops);
	iounmap(bar);
}
module_init(st_init);
module_exit(st_exit);
MODULE_DESCRIPTION("EN7523 WED driver exerciser for the QEMU twin");
MODULE_LICENSE("GPL");
