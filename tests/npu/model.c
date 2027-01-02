// SPDX-License-Identifier: GPL-2.0-only
/* airoha_npu_en7523.c against a stand-in for the NPU written from
 * docs/NPU-PROTOCOL-SPEC.md. It answers the mailbox and fills the host rings; it
 * says nothing about what the vendor firmware really does. */
#include "airoha_npu_en7523.c"

#define N_REG 0x313000
int verbose, live_dma, live_pages, live_skbs, fail_pages = -1, dbg_mode;
u64 now_us;
struct regmap scu; u32 scu_284; struct platform_device the_pdev;
void *mmio_base;
int irqs_on, irq_flags;
static int claim_err, claims;
int airoha_eth_en7523_npu_claim(void) { if (!claim_err) claims++; return claim_err; }
static struct device wifi;

/* ---- the NPU ---- */
static struct { int cmds, silent_from, refuse_from; bool booted, no_boot, no_marker, stuck, bad_rings; u64 prints; u32 log[64][2]; } fw;
static int have_fw = 1; static u32 pkt_size = 0x1a00000;
static u32 *R(u32 r) { return (u32 *)((char *)mmio_base + r); }
u32 mmio_read(void *a) { return *(u32 *)a; }
/* the ring registers of the chip, one set for each band */
void *wifi_regs(u32 a)
{
	u32 *r = calloc(4, 4);

	assert(a == 0x220d4540 || a == 0x200d8550);
	r[0] = 0x1e800000; r[1] = 1536; r[2] = 1535; r[3] = a == 0x220d4540 ? 7 : 9;
	return r;
}
void mmio_write(u32 v, void *a)
{
	u32 r = (char *)a - (char *)mmio_base;
	struct npu_mbox_msg *m;

	if (r == REG_RX_INT_STATUS) { *R(r) &= ~v; return; }
	*R(r) = v;
	if (r == REG_BOOT_TRIGGER && v == 2 && !fw.no_boot && (*R(REG_BOOT_CONFIG) & 0xf) == 0xf) {
		fw.booted = true;
		if (!fw.no_marker) *R(REG_MIB(31)) = NPU_BOOT_READY;
	}
	/* core 0 waits for ring 1 and then prints a line with the lock held */
	if (r == REG_RX_BASE(1) && v && fw.booted) {
		fw.prints = now_us + 10000;
		fw.bad_rings |= !*R(REG_RX_BASE(0)) || !*R(REG_RX_COUNT(0)) || !*R(REG_RX_COUNT(1));
	}
	if (r != REG_MBOX_SEQ)
		return;
	/* the handler prints as well: it would wait for the lock of its own core */
	fw.stuck |= now_us < fw.prints;
	/* the control word must be there before the trigger */
	assert(*R(REG_MBOX_CTRL) == MBOX_WAIT_RSP && *R(REG_MBOX_LEN) == 224 && (fw.booted || fw.no_boot));
	m = dma_to_virt(*R(REG_MBOX_BUF));
	if (fw.cmds < 64) { fw.log[fw.cmds][0] = m->op << 8 | m->id; fw.log[fw.cmds][1] = m->data[0]; }
	fw.cmds++;
	if (fw.no_boot || fw.stuck)
		return;
	if (fw.silent_from && fw.cmds >= fw.silent_from)
		return;
	if (fw.refuse_from && fw.cmds >= fw.refuse_from) {
		*R(REG_MBOX_CTRL) |= MBOX_DONE | FIELD_PREP(MBOX_STATUS, 2);
		return;
	}
	if (m->op >> 4 == NPU_OP_GET && m->id == NPU_GET_RXDESC_BASE)
		m->data[0] = m->op & 15 ? 0x1e800000 : 0x1e806020;
	*R(REG_MBOX_CTRL) |= MBOX_DONE | FIELD_PREP(MBOX_STATUS, 1);
}
int firmware_request_nowarn(const struct firmware **f, const char *name, struct device *d)
{
	static const u8 zero[64];
	struct firmware *n;

	if (!have_fw) return -ENOENT;
	n = malloc(sizeof(*n)); n->size = sizeof(zero); n->data = zero; *f = n;
	return 0;
}
int of_reserved_mem_region_to_resource_byname(void *n, const char *s, struct resource *r)
{
	r->start = !strcmp(s, "binary") ? 0x84000000 : 0x85000000;
	r->end = r->start + (r->start == 0x84000000 ? 0xa00000 : pkt_size) - 1;
	return 0;
}

