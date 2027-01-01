// SPDX-License-Identifier: GPL-2.0-only
/*
 * EN7523 NPU host driver: boot, mailbox and the two host receive rings.
 *
 * Boot sequence, register names and the ready marker follow airoha_npu.c of the
 * airoha_all tree:
 *   Copyright (c) 2025 AIROHA Inc, Lorenzo Bianconi <lorenzo@kernel.org>
 *   EN7523 support by Matheus Sampaio Queiroga <srherobrine20@gmail.com>
 * The Wi-Fi commands, their numbers, order and arguments and the descriptor
 * layout were read out of the vendor's host modules and the dispatch table of
 * firmware V1.001 (docs/NPU-PROTOCOL-SPEC.md). The numbers from 7 on are not
 * those of airoha_offload.h. Nothing here has run on hardware yet.
 *
 * The firmware is not part of this driver and cannot be redistributed. Without
 * airoha/en7523_npu_{rv32,data}.bin en7523_npu_start() fails and the Wi-Fi driver
 * keeps its own rings.
 *
 * All frames are sent to the host (FORCE_TO_CPU): the PPE of this port does
 * not forward traffic that comes in from Wi-Fi, so the NPU must not hand frames
 * to it either.
 *
 * After any mailbox timeout the NPU is considered dead: it may still write to
 * memory it was given, so nothing it has seen is freed or used again, and it
 * is not started a second time before a reboot.
 */

#include <linux/bitfield.h>
#include <linux/debugfs.h>
#include <linux/delay.h>
#include <linux/dma-mapping.h>
#include <linux/etherdevice.h>
#include <linux/firmware.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/mfd/syscon.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/netdevice.h>
#include <linux/of.h>
#include <linux/of_platform.h>
#include <linux/of_reserved_mem.h>
#include <linux/platform_device.h>
#include <linux/regmap.h>
#include <linux/seq_file.h>
#include <linux/soc/airoha/en7523_npu.h>
#include <linux/spinlock.h>
#include <linux/u64_stats_sync.h>
#include <linux/workqueue.h>
#include <net/page_pool/helpers.h>

#define NPU_FW_RV32		"airoha/en7523_npu_rv32.bin"
#define NPU_FW_DATA		"airoha/en7523_npu_data.bin"
#define NPU_FW_RV32_MAX		0x200000
#define NPU_FW_DATA_MAX		0x10000

#define REG_BOOT_TRIGGER	0x308000
#define REG_BOOT_CONFIG		0x308004
#define REG_BOOT_BASE(_n)	(0x308020 + ((_n) << 2))
#define REG_MBOX_BUF		0x30c030	/* core 0 */
#define REG_MBOX_LEN		0x30c034
#define REG_MBOX_SEQ		0x30c038
#define REG_MBOX_CTRL		0x30c03c
#define MBOX_WAIT_RSP		BIT(0)
#define MBOX_DONE		BIT(1)
#define MBOX_STATUS		GENMASK(4, 2)
#define MBOX_STATUS_OK		1
#define REG_MIB(_n)		(0x30c140 + ((_n) << 2))
#define REG_RX_INT_STATUS	0x30d030
#define REG_RX_INT_EN(_n)	(0x30d034 + ((_n) << 2))
#define RX_INT(_n)		BIT(16 + (_n))
#define REG_RX_BASE(_n)		(0x30d180 + ((_n) << 4))
#define REG_RX_COUNT(_n)	(0x30d184 + ((_n) << 4))
#define REG_RX_DMA_IDX(_n)	(0x30d188 + ((_n) << 4))
#define REG_RX_CPU_IDX(_n)	(0x30d18c + ((_n) << 4))

/* state of core n as the vendor's kernel reads it: program counter, stack
 * pointer, return address
 */
#define REG_CORE_PC(_n)		(0x308800 + ((_n) << 8))
/* variables of the vendor's firmware: start done, taken for a FPGA */
#define REG_FW_STARTED		0x420
#define REG_FW_FPGA		0x424
/* rings of the host seen; band 0 and band 1 set up; frames to the host */
static const u16 npu_fw_state[] = { 0xc28, 0xfb8, 0xfbc, 0xfc0, 0xfc4 };

#define NPU_CORES		4
#define NPU_BOOT_READY		0xcccccccc
#define NPU_BOOT_MARKER_US	(1 * USEC_PER_SEC)
#define NPU_MBOX_SIZE		224	/* the vendor always sends this much */
/* some commands print 250 characters on a slow UART before they answer */
#define NPU_MBOX_TIMEOUT_US	(1 * USEC_PER_SEC)
#define NPU_FIRST_TIMEOUT_US	(5 * USEC_PER_SEC)	/* may still be starting */
/* what the vendor reserves; the firmware has no way to be told a size */
#define NPU_PKT_BUF_SIZE	0x1600000
#define NPU_BA_NODE_SIZE	0x200000

/* operation, bits 7:4 of the first word; bits 3:0 are the band */
#define NPU_OP_SET		1
#define NPU_OP_GET		3
/* "set" commands */
#define NPU_SET_PCIE_ADDR	0
#define NPU_SET_DESC		1
#define NPU_SET_FORCE_TO_CPU	3	/* per BSS, bit 3 is the band */
#define NPU_SET_BA_WIN_SIZE	4
#define NPU_SET_DRIVER_MODEL	5
#define NPU_SET_DEL_STA		6
#define NPU_SET_BA_NODE_ADDR	8
#define NPU_SET_PKT_BUF_ADDR	9
#define NPU_SET_PCIE_PORT_TYPE	12
#define NPU_SET_BAR		14
/* "get" commands */
#define NPU_GET_RXDESC_BASE	4

#define NPU_BA_TID		GENMASK(2, 0)
#define NPU_BA_WCID		GENMASK(10, 3)
#define NPU_BA_SIZE		GENMASK(19, 11)
#define NPU_BA_SSN		GENMASK(31, 20)
#define NPU_BAR_SSN		GENMASK(22, 11)

