/* SPDX-License-Identifier: GPL-2.0-only */
/* Lifecycle of airoha_wed.c against a small WED/WDMA register model. */
#include "shim.h"
#include "airoha_wed.c"

int warns, errors, crits, live_allocs, fail_after = -1, modrefs, noderefs;
const struct mtk_wed_ops *mtk_soc_wed_ops;
static u32 wed[2][0xb00 / 4], wdma[2][0x400 / 4], pcie[2][1024], bar[0x100000 / 4];
static int accesses, drops, last_wcid, busy_stuck, reset_stuck, offload_on;
static struct device_node nodes[2], host_np;
static struct platform_device pdevs[2];
static struct device host_parent = { .of_node = &host_np };
static struct pci_host_bridge bridge = { .dev = { .parent = &host_parent } };
static struct pci_bus bus;
static struct pci_dev wifi = { .bus = &bus };
static struct airoha_eth *ETH = (void *)0x1000;

struct pci_host_bridge *pci_find_host_bridge(struct pci_bus *b) { (void)b; return &bridge; }
bool of_device_is_available(struct device_node *n) { (void)n; return true; }
struct platform_device *of_find_device_by_node(struct device_node *n) { return &pdevs[n - nodes]; }
struct regmap *syscon_regmap_lookup_by_phandle(struct device_node *n, const char *p) { (void)p; return (void *)wed[n - nodes]; }
void *of_iomap(struct device_node *n, int i) { assert(i == 1); return wdma[n - nodes]; }
void *ioremap(u32 a, u32 n) { (void)n; return pcie[a == 0x1fa92000]; }
int of_address_to_resource(struct device_node *n, int i, struct resource *r)
{ r->start = n == &host_np ? 0x1fa92000 : i ? 0x1fa06000 : 0x1fa02000; return 0; }

int regmap_read(struct regmap *m, u32 reg, u32 *val)
{
	u32 *w = (void *)m;
	accesses++;
	*val = w[reg / 4];
	if (busy_stuck && reg == MTK_WED_WDMA_GLO_CFG) *val |= MTK_WED_WDMA_GLO_CFG_RX_DRV_BUSY;
	if (reg == MTK_WED_TX_BM_INTF) *val = FIELD_PREP(MTK_WED_TX_BM_INTF_TKFIFO_FDEP, 0x40);
	return 0;
}
int regmap_write(struct regmap *m, u32 reg, u32 val)
{
	u32 *w = (void *)m;
	accesses++;
	assert(reg < 0xb00);
	if (reg == MTK_WED_RESET && !reset_stuck) {	/* self clearing */
		if (val & MTK_WED_RESET_WED) memset(w, 0, 0xb00);
		return 0;
	}
	w[reg / 4] = val;
	return 0;
}
u32 readl(const void *p) { accesses++; return *(const u32 *)p; }
void writel(u32 v, void *p) { accesses++; *(u32 *)p = v; }

void airoha_ppe_en7523_wdma_drop(struct airoha_eth *eth, int idx, int wcid)
{
	/* the PPE side takes flow_offload_mutex: our lock must not be held */
	assert(!airoha_wed_lock.held && eth == ETH && idx == 1);
	if (wcid < 0) assert(!airoha_wed_flow_allowed(idx));
	drops++; last_wcid = wcid;
}

static u32 init_buf(void *p, dma_addr_t a, int t) { (void)p; (void)a; (void)t; return 128; }
static int off_en(struct mtk_wed_device *w) { (void)w; offload_on++; return 0; }
static void off_dis(struct mtk_wed_device *w) { (void)w; offload_on--; }
static struct mtk_wed_device dev;
static int attach(void)
{
	memset(&dev, 0, sizeof(dev));
	dev.wlan.pci_dev = &wifi; dev.wlan.bus_type = MTK_WED_BUS_PCIE;
	dev.wlan.base = bar; dev.wlan.phy_base = 0x20000000;
	dev.wlan.wpdma_phys = 0x200d7000; dev.wlan.wpdma_int = 0x200d7200;
	dev.wlan.wpdma_mask = 0x200d7204; dev.wlan.wpdma_tx = 0x200d7300;
	dev.wlan.wpdma_txfree = 0x200d7410;
	dev.wlan.nbuf = 512; dev.wlan.token_start = 1024;
	dev.wlan.tx_tbit[0] = 30; dev.wlan.tx_tbit[1] = 31; dev.wlan.rx_tbit[0] = 18;
	dev.wlan.init_buf = init_buf; dev.wlan.offload_enable = off_en; dev.wlan.offload_disable = off_dis;
	return mtk_wed_device_attach(&dev);
}
static void bring_up(void)
{
	assert(!mtk_wed_device_tx_ring_setup(&dev, 0, &bar[0xd7300 / 4], false));
	assert(!mtk_wed_device_tx_ring_setup(&dev, 1, &bar[0xd7310 / 4], false));
	assert(!mtk_wed_device_txfree_ring_setup(&dev, &bar[0xd7410 / 4]));
	mtk_wed_device_start(&dev, BIT(1));
	assert(dev.running);
}
#define W(r) wed[1][(r) / 4]
#define D(r) wdma[1][(r) / 4]

