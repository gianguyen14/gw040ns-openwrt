// SPDX-License-Identifier: GPL-2.0-or-later
/* The EN7523 PPE gate of the real driver (driver.inc) against a register model
 * whose engine may write an entry back at any time after a packet used it. */
#include "shim.h"
static struct airoha_flow_table_entry *airoha_ppe_find_pending_flow_by_skb(struct airoha_ppe *p, struct sk_buff *s);
#define airoha_ppe_foe_flow_stats_update(a...) do { } while (0)
#define airoha_ppe_foe_get_entry_hash(p, h) 0
#define airoha_ppe_get_timestamp(p) (jiffies / HZ & 0x7fff)
#define airoha_ppe_foe_set_bridge_addrs(b, h) do { } while (0)
#define airoha_ppe_foe_commit_subflow_entry(a...) do { } while (0)
#define airoha_ppe_foe_remove_l2_flow(p, e) do { } while (0)
#define eth_hdr(s) NULL
/* the flow table is looked up by cookie, the L2 table (always empty here) by address */
#define rhashtable_lookup_fast(t, c, p) \
	__builtin_choose_expr(__builtin_types_compatible_p(typeof(*(c)), unsigned long), \
			      lookup(*(const unsigned long *)(c)), (void *)NULL)
#define rhashtable_destroy(t) do { } while (0)
#define rhashtable_remove_fast(t, n, p) do { } while (0)
#define rhashtable_walk_enter(t, i) do { } while (0)
#define rhashtable_walk_start(i) do { (i)->next = walk_first(); } while (0)
#define rhashtable_walk_next(i) walk_next(i)
#define rhashtable_walk_stop(i) do { } while (0)
#define rhashtable_walk_exit(i) do { } while (0)
static void *lookup(unsigned long cookie);
static struct hlist_node *walk_first(void);
static void *walk_next(struct rhashtable_iter *i);
#include "driver.inc"
#ifdef EN7523_PPE_INV_SLOTS
#define airoha_ppe_en7523_quiesce(p) airoha_ppe_en7523_quiesce_for((p), EN7523_Q_OTHER)
#endif

#if defined(NO_airoha_ppe_en7523_set_ingress) && !defined(NO_airoha_ppe_en7523_setup)
/* the driver of v1.3.0-ppe-test2: airoha_eth.c wrote the register itself */
static void airoha_ppe_en7523_set_ingress(struct airoha_eth *eth, int gdm, u32 port)
{
	if (port == FE_PSE_PORT_PPE1 && eth->ppe->en7523_gdm_redirected)
		port = eth->ppe->en7523_gdm_target[gdm - 1] = airoha_ppe_en7523_cpu_port(eth->ppe, gdm - 1);
	airoha_fe_rmw(eth, REG_GDM_FWD_CFG(gdm), EN7523_GDM_FQ_MASK, EN7523_GDM_FQ_ALL(port));
}
static u32 airoha_ppe_en7523_ingress_hold(struct airoha_eth *eth, int gdm, u32 val)
{
	u32 old = airoha_fe_rr(eth, REG_GDM_FWD_CFG(gdm));

	airoha_fe_wr(eth, REG_GDM_FWD_CFG(gdm), val | 0xffff);
	return old;
}
static void airoha_ppe_en7523_ingress_release(struct airoha_eth *eth, int gdm, u32 old)
{
	airoha_fe_wr(eth, REG_GDM_FWD_CFG(gdm), old);
}
#define EN7523_FAULT_INGRESS -1
#endif

#ifdef NO_airoha_ppe_en7523_audit_work
#define OLD_DRIVER
#endif
#define N_SRAM 512
#define SLOT 1000	/* a DRAM slot */
#define W (64 / 4)

/* ---- hardware ---- */
static u32 reg[0x3000 / 4], sram[N_SRAM][W], port[W];
static bool sram_timeout, busy_stuck, sram_silent, learn_always;
static u64 busy_until_us;
static int en_while_busy, tb_while_busy;
static bool hw_busy(void) { return busy_stuck || (busy_until_us && now_us < busy_until_us); }
/* When the SRAM port does not acknowledge. All of them give the state seen on
 * hardware with v1.3.0-rc3; which one is true is not known. */
enum { PORT_ALWAYS, PORT_NEEDS_EN, PORT_READ_NEEDS_EN, PORT_NEEDS_TABLE, PORT_NEEDS_BOTH, PORT_MODES };
static int port_mode = PORT_NEEDS_BOTH;
static int port_refused;
/* As read on the modem: the engine runs from the boot on, on a table that is not the
 * driver's, and the ingress of both GDMs is on the PPE. A packet that is sent to a
 * stopped PPE counts as lost: the moments in which that can happen are counted. */
#define BOOT_TB 0x01234000
#define ON_PPE 0x4444
static bool boot_engine;
static int black_hole;
static u64 black_hole_since, black_hole_us;	/* the longest time in one go */
static u32 gdm(int i) { return reg[REG_GDM_FWD_CFG(1 + i) / 4] & 0xffff; }
/* unicast, broadcast, multicast and the rest have a port each */
static bool on_ppe(int i)
{
	u32 v = gdm(i);

	return (v & 0xf) == 4 || (v >> 4 & 0xf) == 4 || (v >> 8 & 0xf) == 4 || v >> 12 == 4;
}
static u32 stuck_reg;		/* a register that does not take writes */
static bool en_stuck;		/* EN cannot be set */
static bool port_dead(u32 v)
{
	bool en = reg[REG_PPE_GLO_CFG(0) / 4] & PPE_GLO_CFG_EN_MASK;
	bool table = reg[REG_PPE_TB_CFG(0) / 4] & EN7523_PPE_SRAM_TABLE_EN_MASK;

	switch (port_mode) {
	case PORT_NEEDS_EN: return !en;
	case PORT_READ_NEEDS_EN: return !en && !(v & PPE_SRAM_CTRL_WR_MASK);
	case PORT_NEEDS_TABLE: return !table;
	case PORT_NEEDS_BOTH: return !en || !table;
	}
	return false;
}
struct wb { u64 due; u32 dma; int slot; u32 w[W]; struct wb *next; } *wbs;
static int landed;
static struct airoha_ppe *ppe;
static void (*sleep_hook)(void);
static int advance_skip;	/* sleeps before sleep_hook is called */

#ifndef EN7523_FOE_ALL
#define EN7523_FOE_ALL EN7523_FOE_TABLES
#endif
static u32 *foe_ptr(u32 dma, int slot)
{
	for (int i = 0; i < EN7523_FOE_ALL; i++)
		if (en7523_foe_buf.cpu[i] && en7523_foe_buf.dma[i] == dma)
			return (u32 *)((char *)en7523_foe_buf.cpu[i] + slot * 64);
	return NULL;
}

static void advance(u64 us)
{
	u64 end = now_us + us;

	for (;;) {
		struct wb **p, **first = NULL, *w;

		for (p = &wbs; *p; p = &(*p)->next)
			if ((*p)->due <= end && (!first || (*p)->due < (*first)->due))
				first = p;
		if (!first)
			break;
		w = *first; *first = w->next;
		now_us = max(now_us, w->due);
		if (w->slot < N_SRAM)
			memcpy(sram[w->slot], w->w, 64);
		else if (foe_ptr(w->dma, w->slot))
			memcpy(foe_ptr(w->dma, w->slot), w->w, 64);
		landed++;
		free(w);
	}
	now_us = end;
	if (learn_always && reg[REG_PPE_GLO_CFG(0) / 4] & PPE_GLO_CFG_EN_MASK) {
		u32 *e = foe_ptr(reg[REG_PPE_TB_BASE(0) / 4] - N_SRAM * 64, 5000);

		if (e && !e[0])
			e[0] = FIELD_PREP(AIROHA_FOE_IB1_BIND_STATE, AIROHA_FOE_STATE_UNBIND);
		if (!sram[9][0])
			sram[9][0] = FIELD_PREP(AIROHA_FOE_IB1_BIND_STATE, AIROHA_FOE_STATE_UNBIND);
	}
	if (ppe && ppe->en7523_gate_lock.held)
		return;		/* the other side waits for the lock */
	if (sleep_hook && advance_skip) {
		advance_skip--;
	} else if (sleep_hook) {
		void (*h)(void) = sleep_hook;
		sleep_hook = NULL; h();
	}
}

static u32 airoha_fe_rr(struct airoha_eth *eth, u32 off)
{
	u32 v = reg[off / 4];

	if (off == REG_PPE_GLO_CFG(0))
		v = (v & ~PPE_GLO_CFG_BUSY_MASK) | (hw_busy() ? PPE_GLO_CFG_BUSY_MASK : 0);
	if (off >= REG_PPE_RAM_ENTRY(0, 0) && off < REG_PPE_RAM_ENTRY(0, W))
		v = port[(off - REG_PPE_RAM_ENTRY(0, 0)) / 4];
	return v;
}