/* ---- memory ---- */
static struct { u32 dma; void *p; size_t n; } map[4096]; static int nmap; static u32 next_dma = 0x90000000;
static u32 map_add(void *p, size_t n)
{
	int i;

	for (i = 0; i < nmap && map[i].p; i++) ;
	assert(i < 4096); nmap = i == nmap ? nmap + 1 : nmap;
	map[i].p = p; map[i].n = n; map[i].dma = next_dma; next_dma += 0x10000;
	return map[i].dma;
}
static void map_del(void *p) { for (int i = 0; i < nmap; i++) if (map[i].p == p) { map[i].p = NULL; return; } assert(0); }
void *dma_to_virt(u32 a)
{
	for (int i = 0; i < nmap; i++)
		if (map[i].p && a >= map[i].dma && a < map[i].dma + map[i].n)
			return (char *)map[i].p + (a - map[i].dma);
	return NULL;
}
void *dma_alloc_coherent(struct device *d, size_t n, dma_addr_t *h, gfp_t g)
{ void *p = calloc(1, n); live_dma++; *h = map_add(p, n); return p; }
void dma_free_coherent(struct device *d, size_t n, void *p, dma_addr_t h) { map_del(p); free(p); live_dma--; }
struct page *page_pool_dev_alloc_pages(struct page_pool *p)
{
	struct page *pg;

	if (fail_pages >= 0 && fail_pages-- == 0) return NULL;
	pg = aligned_alloc(64, (sizeof(*pg) + 63) & ~63UL); live_pages++; pg->dma = map_add(pg, PAGE_SIZE); pg->cpu = false;
	return pg;
}
void page_pool_put_full_page(struct page_pool *p, struct page *pg, bool direct) { map_del(pg); free(pg); live_pages--; }
void dma_sync_single_range_for_device(struct device *d, dma_addr_t a, unsigned long o, size_t n, int dir)
{
	struct page *pg = dma_to_virt(a);

	assert(pg && pg->dma == a && o == NPU_RX_HEADROOM && n == NPU_RX_BUF_LEN && dir == DMA_FROM_DEVICE);
	pg->cpu = false;
}
struct sk_buff *napi_build_skb(void *data, u32 n)
{
	struct sk_buff *s = calloc(1, sizeof(*s));

	s->page = data; s->data = data; live_skbs++;
	return s;
}
struct sk_buff *napi_alloc_skb(struct napi_struct *n, u32 len)
{
	struct sk_buff *s = calloc(1, sizeof(*s));

	s->mem = s->data = malloc(len); s->tail_room = len; live_skbs++;
	return s;
}
void dev_kfree_skb_any(struct sk_buff *s)
{ if (s->page) page_pool_put_full_page(NULL, s->page, true); free(s->mem); free(s); live_skbs--; }

/* ---- the Wi-Fi driver ---- */
static int got[2], got_len, bad_data, deaths, polls;
static void w_rx(void *priv, int band, struct sk_buff *s, u32 info)
{
	got[band]++; got_len = s->len;
	for (u32 i = 0; i < s->len; i++) bad_data |= s->data[i] != (u8)(i * 7 + s->len);
	dev_kfree_skb_any(s);
}
static void w_done(void *priv, int band, struct napi_struct *n) { polls++; }
static void w_dead(void *priv) { deaths++; }
static const struct en7523_npu_ops ops = { w_rx, w_done, w_dead };

static int fails, not_synced, idx_differ; static bool fuzz; static const char *cur;
#define CHECK(c) do { if (!(c)) { printf("  %s: not true: %s (line %d)\n", cur, #c, __LINE__); fails++; } } while (0)
static struct en7523_npu *npu;

