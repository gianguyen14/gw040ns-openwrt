// SPDX-License-Identifier: GPL-2.0-only
/* Is every packet given to the hardware when a burst ends badly?
 *
 *   echo "eth0 all" > /sys/module/txburst/parameters/run ; dmesg
 *
 * Hands bursts to ndo_start_xmit() with xmit_more, as dev_hard_start_xmit() does, and
 * waits for the driver to free them, which it does when the hardware is done with them.
 * Nothing else is sent on these rings meanwhile, so a missing doorbell leaves packets
 * behind: "stuck". Patterns, one letter per packet:
 *   g  good        r  good, on another QDMA ring (GPON)
 *   b  dropped by the driver: no service for its VLAN (GPON)
 *   d  dropped by the driver: it cannot be mapped for DMA
 *   f  good, two fragments
 * Do not load this on a router in use.
 */
#include <linux/module.h>
#include <linux/kthread.h>
#include <linux/delay.h>
#include <linux/etherdevice.h>
#include <linux/if_vlan.h>
#include <linux/random.h>
#include <linux/sort.h>
#include <net/page_pool/helpers.h>
#include "airoha_regs.h"
#include "airoha_eth.h"

#define COOKIE	0x7e57
#define VID_R	3001
#define VID_B	3002

static atomic_t left, sent;
static bool gpon;
static u16 vid;

static void txb_free(struct sk_buff *skb)
{
	atomic_dec(&left);
}

static struct sk_buff *txb_skb(struct net_device *dev, char c, u16 txq, int len)
{
	struct sk_buff *skb = netdev_alloc_skb(dev, len + 64);
	struct page *page;
	__be16 *p;

	if (!skb)
		return NULL;
	skb_reserve(skb, 32);
	skb_put_zero(skb, len);
	skb_reset_mac_header(skb);
	eth_broadcast_addr(skb->data);
	ether_addr_copy(skb->data + ETH_ALEN, dev->dev_addr);
	p = (__be16 *)(skb->data + 2 * ETH_ALEN);
	if (gpon) {
		p[0] = htons(ETH_P_8021Q);
		p[1] = htons(c == 'r' ? VID_R : c == 'b' ? VID_B : vid);
		p[2] = htons(ETH_P_802_EX1);
	} else {			/* tag of the switch: port 2 */
		p[0] = 0;
		p[1] = htons(2);
		p[2] = htons(ETH_P_802_EX1);
	}
	skb->protocol = htons(ETH_P_802_EX1);
	if (c == 'f') {
		page = alloc_page(GFP_ATOMIC | __GFP_ZERO);
		if (page)
			skb_add_rx_frag(skb, 0, page, 0, 200, PAGE_SIZE);
	}
	skb->dev = dev;
	skb_set_queue_mapping(skb, txq);
	skb->destructor = txb_free;
	atomic_inc(&left);
	atomic_inc(&sent);
	return skb;
}

/* One burst. Returns false when the ring was full. */
static bool txb_burst(struct net_device *dev, u16 q, const char *pat, int n, int len)
{
	struct netdev_queue *txq = netdev_get_tx_queue(dev, q);
	struct device *dma = dev->dev.parent;
	struct sk_buff *skb[64] = {};
	bool full = false;
	int i, ret;

	for (i = 0; i < n; i++)
		skb[i] = txb_skb(dev, pat[i], q, len);

	local_bh_disable();
	__netif_tx_lock(txq, smp_processor_id());
	if (netif_xmit_frozen_or_stopped(txq)) {
		full = true;
		i = 0;
	} else {
		for (i = 0; i < n && skb[i]; i++) {
			u64 mask = *dma->dma_mask;

			if (pat[i] == 'd')
				*dma->dma_mask = 0xffff;
			ret = netdev_start_xmit(skb[i], dev, txq, i < n - 1);
			if (pat[i] == 'd')
				*dma->dma_mask = mask;
			if (!dev_xmit_complete(ret)) {
				full = true;
				break;
			}
			skb[i] = NULL;
			/* the stack leaves its loop here too */
			if (netif_tx_queue_stopped(txq)) {
				i++;
				break;
			}
		}
	}
	__netif_tx_unlock(txq);
	local_bh_enable();
	for (; i < n; i++)
		kfree_skb(skb[i]);
	return !full;
}

static int txb_wait(int ms)
{
	while (atomic_read(&left) && ms-- > 0)
		usleep_range(900, 1100);
	return atomic_read(&left);
}

#define ROUNDS	10