struct npu_mbox_msg {
	__le32 op;
	__le32 id;
	__le32 data[(NPU_MBOX_SIZE - 8) / 4];
};

#define NPU_RX_RING_SIZE	512
#define NPU_RX_BUF_LEN		3500
#define NPU_RX_HEADROOM		64
#define NPU_RX_MAX_LEN		(8 * NPU_RX_BUF_LEN)

struct npu_rx_desc {
	__le32 ctrl;
	__le32 info;
	__le32 addr;
	__le32 cookie;
};

#define NPU_RXD_DONE		BIT(0)
#define NPU_RXD_LEN		GENMASK(13, 1)
#define NPU_RXD_TOTAL		GENMASK(26, 14)
#define NPU_RXD_LAST		BIT(27)
#define NPU_RXD_FRAG_NO		GENMASK(27, 25)		/* in info, from 1 */

static_assert(sizeof(struct npu_mbox_msg) == NPU_MBOX_SIZE);
static_assert(sizeof(struct npu_rx_desc) == 16);
static_assert(NPU_RX_HEADROOM + NPU_RX_BUF_LEN +
	      SKB_DATA_ALIGN(sizeof(struct skb_shared_info)) <= PAGE_SIZE);

struct npu_rx_ring {
	struct en7523_npu *npu;
	struct napi_struct napi;
	struct page_pool *pool;
	struct npu_rx_desc *desc;
	dma_addr_t dma;
	struct page *page[NPU_RX_RING_SIZE];
	u16 idx;
	int irq;
	/* packet in several buffers */
	struct sk_buff *part;
	u32 part_info;
	u8 part_no;

	/* written by NAPI only */
	struct u64_stats_sync syncp;
	u64_stats_t packets, bytes;
	u64_stats_t frags;	/* buffers that held only a part of a packet */
	u64_stats_t drops;
	u64_stats_t foe_valid;
	u64_stats_t crsn_hit;
	u32 info_last;
	u32 info_sample;
};

/* BAR frames arrive in NAPI context, the mailbox sleeps */
#define NPU_BAR_QUEUE		32
struct npu_bar {
	u8 band;
	u32 arg;
};

struct en7523_npu {
	struct device *dev;
	void __iomem *base;
	struct regmap *scu;
	phys_addr_t fw_addr, pkt_addr;
	size_t fw_size;

	struct mutex lock;	/* mailbox and state */
	struct npu_mbox_msg *msg;
	dma_addr_t msg_dma;
	unsigned long mbox_ok, mbox_refused, mbox_timeout;

	struct work_struct bar_work;
	spinlock_t bar_lock;	/* the queue below */
	struct npu_bar bar[NPU_BAR_QUEUE];
	unsigned int bar_head, bar_tail;

	struct net_device *napi_dev;
	struct npu_rx_ring ring[EN7523_NPU_BANDS];
	phys_addr_t wifi_ring[EN7523_NPU_BANDS];	/* registers in the chip */
	bool irq_ok, running, enabled;
	/* true: all Wi-Fi RX goes straight to the host rings (default).
	 * false: NPU sends frames to QDMA0 TX ring 6 -> PPE1 (only while PPE runs).
	 */
	bool force_to_cpu;
	/* set once, never cleared: see the comment at the top */
	bool irq_on;		/* the block has been touched */
	bool used, dead;

	const struct en7523_npu_ops *ops;
	void *priv;
};

static struct en7523_npu *en7523_active_npu;

static u32 npu_rr(struct en7523_npu *npu, u32 reg)
{
	return readl(npu->base + reg);
}

static void npu_wr(struct en7523_npu *npu, u32 reg, u32 val)
{
	writel(val, npu->base + reg);
}

static void npu_died(struct en7523_npu *npu, const char *what)
{
	if (npu->dead)
		return;
	WRITE_ONCE(npu->dead, true);
	dev_err(npu->dev, "%s: NPU is not used again before a reboot\n", what);
	if (npu->enabled && npu->ops->dead)
		npu->ops->dead(npu->priv);
}

/* One request to core 0. *val is the argument of a set, the result of a get. */
static int npu_msg(struct en7523_npu *npu, int band, int op, int id, u32 *val)
{
	u32 ctrl;
	int err;

	lockdep_assert_held(&npu->lock);

	if (npu->dead)
		return -EIO;

	memset(npu->msg, 0, sizeof(*npu->msg));
	npu->msg->op = cpu_to_le32(op << 4 | band);
	npu->msg->id = cpu_to_le32(id);
	if (op == NPU_OP_SET)
		npu->msg->data[0] = cpu_to_le32(*val);
	/* the request is complete before the core is told about it */
	dma_wmb();

	npu_wr(npu, REG_MBOX_BUF, lower_32_bits(npu->msg_dma));
	npu_wr(npu, REG_MBOX_LEN, NPU_MBOX_SIZE);
	npu_wr(npu, REG_MBOX_CTRL, MBOX_WAIT_RSP);	/* function 0: Wi-Fi */
	npu_wr(npu, REG_MBOX_SEQ, npu_rr(npu, REG_MBOX_SEQ) + 1);

	err = read_poll_timeout(npu_rr, ctrl, ctrl & MBOX_DONE, 50,
				npu->mbox_ok ? NPU_MBOX_TIMEOUT_US :
				NPU_FIRST_TIMEOUT_US, false, npu, REG_MBOX_CTRL);
	if (err) {
		npu->mbox_timeout++;
		/* it may still answer, into a buffer the next request would use */
		npu_died(npu, "mailbox timeout");
		return err;
	}
	if (FIELD_GET(MBOX_STATUS, ctrl) != MBOX_STATUS_OK) {
		npu->mbox_refused++;
		dev_dbg(npu->dev, "command %d/%d refused, status %lu\n", op, id,
			(unsigned long)FIELD_GET(MBOX_STATUS, ctrl));
		return -EOPNOTSUPP;
	}
	npu->mbox_ok++;
	dma_rmb();
	if (op == NPU_OP_GET)
		*val = le32_to_cpu(npu->msg->data[0]);

	return 0;
}