static void airoha_fe_wr(struct airoha_eth *eth, u32 off, u32 v)
{
	if (off >= REG_PPE_RAM_ENTRY(0, 0) && off < REG_PPE_RAM_ENTRY(0, W)) {
		port[(off - REG_PPE_RAM_ENTRY(0, 0)) / 4] = v;
		return;
	}
	if (off == REG_PPE_RAM_CTRL(0))
		advance(1);
	if (off == REG_PPE_RAM_CTRL(0) && port_dead(v))
		port_refused++;
	else if (off == REG_PPE_RAM_CTRL(0) && !sram_timeout) {
		u32 i = FIELD_GET(PPE_SRAM_CTRL_ENTRY_MASK, v);

		if (sram_silent)
			;
		else if (v & PPE_SRAM_CTRL_WR_MASK)
			memcpy(sram[i], port, 64);
		else
			memcpy(port, sram[i], 64);
		v |= PPE_SRAM_CTRL_ACK_MASK;
	}
	if (off == REG_PPE_GLO_CFG(0) && en_stuck)
		v &= ~PPE_GLO_CFG_EN_MASK;
	if (off == REG_PPE_GLO_CFG(0) && (v & PPE_GLO_CFG_EN_MASK) && hw_busy())
		en_while_busy++;
	if (off == REG_PPE_TB_BASE(0) && hw_busy())
		tb_while_busy++;
	if (!stuck_reg || off != stuck_reg)
		reg[off / 4] = v;
	if (off == REG_PPE_GLO_CFG(0) && !(v & PPE_GLO_CFG_EN_MASK) &&
	    !npu_force_cpu && !ppe->en7523_quiesced)
		black_hole++;
	if (boot_engine && !(reg[REG_PPE_GLO_CFG(0) / 4] & PPE_GLO_CFG_EN_MASK) &&
	    (on_ppe(0) || on_ppe(1))) {
		if (!black_hole++ || !black_hole_since)
			black_hole_since = now_us;
		black_hole_us = max(black_hole_us, now_us - black_hole_since);
	} else {
		black_hole_since = 0;
	}
}

/* ---- the driver around the gate ---- */
static struct device dev;
static const struct airoha_eth_soc_data soc = { en7523, 1, N_SRAM, 16384, 4 };
/* as airoha_alloc_gdm_port() does it: GDM n is ports[n - 1] */
static struct airoha_gdm_dev lan_dev, pon_dev = { AIROHA_PRIV_F_XPON_MANAGED };
static struct airoha_gdm_port gdm1 = { { &lan_dev } }, gdm2 = { { &pon_dev } };
static struct airoha_eth eth = { .dev = &dev, .soc = &soc, .ports = { &gdm1, &gdm2 }, .state = 1 << DEV_STATE_REGISTERED };
static struct airoha_flow_table_entry *offer;	/* flow the next packet belongs to */
static int nflows;
#ifdef OLD_DRIVER
static struct airoha_flow_table_entry *all[4096]; static int nall;
#endif
#define TABLE_BYTES ((N_SRAM + 16384) * 64)
#define stat(x) ((long)ppe->en7523_stats.x.v)

static struct airoha_flow_table_entry *airoha_ppe_find_pending_flow_by_skb(struct airoha_ppe *p, struct sk_buff *s)
{
	struct airoha_flow_table_entry *e;

	hlist_for_each_entry(e, &p->pending_flows, list)
		if (e == offer)
			return e;
	return NULL;
}
static void *lookup(unsigned long cookie) { return (void *)cookie; }
static struct hlist_node *walk_first(void)
{
#ifndef OLD_DRIVER
	return ppe->flows.first;
#else
	return NULL;
#endif
}
static void *walk_next(struct rhashtable_iter *i)
{
#ifndef OLD_DRIVER
	struct airoha_flow_table_entry *e = hlist_entry_safe(i->next, struct airoha_flow_table_entry, all);

	if (e)
		i->next = e->all.next;
	return e;
#else
	return NULL;
#endif
}

static u32 tb(void) { return airoha_fe_rr(&eth, REG_PPE_TB_BASE(0)); }
/* runs on a table of the driver, not just as it was found */
static bool engine(void) { return airoha_fe_rr(&eth, REG_PPE_GLO_CFG(0)) & PPE_GLO_CFG_EN_MASK && tb() != BOOT_TB; }
static void works(void)
{
	if (ppe->en7523_flush_work.pending) {
		ppe->en7523_flush_work.pending = false;
		airoha_ppe_en7523_flush_work(&ppe->en7523_flush_work);
	}
#ifndef OLD_DRIVER
	if (ppe->en7523_audit_work.work.pending && ppe->en7523_audit_work.due <= now_us) {
		ppe->en7523_audit_work.work.pending = false;
		airoha_ppe_en7523_audit_work(&ppe->en7523_audit_work.work);
	}
#endif
#ifdef EN7523_PPE_INV_SLOTS
	if (ppe->en7523_inv_work.work.pending && ppe->en7523_inv_work.due <= now_us) {
		ppe->en7523_inv_work.work.pending = false;
		airoha_ppe_en7523_inv_work(&ppe->en7523_inv_work.work);
	}
#endif
}
static void pass(u64 ms)	/* time passes and the work queue runs */
{
	works();
	for (; ms; ms--) {
		advance(1000);
		works();
	}
}

/* values that are not the driver's, to see that it puts them back */
#define TB_CFG_RESET 0x00400001
#define GLO_RESET (0x400 | boot_engine)
static void setup_raw(void)
{
	while (wbs) { struct wb *w = wbs; wbs = w->next; free(w); }
	for (int i = 0; i < EN7523_FOE_ALL; i++)
		free(en7523_foe_buf.cpu[i]);
	memset(&en7523_foe_buf, 0, sizeof(en7523_foe_buf));
	memset(reg, 0, sizeof(reg)); memset(sram, 0, sizeof(sram));
	sram_timeout = busy_stuck = sram_silent = learn_always = false; port_refused = 0; sleep_hook = NULL; dma_live = 0; max_sleep_ms = 0;
	busy_until_us = 0; en_while_busy = 0; tb_while_busy = 0;
	if (ppe) { free(ppe->foe_flow); free(ppe); }
	ppe = calloc(1, sizeof(*ppe));
	ppe->eth = &eth; eth.ppe = ppe; en7523_ppe = ppe;
	ppe->foe_flow = calloc(N_SRAM + 16384, sizeof(*ppe->foe_flow));
	ppe->foe = airoha_ppe_en7523_foe_alloc(&dev, TABLE_BYTES, &ppe->foe_dma);
	en7523_hw_offload = true; en7523_age_off = 0;
#ifndef OLD_DRIVER
	en7523_sram = 0;
#endif
#ifdef EN7523_PPE_INV_SLOTS
	en7523_destroy_wipe = 0;
#endif
	reg[REG_PPE_TB_CFG(0) / 4] = TB_CFG_RESET;
	reg[REG_PPE_GLO_CFG(0) / 4] = GLO_RESET;
	reg[REG_PPE_TB_BASE(0) / 4] = boot_engine ? BOOT_TB : 0;
	reg[REG_GDM_FWD_CFG(1) / 4] = 0x07f00000 | ON_PPE;
	reg[REG_GDM_FWD_CFG(2) / 4] = 0x17f10000 | ON_PPE;
	airoha_fe_rmw(&eth, REG_PPE_DFT_CPORT(0, FE_PSE_PORT_GDM1), DFT_CPORT_MASK(FE_PSE_PORT_GDM1), FE_PSE_PORT_CDM1 << __ffs(DFT_CPORT_MASK(FE_PSE_PORT_GDM1)));
	airoha_fe_rmw(&eth, REG_PPE_DFT_CPORT(0, FE_PSE_PORT_GDM2), DFT_CPORT_MASK(FE_PSE_PORT_GDM2), FE_PSE_PORT_CDM2 << __ffs(DFT_CPORT_MASK(FE_PSE_PORT_GDM2)));
	black_hole = 0; black_hole_us = black_hole_since = 0; stuck_reg = 0; en_stuck = false;
	nflows = 0;
}
/* the first start, as the driver under test does it */
static int start(void)
{
	int err;

#ifdef NO_airoha_ppe_en7523_setup
	mutex_lock(&flow_offload_mutex);
	assert(!airoha_ppe_en7523_alloc_tables(ppe));
	airoha_ppe_hw_init(ppe);
	ppe->en7523_ready = true;
	mutex_lock(&ppe->en7523_flush_mutex);
	err = airoha_ppe_en7523_flush(ppe);
	mutex_unlock(&ppe->en7523_flush_mutex);
	mutex_unlock(&flow_offload_mutex);
#else
	err = airoha_ppe_en7523_engine_resume();
#endif
	return err;
}
static void setup(void)
{
	npu_force_cpu = true;
	npu_force_cpu_fail = false;
#if defined(NEW_DRIVER) && !defined(NO_airoha_ppe_en7523_set_ingress)
	en7523_wifi_up = 0;
#endif
	setup_raw();
	assert(!start());
	assert(engine());
}

static void engine_must_be_off(void) { assert(!engine()); }

static int seq;
static struct airoha_flow_table_entry *flow(void)
{
	struct airoha_flow_table_entry *e = calloc(1, sizeof(*e));