/* A packet of somebody else on the ring rings the doorbell too, so do it a few times. */
static int txb_one(struct net_device *dev, u16 q, const char *pat)
{
	unsigned long drops = dev->stats.tx_dropped;
	int i, n, stuck = 0, rounds = 0, after = 0;

	for (i = 0; i < ROUNDS; i++) {
		txb_burst(dev, q, pat, strlen(pat), 100);
		n = txb_wait(100);
		if (!n)
			continue;
		rounds++;
		stuck = max(stuck, n);
		/* does a later packet bring them along? */
		txb_burst(dev, q, "g", 1, 100);
		if (gpon)
			txb_burst(dev, q, "r", 1, 100);
		after += txb_wait(400);
	}
	for (n = 0, i = 0; pat[i]; i++)
		n += pat[i] == 'b' || pat[i] == 'd';
	pr_info("txburst: %s q%u %-8s dropped %lu of %d, %s in %d of %d rounds, up to %d packets, %d after another packet\n",
		dev->name, q, pat, dev->stats.tx_dropped - drops, n * ROUNDS,
		rounds ? "STUCK" : "ok", rounds, ROUNDS, stuck, after);
	return stuck || dev->stats.tx_dropped - drops != n * ROUNDS;
}

/* fill the ring faster than it drains, until it was full many times */
static int txb_full(struct net_device *dev, u16 q)
{
	unsigned long end = jiffies + 8 * HZ;
	int n = 0, stuck;

	while (n < 200 && time_before(jiffies, end)) {
		if (!txb_burst(dev, q, "gggggggggggggggggggggggggggggggg", 32, 1000)) {
			n++;
			usleep_range(50, 200);
		}
	}
	stuck = txb_wait(3000);
	pr_info("txburst: %s q%u ring or BQL full %d times %s stuck=%d\n", dev->name, q, n,
		stuck ? "STUCK" : "ok", stuck);
	return stuck;
}

struct txb_job {
	struct net_device *dev;
	int id;
	unsigned long n;
};

static int txb_thread(void *data)
{
	struct txb_job *j = data;
	static const char kinds[] = "gggfgrgb";
	char pat[16];

	while (!kthread_should_stop()) {
		int i, n = 1 + get_random_u32_below(15);

		for (i = 0; i < n; i++) {
			pat[i] = kinds[get_random_u32_below(8)];
			if (!gpon && (pat[i] == 'r' || pat[i] == 'b'))
				pat[i] = 'g';
		}
		/* two threads per TX queue, all queues on two rings */
		if (!txb_burst(j->dev, j->id / 2, pat, n, 60 + get_random_u32_below(900)))
			usleep_range(100, 300);
		j->n++;
		cond_resched();
	}
	return 0;
}

static int txb_many(struct net_device *dev, int secs)
{
	struct task_struct *t[6];
	struct txb_job j[6];
	unsigned long n = 0;
	int i, stuck;

	for (i = 0; i < 6; i++) {
		j[i] = (struct txb_job){ .dev = dev, .id = i };
		t[i] = kthread_run(txb_thread, &j[i], "txburst%d", i);
	}
	ssleep(secs);
	for (i = 0; i < 6; i++) {
		if (!IS_ERR(t[i]))
			kthread_stop(t[i]);
		n += j[i].n;
	}
	stuck = txb_wait(3000);
	pr_info("txburst: %s 6 threads, %lu bursts %s stuck=%d\n", dev->name, n, stuck ? "STUCK" : "ok", stuck);
	return stuck;
}

static int txb_run(const char *val, const struct kernel_param *kp)
{
	static const char * const pats[] = { "g", "gggggggg", "gfgf", "gggd", "d", "dg", "gdgd" };
	static const char * const gpats[] = { "gggb", "b", "bg", "gbgb", "gggr", "rrrg", "grgrgr", "grb", "grgb", "gd", "grd" };
	struct net_device *dev;
	char name[IFNAMSIZ], what[8];
	int i, bad = 0, err = 0;

	if (sscanf(val, "%15s %7s %hu", name, what, &vid) < 2)
		return -EINVAL;
	dev = dev_get_by_name(&init_net, name);
	if (!dev)
		return -ENODEV;
	gpon = !strcmp(name, "eth1");
	if (!netif_running(dev)) {
		err = -ENETDOWN;
		goto out;
	}
	if (gpon) {
		struct airoha_gdm_dev *gdm = netdev_priv(dev);
		struct airoha_xpon_service_cfg cfg = {};
		bool dflt = false;

		for (i = 0; i < ARRAY_SIZE(gdm->xpon_services); i++) {
			if (!gdm->xpon_services[i].valid)
				continue;
			dflt |= gdm->xpon_services[i].default_service;
			if (gdm->xpon_services[i].vlan_valid && gdm->xpon_services[i].vlan_id == vid)
				cfg = gdm->xpon_services[i];
		}
		err = -ENOENT;
		if (!cfg.valid)
			goto out;
		i = cfg.queue;
		cfg.cookie = COOKIE;
		cfg.vlan_id = VID_R;
		cfg.queue = (i + 1) % 6;
		err = airoha_eth_xpon_add_service(dev, &cfg);
		if (err)
			goto out;
		pr_info("txburst: rings %d and %u, unknown VLAN %s\n", i, cfg.queue,
			dflt ? "HAS A DEFAULT SERVICE" : "is dropped");
	}
	atomic_set(&sent, 0);
	if (strcmp(what, "many")) {
		for (i = 0; i < ARRAY_SIZE(pats); i++)
			bad += !!txb_one(dev, i % 4, pats[i]);
		for (i = 0; gpon && i < ARRAY_SIZE(gpats); i++)
			bad += !!txb_one(dev, i % 4, gpats[i]);
		bad += !!txb_full(dev, 0);
	}
	bad += !!txb_many(dev, 15);
	if (gpon)
		airoha_eth_xpon_del_service(dev, COOKIE, NULL);
	pr_info("txburst: DONE bad=%d sent=%d left=%d\n", bad, atomic_read(&sent), atomic_read(&left));
out:
	dev_put(dev);
	return err;
}