static int npu_set(struct en7523_npu *npu, int band, int id, u32 val)
{
	return npu_msg(npu, band, NPU_OP_SET, id, &val);
}

/* ---- host receive rings ---- */

static int npu_rx_refill(struct npu_rx_ring *r, int i)
{
	struct page *page = page_pool_dev_alloc_pages(r->pool);

	if (!page)
		return -ENOMEM;
	r->page[i] = page;
	r->desc[i].addr = cpu_to_le32(page_pool_get_dma_addr(page) +
				      NPU_RX_HEADROOM);

	return 0;
}

/* Give descriptor i back. The done bit is the only sign of ownership. */
static void npu_rx_release(struct npu_rx_ring *r, int i)
{
	dma_wmb();
	WRITE_ONCE(r->desc[i].ctrl, 0);
	/* before the index tells the NPU to look at it */
	wmb();
	/* the next one to be looked at, as the vendor does: equal to the index of
	 * the NPU when the ring is empty
	 */
	npu_wr(r->npu, REG_RX_CPU_IDX(r - r->npu->ring),
	       (i + 1) % NPU_RX_RING_SIZE);
}

static void npu_rx_count(struct npu_rx_ring *r, u64_stats_t *what)
{
	u64_stats_update_begin(&r->syncp);
	u64_stats_inc(what);
	u64_stats_update_end(&r->syncp);
}

static void npu_rx_drop_part(struct npu_rx_ring *r)
{
	if (!r->part)
		return;
	dev_kfree_skb_any(r->part);
	r->part = NULL;
	r->part_info = 0;
	npu_rx_count(r, &r->drops);
}

/* Take the packet, or the part of one, out of descriptor i. Returns a finished
 * packet or NULL, and writes word 1 (PPE FOE hash / CRSN) to *info_out.
 * Lengths come from the firmware and are not trusted.
 */
static struct sk_buff *npu_rx_one(struct npu_rx_ring *r, int i, u32 ctrl,
				  u32 *info_out)
{
	u32 len = FIELD_GET(NPU_RXD_LEN, ctrl);
	u32 total = FIELD_GET(NPU_RXD_TOTAL, ctrl);
	u32 desc_info = le32_to_cpu(r->desc[i].info);
	u32 no = FIELD_GET(NPU_RXD_FRAG_NO, desc_info);
	struct page *page = r->page[i];
	struct sk_buff *skb;
	void *data;

	*info_out = 0;
	if (!len || len > NPU_RX_BUF_LEN || total < len ||
	    total > NPU_RX_MAX_LEN) {
		npu_rx_drop_part(r);
		npu_rx_count(r, &r->drops);
		return NULL;
	}

	page_pool_dma_sync_for_cpu(r->pool, page, 0, len);
	data = page_address(page) + NPU_RX_HEADROOM;

	if (desc_info) {
		u32 foe = desc_info & 0x7fff;
		u32 crsn = (desc_info >> 15) & 0x1f;

		r->info_last = desc_info;
		if (foe != 0x7fff) {
			npu_rx_count(r, &r->foe_valid);
			r->info_sample = desc_info;
			if (crsn >= 0x0d && crsn <= 0x0f)
				npu_rx_count(r, &r->crsn_hit);
		}
	}

	if (len == total) {
		npu_rx_drop_part(r);
		if (npu_rx_refill(r, i)) {	/* keep the buffer, lose the packet */
			npu_rx_count(r, &r->drops);
			return NULL;
		}
		skb = napi_build_skb(page_address(page), PAGE_SIZE);
		if (!skb) {
			page_pool_put_full_page(r->pool, page, true);
			npu_rx_count(r, &r->drops);
			return NULL;
		}
		skb_reserve(skb, NPU_RX_HEADROOM);
		__skb_put(skb, len);
		skb_mark_for_recycle(skb);
		*info_out = desc_info;
		return skb;
	}

	/* several buffers: copy, as the vendor does; the buffer stays */
	npu_rx_count(r, &r->frags);
	if (no == 1) {
		npu_rx_drop_part(r);
		r->part = napi_alloc_skb(&r->napi, total);
		r->part_info = desc_info;
		r->part_no = 0;
		if (!r->part)
			npu_rx_count(r, &r->drops);
	}
	skb = r->part;
	if (!skb || no != r->part_no + 1 || skb_tailroom(skb) < len) {
		npu_rx_drop_part(r);
		return NULL;
	}
	skb_put_data(skb, data, len);
	r->part_no = no;
	if (!(ctrl & NPU_RXD_LAST))
		return NULL;
	r->part = NULL;
	*info_out = r->part_info;
	r->part_info = 0;
	if (skb->len != total) {
		dev_kfree_skb_any(skb);
		npu_rx_count(r, &r->drops);
		return NULL;
	}

	return skb;
}

static int npu_rx_poll(struct napi_struct *napi, int budget)
{
	struct npu_rx_ring *r = container_of(napi, struct npu_rx_ring, napi);
	struct en7523_npu *npu = r->npu;
	int band = r - npu->ring, done = 0;

	/* every descriptor counts: parts and errors cost time as well */
	while (done < budget) {
		int i = r->idx;
		u32 ctrl = le32_to_cpu(READ_ONCE(r->desc[i].ctrl));
		u32 info = 0;
		struct page *page = r->page[i];
		struct sk_buff *skb;

		if (!(ctrl & NPU_RXD_DONE))
			break;
		/* the other words after the done bit */
		dma_rmb();
		skb = npu_rx_one(r, i, ctrl, &info);
		/* the same buffer goes back: a part, an error or no memory */
		if (r->page[i] == page)
			dma_sync_single_range_for_device(npu->dev,
							 page_pool_get_dma_addr(page),
							 NPU_RX_HEADROOM,
							 NPU_RX_BUF_LEN,
							 DMA_FROM_DEVICE);
		npu_rx_release(r, i);
		r->idx = (i + 1) % NPU_RX_RING_SIZE;
		done++;
		if (skb) {
			u64_stats_update_begin(&r->syncp);
			u64_stats_inc(&r->packets);
			u64_stats_add(&r->bytes, skb->len);
			u64_stats_update_end(&r->syncp);
			npu->ops->rx(npu->priv, band, skb, info);
		}
	}
	npu->ops->rx_done(npu->priv, band, napi);

	if (done < budget && napi_complete_done(napi, done))
		npu_wr(npu, REG_RX_INT_EN(band), RX_INT(band));

	return done;
}