	e->type = FLOW_TYPE_L4; e->hash = 0xffff;
	e->data.ib1 = FIELD_PREP(AIROHA_FOE_IB1_BIND_STATE, AIROHA_FOE_STATE_BIND) |
		      FIELD_PREP(AIROHA_FOE_IB1_BIND_PACKET_TYPE, PPE_PKT_TYPE_IPV4_HNAPT);
	e->data.ipv4.orig_tuple.src_ip = ++seq;
	e->data.ipv4.new_tuple.src_ip = 0x0a000000 + seq;
	e->data.ipv4.ib2 = FIELD_PREP(AIROHA_FOE_IB2_PSE_PORT, FE_PSE_PORT_GDM1) | AIROHA_FOE_IB2_PSE_QOS;
	hlist_add_head(&e->list, &ppe->pending_flows);
#ifndef OLD_DRIVER
	hlist_add_head(&e->all, &ppe->flows);
#endif
	return e;
}
static bool bind(struct airoha_flow_table_entry *e, int slot)
{
	struct sk_buff skb;

	offer = e;
	airoha_ppe_foe_insert_entry(ppe, &skb, slot, false);
	return e->hash == slot;
}
static void destroy(struct airoha_flow_table_entry *e)
{
	struct flow_cls_offload f = { .cookie = (unsigned long)e };

	mutex_lock(&flow_offload_mutex);
	assert(!airoha_ppe_flow_offload_destroy(&eth, &f));
	mutex_unlock(&flow_offload_mutex);
}
static u32 *hw(int slot)
{
	return slot < N_SRAM ? sram[slot] : foe_ptr(tb() - N_SRAM * 64, slot);
}
static int hw_state(int slot) { return FIELD_GET(AIROHA_FOE_IB1_BIND_STATE, hw(slot)[0]); }
static void set_state(int slot, int st)
{
	hw(slot)[0] = (hw(slot)[0] & ~AIROHA_FOE_IB1_BIND_STATE) | FIELD_PREP(AIROHA_FOE_IB1_BIND_STATE, st);
}
/* A packet: source address of the flow that forwarded it, or 0 for the CPU. The
 * engine writes the entry back delay_ms later, where it was. */
static u32 packet(int slot, long delay_ms)
{
	struct airoha_foe_entry *h;

	if (!engine() || (slot < N_SRAM && !(reg[REG_PPE_TB_CFG(0) / 4] & EN7523_PPE_SRAM_TABLE_EN_MASK)))
		return 0;
	h = (void *)hw(slot);
	if (hw_state(slot) != AIROHA_FOE_STATE_BIND)
		return 0;
	if (delay_ms >= 0) {
		struct wb *w = calloc(1, sizeof(*w));

		w->due = now_us + delay_ms * 1000ULL; w->dma = tb() - N_SRAM * 64; w->slot = slot;
		memcpy(w->w, h, 64); w->next = wbs; wbs = w;
	}
	return h->ipv4.orig_tuple.src_ip;
}
static void wipe(void) { airoha_ppe_en7523_quiesce(ppe); pass(0); }

/* ---- cases ---- */
static int fails;
static const char *cur;
#define CHECK(c) do { if (!(c)) { printf("  %s: not true: %s (line %d)\n", cur, #c, __LINE__); fails++; } } while (0)

static void t_normal(void)
{
	struct airoha_flow_table_entry *e = flow();

	CHECK(bind(e, SLOT));
	CHECK(packet(SLOT, 0) == e->data.ipv4.orig_tuple.src_ip);
	pass(5000);
	CHECK(engine() && !ppe->en7523_fault && hw_state(SLOT) == AIROHA_FOE_STATE_BIND);
	wipe();
	CHECK(engine() && packet(SLOT, -1) == 0);
	CHECK(bind(e, SLOT + 1));	/* and it comes back */
	pass(1500);
	CHECK(!ppe->en7523_fault);
}
#ifndef NO_airoha_ppe_en7523_setup
#define NEW_DRIVER
#endif
struct seen { bool engine, quiesced, fault, sw; u32 stale, bound, gpon, unread; };
static struct seen look(void)
{
	struct seen s = { engine(), ppe->en7523_quiesced, ppe->en7523_fault };

	s.stale = ppe->en7523_last_stale;
#ifdef NEW_DRIVER
	airoha_ppe_en7523_scan(ppe, &s.bound, &s.gpon, &s.unread);
	s.sw = airoha_ppe_en7523_sw_path(ppe);
#else
	airoha_ppe_en7523_scan(ppe, &s.bound, &s.gpon);
#endif
	return s;
}
/* The run on hardware: ready 1, engine 0, quiesced 1, fault 1, bound 512,
 * bound_gpon_upstream 0, last_stale 512, flushed 0. With each of the ways in which
 * the port may refuse, the engine has to start, stop and start again. */
static void t_silicon(void)
{
	static const char *const name[] = { "always works", "needs EN", "reads need EN", "needs the table", "needs both" };

	for (port_mode = 0; port_mode < PORT_MODES; port_mode++) {
		struct airoha_flow_table_entry *e;
		struct seen s;
		int err, off;

		setup_raw();
		err = start();
		if (!err)
			wipe();		/* e.g. the first closed connection */
		s = look();
		printf("    port %-16s start %3d, then engine %d quiesced %d fault %d last_stale %u bound %u gpon %u flushed %ld verify_fail %ld wipe_retry %ld flush_runs %ld",
		       name[port_mode], err, s.engine, s.quiesced, s.fault, s.stale, s.bound, s.gpon, stat(flushed_entries),
		       stat(flush_verify_fail), stat(wipe_retry), stat(flush_runs));
		CHECK(!err && s.engine && !s.quiesced && !s.fault && !s.stale && !s.bound);
		if (engine()) {
			e = flow();
			CHECK(bind(e, SLOT) && packet(SLOT, 0));
			pass(1100);
			CHECK(look().bound == 1 && !ppe->en7523_fault);
		}
		en7523_hw_offload = false;
		off = airoha_ppe_en7523_sync_flush();
		printf(", off %d\n", off);
		CHECK(!off && !engine() && !look().bound && !ppe->en7523_fault);
		CHECK(!packet(SLOT, -1));
		CHECK(port_refused == 0);
	}
	port_mode = PORT_NEEDS_BOTH;
}
#ifdef NEW_DRIVER
static void switch_on(void) { en7523_hw_offload = true; }
/* A port that is dead for good: the write fails, the switch says off, the
 * registers are the old ones, and switching off reports that the wipe is
 * still not verified. */
static void t_port_dead(void)
{
	struct seen s;

	setup_raw(); sram_timeout = true;
	CHECK(start() == -EIO);
	s = look();
	CHECK(!s.engine && s.fault && !s.stale && !s.bound && s.sw && !en7523_hw_offload);
	CHECK(ppe->en7523_fault_reason == EN7523_FAULT_SRAM_PORT && ppe->en7523_last_unread == N_SRAM);
	CHECK(reg[REG_PPE_TB_CFG(0) / 4] == TB_CFG_RESET && (boot_engine ? !(reg[REG_PPE_GLO_CFG(0) / 4] & 1) && !gdm(0) && gdm(1) == 0x5555 : reg[REG_PPE_GLO_CFG(0) / 4] == 0x400));
	CHECK(airoha_ppe_en7523_sync_flush() == -EIO && look().sw);
	sram_timeout = false;			/* locked all the same */
	switch_on(); CHECK(airoha_ppe_en7523_engine_resume() == -EIO && !engine());
	CHECK(!airoha_ppe_en7523_sync_flush() && ppe->en7523_fault);
	CHECK(ppe->en7523_fault_reason == EN7523_FAULT_SRAM_PORT);
}
/* fails while running: the flow must not go on in hardware */
static void t_port_dies(void)
{
	struct airoha_flow_table_entry *e = flow();

#ifdef EN7523_PPE_INV_SLOTS
	en7523_destroy_wipe = 1;
#endif
	bind(e, SLOT); sram_timeout = true;
	destroy(e); CHECK(!engine()); pass(50);
	CHECK(!engine() && ppe->en7523_fault && !en7523_hw_offload && look().sw);
	CHECK(!bind(flow(), SLOT + 1) && !packet(SLOT, -1));
	CHECK(airoha_ppe_en7523_sync_flush() == -EIO && look().sw);
}
static void t_silent(void)
{
	setup_raw(); sram_silent = true;
	CHECK(start() == -EIO && ppe->en7523_fault_reason == EN7523_FAULT_SRAM_SELFTEST);
	CHECK(!engine() && look().sw);
}
/* real leftovers in the SRAM are found, counted and wiped */
static void t_sram_leftover(void)
{
	setup_raw();
	for (int i = 0; i < 5; i++)
		sram[i * 100][0] = FIELD_PREP(AIROHA_FOE_IB1_BIND_STATE, AIROHA_FOE_STATE_BIND);
	CHECK(!start() && engine() && stat(flushed_entries) == 5);
	for (int i = 0; i < N_SRAM; i++)
		CHECK(!sram[i][0]);
}
static void t_busy_off(void)
{
	bind(flow(), SLOT); busy_stuck = true;
	en7523_hw_offload = false;
	CHECK(airoha_ppe_en7523_sync_flush() == -EIO);	/* not proven off */
	CHECK(!look().sw && ppe->en7523_fault_reason == EN7523_FAULT_BUSY);
	busy_stuck = false;
	CHECK(!airoha_ppe_en7523_sync_flush() && look().sw && ppe->en7523_fault);
}
static void t_registers(void)
{
	u32 before[ARRAY_SIZE(reg)], glo;
	int i;

	setup_raw(); memcpy(before, reg, sizeof(reg));
	CHECK(!start());
	glo = reg[REG_PPE_GLO_CFG(0) / 4];
	CHECK((glo & 0x3ffff) == 0x38743);	/* the vendor's value */
	for (i = 0; i < 3; i++) {
		en7523_hw_offload = false;
		CHECK(!airoha_ppe_en7523_sync_flush());
		for (unsigned r = 0xe00; r < 0xf00; r += 4)
			if (r != REG_PPE_TB_BASE(0) && reg[r / 4] != before[r / 4]) {
				printf("  0x%x: %08x, was %08x\n", r, reg[r / 4], before[r / 4]); fails++;
			}
		switch_on(); CHECK(!airoha_ppe_en7523_engine_resume() && engine());
		CHECK(reg[REG_PPE_GLO_CFG(0) / 4] == glo);
	}
	reg[REG_PPE_BIND_LIMIT0(0) / 4] = 5;	/* a register that does not take the value */
	CHECK(!look().sw);
}
/* requests that come while the SRAM port is open */
static int in_window;
static void hook_quiesce(void) { in_window = ppe->en7523_port_open; airoha_ppe_en7523_quiesce(ppe); }
static void t_stop_in_window(void)
{
	int seen = 0;

	/* the port is used some 1500 times per wipe */
	for (int n = 0; n < 1700; n += n < 40 ? 1 : 83) {
		struct airoha_flow_table_entry *e;

		setup(); e = flow(); bind(e, SLOT);
		airoha_ppe_en7523_quiesce(ppe);
		in_window = 0; sleep_hook = hook_quiesce;
		advance_skip = n; pass(200);
		seen += in_window;
		sleep_hook = NULL; advance_skip = 0;
		CHECK(engine() && !ppe->en7523_fault && !packet(SLOT, -1));
	}
	CHECK(seen > 10);
}
static int calls;
static void hook_always(void) { calls++; airoha_ppe_en7523_quiesce(ppe); sleep_hook = hook_always; }
static void t_never_quiet(void)
{
	setup_raw(); calls = 0; sleep_hook = hook_always;
	CHECK(start() == -EAGAIN && calls);	/* not "enabled" */
	sleep_hook = NULL; pass(100);
	CHECK(!engine() && !en7523_hw_offload && !ppe->en7523_fault && look().sw);
	switch_on(); CHECK(!airoha_ppe_en7523_engine_resume() && engine());
}
/* An engine that learns even though a miss should not make it: learned entries
 * forward nothing, and are no reason to lock the PPE */