static void fresh(void)
{
	free(mmio_base); mmio_base = calloc(1, N_REG);
	memset(&fw, 0, sizeof(fw)); have_fw = 1; fail_pages = -1;
	nmap = 0; memset(map, 0, sizeof(map));
	live_dma = live_pages = live_skbs = deaths = got[0] = got[1] = bad_data = polls = 0;
	memset(&the_pdev, 0, sizeof(the_pdev));
	assert(!en7523_npu_probe(&the_pdev));
}
static void up(void)
{
	u32 b;

	fresh();
	npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
	assert(!IS_ERR(npu));
	assert(!en7523_npu_rx_ring(npu, 0, 0x220d4540, 1536, &b) && !en7523_npu_rx_ring(npu, 1, 0x200d8550, 1536, &b));
	assert(!en7523_npu_rx_enable(npu));
}
static int head[2];
/* the NPU delivers one buffer */
static void deliver(int band, u32 len, u32 total, int no, bool last, int off)
{
	struct npu_rx_ring *r = &npu->ring[band];
	struct npu_rx_desc *d = &r->desc[head[band] % NPU_RX_RING_SIZE];
	u8 *p = dma_to_virt(d->addr);

	assert(!(d->ctrl & NPU_RXD_DONE) && p);
	not_synced += r->page[head[band] % NPU_RX_RING_SIZE]->cpu;
	for (u32 i = 0; i < len && i < NPU_RX_BUF_LEN; i++) p[i] = (off + i) * 7 + total;
	d->info = FIELD_PREP(NPU_RXD_FRAG_NO, no);
	d->ctrl = FIELD_PREP(NPU_RXD_LEN, len) | FIELD_PREP(NPU_RXD_TOTAL, total) | (last ? NPU_RXD_LAST : 0) | NPU_RXD_DONE;
	head[band]++;
	*R(REG_RX_DMA_IDX(band)) = head[band] % NPU_RX_RING_SIZE;
	*R(REG_RX_INT_STATUS) |= RX_INT(band);
}
static void irq(void)
{
	for (int b = 0; b < 2; b++) {
		struct npu_rx_ring *r = &npu->ring[b];

		if (*R(REG_RX_INT_STATUS) & *R(REG_RX_INT_EN(b)) & RX_INT(b))
			assert(npu_rx_irq(118 + b, r) == IRQ_HANDLED);
		while (r->napi.sched)
			r->napi.poll(&r->napi, 64);
		/* the vendor's host leaves both indices equal when nothing is left */
		if (npu->enabled && !fuzz) idx_differ += *R(REG_RX_CPU_IDX(b)) != *R(REG_RX_DMA_IDX(b));
		/* what the NPU may write to belongs to it */
		for (int i = 0; i < NPU_RX_RING_SIZE; i++)
			if (!(r->desc[i].ctrl & NPU_RXD_DONE)) not_synced += r->page[i]->cpu;
	}
}