static irqreturn_t npu_rx_irq(int irq, void *data)
{
	struct npu_rx_ring *r = data;
	struct en7523_npu *npu = r->npu;
	int band = r - npu->ring;

	if (!(npu_rr(npu, REG_RX_INT_STATUS) & RX_INT(band)))
		return IRQ_NONE;
	npu_wr(npu, REG_RX_INT_EN(band), 0);
	npu_wr(npu, REG_RX_INT_STATUS, RX_INT(band));
	napi_schedule(&r->napi);

	return IRQ_HANDLED;
}

static int npu_rx_ring_init(struct en7523_npu *npu, int band)
{
	struct npu_rx_ring *r = &npu->ring[band];
	struct page_pool_params pp = {
		.order = 0,
		.flags = PP_FLAG_DMA_MAP | PP_FLAG_DMA_SYNC_DEV,
		.pool_size = NPU_RX_RING_SIZE,
		.nid = NUMA_NO_NODE,
		.dev = npu->dev,
		.napi = &r->napi,
		.dma_dir = DMA_FROM_DEVICE,
		.offset = NPU_RX_HEADROOM,
		.max_len = NPU_RX_BUF_LEN,
	};
	int i, err;

	r->npu = npu;
	r->pool = page_pool_create(&pp);
	if (IS_ERR(r->pool)) {
		err = PTR_ERR(r->pool);
		r->pool = NULL;
		return err;
	}
	r->desc = dma_alloc_coherent(npu->dev, NPU_RX_RING_SIZE * sizeof(*r->desc),
				     &r->dma, GFP_KERNEL);
	if (!r->desc)
		return -ENOMEM;
	for (i = 0; i < NPU_RX_RING_SIZE; i++) {
		err = npu_rx_refill(r, i);
		if (err)
			return err;
	}

	return 0;
}

/* Only for rings the NPU has never seen */
static void npu_rx_ring_free(struct en7523_npu *npu, int band)
{
	struct npu_rx_ring *r = &npu->ring[band];
	int i;

	for (i = 0; i < NPU_RX_RING_SIZE; i++)
		if (r->page[i])
			page_pool_put_full_page(r->pool, r->page[i], false);
	if (r->desc)
		dma_free_coherent(npu->dev, NPU_RX_RING_SIZE * sizeof(*r->desc),
				  r->desc, r->dma);
	page_pool_destroy(r->pool);
	memset(r->page, 0, sizeof(r->page));
	r->desc = NULL;
	r->pool = NULL;
}

static void npu_rx_ring_setup(struct en7523_npu *npu, int band)
{
	struct npu_rx_ring *r = &npu->ring[band];

	npu_wr(npu, REG_RX_INT_EN(band), 0);
	npu_wr(npu, REG_RX_COUNT(band), NPU_RX_RING_SIZE);
	npu_wr(npu, REG_RX_DMA_IDX(band), 0);
	npu_wr(npu, REG_RX_CPU_IDX(band), 0);
	npu_wr(npu, REG_RX_INT_STATUS, RX_INT(band));
	/* last: the firmware waits for the base of ring 1 and goes on at once */
	npu_wr(npu, REG_RX_BASE(band), lower_32_bits(r->dma));
}

/* ---- boot ---- */

/* Where the firmware got to. Code addresses and states only. */
static void npu_dump(struct en7523_npu *npu)
{
	int i, n;

	for (n = 0; n < 3; n++) {
		for (i = 0; i < NPU_CORES; i++)
			dev_info(npu->dev, "core %d pc 0x%08x sp 0x%08x ra 0x%08x\n", i,
				 npu_rr(npu, REG_CORE_PC(i)),
				 npu_rr(npu, REG_CORE_PC(i) + 4),
				 npu_rr(npu, REG_CORE_PC(i) + 8));
		msleep(20);
	}
	dev_info(npu->dev, "config 0x%08x started 0x%08x fpga 0x%08x\n",
		 npu_rr(npu, REG_BOOT_CONFIG), npu_rr(npu, REG_FW_STARTED),
		 npu_rr(npu, REG_FW_FPGA));
	dev_info(npu->dev, "scratch %08x %08x %08x %08x\n",
		 npu_rr(npu, REG_MIB(0)), npu_rr(npu, REG_MIB(10)),
		 npu_rr(npu, REG_MIB(11)), npu_rr(npu, REG_MIB(12)));
	for (i = 0x30c000; i < 0x30c040; i += 16)
		dev_info(npu->dev, "mailbox +%02x %08x %08x %08x %08x\n", i & 0xff,
			 npu_rr(npu, i), npu_rr(npu, i + 4),
			 npu_rr(npu, i + 8), npu_rr(npu, i + 12));
}

/* There is no known way to ask the firmware to stop. Whether this ends every
 * access to memory is not proven.
 */
static void npu_cores_off(struct en7523_npu *npu)
{
	int i;

	/* the vendor's kernel writes the trigger after clearing a core, too */
	for (i = NPU_CORES - 1; i >= 0; i--) {
		npu_wr(npu, REG_BOOT_CONFIG, npu_rr(npu, REG_BOOT_CONFIG) &
					     ~(BIT(i) | BIT(8 + i)));
		npu_wr(npu, REG_BOOT_TRIGGER, 2);
		msleep(100);
	}
	dev_info(npu->dev, "cores off, config 0x%08x\n",
		 npu_rr(npu, REG_BOOT_CONFIG));
}