static void t_learns(void)
{
	setup_raw(); learn_always = true;
	CHECK(!start() && engine() && !ppe->en7523_fault && stat(port_learned) > 0);
	wipe(); CHECK(engine());
}
/* A write of the time the port was open that comes late, after 5 ms to 3 s: never into
 * the table in use, and found by the next wipe at the latest */
static u32 window_tb;
static void hook_window(void)
{
	struct wb *w;

	if (!ppe->en7523_port_open) { sleep_hook = hook_window; return; }
	window_tb = tb();
	w = calloc(1, sizeof(*w));
	w->due = now_us + calls * 1000ULL; w->slot = SLOT; w->w[0] = 2 << 28;
	w->dma = tb() - N_SRAM * 64; w->next = wbs; wbs = w;
}
static void t_window_write(void)
{
	static const int ms[] = { 5, 100, 500, 1500, 3000 };

	for (int i = 0; i < 5; i++) {
		setup(); calls = ms[i]; window_tb = 0; sleep_hook = hook_window;
		wipe();
		CHECK(window_tb && window_tb != tb());
		pass(ms[i] + 100);
		CHECK(!hw_state(SLOT) && !packet(SLOT, -1));
		CHECK(!wbs);
		wipe();
		/* the first one comes within the settle time, that is what it is for */
		CHECK(ms[i] < 20 ? engine() && stat(wipe_retry) : ppe->en7523_fault && !engine());
	}
}
/* off is off as it was found, engine and table included, however often */
static void t_as_found(void)
{
	u32 before[ARRAY_SIZE(reg)];

	setup_raw(); memcpy(before, reg, sizeof(reg));
	CHECK(look().sw);
	for (int i = 0; i < 3; i++) {
		switch_on(); CHECK(!start() && engine() && gdm(0) == ON_PPE && gdm(1) == ON_PPE);
		CHECK(!look().sw);
		bind(flow(), SLOT); packet(SLOT, i == 2 ? 3000 : 5);
		en7523_hw_offload = false; CHECK(!airoha_ppe_en7523_sync_flush() && look().sw);
		for (unsigned r = 0; r < sizeof(reg); r += 4)
			if (reg[r / 4] != before[r / 4] && (boot_engine || r != REG_PPE_TB_BASE(0)) && (r < REG_PPE_RAM_CTRL(0) || r > REG_PPE_RAM_ENTRY(0, W))) {
				printf("  0x%x: %08x, was %08x\n", r, reg[r / 4], before[r / 4]); fails++;
			}
		/* a link event finds nothing to stop; a write that comes late, no table in use */
		airoha_ppe_en7523_quiesce(ppe);
		CHECK(!ppe->en7523_flush_work.pending && look().sw);
		pass(4000); CHECK(!packet(SLOT, -1) && !engine());
	}
	CHECK(!black_hole);
}
/* a port that is closed and opened while the PPE is stopped, and after */
static void t_open_stopped(void)
{
	setup_raw(); reg[REG_GDM_FWD_CFG(2) / 4] = 0x17f1ffff;	/* closed */
	sram_timeout = true; CHECK(start() == -EIO);
	CHECK(!engine() && gdm(1) == 0xffff);
	airoha_ppe_en7523_set_ingress(&eth, 2, 4); airoha_ppe_en7523_set_ingress(&eth, 1, 4);
	if (boot_engine)
		CHECK(gdm(0) == 0 && gdm(1) == 0x5555 && look().sw);
	setup(); airoha_ppe_en7523_set_ingress(&eth, 2, 4);
	CHECK(gdm(1) == ON_PPE);
	CHECK(!black_hole);
}
/* Classes that do not all have the same port: only those on PPE1 are moved, a closed one
 * stays closed, and in the end every bit of the register is what it was. */
static void t_mixed(void)
{
	static const u32 fq[] = { 0x4555, 0x4000, 0x0444, 0x5444, 0x4540, 0x0040, 0x4fff, 0xfff4, 0x4747, 0xffff, 0x0000, 0x4444 };

	for (unsigned i = 0; i < ARRAY_SIZE(fq) * ARRAY_SIZE(fq); i++)
		for (int dead = 0; dead < 2; dead++) {
			u32 a = 0x07f00000 | fq[i / ARRAY_SIZE(fq)], b = 0x17f10000 | fq[i % ARRAY_SIZE(fq)];
			int k, before = fails;

			setup_raw();
			reg[REG_GDM_FWD_CFG(1) / 4] = a; reg[REG_GDM_FWD_CFG(2) / 4] = b;
			sram_timeout = dead;
			CHECK(start() == (dead ? -EIO : 0));
			if (!dead) {
				CHECK(engine() && reg[REG_GDM_FWD_CFG(1) / 4] == a && reg[REG_GDM_FWD_CFG(2) / 4] == b);
				airoha_ppe_en7523_quiesce(ppe);
				CHECK(!engine());
			}
			for (k = 0; k < 16 && (!dead || boot_engine); k += 4) {	/* stopped now */
				u32 x = a >> k & 0xf, y = b >> k & 0xf;

				CHECK((gdm(0) >> k & 0xf) == (x == 4 ? 0 : x) && (gdm(1) >> k & 0xf) == (y == 4 ? 5 : y));
			}
			CHECK(reg[REG_GDM_FWD_CFG(1) / 4] >> 16 == a >> 16 && reg[REG_GDM_FWD_CFG(2) / 4] >> 16 == b >> 16);
			CHECK(!dead || look().sw);
			pass(100);
			if (!dead) {
				en7523_hw_offload = false;
				CHECK(!airoha_ppe_en7523_sync_flush() && look().sw);
				CHECK(reg[REG_GDM_FWD_CFG(1) / 4] == a && reg[REG_GDM_FWD_CFG(2) / 4] == b);
			}
			CHECK(!black_hole);
			if (fails != before) {
				printf("  GDM1 %08x GDM2 %08x%s: now %08x %08x\n", a, b, dead ? ", port dead" : "",
				       reg[REG_GDM_FWD_CFG(1) / 4], reg[REG_GDM_FWD_CFG(2) / 4]);
				return;
			}
		}
}
/* airoha_eth_xpon_retire_all() closes GDM2 for up to 300 ms and opens it again. The PPE is
 * stopped or started meanwhile, or the port is closed for good. */
