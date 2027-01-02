/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Just enough kernel for tests/ppe/driver.inc in user space. Time is virtual:
 * sleeping advances it, and writes scheduled by the test land on the way. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
typedef int64_t s64; typedef uint32_t dma_addr_t; typedef unsigned int gfp_t;
#define __packed __attribute__((packed))
#define __aligned(x) __attribute__((aligned(x)))
#define DECLARE_FLEX_ARRAY(t, n) struct { struct { } __e_##n; t n[]; }
#define IPV6_ADDR_WORDS 4
#define ETH_ALEN 6
#define ETH_HLEN 14
#define VLAN_HLEN 4
#define U32_MAX 0xffffffffU
#define USEC_PER_MSEC 1000UL
#define USEC_PER_SEC 1000000UL
#define ENOTSUPP 524
#define GFP_KERNEL 0
#define __GFP_NOWARN 0
#define HZ 100
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((0xffffffffU >> (31 - (h))) & (0xffffffffU << (l)))
#define __ffs(x) __builtin_ctzl(x)
#define __bf(m) __builtin_ctz(m)
#define FIELD_PREP(m, v) (((u32)(v) << __bf(m)) & (m))
#define FIELD_GET(m, v) (((u32)(v) & (m)) >> __bf(m))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define max_t(t, a, b) ((t)(a) > (t)(b) ? (t)(a) : (t)(b))
#define min(a, b) ((a) < (b) ? (a) : (b))
#define max(a, b) ((a) > (b) ? (a) : (b))
#define READ_ONCE(x) (*(volatile __typeof__(x) *)&(x))
#define WRITE_ONCE(x, v) (*(volatile __typeof__(x) *)&(x) = (v))
#define wmb() __sync_synchronize()
#define IS_ERR(p) ((uintptr_t)(p) > (uintptr_t)-4096)
#define PTR_ERR(p) ((long)(p))
static inline void *memchr_inv(const void *p, int c, size_t n)
{ for (const u8 *b = p; n--; b++) if (*b != c) return (void *)b; return NULL; }

/* ---- atomics, lists ---- */
typedef struct { s64 v; } atomic64_t;
typedef struct { int v; } atomic_t;
#define atomic64_inc(a) ((a)->v++)
#define atomic64_add(n, a) ((a)->v += (n))
#define atomic64_read(a) ((a)->v)
#define atomic64_set(a, val) ((a)->v = (val))
#define atomic_read(a) ((a)->v)
struct hlist_node { struct hlist_node *next, **pprev; };
struct hlist_head { struct hlist_node *first; };
#define INIT_HLIST_HEAD(h) ((h)->first = NULL)
static inline bool hlist_empty(const struct hlist_head *h) { return !h->first; }
static inline void hlist_del(struct hlist_node *n)
{ *n->pprev = n->next; if (n->next) n->next->pprev = n->pprev; }
static inline void hlist_del_init(struct hlist_node *n)
{ if (n->pprev) { hlist_del(n); n->next = NULL; n->pprev = NULL; } }
static inline void hlist_add_head(struct hlist_node *n, struct hlist_head *h)
{ n->next = h->first; if (h->first) h->first->pprev = &n->next; h->first = n; n->pprev = &h->first; }
#define hlist_entry_safe(p, t, m) ({ __typeof__(p) __p = (p); __p ? container_of(__p, t, m) : NULL; })
#define hlist_for_each_entry(p, h, m) \
	for (p = hlist_entry_safe((h)->first, __typeof__(*(p)), m); p; \
	     p = hlist_entry_safe((p)->m.next, __typeof__(*(p)), m))
#define hlist_for_each_entry_safe(p, n, h, m) \
	for (p = hlist_entry_safe((h)->first, __typeof__(*p), m); \
	     p && ({ n = p->m.next; 1; }); p = hlist_entry_safe(n, __typeof__(*p), m))