static int npu_load(struct en7523_npu *npu, const char *name, void __iomem *to,
		    size_t max)
{
	const struct firmware *fw;
	int err;

	err = firmware_request_nowarn(&fw, name, npu->dev);
	if (err) {
		dev_info(npu->dev, "no firmware %s (%d)\n", name, err);
		return err;
	}
	if (!fw->size || fw->size > max) {
		dev_err(npu->dev, "%s: bad size %zu\n", name, fw->size);
		err = -EINVAL;
	} else {
		memcpy_toio(to, fw->data, fw->size);
	}
	release_firmware(fw);

	return err;
}

static int npu_boot(struct en7523_npu *npu)
{
	u32 val, l2c = 0, strap = 0;
	void __iomem *mem;
	int i, err;

	/* no-map memory: nothing else has it mapped */
	mem = ioremap_wc(npu->fw_addr, NPU_FW_RV32_MAX);
	if (!mem)
		return -ENOMEM;
	err = npu_load(npu, NPU_FW_RV32, mem, NPU_FW_RV32_MAX);
	iounmap(mem);
	if (!err)
		err = npu_load(npu, NPU_FW_DATA, npu->base, NPU_FW_DATA_MAX);
	if (!err) {
		/* the vendor hands this over cleared */
		mem = ioremap_wc(npu->pkt_addr + NPU_PKT_BUF_SIZE,
				 NPU_BA_NODE_SIZE);
		if (!mem)
			return -ENOMEM;
		memset_io(mem, 0, NPU_BA_NODE_SIZE);
		iounmap(mem);
	}
	if (err)
		return err;

	err = airoha_eth_en7523_npu_claim();
	if (err)
		return err;

	/* From here on the cores may touch memory: no second attempt. */
	npu->used = true;

	regmap_read(npu->scu, 0x280, &l2c);
	regmap_read(npu->scu, 0x284, &strap);
	dev_info(npu->dev, "starting, scu 0x280 0x%08x 0x284 0x%08x config 0x%08x\n",
		 l2c, strap, npu_rr(npu, REG_BOOT_CONFIG));
	npu_wr(npu, REG_MIB(10), npu->fw_addr + NPU_FW_RV32_MAX);
	npu_wr(npu, REG_MIB(11), l2c);
	npu_wr(npu, REG_MIB(12), FIELD_GET(BIT(9), strap));	/* is a FPGA */
	npu_wr(npu, REG_MIB(21), 1);		/* no UART output */
	npu_wr(npu, REG_MIB(31), 0);		/* the ready marker */
	msleep(100);

	for (i = 0; i < NPU_CORES; i++) {
		npu_wr(npu, REG_BOOT_BASE(i), npu->fw_addr);
		usleep_range(1000, 2000);
		val = 1;
		if (i)
			val = (npu_rr(npu, REG_BOOT_CONFIG) & 0xff) |
			      BIT(i) | BIT(8 + i);
		npu_wr(npu, REG_BOOT_CONFIG, val);
		npu_wr(npu, REG_BOOT_TRIGGER, i ? 2 : 1);
		msleep(100);
		dev_info(npu->dev, "core %d started, marker 0x%08x\n", i,
			 npu_rr(npu, REG_MIB(31)));
	}

	/* OpenNPU sets the marker, the firmware of the vendor never does, and the
	 * vendor's driver does not wait for anything. So a missing marker is no
	 * error: whether the firmware runs is seen from its first answer.
	 */
	if (read_poll_timeout(npu_rr, val, val == NPU_BOOT_READY,
			      10 * USEC_PER_MSEC, NPU_BOOT_MARKER_US, false,
			      npu, REG_MIB(31)))
		dev_info(npu->dev, "no ready marker (0x%08x), asking the firmware\n",
			 val);

	return 0;
}

/* ---- interface to the Wi-Fi driver ---- */

/* The commands of a start, in the order of the vendor */
static int npu_setup(struct en7523_npu *npu, enum en7523_npu_port port)
{
	int i, err;

	err = npu_set(npu, 0, NPU_SET_PKT_BUF_ADDR, npu->pkt_addr);
	if (!err)	/* MT7916, both bands */
		err = npu_set(npu, 0, NPU_SET_DRIVER_MODEL, 2);
	if (!err)
		err = npu_set(npu, 0, NPU_SET_BA_NODE_ADDR,
			      npu->pkt_addr + NPU_PKT_BUF_SIZE);
	if (!err)
		err = npu_set(npu, 0, NPU_SET_PCIE_PORT_TYPE, port);
	/* one flag for each band is what the firmware looks at; start forced to CPU */
	for (i = 0; !err && i < EN7523_NPU_BANDS; i++)
		err = npu_set(npu, i << 3, NPU_SET_FORCE_TO_CPU, 1);
	if (!err)
		WRITE_ONCE(npu->force_to_cpu, true);

	return err;
}