static void t_retire(void)
{
	u32 old, was;

	was = reg[REG_GDM_FWD_CFG(2) / 4];
	old = airoha_ppe_en7523_ingress_hold(&eth, 2, 0x03f00000);
	CHECK(reg[REG_GDM_FWD_CFG(2) / 4] == 0x03f0ffff);
	sram_timeout = true; airoha_ppe_en7523_quiesce(ppe); pass(100);
	CHECK(ppe->en7523_fault && gdm(1) == 0xffff);
	airoha_ppe_en7523_ingress_release(&eth, 2, old);
	CHECK(reg[REG_GDM_FWD_CFG(2) / 4] == (boot_engine ? 0x17f15555 : was) && !black_hole);

	setup();	/* closed while it is stopped, opened when it runs */
	airoha_ppe_en7523_quiesce(ppe);
	old = airoha_ppe_en7523_ingress_hold(&eth, 2, 0x03f00000);
	pass(100); CHECK(engine() && gdm(1) == 0xffff);
	airoha_ppe_en7523_ingress_release(&eth, 2, old);
	CHECK(reg[REG_GDM_FWD_CFG(2) / 4] == was);

	old = airoha_ppe_en7523_ingress_hold(&eth, 2, 0x03f00000);
	airoha_ppe_en7523_set_ingress(&eth, 2, FE_PSE_PORT_DROP);	/* ndo_stop */
	wipe();
	airoha_ppe_en7523_ingress_release(&eth, 2, old);
	CHECK(reg[REG_GDM_FWD_CFG(2) / 4] == 0x17f1ffff && !black_hole);
}
/* The ingress cannot be moved: an engine that was found running must go on */
static void t_ingress_stuck(void)
{
	for (int i = 1; i <= 2; i++) {
		u32 before[ARRAY_SIZE(reg)];

		setup_raw(); memcpy(before, reg, sizeof(reg));
		stuck_reg = REG_GDM_FWD_CFG(i);
		CHECK(start() == (boot_engine ? -EIO : 0));
		if (!boot_engine)
			continue;	/* a stopped engine is how it was found */
		CHECK(!memcmp(before, reg, sizeof(reg)) && look().sw && !en7523_hw_offload);
		CHECK(ppe->en7523_fault_reason == EN7523_FAULT_INGRESS && !black_hole);
		CHECK(!airoha_ppe_en7523_sync_flush());

		setup(); bind(flow(), SLOT);
		stuck_reg = REG_GDM_FWD_CFG(i);
		airoha_ppe_en7523_quiesce(ppe); pass(100);
		CHECK(ppe->en7523_fault_reason == EN7523_FAULT_INGRESS && !engine() && !packet(SLOT, -1));
		CHECK(reg[REG_PPE_GLO_CFG(0) / 4] == GLO_RESET && tb() == BOOT_TB && gdm(0) == ON_PPE && gdm(1) == ON_PPE);
		CHECK(!bind(flow(), SLOT + 1) && !black_hole_us && look().sw);
		black_hole = 0;		/* the registers are loaded with EN off, in one go */
	}
}
/* EN does not come back: the ingress must stay where it is */
static void t_en_stuck(void)
{
	bind(flow(), SLOT); airoha_ppe_en7523_quiesce(ppe); en_stuck = true; pass(100);
	CHECK(ppe->en7523_fault && !engine() && !en7523_hw_offload);
	if (boot_engine)
		CHECK(gdm(0) == 0 && gdm(1) == 0x5555 && look().sw && !black_hole);
}
/* "path": two registers for the time that was asked for, nothing else */
static u32 seen_reg[ARRAY_SIZE(reg)];
static void hook_path(void) { memcpy(seen_reg, reg, sizeof(reg)); airoha_ppe_en7523_quiesce(ppe); }
static void t_path(void)
{
	u32 before[ARRAY_SIZE(reg)];
	u64 t0;

	for (int again = 0; again < 2; again++) {
		if (again)	/* after HW NAT was used */
			setup();
		else
			setup_raw();
		en7523_hw_offload = false;
		if (again)
			CHECK(!airoha_ppe_en7523_sync_flush());
		memcpy(before, reg, sizeof(reg)); sleep_hook = hook_path; t0 = now_us; max_sleep_ms = 0;
		CHECK(!airoha_ppe_en7523_diag_path(ppe, 3));
		CHECK(max_sleep_ms == 3000 && now_us - t0 < 3010000);
		CHECK(!memcmp(before, reg, sizeof(reg)) && look().sw);
		for (unsigned r = 0; r < ARRAY_SIZE(reg); r++)
			if (seen_reg[r] != before[r]) {
				CHECK(r == REG_GDM_FWD_CFG(1) / 4 || r == REG_GDM_FWD_CFG(2) / 4);
				CHECK(seen_reg[r] >> 16 == before[r] >> 16);
			}
		CHECK((seen_reg[REG_GDM_FWD_CFG(1) / 4] & 0xffff) == 0 && (seen_reg[REG_GDM_FWD_CFG(2) / 4] & 0xffff) == 0x5555);
		CHECK(airoha_ppe_en7523_diag_path(ppe, 0) == -EINVAL && airoha_ppe_en7523_diag_path(ppe, 21) == -EINVAL);
		en7523_hw_offload = true; CHECK(airoha_ppe_en7523_diag_path(ppe, 3) == -EBUSY);
		en7523_hw_offload = false;
		for (int i = 1; i <= 2; i++) {
			stuck_reg = REG_GDM_FWD_CFG(i); t0 = now_us;
			CHECK(airoha_ppe_en7523_diag_path(ppe, 3) == -EIO && now_us - t0 < 10000);
			stuck_reg = 0;
			CHECK(!memcmp(before, reg, sizeof(reg)));
		}
	}
	CHECK(!black_hole);
}
static void t_not_registered(void)
{
	setup_raw(); eth.state = 0;
	CHECK(start() == -EAGAIN);
	en7523_hw_offload = true; en7523_ppe = NULL;
	CHECK(airoha_ppe_en7523_engine_resume() == -ENODEV);
	eth.state = 1 << DEV_STATE_REGISTERED;
}
#endif
/* C3: a write into a retired table: nothing moves any more */
static void t_error_path(void)
{
	u32 before, active;

	bind(flow(), SLOT); packet(SLOT, 500);
	wipe(); pass(600);
	before = tb(); active = en7523_foe_buf.active;
	wipe();
	CHECK(ppe->en7523_fault && !engine());
	CHECK(tb() == before && en7523_foe_buf.active == active);
	CHECK(airoha_ppe_en7523_sync_flush() != 0);
	CHECK(airoha_ppe_en7523_engine_resume() != 0 && !engine());
}
/* C4: a write lands during a wipe, in a table that an earlier wipe retired.
 * Every moment of the wipe is tried: before the switch and in the settle time. */
static void t_settle_scan(void)
{
	int ms, older;
	struct wb *w;

	for (ms = 0; ms < 60; ms++) {
		setup(); wipe();
		older = (en7523_foe_buf.active + EN7523_FOE_TABLES - 1) % EN7523_FOE_TABLES;
		w = calloc(1, sizeof(*w));
		w->due = now_us + 100 + ms * 1000; w->slot = SLOT; w->w[0] = 2 << 28;
		w->dma = en7523_foe_buf.dma[older]; wbs = w;
		wipe();
		if (wbs)	/* the wipe was over before it */
			break;
		CHECK(ppe->en7523_fault && !engine());
		if (!ppe->en7523_fault)
			return;
	}
	CHECK(ms > EN7523_PPE_SETTLE_MS && ms < 60);
}
/* C1: longer than the whole ring can cover */
static void t_reused_table(void)
{
	u32 first = tb();
	int i;

	bind(flow(), SLOT); packet(SLOT, 5000);
	for (i = 0; i < EN7523_FOE_TABLES || tb() != first; i++)
		wipe();
	for (i = 0; !landed && i < 8000; i++)
		advance(1000);
	CHECK(landed && packet(SLOT, -1));	/* the hazard is real */
	pass(1100);
	CHECK(packet(SLOT, -1) == 0 && !engine() && ppe->en7523_fault);
	CHECK(airoha_ppe_en7523_engine_resume() != 0 && !engine());
}
#ifndef OLD_DRIVER
/* C5 */
static void t_sram_unused(void)
{
	struct airoha_flow_table_entry *e = flow();

	CHECK(!(reg[REG_PPE_TB_CFG(0) / 4] & EN7523_PPE_SRAM_TABLE_EN_MASK));
	CHECK(!bind(e, 7) && hw_state(7) != AIROHA_FOE_STATE_BIND && stat(sram_slot_skipped) == 1);
	CHECK(bind(e, SLOT));
}
static void t_sram_late(void)
{
	en7523_sram = 1; wipe();
	CHECK(bind(flow(), 7)); packet(7, 50);
	wipe(); pass(60);
	CHECK(packet(7, -1));			/* no table ring for these */
	pass(1100);
	CHECK(packet(7, -1) == 0 && ppe->en7523_fault && stat(orphan_bind) == 1);
}
static void t_sram_commit_timeout(void)
{
	en7523_sram = 1; wipe();
	sram_timeout = true;
	/* reading the slot already fails: nothing is written */
	CHECK(!bind(flow(), 7) && engine());
	sram_timeout = false;
	{	/* fails between the read and the write */
		struct airoha_flow_table_entry *e = flow();

		spin_lock_bh(&ppe_lock); sram_timeout = true;
		CHECK(airoha_ppe_foe_commit_entry(ppe, &e->data, 7, false) != 0);
		spin_unlock_bh(&ppe_lock);
	}
	CHECK(!engine() && ppe->en7523_flush_work.pending);
}
static void t_same_tuple_other_egress(void)
{
	struct airoha_flow_table_entry *e = flow();
	struct airoha_foe_entry *h;

	bind(e, SLOT); pass(1100);
	CHECK(!ppe->en7523_fault);
	h = (void *)hw(SLOT);
	h->ipv4.new_tuple.src_ip ^= 1;		/* an older binding of the same flow */
	pass(1100);
	CHECK(ppe->en7523_fault);
}
#endif
/* C2: many wipes in a row */
static void t_many_wipes(void)
{
	u64 t = now_us, on = 0;
	int i;

	for (i = 0; i < 20; i++) {
		u64 s = now_us;

		wipe();
		on += now_us - s;
		CHECK(engine());
	}
	printf("    20 wipes back to back: %u ms each, engine off %u%% of the time, longest sleep %u ms\n",
	       (unsigned)((now_us - t) / 20000), (unsigned)(on * 100 / (now_us - t)), (unsigned)max_sleep_ms);
	CHECK(max_sleep_ms <= EN7523_PPE_RETIRE_MS + 20);
}
static void t_closed_connections(void)
{
	long before = stat(table_switches);

	for (int i = 0; i < 50; i++) {
		struct airoha_flow_table_entry *e = flow();

		CHECK(bind(e, SLOT + i)); packet(SLOT + i, 1);
		set_state(SLOT + i, i % 2 ? AIROHA_FOE_STATE_FIN : AIROHA_FOE_STATE_UNBIND);
		advance(0);
		while (wbs) { struct wb *w = wbs; wbs = w->next; free(w); }
		destroy(e); pass(10);
	}
	CHECK(engine() && stat(table_switches) == before);
	pass(1500);
	CHECK(!ppe->en7523_fault);
}
static void t_destroy_bound(void)
{
	struct airoha_flow_table_entry *e = flow();

#ifdef EN7523_PPE_INV_SLOTS
	en7523_destroy_wipe = 1;
#endif
	bind(e, SLOT);
	destroy(e);
	CHECK(!engine());			/* at once, before any wipe */
	pass(50);
	CHECK(engine() && packet(SLOT, -1) == 0);
}
/* nftables unbinds the block and never asks for the flows to be destroyed */
static void t_block_released(void)
{
	bind(flow(), SLOT); bind(flow(), SLOT + 1); flow();
#ifdef NO_airoha_ppe_flow_block_released
	CHECK(!"no way to drop the flows of a released block");
#else
	airoha_ppe_flow_block_released(&eth);
	CHECK(!engine() && hlist_empty(&ppe->flows) && hlist_empty(&ppe->pending_flows));
#ifdef EN7523_PPE_INV_SLOTS
	CHECK(stat(quiesce_block) == 1);
#endif
	pass(50);
	CHECK(engine() && !packet(SLOT, -1) && !packet(SLOT + 1, -1));
#endif
}
static void t_long_uptime(void)
{
	wipe(); wipe(); wipe(); wipe(); wipe();
	max_sleep_ms = 0;
	now_us += 300ULL * 86400 * 1000000;
	wipe();
	CHECK(max_sleep_ms <= 1100);
	if (max_sleep_ms > 1100)
		printf("    slept %u days\n", (unsigned)(max_sleep_ms / 86400000));
}
/* Switching off stops the engine at once and does not sleep under
 * flow_offload_mutex, which is also taken under RTNL. */