static void t_start(void)
{
	static const u32 want[][2] = {
		/* numbers of the dispatch table of firmware V1.001 */
		{ 0x1000 | 9, 0x85000000 }, { 0x1000 | 5, 2 }, { 0x1000 | 8, 0x86600000 }, { 0x1000 | 12, 3 },
		{ 0x1000 | 3, 1 }, { 0x1800 | 3, 1 },
		{ 0x1000 | 0, 0x220d4540 }, { 0x1000 | 1, 1536 }, { 0x3000 | 4, 0 },
		{ 0x1100 | 0, 0x200d8550 }, { 0x1100 | 1, 1536 }, { 0x3100 | 4, 0 } };
	u32 b = 0;

	up();
	for (unsigned i = 0; i < sizeof(want) / sizeof(want[0]); i++)
		CHECK(fw.log[i][0] == want[i][0] && fw.log[i][1] == want[i][1]);
	CHECK(!en7523_npu_rx_ring(npu, 1, 0x200d8550, 1536, &b) && b == 0x1e800000);
	CHECK(en7523_npu_rx_ring(npu, 0, 0x220d4540, 1537, &b) == -EINVAL);
	CHECK(*R(REG_RX_BASE(0)) == npu->ring[0].dma && *R(REG_RX_COUNT(1)) == 512);
	CHECK(!en7523_npu_rx_ba(npu, 1, 200, 5, 0xabc, 64));
	CHECK(fw.log[15][0] == (0x1100 | 4) && fw.log[15][1] == (5 | 200 << 3 | 64 << 11 | 0xabcu << 20));
	CHECK(!en7523_npu_rx_ba(npu, 0, 3, 1, 0x123, 0) && fw.log[16][1] == (1 | 3 << 3));
	CHECK(!en7523_npu_sta_flush(npu, 0, 255) && fw.log[17][0] == (0x1000 | 6) && fw.log[17][1] == 255);
	CHECK(en7523_npu_sta_flush(npu, 0, 256) == -EINVAL && en7523_npu_rx_ba(npu, 0, 256, 0, 0, 1) == -EINVAL);
	CHECK(fw.cmds == 18);
}
static void t_rx(void)
{
	int pages;

	up(); pages = live_pages; head[0] = head[1] = 0;
	deliver(0, 100, 100, 1, true, 0); irq();
	CHECK(got[0] == 1 && got_len == 100);
	deliver(1, 3500, 3500, 1, true, 0); irq();
	CHECK(got[1] == 1 && got_len == 3500);
	deliver(0, 3500, 8000, 1, false, 0); irq();
	CHECK(got[0] == 1);
	deliver(0, 3500, 8000, 2, false, 3500); deliver(0, 1000, 8000, 3, true, 7000); irq();
	CHECK(got[0] == 2 && got_len == 8000);
	for (int i = 0; i < 2000; i++) { deliver(0, 60 + i % 1500, 60 + i % 1500, 1, true, 0); if (i % 7 == 0) irq(); }
	irq();
	CHECK(got[0] == 2002 && !bad_data && live_pages == pages && !live_skbs);
	CHECK(*R(REG_RX_CPU_IDX(0)) == (u32)head[0] % 512 && (*R(REG_RX_INT_EN(0)) & RX_INT(0)));
}
static void t_rx_bad(void)
{
	int pages;

	up(); pages = live_pages; head[0] = head[1] = 0;
	deliver(0, 0, 0, 1, true, 0); deliver(0, 4000, 4000, 1, true, 0); deliver(0, 200, 100, 1, true, 0);
	deliver(0, 100, 5000, 2, false, 0);		/* no first part */
	deliver(0, 3500, 8000, 1, false, 0); deliver(0, 1000, 8000, 3, true, 0);	/* second one missing */
	deliver(0, 3500, 8000, 1, false, 0); deliver(0, 3500, 8000, 2, true, 3500);	/* last, but too short */
	deliver(0, 3500, 4000, 1, false, 0); deliver(0, 3500, 4000, 2, true, 3500);	/* longer than announced */
	irq();
	CHECK(got[0] == 0 && live_pages == pages && !live_skbs);
	deliver(0, 77, 77, 1, true, 0); irq();
	CHECK(got[0] == 1 && got_len == 77 && !bad_data);
	fail_pages = 0; deliver(0, 78, 78, 1, true, 0); irq();	/* no memory: lose the packet, not the buffer */
	CHECK(got[0] == 1 && live_pages == pages);
	deliver(0, 79, 79, 1, true, 0); irq();
	CHECK(got[0] == 2 && got_len == 79);
}
static void t_rx_fuzz(void)
{
	int pages;

	srand(7523); up(); fuzz = true; pages = live_pages; head[0] = head[1] = 0;
	for (int i = 0; i < 200000; i++) {
		int b = rand() & 1;
		struct npu_rx_desc *d = &npu->ring[b].desc[head[b] % NPU_RX_RING_SIZE];

		if (!(d->ctrl & NPU_RXD_DONE)) {
			d->info = rand() ^ (u32)rand() << 16;
			d->ctrl = (rand() ^ (u32)rand() << 16) | NPU_RXD_DONE;
			head[b]++; *R(REG_RX_INT_STATUS) |= RX_INT(b);
		}
		if (rand() % 5 == 0) irq();
	}
	irq();
	en7523_npu_stop(npu);
	CHECK(live_pages == pages && !live_skbs);
}
/* The node is enabled on every board: without the firmware the block is not touched */
static void t_untouched(void)
{
	u32 *before = malloc(N_REG);

	irqs_on = irq_flags = claims = 0;
	fresh();
	CHECK(irq_flags == IRQF_NO_AUTOEN && !irqs_on && !claims);
	/* fresh() cleared the registers before the probe */
	memset(before, 0, N_REG); CHECK(!memcmp(before, mmio_base, N_REG)); free(before);
	/* TX ring 6 is not free: refused before the boot, a later attempt may work */
	claim_err = -EBUSY;
	npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
	CHECK(PTR_ERR(npu) == -EBUSY && !fw.cmds && !*R(REG_BOOT_CONFIG) && !*R(REG_BOOT_TRIGGER) && !live_pages);
	claim_err = 0;
	npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
	CHECK(!IS_ERR(npu) && claims == 1 && irqs_on == 2);
}
static void t_no_firmware(void)
{
	fresh(); have_fw = 0;
	int dma = live_dma;

	npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
	CHECK(PTR_ERR(npu) == -ENOENT && !fw.cmds && !*R(REG_BOOT_CONFIG));
	CHECK(live_dma == dma && !live_pages && !deaths && the_pdev.dev.refs == 0);
	have_fw = 1;		/* installed later */
	npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
	CHECK(!IS_ERR(npu));
	/* the region of the vendor and the block ack nodes must fit */
	pkt_size = 0x17fffff; memset(&the_pdev, 0, sizeof(the_pdev));
	CHECK(en7523_npu_probe(&the_pdev) == -EINVAL);
	pkt_size = 0x1a00000;
}
static void t_boot_timeout(void)
{
	fresh(); fw.no_boot = true;
	npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
	/* one question, no answer, nothing more is sent */
	CHECK(PTR_ERR(npu) == -ETIMEDOUT && fw.cmds == 1 && !deaths);
	CHECK(live_pages == 1024);	/* the cores may know the memory */
	CHECK(!*R(REG_BOOT_CONFIG));	/* and are not left running */
	fw.no_boot = false;
	CHECK(PTR_ERR(en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL)) == -EBUSY);
}
/* The firmware of the vendor never writes the marker. Waiting for it made every
 * start with that firmware fail (seen on a modem). */