struct en7523_npu *en7523_npu_start(struct device *dev,
				    enum en7523_npu_port port,
				    const struct en7523_npu_ops *ops, void *priv)
{
	struct platform_device *pdev;
	struct en7523_npu *npu;
	struct device_node *np;
	int err, i;

	np = of_parse_phandle(dev->of_node, "airoha,npu", 0);
	if (!np)
		return ERR_PTR(-ENODEV);
	pdev = of_find_device_by_node(np);
	of_node_put(np);
	if (!pdev)
		return ERR_PTR(-ENODEV);
	npu = platform_get_drvdata(pdev);
	if (!npu) {
		put_device(&pdev->dev);
		return ERR_PTR(-ENODEV);
	}

	mutex_lock(&npu->lock);
	if (npu->used || npu->dead || npu->running) {
		dev_info(npu->dev, "already used since boot\n");
		err = -EBUSY;
		goto err_unlock;
	}
	if (!device_link_add(dev, npu->dev, DL_FLAG_AUTOREMOVE_CONSUMER)) {
		err = -EINVAL;
		goto err_unlock;
	}

	npu->ops = ops;
	npu->priv = priv;
	/* first access to the block */
	for (i = 0; !npu->irq_on && i < EN7523_NPU_BANDS; i++) {
		npu_wr(npu, REG_RX_INT_EN(i), 0);
		enable_irq(npu->ring[i].irq);
	}
	npu->irq_on = true;
	for (i = 0; i < EN7523_NPU_BANDS; i++) {
		err = npu_rx_ring_init(npu, i);
		if (err)
			goto err_free;
	}
	err = npu_boot(npu);
	if (err)
		goto err_free;

	/* Core 0 waits for the base of ring 1, then prints a line, and it answers
	 * messages in an interrupt that prints, too. A message that comes while the
	 * line is printed finds the lock of the printer taken by the core itself and
	 * stops it for good. So: the messages first, as the vendor does, then the
	 * rings, and time for the line (70 characters at 115200 baud, 6 ms).
	 */
	err = npu_setup(npu, port);
	if (err) {
		/* refused, not timed out: still unusable */
		npu_died(npu, "set-up failed");
		goto err_free;
	}
	for (i = 0; i < EN7523_NPU_BANDS; i++)
		npu_rx_ring_setup(npu, i);
	msleep(200);
	npu->running = true;
	dev_info(npu->dev, "firmware answers\n");
	mutex_unlock(&npu->lock);

	return npu;

err_free:
	/* started and of no use: do not leave the cores running */
	if (npu->used) {
		npu_dump(npu);
		npu_cores_off(npu);
	}
	/* the NPU has been told about the rings only if it was booted */
	for (i = 0; !npu->used && i < EN7523_NPU_BANDS; i++)
		npu_rx_ring_free(npu, i);
err_unlock:
	mutex_unlock(&npu->lock);
	put_device(&pdev->dev);

	return ERR_PTR(err);
}
EXPORT_SYMBOL_GPL(en7523_npu_start);

/* Hand the RX data ring of a band over. ring_reg is the bus address of the
 * ring's base register in the Wi-Fi chip, desc_base what to write there.
 */
int en7523_npu_rx_ring(struct en7523_npu *npu, int band, phys_addr_t ring_reg,
		       u32 ndesc, u32 *desc_base)
{
	int err;

	if (band < 0 || band >= EN7523_NPU_BANDS || !ndesc ||
	    ndesc > EN7523_NPU_MAX_NDESC || upper_32_bits(ring_reg))
		return -EINVAL;

	mutex_lock(&npu->lock);
	err = npu_set(npu, band, NPU_SET_PCIE_ADDR, lower_32_bits(ring_reg));
	if (!err)
		err = npu_set(npu, band, NPU_SET_DESC, ndesc);
	if (!err)
		err = npu_msg(npu, band, NPU_OP_GET, NPU_GET_RXDESC_BASE,
			      desc_base);
	if (!err && (!*desc_base || *desc_base & 0xf)) {
		dev_err(npu->dev, "bad descriptor ring 0x%08x for band %d\n",
			*desc_base, band);
		err = -EIO;
	}
	if (!err)
		npu->wifi_ring[band] = ring_reg;
	mutex_unlock(&npu->lock);

	return err;
}
EXPORT_SYMBOL_GPL(en7523_npu_rx_ring);

int en7523_npu_rx_enable(struct en7523_npu *npu)
{
	int i, err = 0;

	mutex_lock(&npu->lock);
	if (npu->dead || npu->enabled) {
		err = -EIO;
		goto out;
	}
	for (i = 0; i < EN7523_NPU_BANDS; i++)
		napi_enable(&npu->ring[i].napi);
	npu->enabled = true;
	for (i = 0; i < EN7523_NPU_BANDS; i++)
		npu_wr(npu, REG_RX_INT_EN(i), RX_INT(i));
out:
	mutex_unlock(&npu->lock);

	return err;
}
EXPORT_SYMBOL_GPL(en7523_npu_rx_enable);

/* A station was added or removed: forget the state kept for its number. */
int en7523_npu_sta_flush(struct en7523_npu *npu, int band, u16 wcid)
{
	int err;

	if (wcid >= EN7523_NPU_MAX_WCID)
		return -EINVAL;

	mutex_lock(&npu->lock);
	err = npu_set(npu, band, NPU_SET_DEL_STA, wcid);
	mutex_unlock(&npu->lock);

	return err;
}
EXPORT_SYMBOL_GPL(en7523_npu_sta_flush);

/* size 0 ends the session */
int en7523_npu_rx_ba(struct en7523_npu *npu, int band, u16 wcid, u8 tid,
		     u16 ssn, u16 size)
{
	int err;

	if (wcid >= EN7523_NPU_MAX_WCID || tid > 7 || size > 256)
		return -EINVAL;

	mutex_lock(&npu->lock);
	err = npu_set(npu, band, NPU_SET_BA_WIN_SIZE,
		      FIELD_PREP(NPU_BA_TID, tid) |
		      FIELD_PREP(NPU_BA_WCID, wcid) |
		      FIELD_PREP(NPU_BA_SIZE, size) |
		      FIELD_PREP(NPU_BA_SSN, size ? ssn & 0xfff : 0));
	mutex_unlock(&npu->lock);

	return err;
}
EXPORT_SYMBOL_GPL(en7523_npu_rx_ba);

static void npu_bar_work(struct work_struct *work)
{
	struct en7523_npu *npu = container_of(work, struct en7523_npu, bar_work);
	struct npu_bar b;

	for (;;) {
		spin_lock_bh(&npu->bar_lock);
		if (npu->bar_tail == npu->bar_head) {
			spin_unlock_bh(&npu->bar_lock);
			return;
		}
		b = npu->bar[npu->bar_tail++ % NPU_BAR_QUEUE];
		spin_unlock_bh(&npu->bar_lock);

		mutex_lock(&npu->lock);
		npu_set(npu, b.band, NPU_SET_BAR, b.arg);
		mutex_unlock(&npu->lock);
	}
}