static void t_switch_off(void)
{
	bind(flow(), SLOT);
	wipe(); wipe();			/* the next table has not rested */
	max_sleep_ms = 0;
	bind(flow(), SLOT + 1);
	track_mutex = true; mutex_max_ms = 0;
	en7523_hw_offload = false;
	CHECK(!airoha_ppe_en7523_sync_flush());
	track_mutex = false;
#ifdef OLD_DRIVER
	printf("    under flow_offload_mutex: %u ms\n", (unsigned)mutex_max_ms);
#endif
	CHECK(!engine() && !packet(SLOT + 1, -1));
	CHECK(max_sleep_ms > 500);	/* it did have to wait */
	CHECK(mutex_max_ms < 100);
	printf("    longest sleep under flow_offload_mutex: %u ms\n", (unsigned)mutex_max_ms);
	pass(2000);
	CHECK(!engine() && !ppe->en7523_fault);
}
/* A flow towards GPON is bound with the GEM and T-CONT of the moment */
static void t_gpon(void)
{
	struct airoha_flow_table_entry *e = flow();

	e->data.ipv4.ib2 = FIELD_PREP(AIROHA_FOE_IB2_PSE_PORT, FE_PSE_PORT_GDM2) | AIROHA_FOE_IB2_PSE_QOS;
	gpon_service.gem_port_id = 0;
	CHECK(!bind(e, SLOT) && stat(gpon_revalidate_drop) == 1);
	gpon_service = (struct airoha_xpon_tx_info){ 257, 1, 3 };
	CHECK(bind(e, SLOT));
	CHECK(((struct airoha_foe_entry *)hw(SLOT))->ipv4.l2.common.etype == 257);
	CHECK(FIELD_GET(AIROHA_FOE_CHANNEL, ((struct airoha_foe_entry *)hw(SLOT))->ipv4.data) == 1);
#ifdef EN7523_PPE_INV_SLOTS
	/* 954-06: EN7523 GDM2 output queue (NBQ) must match T-CONT, not 0 */
	CHECK(FIELD_GET(AIROHA_FOE_IB2_NBQ, ((struct airoha_foe_entry *)hw(SLOT))->ipv4.ib2) == 1);
#endif
	pass(1100);
	CHECK(!ppe->en7523_fault);
	wipe();			/* OMCI gives another GEM port and T-CONT */
	gpon_service.gem_port_id = 300;
#ifdef EN7523_PPE_INV_SLOTS
	gpon_service.tcont = 3;
#endif
	CHECK(bind(e, SLOT) && ((struct airoha_foe_entry *)hw(SLOT))->ipv4.l2.common.etype == 300);
#ifdef EN7523_PPE_INV_SLOTS
	CHECK(FIELD_GET(AIROHA_FOE_CHANNEL, ((struct airoha_foe_entry *)hw(SLOT))->ipv4.data) == 3);
	CHECK(FIELD_GET(AIROHA_FOE_IB2_NBQ, ((struct airoha_foe_entry *)hw(SLOT))->ipv4.ib2) == 3);
	/* Revalidating a live bind whose NBQ drifted must quiesce rather than rewrite in place */
	e->data.ipv4.ib2 &= ~AIROHA_FOE_IB2_NBQ;
	spin_lock_bh(&ppe_lock);
	CHECK(airoha_ppe_foe_commit_entry(ppe, &e->data, SLOT, false) == -EAGAIN && ppe->en7523_quiesced);
	spin_unlock_bh(&ppe_lock);
	wipe();
	CHECK(bind(e, SLOT) && FIELD_GET(AIROHA_FOE_IB2_NBQ, ((struct airoha_foe_entry *)hw(SLOT))->ipv4.ib2) == 3);
#endif
	pass(1100);
	CHECK(!ppe->en7523_fault);
}
static void hook_deinit(void)
{
	bool flushing = ppe->en7523_flush_mutex.held;

	assert(flushing);
	airoha_ppe_deinit(&eth);
	CHECK(!engine());
}
static void t_remove_during_flush(void)
{
	airoha_ppe_en7523_quiesce(ppe);
	sleep_hook = hook_deinit;
	pass(0);
	CHECK(!engine());
	pass(2000);
	CHECK(!engine());
	/* cancel_work_sync() of the shim cannot wait for the flush below it, so that
	 * one ran on after the registers were put back */
	black_hole = 0;
}
static void t_busy_stuck(void)
{
	bind(flow(), SLOT);
	busy_stuck = true;
	wipe();
	CHECK(ppe->en7523_fault && !engine());	/* a timeout is not quiescence */
	busy_stuck = false;
	CHECK(airoha_ppe_en7523_engine_resume() != 0 && !engine());
}
static void t_no_memory(void)
{
	for (int i = 0; i < EN7523_FOE_ALL; i++)
		free(en7523_foe_buf.cpu[i]);
	memset(&en7523_foe_buf, 0, sizeof(en7523_foe_buf));
	dma_live = 0;
	ppe->foe = airoha_ppe_en7523_foe_alloc(&dev, TABLE_BYTES, &ppe->foe_dma);
	fail_dma_at = 1;
	CHECK(airoha_ppe_en7523_alloc_tables(ppe) == -ENOMEM && ppe->en7523_fault);
	CHECK(dma_live == 1);
	wipe();
	CHECK(!engine());
	fail_dma_at = -1;
}

/* Random operations; hold_ms: how late the engine may write back. Returns the
 * longest time in ms that an entry forwarded which no flow owned. */
static long fuzz(unsigned seed, int hold_ms, bool use_sram, int *faults)
{
	struct { struct airoha_flow_table_entry *e; u64 stale; } s[4] = { };
	static const int slots[4] = { SLOT, SLOT + 1, 7, 8 };
	int n = use_sram ? 4 : 2, i, k;
	long worst = 0;

	srand(seed); setup();
#ifndef OLD_DRIVER
	en7523_sram = use_sram;
#endif
#ifdef EN7523_PPE_INV_SLOTS
	en7523_destroy_wipe = 1;
#endif
	wipe();
	for (k = 0; k < 120; k++) {
		i = rand() % n;
		switch (rand() % 8) {
		case 0: case 1:
			if (!s[i].e && engine() && hw_state(slots[i]) == 0) {
				s[i].e = flow();
				bind(s[i].e, slots[i]);
			}
			break;
		case 2:
			if (s[i].e) { destroy(s[i].e); s[i].e = NULL; }
			break;
		case 3:
			wipe();
			break;
		case 4:
			pass(rand() % 2 ? 5 : 300);
			break;
		default: {
			u32 g = packet(slots[i], rand() % 4 ? rand() % 30 : rand() % (hold_ms + 1));

			if (g && (!s[i].e || s[i].e->hash != slots[i] ||
				  g != s[i].e->data.ipv4.orig_tuple.src_ip)) {
				if (!s[i].stale)
					s[i].stale = now_us;
				worst = max(worst, (long)((now_us - s[i].stale) / 1000) + 1);
			} else {
				s[i].stale = 0;
			}
			pass(1);
		} }
	}
	*faults += ppe->en7523_fault;
	return worst;
}