static void t_no_marker(void)
{
	u64 t0;
	u32 b;

	fresh(); fw.no_marker = true; t0 = now_us;
	npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
	CHECK(!IS_ERR(npu) && now_us - t0 < 3000000 && !deaths);
	CHECK(fw.cmds == 6 && fw.log[0][0] == (0x1000 | 9) && fw.log[0][1] == 0x85000000);
	if (IS_ERR(npu)) return;
	CHECK(!en7523_npu_rx_ring(npu, 0, 0x20000000, 512, &b) && !en7523_npu_rx_enable(npu));
	en7523_npu_stop(npu);
	CHECK(!*R(REG_BOOT_CONFIG) && *R(REG_BOOT_TRIGGER) == 2);
}
/* Seen on a modem: the first message came right after the rings and stopped core 0 */
static void t_print_lock(void)
{
	up();
	CHECK(!*R(REG_RX_CPU_IDX(0)) && !*R(REG_RX_CPU_IDX(1)));
	CHECK(!fw.stuck && !fw.bad_rings && fw.prints && *R(REG_RX_BASE(0)) == npu->ring[0].dma);
	CHECK(!en7523_npu_sta_flush(npu, 0, 1));
}
/* Scratch 12 tells the firmware whether it runs on a FPGA: SCU 0x284 bit 9 */
static void t_params(void)
{
	scu_284 = ~BIT(9); up();
	CHECK(!*R(REG_MIB(12)) && *R(REG_MIB(11)) == 0x40000 && *R(REG_MIB(10)) == 0x84200000);
	scu_284 = BIT(9); up(); CHECK(*R(REG_MIB(12)) == 1);
	scu_284 = 0;
}
/* silence or refusal at every command */
static void t_mailbox_errors(void)
{
	for (int refuse = 0; refuse < 2; refuse++)
		for (int n = 1; n <= 15; n++) {
			u32 b; int err, before;

			fresh(); *(refuse ? &fw.refuse_from : &fw.silent_from) = n;
			npu = en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL);
			if (n <= 6) {
				CHECK(IS_ERR(npu) && !deaths && live_pages == 1024);
				CHECK(!*R(REG_BOOT_CONFIG));
				CHECK(PTR_ERR(en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL)) == -EBUSY);
				continue;
			}
			CHECK(!IS_ERR(npu));
			err = en7523_npu_rx_ring(npu, 0, 0x220d4540, 1536, &b);
			err = err ?: en7523_npu_rx_ring(npu, 1, 0x200d8550, 1536, &b);
			CHECK((n <= 12) == !!err);
			if (err) { en7523_npu_stop(npu); CHECK(!deaths); continue; }
			CHECK(!en7523_npu_rx_enable(npu));
			for (int k = 13; k < n; k++) CHECK(!en7523_npu_sta_flush(npu, 0, k));
			CHECK(en7523_npu_sta_flush(npu, 0, 1) == (refuse ? -EOPNOTSUPP : -ETIMEDOUT));
			CHECK(deaths == !refuse);
			before = fw.cmds;
			CHECK(en7523_npu_rx_ba(npu, 0, 1, 1, 1, 64) && (refuse || fw.cmds == before));
			en7523_npu_stop(npu); CHECK(deaths == !refuse);
		}
}
static void t_bar(void)
{
	int n;

	up(); n = fw.cmds;
	en7523_npu_rx_bar(npu, 1, 200, 5, 0xabc);
	CHECK(fw.cmds == n);			/* nothing from atomic context */
	npu->bar_work.pending = false; npu->bar_work.fn(&npu->bar_work);
	CHECK(fw.cmds == n + 1 && fw.log[n][0] == (0x1100 | 14) && fw.log[n][1] == (5 | 200 << 3 | 0xabc << 11));
	en7523_npu_rx_bar(npu, 0, 256, 0, 0); en7523_npu_rx_bar(npu, 0, 1, 8, 0); en7523_npu_rx_bar(npu, 2, 1, 0, 0);
	CHECK(!npu->bar_work.pending);
	for (int k = 0; k < 100; k++) en7523_npu_rx_bar(npu, 0, 1, 0, k);
	npu->bar_work.fn(&npu->bar_work);
	CHECK(fw.cmds == n + 1 + 32);
	en7523_npu_rx_bar(npu, 0, 1, 0, 1);
	en7523_npu_stop(npu);
	CHECK(!npu->bar_work.pending);
	en7523_npu_rx_bar(npu, 0, 1, 0, 1);
	CHECK(!npu->bar_work.pending);
}
static void t_stop(void)
{
	up(); head[0] = 0; deliver(0, 3500, 8000, 1, false, 0); irq();
	en7523_npu_stop(npu);
	CHECK(!*R(REG_BOOT_CONFIG) && !*R(REG_RX_INT_EN(0)) && !*R(REG_RX_INT_EN(1)));
	CHECK(!live_skbs && live_pages == 1024 && the_pdev.dev.refs == 0);
	CHECK(en7523_npu_sta_flush(npu, 0, 1) == -EIO);
	en7523_npu_stop(npu);
	CHECK(the_pdev.dev.refs == 0);
	CHECK(PTR_ERR(en7523_npu_start(&wifi, EN7523_NPU_PORT1_PORT0, &ops, NULL)) == -EBUSY);
}