int main(void)
{
	int i, base, n;

	bus.self = NULL; noderefs = 2;
	for (i = 0; i < 2; i++) assert(!airoha_wed_add_hw(ETH, &nodes[i], i));
	assert(!accesses); puts("ok   registering the blocks touches no register");
	base = live_allocs;

	assert(attach() == -ENODEV && !accesses && !modrefs && live_allocs == base && !dev.ops);
	puts("ok   en7523_wed=0: attach refused, no register access, nothing allocated");

	en7523_wed = 1;
	assert(!attach() && dev.wdma_idx == 1 && dev.version == 1);
	assert(W(MTK_WED_WDMA_CFG_BASE) == 0x1fa00000 && W(MTK_WED_WDMA_OFFSET0) == 0x66046620 &&
	       W(MTK_WED_WDMA_OFFSET1) == 0x65006400 && W(MTK_WED_PCIE_CFG_BASE) == 0x1fa92000 &&
	       W(MTK_WED_WPDMA_CFG_BASE) == 0x200d7000 && W(MTK_WED_WDMA_GLO_CFG) == 0x00210020 &&
	       (D(MTK_WDMA_GLO_CFG) & 0x1c000000) == 0x1c000000);
	puts("ok   attach picks WED1 for the second PCIe port and writes the vendor values");
	pcie[1][0x420 / 4] = 0x00000001;
	bring_up();
	assert(W(MTK_WED_EXT_INT_MASK) == 0x006f0013 && W(MTK_WED_WPDMA_INT_TRIGGER) == 0x32 &&
	       D(MTK_WDMA_INT_MASK) == 0x30000 && (W(MTK_WED_GLO_CFG) & 5) == 5 &&
	       (pcie[1][0x420 / 4] & BIT(23)));
	assert(W(MTK_WED_TX_BM_DYN_THR) == 0x007f0001 && !(W(MTK_WED_TX_BM_CTRL) & MTK_WED_TX_BM_CTRL_PAUSE));
	puts("ok   start: rings, buffer manager and interrupts as the vendor sets them");
	assert(airoha_wed_flow_prepare(1) == -EOPNOTSUPP && !airoha_wed_flow_allowed(1) && !offload_on);
	puts("ok   en7523_wed=1: no PPE flow is let through");

	en7523_wed = 2;
	assert(airoha_wed_flow_prepare(0) && !airoha_wed_flow_prepare(1) && airoha_wed_flow_allowed(1) && offload_on == 1);
	mtk_wed_device_flow_flush(&dev, 7);
	assert(drops == 1 && last_wcid == 7);
	puts("ok   en7523_wed=2: flows allowed, a leaving station is flushed");

	mtk_wed_device_stop(&dev);
	assert(drops == 2 && last_wcid == -1 && !airoha_wed_flow_allowed(1) && !dev.running);
	mtk_wed_device_dma_reset(&dev);
	for (i = 0; i < 2; i++) assert(!mtk_wed_device_tx_ring_setup(&dev, i, &bar[(0xd7300 + i * 16) / 4], true));
	n = live_allocs; mtk_wed_device_start(&dev, BIT(1)); assert(dev.running && live_allocs == n);
	puts("ok   Wi-Fi reset: flows dropped first, rings reused");

	mtk_wed_device_detach(&dev);
	assert(live_allocs == base && !modrefs && !crits && !dev.hw && pcie[1][0x420 / 4] == 1);
	puts("ok   detach: every ring and buffer freed, PCIe interrupt mask restored");

	for (n = 0; n < 262; n++) {
		fail_after = n;
		if (!attach()) { fail_after = -1; mtk_wed_device_detach(&dev); break; }
		assert(live_allocs == base && !modrefs && !crits);
	}
	fail_after = -1; assert(n > 256 && n < 262 && live_allocs == base);
	printf("ok   allocation failure at each of %d steps of attach leaks nothing\n", n);

	assert(!attach()); bring_up(); assert(!airoha_wed_flow_prepare(1));
	n = live_allocs; busy_stuck = 1;
	mtk_wed_device_detach(&dev);
	assert(live_allocs == n && crits == 1 && !airoha_wed_flow_allowed(1) && !modrefs);
	busy_stuck = 0;
	assert(attach() == -ENODEV);
	puts("ok   BUSY never clears: memory kept, WED locked, no second attach");

	wed_dead[1] = false; reset_stuck = 1; n = live_allocs;
	assert(attach() && live_allocs > n && wed_dead[1]);
	puts("ok   reset never completes: attach fails, memory kept, WED locked");

	airoha_wed_exit();
	assert(!mtk_soc_wed_ops && noderefs == 0 && !warns);
	puts("ok   remove");
	return 0;
}