#if defined(NEW_DRIVER) && !defined(NO_airoha_ppe_en7523_set_ingress)
/* Wi-Fi upload offload (954-03): FORCE_TO_CPU stays 1 by default, clears only
 * when en7523_wifi_up=1 and PPE is running, returns to 1 before PPE stops on
 * sync_flush / fault, and fails closed if NPU refuses.
 */
static void t_wifi_up_force_cpu(void)
{
	CHECK(en7523_wifi_up == 0);
	CHECK(npu_force_cpu == true);

	/* enable wifi_up and wipe/restart: NPU goes to PPE only after EN=1 */
	en7523_wifi_up = 1;
	CHECK(!airoha_ppe_en7523_sync_flush());
	CHECK(engine());
	CHECK(npu_force_cpu == false);

	/* switch HW NAT off: FORCE_TO_CPU must return to 1 BEFORE EN clears */
	en7523_hw_offload = false;
	CHECK(!airoha_ppe_en7523_sync_flush());
	CHECK(npu_force_cpu == true);

	/* negative control: NPU refuses FORCE_TO_CPU=0 -> fails closed */
	en7523_hw_offload = true;
	npu_force_cpu_fail = true;
	CHECK(!airoha_ppe_en7523_engine_resume());
	CHECK(engine());
	CHECK(npu_force_cpu == true);
	CHECK(en7523_wifi_up == 0);

	/* cleanup */
	npu_force_cpu_fail = false;
	en7523_hw_offload = false;
	CHECK(!airoha_ppe_en7523_sync_flush());
	CHECK(npu_force_cpu == true);
}
#endif

#ifdef EN7523_PPE_INV_SLOTS
/* 954-04: normal bound FLOW_CLS_DESTROY invalidates DRAM slot in place and
 * verifies after settle with zero table switches, while keeping the slot out
 * of reuse during the settle window.
 */
static void t_destroy_inplace_clean(void)
{
	long sw0 = stat(table_switches);
	struct airoha_flow_table_entry *e;

	for (int i = 0; i < 50; i++) {
		e = flow();
		CHECK(bind(e, SLOT + i));
		destroy(e);
		CHECK(engine() && hw_state(SLOT + i) == AIROHA_FOE_STATE_INVALID);
		/* slot held out of reuse until verified */
		CHECK(!bind(flow(), SLOT + i));
		pass(EN7523_PPE_INV_SETTLE_MS + 15);
		CHECK(engine() && !ppe->en7523_fault);
	}
	CHECK(stat(table_switches) == sw0);
	CHECK(stat(quiesce_destroy) == 0);
	CHECK(stat(destroy_inplace_ok) == 50);
	/* after settle, slot is reusable again */
	CHECK(bind(flow(), SLOT));
	pass(1200);
	CHECK(!ppe->en7523_fault);
}
/* 954-04: if hardware resurrects an in-place deleted slot (PPE-BIND-01),
 * en7523_inv_work detects the bounce and triggers a full table wipe.
 */
static void t_destroy_inplace_bounce(void)
{
	long sw0 = stat(table_switches);
	struct airoha_flow_table_entry *e = flow();

	CHECK(bind(e, SLOT));
	packet(SLOT, 10);			/* full-entry write-back at +10 ms */
	destroy(e);
	CHECK(engine());
	pass(EN7523_PPE_INV_SETTLE_MS + 80);
	CHECK(stat(destroy_inplace_bounce) == 1);
	CHECK(stat(quiesce_destroy) == 1);
	CHECK(stat(table_switches) == sw0 + 1);
	CHECK(engine() && !ppe->en7523_fault && packet(SLOT, -1) == 0);
}
/* 954-04: >64 bound destroys in one settle window coalesce into 1 wipe. */
static void t_destroy_inplace_overflow(void)
{
	struct airoha_flow_table_entry *es[EN7523_PPE_INV_SLOTS + 1];
	long sw0 = stat(table_switches);

	for (int i = 0; i <= EN7523_PPE_INV_SLOTS; i++) {
		es[i] = flow();
		CHECK(bind(es[i], SLOT + i));
	}
	for (int i = 0; i <= EN7523_PPE_INV_SLOTS; i++)
		destroy(es[i]);
	CHECK(!engine());
	CHECK(stat(destroy_inplace_overflow) == 1);
	CHECK(stat(quiesce_destroy) == 1);
	pass(80);
	CHECK(engine() && !ppe->en7523_fault && stat(table_switches) == sw0 + 1);
}
/* 955-02: a station leaves. Its flows are gone when the call returns, those of
 * the others stay bound and the engine is never stopped.
 */
static struct airoha_flow_table_entry *wifi_flow(int ring, int wcid)
{
	struct airoha_flow_table_entry *e = flow();

	e->data.ipv4.ib2 = FIELD_PREP(AIROHA_FOE_IB2_PSE_PORT, FE_PSE_PORT_GDM3) |
			   AIROHA_FOE_IB2_PSE_QOS | FIELD_PREP(AIROHA_FOE_IB2_NBQ, ring);
	e->data.ipv4.data = FIELD_PREP(AIROHA_FOE_CHANNEL, 6);
	e->data.ipv4.l2.common.etype = wcid << 6;
	return e;
}
static void t_station_leaves(void)
{
	struct airoha_flow_table_entry *a = wifi_flow(0, 5), *b = wifi_flow(1, 5);
	long sw0 = stat(table_switches), q0 = stat(quiesce_events);

	wed_allowed = true;
	CHECK(bind(a, SLOT) && bind(b, SLOT + 1));
	CHECK(bind(wifi_flow(0, 6), SLOT + 2));	/* another station */
	CHECK(bind(wifi_flow(2, 5), SLOT + 3));	/* the same number on the other band */
	CHECK(bind(flow(), SLOT + 4));
	airoha_ppe_en7523_wdma_drop(&eth, 0, 5);
	CHECK(engine() && !packet(SLOT, -1) && !packet(SLOT + 1, -1));
	CHECK(packet(SLOT + 2, -1) && packet(SLOT + 3, -1) && packet(SLOT + 4, -1));
	CHECK(!bind(a, SLOT) && !bind(b, SLOT + 1));
	CHECK(stat(wdma_dropped) == 2 && stat(wdma_inplace) == 1);
	CHECK(stat(table_switches) == sw0 && stat(quiesce_events) == q0);
	airoha_ppe_en7523_wdma_drop(&eth, 0, 9);	/* had no flows: no wait, nothing */
	CHECK(stat(wdma_inplace) == 1 && engine());
	pass(1200);
	CHECK(!ppe->en7523_fault && stat(orphan_bind) == 0);
}
/* The hardware writes the old entry back: known before the number is given away */
static void t_station_bounce(void)
{
	wed_allowed = true;
	CHECK(bind(wifi_flow(0, 5), SLOT));
	packet(SLOT, 10);
	airoha_ppe_en7523_wdma_drop(&eth, 0, 5);
	CHECK(!engine() && stat(destroy_inplace_bounce) == 1);
	pass(80);
	CHECK(engine() && !packet(SLOT, -1) && !ppe->en7523_fault);
}
/* too many flows, the switch back to the old way, a whole WED: stop and wipe */
static void t_station_wipe(void)
{
	wed_allowed = true;
	for (int i = 0; i <= EN7523_PPE_INV_SLOTS; i++)
		CHECK(bind(wifi_flow(0, 5), SLOT + i));
	airoha_ppe_en7523_wdma_drop(&eth, 0, 5);
	CHECK(!engine() && stat(quiesce_wdma) >= 1 && stat(wdma_inplace) == 0);
	pass(80);
	for (int i = 0; i <= EN7523_PPE_INV_SLOTS; i++)
		CHECK(!packet(SLOT + i, -1));
	CHECK(bind(wifi_flow(0, 5), SLOT));
	en7523_destroy_wipe = 1;
	airoha_ppe_en7523_wdma_drop(&eth, 0, 5);
	CHECK(!engine());
	pass(80);
	en7523_destroy_wipe = 0;
	CHECK(engine() && bind(wifi_flow(1, 7), SLOT));
	airoha_ppe_en7523_wdma_drop(&eth, 0, -1);
	CHECK(!engine());
	pass(80);
	CHECK(engine() && !packet(SLOT, -1) && !ppe->en7523_fault);
}
/* 954-04: BUSY stays set for 1500 ms (> 20 ms) while PPE stays stopped on CPU
 * path, then clears -> recovers cleanly without faulting and never sets EN=1
 * while BUSY=1.
 */