/* what "status" says about a key, or -1 */
static long long st(const char *key)
{
	struct seq_file m = { .private = npu };
	char *p, k[40];

	/* reading must not write a register: the stand-in would act on it */
	u32 *before = malloc(N_REG);
	memcpy(before, mmio_base, N_REG);
	npu_status_show(&m, NULL);
	CHECK(!memcmp(before, mmio_base, N_REG)); free(before);
	snprintf(k, sizeof(k), "%s ", key);
	for (p = m.buf; p && *p; p = strchr(p, '\n') ? strchr(p, '\n') + 1 : NULL)
		if (!strncmp(p, k, strlen(k))) return strtoll(p + strlen(k), NULL, 0);
	return -1;
}
/* the counters against what the stand-in really delivered */
static void t_counters(void)
{
	struct seq_file m = {}; long long bytes = 0; char pat[16];

	up(); head[0] = head[1] = 0;
	CHECK(dbg_mode == 0400 && st("mbox_ok") == 12 && !st("mbox_refused") && !st("mbox_timeout"));
	CHECK(st("running") == 1 && st("enabled") == 1 && !st("dead") && st("ready_marker") == NPU_BOOT_READY);
	CHECK(!st("band0_rx_packets") && !st("band1_rx_drops"));
	*R(0xc28) = 1; *R(REG_CORE_PC(2)) = 0x840026f0;
	CHECK(st("fw_0xc28") == 1 && st("core2_pc") == 0x840026f0);
	CHECK(st("band0_wifi_dma_idx") == 7 && st("band1_wifi_dma_idx") == 9 && st("band1_wifi_count") == 1536);
	for (int i = 0; i < 1000; i++) { deliver(1, 60 + i, 60 + i, 1, true, 0); bytes += 60 + i; if (i % 9 == 0) irq(); }
	deliver(1, 3500, 8000, 1, false, 0); deliver(1, 3500, 8000, 2, false, 3500); deliver(1, 1000, 8000, 3, true, 7000); irq();
	CHECK(st("band1_rx_packets") == 1001 && st("band1_rx_bytes") == bytes + 8000);
	CHECK(st("band1_rx_fragments") == 3 && !st("band1_rx_drops") && !st("band0_rx_packets"));
	CHECK(got[1] == 1001 && st("band1_cpu_idx") == head[1] % 512);
	/* every kind of loss counts one packet */
	deliver(0, 0, 0, 1, true, 0); irq(); CHECK(st("band0_rx_drops") == 1);
	deliver(0, 200, 100, 1, true, 0); irq(); CHECK(st("band0_rx_drops") == 2);
	deliver(0, 3500, 8000, 1, false, 0); deliver(0, 1000, 8000, 3, true, 0); irq(); CHECK(st("band0_rx_drops") == 3);
	fail_pages = 0; deliver(0, 78, 78, 1, true, 0); irq(); CHECK(st("band0_rx_drops") == 4);
	CHECK(!st("band0_rx_packets") && !st("band0_rx_bytes") && !got[0]);
	/* mailbox: refused, then silent */
	fw.refuse_from = fw.cmds + 1; en7523_npu_sta_flush(npu, 0, 1); CHECK(st("mbox_refused") == 1 && !st("dead"));
	fw.refuse_from = 0; fw.silent_from = fw.cmds + 1; en7523_npu_sta_flush(npu, 0, 1);
	CHECK(st("mbox_timeout") == 1 && st("dead") == 1 && st("mbox_ok") == 12);
	/* no address of a ring, buffer or region in it */
	m.private = npu; npu_status_show(&m, NULL);
	for (int b = 0; b < 2; b++) { snprintf(pat, sizeof(pat), "%x", npu->ring[b].dma); CHECK(!strstr(m.buf, pat)); }
	CHECK(!strstr(m.buf, "84000000") && !strstr(m.buf, "85000000"));
}