/* ---- locks: check that they are held and not nested into themselves ---- */
typedef struct { int held; } spinlock_t;
struct mutex { int held; };
#define spin_lock(l) (assert(!(l)->held), (l)->held = 1)
#define spin_unlock(l) (assert((l)->held), (l)->held = 0)
#define spin_lock_bh spin_lock
#define spin_unlock_bh spin_unlock
#define spin_lock_irq spin_lock
#define spin_unlock_irq spin_unlock
#define spin_lock_irqsave(l, f) ((void)(f = 0), spin_lock(l))
#define spin_unlock_irqrestore(l, f) ((void)(f), spin_unlock(l))
#define spin_lock_init(l) ((l)->held = 0)
#define mutex_lock spin_lock
#define mutex_unlock spin_unlock
#define lockdep_assert_held(l) assert((l)->held)
#define lockdep_is_held(l) ((l)->held)
#define rcu_read_lock() do { } while (0)
#define rcu_read_unlock() do { } while (0)
#define synchronize_rcu() do { } while (0)
#define rcu_dereference(p) (p)
#define rcu_replace_pointer(p, v, c) ({ __typeof__(p) __o = (p); (p) = (v); __o; })
static struct mutex flow_offload_mutex;
static spinlock_t ppe_lock;

/* ---- time ---- */
static u64 now_us;
static u64 max_sleep_ms;
static void advance(u64 us);
static inline void no_atomic(void) { assert(!ppe_lock.held); }
#define jiffies ((unsigned int)(jiffies_base + now_us / 10000))	/* 32 bit, as on ARM */
static u64 jiffies_base = 0xffffffffULL - 30000;	/* INITIAL_JIFFIES */
#define get_jiffies_64() (jiffies_base + now_us / 10000)
#define time_before(a, b) ((int)((unsigned int)(a) - (unsigned int)(b)) < 0)
#define msecs_to_jiffies(m) (((m) + 9) / 10)
#define jiffies_to_msecs(j) ((unsigned int)(j) * 10)
static bool track_mutex;
static u64 mutex_max_ms;
static void engine_must_be_off(void);
static void msleep(unsigned int ms)
{
	no_atomic();
	if (track_mutex && flow_offload_mutex.held && ms > mutex_max_ms)
		mutex_max_ms = ms;
	if (track_mutex)
		engine_must_be_off();
	if (ms > max_sleep_ms)
		max_sleep_ms = ms;
	advance(ms * 1000ULL);
}
#define udelay(us) advance(us)
#define usleep_range(a, b) do { no_atomic(); advance(a); } while (0)
#define cond_resched() no_atomic()
#define read_poll_timeout_atomic(op, val, cond, delay, timeout, before, args...) ({ \
	u64 __e = now_us + (timeout); int __r = -ETIMEDOUT; \
	for (;;) { (val) = op(args); if (cond) { __r = 0; break; } \
		if (now_us > __e) break; advance(delay); } __r; })
#define read_poll_timeout read_poll_timeout_atomic

/* ---- work items: run by the test ---- */
struct work_struct { bool pending; };
struct delayed_work { struct work_struct work; u64 due; };
#define to_delayed_work(w) container_of(w, struct delayed_work, work)
#define schedule_work(w) ((w)->pending = true)
#define schedule_delayed_work(w, d) \
	({ if (!(w)->work.pending) { (w)->work.pending = true; (w)->due = now_us + (d) * 10000ULL; } })
static void run_pending_flush(void);
#define flush_delayed_work(w) \
	do { no_atomic(); if ((w)->work.pending) { (w)->work.pending = false; airoha_ppe_en7523_inv_work(&(w)->work); } } while (0)
#define cancel_work_sync(w) ((w)->pending = false)
#define cancel_delayed_work_sync(w) ((w)->work.pending = false)

/* ---- devices, memory ---- */
struct device { int unused; };
struct dentry; struct net_device; struct sk_buff { int unused; };
struct notifier_block { int unused; };
static int quiet = 1;
#define dev_msg(d, f, a...) ((void)(d), quiet ? 0 : printf("    " f, ##a))
#define dev_info dev_msg
#define dev_dbg dev_msg
#define scnprintf snprintf
#define dev_warn dev_msg
#define dev_err dev_msg
#define dev_crit dev_msg
#define dev_err_ratelimited dev_msg
#define dev_warn_ratelimited dev_msg
#define dev_info_ratelimited dev_msg
static inline bool is_valid_ether_addr(const u8 *addr)
{
	return !(addr[0] & 1) && (addr[0] | addr[1] | addr[2] | addr[3] | addr[4] | addr[5]);
}
static int fail_dma_at = -1, dma_live;
static void *dma_alloc_coherent(struct device *d, size_t n, dma_addr_t *h, gfp_t g)
{
	void *p;
	static u32 next = 0x80000000;

	if (fail_dma_at >= 0 && fail_dma_at-- == 0)
		return NULL;
	p = calloc(1, n); *h = next; next += 0x200000; dma_live++;
	return p;
}
static void dma_free_coherent(struct device *d, size_t n, void *p, dma_addr_t h) { free(p); dma_live--; }
#define kfree free
#define __rcu
/* the interface a packet comes in on is not modelled: hil_gpon_down.py tests that */
#define airoha_ppe_en7523_ingress_match(a...) true
#define devm_add_action_or_reset(d, f, p) ((void)(f), 0)
#define debugfs_remove(d) do { } while (0)
#define unregister_netdevice_notifier(n) do { (void)(n); } while (0)
static struct notifier_block en7523_netdev_nb;