static void t_busy_grace_recovers(void)
{
	CHECK(bind(flow(), SLOT));
	busy_until_us = now_us + 1500 * 1000ULL;
	wipe();
	CHECK(engine() && !ppe->en7523_fault);
	CHECK(stat(busy_recovered) >= 1 && stat(busy_wait_max_ms) >= 1450);
	CHECK(en_while_busy == 0 && !packet(SLOT, -1));
}
/* 954-04: BUSY stays set after port_close and a write-back lands right before
 * BUSY clears -> grace path re-wipes, re-settles and verifies clean.
 */
static void t_busy_grace_post_port(void)
{
	struct airoha_flow_table_entry *e = flow();

	CHECK(bind(e, SLOT));
	busy_until_us = now_us + 800 * 1000ULL;
	packet(SLOT, 700);
	wipe();
	CHECK(engine() && !ppe->en7523_fault);
	CHECK(stat(busy_recovered) >= 1 && en_while_busy == 0);
	CHECK(packet(SLOT, -1) == 0);
}
#endif
#ifdef REG_FE_LAN_MAC_H
/* 954-07: FE_LAN_MAC must track the L3 LAN bridge MAC (not eth0's random MAC)
 * so PPE1 classifies upstream LAN/Wi-Fi packets as routed 5T rather than L2B.
 */
static void t_lan_mac_sync(void)
{
	const u8 br_mac[ETH_ALEN] = { 0x02, 0x11, 0x22, 0x33, 0x44, 0x55 };
	const u8 br_mac2[ETH_ALEN] = { 0x02, 0x11, 0x22, 0x33, 0x44, 0x57 };
	const u8 zero_mac[ETH_ALEN] = {};
	const u8 mcast_mac[ETH_ALEN] = { 0x01, 0x00, 0x5e, 0x00, 0x00, 0x01 };

	/* Simulate boot with random eth0 MAC in FE_LAN_MAC */
	airoha_fe_wr(&eth, REG_FE_LAN_MAC_H, 0x92be54);
	airoha_fe_wr(&eth, REG_FE_MAC_LMIN(REG_FE_LAN_MAC_H), 0x2b4764);
	airoha_fe_wr(&eth, REG_FE_MAC_LMAX(REG_FE_LAN_MAC_H), 0x2b4764);

	mutex_lock(&flow_offload_mutex);
	airoha_ppe_en7523_sync_lan_mac(&eth, zero_mac);
	airoha_ppe_en7523_sync_lan_mac(&eth, mcast_mac);
	CHECK(stat(lan_mac_sync) == 0 && airoha_fe_rr(&eth, REG_FE_LAN_MAC_H) == 0x92be54);

	airoha_ppe_en7523_sync_lan_mac(&eth, br_mac);
	CHECK(stat(lan_mac_sync) == 1);
	CHECK(airoha_fe_rr(&eth, REG_FE_LAN_MAC_H) == 0x021122);
	CHECK(airoha_fe_rr(&eth, REG_FE_MAC_LMIN(REG_FE_LAN_MAC_H)) == 0x334455);
	CHECK(airoha_fe_rr(&eth, REG_FE_MAC_LMAX(REG_FE_LAN_MAC_H)) == 0x334455);

	/* Idempotent when already covered */
	airoha_ppe_en7523_sync_lan_mac(&eth, br_mac);
	CHECK(stat(lan_mac_sync) == 1);

	/* Same OUI widens [LMIN, LMAX] without dropping the original MAC */
	airoha_ppe_en7523_sync_lan_mac(&eth, br_mac2);
	CHECK(stat(lan_mac_sync) == 2);
	CHECK(airoha_fe_rr(&eth, REG_FE_LAN_MAC_H) == 0x021122);
	CHECK(airoha_fe_rr(&eth, REG_FE_MAC_LMIN(REG_FE_LAN_MAC_H)) == 0x334455);
	CHECK(airoha_fe_rr(&eth, REG_FE_MAC_LMAX(REG_FE_LAN_MAC_H)) == 0x334457);
	mutex_unlock(&flow_offload_mutex);
}
#endif

int main(int argc, char **argv)
{
	static const struct { const char *name; void (*fn)(void); } t[] = {
		{ "state seen on hardware: start, wipe, off", t_silicon },
#ifdef NEW_DRIVER
		{ "SRAM port dead: enable fails, software path back", t_port_dead },
		{ "SRAM port dies while flows are bound", t_port_dies },
		{ "SRAM port acknowledges but moves no data", t_silent },
		{ "real leftovers in the SRAM", t_sram_leftover },
		{ "off is not proven while BUSY is set", t_busy_off },
		{ "registers: vendor values on, old values off", t_registers },
		{ "stop request while the SRAM port is open", t_stop_in_window },
		{ "never left alone: enable fails without a fault", t_never_quiet },
		{ "engine learns while the port is open", t_learns },
		{ "late write from the time the port was open", t_window_write },
		{ "off is as it was found", t_as_found },
		{ "a port is opened while the PPE is stopped", t_open_stopped },
		{ "packet classes with different ports", t_mixed },
		{ "GDM2 closed and opened around a stop", t_retire },
		{ "ingress register does not take the value", t_ingress_stuck },
		{ "EN does not come back", t_en_stuck },
		{ "path: two registers, for 3 s", t_path },
		{ "enable without a registered device", t_not_registered },
#if !defined(NO_airoha_ppe_en7523_set_ingress)
		{ "Wi-Fi upload FORCE_TO_CPU stays synchronized with PPE", t_wifi_up_force_cpu },
#endif
#ifdef EN7523_PPE_INV_SLOTS
		{ "in-place destroy verifies clean without table switches", t_destroy_inplace_clean },
		{ "in-place destroy bounce triggers full table wipe", t_destroy_inplace_bounce },
		{ "in-place destroy burst overflow coalesces into one wipe", t_destroy_inplace_overflow },
		{ "a station leaves: only its flows go, no wipe", t_station_leaves },
		{ "a station leaves, a slot comes back: wipe before the number is free", t_station_bounce },
		{ "a station with many flows, a WED that goes away: wipe", t_station_wipe },
		{ "BUSY clearing within 5 s grace recovers on CPU path", t_busy_grace_recovers },
		{ "BUSY clearing after late write-back re-verifies clean", t_busy_grace_post_port },
#endif
#ifdef REG_FE_LAN_MAC_H
		{ "FE_LAN_MAC syncs to L3 LAN bridge address", t_lan_mac_sync },
#endif
#endif
		{ "bind, wipe, bind again", t_normal },
		{ "C1 write into a table that is in use again", t_reused_table },
		{ "C2 many wipes in a row", t_many_wipes },
		{ "C3 no state change after a dirty retired table", t_error_path },
		{ "C4 settle check covers all retired tables", t_settle_scan },
#ifndef OLD_DRIVER
		{ "C5 SRAM entries are not used by default", t_sram_unused },
		{ "C5 late write into the SRAM with en7523_sram=1", t_sram_late },
		{ "SRAM port fails during a bind", t_sram_commit_timeout },
		{ "older binding of the same connection", t_same_tuple_other_egress },
#endif
		{ "closed connections do not cause wipes", t_closed_connections },
		{ "removed flow stops the engine at once", t_destroy_bound },
		{ "flows of a released flow block", t_block_released },
		{ "flow towards GPON", t_gpon },
		{ "switching off", t_switch_off },
		{ "wipe after 300 days", t_long_uptime },
		{ "driver removed during a flush", t_remove_during_flush },
		{ "BUSY never clears", t_busy_stuck },
		{ "no memory for all tables", t_no_memory },
	};
	int runs = argc > 1 ? atoi(argv[1]) : 300, bad = 0, faults;
	long w, worst;

	quiet = !getenv("VERBOSE");
	setbuf(stdout, NULL);
	for (unsigned k = 0; k < 2 * ARRAY_SIZE(t); k++) {
		unsigned i = k % ARRAY_SIZE(t);

		if (!i)
			printf("-- engine %s at boot\n", k ? "running, as on the modem" : "stopped");
		boot_engine = k >= ARRAY_SIZE(t);
		fails = landed = 0; cur = t[i].name;
#ifdef OLD_PORT
		port_mode = PORT_ALWAYS;	/* the old driver starts with no other */
#endif
		setup(); t[i].fn();
#ifdef NEW_DRIVER
		CHECK(!black_hole);
#endif
#ifdef EN7523_PPE_INV_SLOTS
		CHECK(!en_while_busy && !tb_while_busy);
#endif
		if (black_hole && !quiet)
			printf("    ingress on a stopped PPE\n");
		printf("%s %s\n", fails ? "FAIL" : "ok  ", t[i].name);
		bad += fails;
	}
	for (int m = 0; m < 3; m++) {
		static const char *const name[] = { "writes up to 0.9 s late", "writes up to 6 s late",
						    "with SRAM entries, up to 6 s late" };
		long limit = m ? EN7523_PPE_SETTLE_MS + 1100 : 0;

		worst = faults = 0;
		for (int i = 0; i < runs; i++) {
			w = fuzz(i, m ? 6000 : 900, m == 2, &faults);
			worst = max(worst, w);
		}
		printf("%s fuzz, %s: %d sequences, stale entry forwarded for at most %ld ms (limit %ld), %d latched off\n",
		       worst > limit ? "FAIL" : "ok  ", name[m], runs, worst, limit, faults);
		bad += worst > limit;
	}
	return !!bad;
}