/* Any context. A BAR that does not fit is dropped: the session then waits for
 * the timeout of the firmware, as after a BAR lost on the air.
 */
void en7523_npu_rx_bar(struct en7523_npu *npu, int band, u16 wcid, u8 tid,
		       u16 ssn)
{
	if (band < 0 || band >= EN7523_NPU_BANDS ||
	    wcid >= EN7523_NPU_MAX_WCID || tid > 7 || READ_ONCE(npu->dead))
		return;

	spin_lock_bh(&npu->bar_lock);
	if (npu->bar_head - npu->bar_tail < NPU_BAR_QUEUE) {
		npu->bar[npu->bar_head++ % NPU_BAR_QUEUE] = (struct npu_bar) {
			.band = band,
			.arg = FIELD_PREP(NPU_BA_TID, tid) |
			       FIELD_PREP(NPU_BA_WCID, wcid) |
			       FIELD_PREP(NPU_BAR_SSN, ssn),
		};
		schedule_work(&npu->bar_work);
	}
	spin_unlock_bh(&npu->bar_lock);
}
EXPORT_SYMBOL_GPL(en7523_npu_rx_bar);

/* The Wi-Fi driver takes its rings back. There is no known way to ask the
 * firmware to stop, so the cores are switched off. That this ends every access
 * to memory is not proven: the rings and buffers stay allocated.
 */
void en7523_npu_stop(struct en7523_npu *npu)
{
	int i;

	mutex_lock(&npu->lock);
	if (!npu->running) {
		mutex_unlock(&npu->lock);
		return;
	}
	npu_cores_off(npu);
	for (i = 0; i < EN7523_NPU_BANDS; i++) {
		struct npu_rx_ring *r = &npu->ring[i];

		npu_wr(npu, REG_RX_INT_EN(i), 0);
		synchronize_irq(r->irq);
		if (npu->enabled) {
			napi_disable(&r->napi);
			/* a poll that was running may have enabled it again */
			npu_wr(npu, REG_RX_INT_EN(i), 0);
		}
		if (r->part)
			dev_kfree_skb_any(r->part);
		r->part = NULL;
	}
	npu->enabled = false;
	npu->running = false;
	WRITE_ONCE(npu->force_to_cpu, true);
	WRITE_ONCE(npu->dead, true);
	mutex_unlock(&npu->lock);
	cancel_work_sync(&npu->bar_work);	/* not under the lock it takes */

	dev_info(npu->dev, "stopped, not started again before a reboot\n");
	put_device(npu->dev);
}
EXPORT_SYMBOL_GPL(en7523_npu_stop);

/* Toggle NPU_SET_FORCE_TO_CPU (command 3) on both bands at runtime.
 * force=true keeps every Wi-Fi RX frame on the host rings (safe while PPE is
 * stopped or quiesced); force=false lets the NPU feed QDMA0 TX ring 6 -> PPE1.
 * Process context.
 */
int en7523_npu_set_force_to_cpu(bool force)
{
	struct en7523_npu *npu = READ_ONCE(en7523_active_npu);
	int i, err = 0;

	if (!npu)
		return force ? 0 : -ENODEV;

	mutex_lock(&npu->lock);
	if (!npu->running || npu->dead) {
		err = force ? 0 : -ENODEV;
		goto out;
	}
	if (npu->force_to_cpu == force)
		goto out;

	for (i = 0; i < EN7523_NPU_BANDS; i++) {
		err = npu_set(npu, i << 3, NPU_SET_FORCE_TO_CPU, force ? 1 : 0);
		if (err) {
			/* never leave one band on PPE and the other on CPU */
			if (!force && i > 0)
				npu_set(npu, 0, NPU_SET_FORCE_TO_CPU, 1);
			goto out;
		}
	}
	WRITE_ONCE(npu->force_to_cpu, force);
out:
	mutex_unlock(&npu->lock);

	return err;
}
EXPORT_SYMBOL_GPL(en7523_npu_set_force_to_cpu);

bool en7523_npu_force_to_cpu(void)
{
	struct en7523_npu *npu = READ_ONCE(en7523_active_npu);

	return !npu || !READ_ONCE(npu->running) || READ_ONCE(npu->dead) ||
	       READ_ONCE(npu->force_to_cpu);
}
EXPORT_SYMBOL_GPL(en7523_npu_force_to_cpu);