static const struct kernel_param_ops txb_ops = { .set = txb_run };
module_param_cb(run, &txb_ops, NULL, 0200);

/* Reads "rings": is every RX descriptor accounted for, and every buffer posted only once?
 * Quiet lines only: the counters move while packets arrive.
 */
static int txb_cmp(const void *a, const void *b)
{
	u32 x = *(u32 *)a, y = *(u32 *)b;

	return x < y ? -1 : x > y;
}

static int txb_rings(char *buf, const struct kernel_param *kp)
{
	struct net_device *dev = dev_get_by_name(&init_net, "eth0");
	struct airoha_gdm_dev *gdm;
	int i, r, n = 0;

	if (!dev)
		return -ENODEV;
	gdm = netdev_priv(dev);
	for (r = 0; r < ARRAY_SIZE(gdm->eth->qdma); r++) {
		struct airoha_qdma *qdma = &gdm->eth->qdma[r];

		for (i = 0; i < gdm->eth->soc->rx_ring; i++) {
			struct airoha_queue *q = &qdma->q_rx[i];
			int k, bad = 0, twice = 0, posted, own = 0, idle = 0;
			struct page_pool *pp = q->page_pool;
			u32 *addr;

			if (!q->ndesc || !pp)
				continue;
			posted = (q->head - q->tail + q->ndesc) % q->ndesc;
			addr = kvmalloc_array(q->ndesc, sizeof(*addr), GFP_KERNEL);
			if (!addr)
				break;
			for (k = 0; k < posted; k++) {
				int d = (q->tail + k) % q->ndesc;
				struct airoha_queue_entry *e = &q->entry[d];
				struct page *page = virt_to_head_page(e->buf);

				addr[k] = e->dma_addr;
				if (le32_to_cpu(READ_ONCE(q->desc[d].addr)) != e->dma_addr ||
				    le32_to_cpu(READ_ONCE(q->desc[d].ctrl)) & QDMA_DESC_DONE_MASK ||
				    !page_ref_count(page) ||
				    page_pool_get_dma_addr(page) + (e->buf - page_address(page)) != e->dma_addr)
					bad++;
			}
			sort(addr, posted, sizeof(*addr), txb_cmp, NULL);
			for (k = 1; k < posted; k++)
				twice += addr[k] - addr[k - 1] < q->buf_size;
			/* where the pages of the pool are: under a descriptor, idle in
			 * the pool, or with neither, which would be a leak
			 */
			for (k = 0; k < posted; k++)
				own += !k || addr[k] >> PAGE_SHIFT != addr[k - 1] >> PAGE_SHIFT;
			idle = pp->alloc.count;
			/* from the reader on: what it has taken is cleared later, in batches */
			for (k = 0; k < pp->ring.size; k++) {
				if (!READ_ONCE(pp->ring.queue[(pp->ring.consumer_head + k) % pp->ring.size]))
					break;
				idle++;
			}
			kvfree(addr);
			n += scnprintf(buf + n, PAGE_SIZE - n,
				       "qdma%d rx%d ndesc=%d queued=%d posted=%d bad=%d overlap=%d pages=%d under=%d idle=%d\n",
				       r, i, q->ndesc, q->queued, posted, bad, twice,
				       (int)(pp->pages_state_hold_cnt - atomic_read(&pp->pages_state_release_cnt)),
				       own, idle);
		}
	}
	dev_put(dev);
	return n;
}

static const struct kernel_param_ops txb_rings_ops = { .get = txb_rings };
module_param_cb(rings, &txb_rings_ops, NULL, 0400);

static int __init txb_init(void)
{
	return 0;
}
module_init(txb_init);

/* the packets call txb_free() */
static void __exit txb_exit(void)
{
	WARN_ON(txb_wait(3000));
}
module_exit(txb_exit);

MODULE_DESCRIPTION("Bursts that end badly, for the EN7523 Ethernet driver");
MODULE_LICENSE("GPL");