int main(int argc, char **argv)
{
	static const struct { const char *n; void (*f)(void); } t[] = {
		{ "start: commands and arguments as decoded", t_start }, { "receive: one buffer, several, ring wrap", t_rx },
		{ "receive: bad lengths, missing parts, no memory", t_rx_bad }, { "receive: 200000 random descriptors", t_rx_fuzz },
		{ "not touched before it is used, TX ring 6 checked", t_untouched },
		{ "no firmware installed", t_no_firmware }, { "firmware does not come up", t_boot_timeout },
		{ "values for the firmware", t_params }, { "no message while the firmware prints", t_print_lock },
		{ "no ready marker, as with the vendor's firmware", t_no_marker },
		{ "silence or refusal at every command", t_mailbox_errors }, { "BAR frames", t_bar }, { "stop, no second start", t_stop },
		{ "counters and debugfs status", t_counters } };
	int bad = 0;

	verbose = argc > 1; setbuf(stdout, NULL);
	for (unsigned i = 0; i < sizeof(t) / sizeof(t[0]); i++) {
		fails = not_synced = idx_differ = 0; fuzz = false; cur = t[i].n; t[i].f();
		CHECK(!not_synced); CHECK(!idx_differ);
		printf("%s %s\n", fails ? "FAIL" : "ok  ", t[i].n); bad += fails;
	}
	return !!bad;
}