/* Read only: counters, flags and registers without side effects. No addresses. */
static int npu_status_show(struct seq_file *m, void *v)
{
	struct en7523_npu *npu = m->private;
	int i;

	if (!READ_ONCE(npu->irq_on)) {
		seq_puts(m, "used 0\nrunning 0\nenabled 0\ndead 0\nforce_to_cpu 1\n");
		return 0;
	}
	seq_printf(m, "used %d\nrunning %d\nenabled %d\ndead %d\nforce_to_cpu %d\nready_marker 0x%08x\n",
		   READ_ONCE(npu->used), READ_ONCE(npu->running),
		   READ_ONCE(npu->enabled), READ_ONCE(npu->dead),
		   READ_ONCE(npu->force_to_cpu),
		   npu_rr(npu, REG_MIB(31)));
	seq_printf(m, "mbox_ok %lu\nmbox_refused %lu\nmbox_timeout %lu\n",
		   READ_ONCE(npu->mbox_ok), READ_ONCE(npu->mbox_refused),
		   READ_ONCE(npu->mbox_timeout));

	for (i = 0; i < EN7523_NPU_BANDS; i++) {
		struct npu_rx_ring *r = &npu->ring[i];
		u64 packets, bytes, frags, drops, foe_valid, crsn_hit;
		unsigned int start;

		do {
			start = u64_stats_fetch_begin(&r->syncp);
			packets = u64_stats_read(&r->packets);
			bytes = u64_stats_read(&r->bytes);
			frags = u64_stats_read(&r->frags);
			drops = u64_stats_read(&r->drops);
			foe_valid = u64_stats_read(&r->foe_valid);
			crsn_hit = u64_stats_read(&r->crsn_hit);
		} while (u64_stats_fetch_retry(&r->syncp, start));
		seq_printf(m, "band%d_rx_packets %llu\nband%d_rx_bytes %llu\n",
			   i, packets, i, bytes);
		seq_printf(m, "band%d_rx_fragments %llu\nband%d_rx_drops %llu\n",
			   i, frags, i, drops);
		seq_printf(m, "band%d_foe_valid %llu\nband%d_crsn_hit %llu\n",
			   i, foe_valid, i, crsn_hit);
		seq_printf(m, "band%d_info_last 0x%08x\nband%d_info_sample 0x%08x\n",
			   i, READ_ONCE(r->info_last), i,
			   READ_ONCE(r->info_sample));
		seq_printf(m, "band%d_dma_idx %u\nband%d_cpu_idx %u\n",
			   i, npu_rr(npu, REG_RX_DMA_IDX(i)),
			   i, npu_rr(npu, REG_RX_CPU_IDX(i)));
	}

	/* where the firmware is and what the Wi-Fi chip has delivered to it */
	mutex_lock(&npu->lock);
	for (i = 0; npu->running && i < NPU_CORES; i++)
		seq_printf(m, "core%d_pc 0x%08x\n", i, npu_rr(npu, REG_CORE_PC(i)));
	for (i = 0; npu->running && i < ARRAY_SIZE(npu_fw_state); i++)
		seq_printf(m, "fw_0x%x 0x%08x\n", npu_fw_state[i],
			   npu_rr(npu, npu_fw_state[i]));
	for (i = 0; npu->running && npu->enabled && i < EN7523_NPU_BANDS; i++) {
		void __iomem *ring;

		ring = npu->wifi_ring[i] ? ioremap(npu->wifi_ring[i], 16) : NULL;
		if (!ring)
			continue;
		seq_printf(m, "band%d_wifi_count %u\nband%d_wifi_cpu_idx %u\nband%d_wifi_dma_idx %u\n",
			   i, readl(ring + 4), i, readl(ring + 8),
			   i, readl(ring + 12));
		iounmap(ring);
	}
	mutex_unlock(&npu->lock);

	return 0;
}
DEFINE_SHOW_ATTRIBUTE(npu_status);

static int en7523_npu_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct en7523_npu *npu;
	struct resource fw, pkt;
	int i, err;

	npu = devm_kzalloc(dev, sizeof(*npu), GFP_KERNEL);
	if (!npu)
		return -ENOMEM;
	npu->dev = dev;
	npu->force_to_cpu = true;
	mutex_init(&npu->lock);
	spin_lock_init(&npu->bar_lock);
	INIT_WORK(&npu->bar_work, npu_bar_work);

	npu->base = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(npu->base))
		return PTR_ERR(npu->base);
	npu->scu = syscon_regmap_lookup_by_phandle(dev->of_node, "airoha,scu");
	if (IS_ERR(npu->scu))
		return dev_err_probe(dev, PTR_ERR(npu->scu), "no airoha,scu\n");
	err = of_reserved_mem_region_to_resource_byname(dev->of_node, "binary", &fw);
	if (!err)
		err = of_reserved_mem_region_to_resource_byname(dev->of_node,
								"pkt", &pkt);
	if (err)
		return dev_err_probe(dev, err, "no reserved memory\n");
	if (resource_size(&fw) < 2 * NPU_FW_RV32_MAX ||
	    resource_size(&pkt) < NPU_PKT_BUF_SIZE + NPU_BA_NODE_SIZE)
		return dev_err_probe(dev, -EINVAL, "reserved memory too small\n");
	npu->fw_addr = fw.start;
	npu->pkt_addr = pkt.start;

	err = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(32));
	if (err)
		return err;
	/* not managed: must outlive the driver once the NPU has seen it */
	npu->msg = dma_alloc_coherent(dev, sizeof(*npu->msg), &npu->msg_dma,
				      GFP_KERNEL);
	if (!npu->msg)
		return -ENOMEM;
	npu->napi_dev = alloc_netdev_dummy(0);
	if (!npu->napi_dev) {
		err = -ENOMEM;
		goto err_msg;
	}

	for (i = 0; i < EN7523_NPU_BANDS; i++) {
		struct npu_rx_ring *r = &npu->ring[i];

		r->npu = npu;
		u64_stats_init(&r->syncp);
		netif_napi_add(npu->napi_dev, &r->napi, npu_rx_poll);
		r->irq = platform_get_irq(pdev, i);
		/* the block is left alone until the Wi-Fi driver asks for it */
		err = r->irq < 0 ? r->irq :
		      devm_request_irq(dev, r->irq, npu_rx_irq, IRQF_NO_AUTOEN,
				       dev_name(dev), r);
		if (err)
			goto err_napi;
	}
	platform_set_drvdata(pdev, npu);
	WRITE_ONCE(en7523_active_npu, npu);
	/* stays: the driver cannot be unbound, see suppress_bind_attrs */
	debugfs_create_file("status", 0400,
			    debugfs_create_dir("airoha_npu", NULL),
			    npu, &npu_status_fops);

	return 0;

err_napi:
	for (; i >= 0; i--)
		netif_napi_del(&npu->ring[i].napi);
	free_netdev(npu->napi_dev);
err_msg:
	dma_free_coherent(dev, sizeof(*npu->msg), npu->msg, npu->msg_dma);

	return err;
}

static const struct of_device_id en7523_npu_match[] = {
	{ .compatible = "airoha,en7523-npu" },
	{ }
};
MODULE_DEVICE_TABLE(of, en7523_npu_match);

static struct platform_driver en7523_npu_driver = {
	.probe = en7523_npu_probe,
	.driver = {
		.name = "airoha-en7523-npu",
		.of_match_table = en7523_npu_match,
		/* the state "used since boot" must survive */
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(en7523_npu_driver);

MODULE_FIRMWARE(NPU_FW_RV32);
MODULE_FIRMWARE(NPU_FW_DATA);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("EN7523 NPU host driver (Wi-Fi receive)");