/* ---- rhashtable: only what the flow table needs ---- */
struct rhash_head { int unused; };
struct rhashtable { atomic_t nelems; };
struct rhashtable_iter { struct hlist_node *next; };
struct rhashtable_params { int unused; };
static const struct rhashtable_params airoha_flow_table_params, airoha_l2_flow_table_params;
struct flow_cls_offload { unsigned long cookie; };

/* ---- the SoC ---- */
enum { en7523 = 0x7523, en7581 = 0x7581, an7583 = 0x7583 };
struct airoha_npu_ops { int (*ppe_deinit)(void *); };
struct airoha_npu { struct airoha_npu_ops ops; };
#define airoha_npu_put(n) do { } while (0)
struct airoha_eth_soc_data { u16 version; int num_ppe; u32 ppe_sram_entries, ppe_dram_entries;
	int max_gdm_ports; };
struct airoha_ppe;
struct airoha_eth {
	struct device *dev; const struct airoha_eth_soc_data *soc; struct airoha_npu *npu;
	struct airoha_ppe *ppe; struct rhashtable flow_table;
	struct airoha_gdm_port *ports[4];
	unsigned long state;
};
enum { DEV_STATE_REGISTERED = 1 };
#define test_bit(n, p) (*(p) >> (n) & 1)
#define airoha_is(e, v) ((e)->soc->version == (v))
struct airoha_ppe_dev { int unused; };
struct airoha_foe_stats { int unused; };
static u32 airoha_fe_rr(struct airoha_eth *eth, u32 off);
static void airoha_fe_wr(struct airoha_eth *eth, u32 off, u32 val);
#define airoha_fe_rmw(e, r, m, v) airoha_fe_wr(e, r, (airoha_fe_rr(e, r) & ~(m)) | (v))
#define airoha_fe_set(e, r, v) airoha_fe_rmw(e, r, 0, v)
#define airoha_fe_clear(e, r, v) airoha_fe_rmw(e, r, v, 0)
enum { AIROHA_PRIV_F_XPON_MANAGED = BIT(2) };
struct airoha_gdm_dev { u32 flags; };
struct airoha_gdm_port { struct airoha_gdm_dev *devs[2]; };
struct airoha_xpon_tx_info { u16 gem_port_id; u8 tcont, queue; };
static struct airoha_xpon_tx_info gpon_service;	/* GEM 0: none (or no O5) */
static int airoha_eth_xpon_flow_tx_info(struct airoha_gdm_dev *d, bool v, u16 vid, struct airoha_xpon_tx_info *x)
{ *x = gpon_service; return x->gem_port_id ? 0 : -ENOENT; }
#define airoha_ppe_set_cpu_port(d, p, f) do { (void)(p); (void)(f); } while (0)
#define airoha_ppe_set_mtu(d) do { } while (0)
#define airoha_is_lan_gdm_dev(d) (!((d)->flags & AIROHA_PRIV_F_XPON_MANAGED))
#define airoha_get_fe_port(d) 1
#define airoha_ppe_get_num_stats_entries(p) (-EOPNOTSUPP)
static bool wed_allowed = true;
#define airoha_wed_flow_allowed(i) wed_allowed
static bool npu_force_cpu = true;
static bool npu_force_cpu_fail;
static inline bool en7523_npu_force_to_cpu(void) { return npu_force_cpu; }
static inline int en7523_npu_set_force_to_cpu(bool force)
{
	if (!force && npu_force_cpu_fail)
		return -ENODEV;
	npu_force_cpu = force;
	return 0;
}
#define airoha_ppe_en7523_wifi_diag(p, e, s, i, h, r) \
	do { (void)(p); (void)(e); (void)(s); (void)(i); (void)(h); (void)(r); } while (0)
