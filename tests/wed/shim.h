/* SPDX-License-Identifier: GPL-2.0-only */
/* Just enough of the kernel API to run airoha_wed.c in userspace. */
#pragma once
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
typedef u16 __le16; typedef u32 __le32; typedef u32 __be32; typedef u32 dma_addr_t; typedef u32 phys_addr_t;
#define __iomem
#define __rcu
#define __releases(x)
#define __packed __attribute__((packed))
#define __aligned(x) __attribute__((aligned(x)))
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((~0U << (l)) & (~0U >> (31 - (h))))
#define FIELD_PREP(m, v) (((u32)(v) << __builtin_ctz(m)) & (m))
#define FIELD_GET(m, v) (((u32)(v) & (m)) >> __builtin_ctz(m))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define IS_ENABLED(x) IS_ENABLED_(x)
#define IS_ENABLED_(x) IS_ENABLED__(ARG_##x)
#define IS_ENABLED__(j) SECOND(j 1, 0)
#define SECOND(...) SECOND_(__VA_ARGS__)
#define SECOND_(a, b, ...) b
#define ARG_1 0,
#define CONFIG_NET_MEDIATEK_WED_COMMON 1
#define CONFIG_NET_AIROHA_SOC_WED 1
#define PAGE_SIZE 4096
#define SZ_4K 4096
#define HZ 100
#define GFP_KERNEL 0
#define GFP_DMA32 0
#define DMA_BIDIRECTIONAL 0
#define cpu_to_le32(x) (x)
#define max(a, b) ((a) > (b) ? (a) : (b))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define THIS_MODULE NULL
#define module_param(n, t, p)
#define MODULE_PARM_DESC(n, d)
#define EXPORT_SYMBOL_GPL(x)
#define WARN_ON(c) ({ bool c_ = (c); if (c_) warns++; c_; })
#define WARN_ON_ONCE(c) WARN_ON(c)
#define RCU_LOCKDEP_WARN(c, s) do {} while (0)
#define rcu_read_lock() do {} while (0)
#define rcu_read_unlock() do {} while (0)
#define rcu_read_lock_held() 1
#define synchronize_rcu() do {} while (0)
#define rcu_dereference(p) (p)
#define rcu_assign_pointer(p, v) ((p) = (v))
#define RCU_INIT_POINTER(p, v) ((p) = (v))
#define net_ratelimit() 1
#define dev_dbg(d, ...) do {} while (0)
#define dev_dbg_ratelimited(d, ...) do {} while (0)
#define pr_debug(...) do {} while (0)
#define dev_info(d, ...) do {} while (0)
#define dev_err(d, ...) (errors++)
#define dev_warn(d, ...) (errors++)
#define dev_crit(d, ...) (crits++)
extern int warns, errors, crits;

struct mutex { int held; };
#define DEFINE_MUTEX(m) struct mutex m
static inline void mutex_lock(struct mutex *m) { assert(!m->held); m->held = 1; }
static inline void mutex_unlock(struct mutex *m) { assert(m->held); m->held = 0; }
#define lockdep_assert_held(m) assert((m)->held)

struct device_node { int x; };
struct device { struct device *parent; struct device_node *of_node; };
struct platform_device { struct device dev; };
struct pci_dev;
struct pci_bus { struct pci_dev *self; };
struct pci_dev { struct device dev; struct pci_bus *bus; int devfn; };
struct pci_host_bridge { struct device dev; };
struct resource { u32 start; };
struct dentry; struct net_device; struct regmap; struct sk_buff; struct page { char d[PAGE_SIZE]; };
enum tc_setup_type { TC_SETUP_BLOCK };
#define PCI_SLOT(d) (d)
static inline struct device_node *dev_of_node(struct device *d) { return d->of_node; }
static inline const char *dev_name(struct device *d) { (void)d; return "dev"; }
struct pci_host_bridge *pci_find_host_bridge(struct pci_bus *b);
static inline int pci_domain_nr(struct pci_bus *b) { (void)b; return 0; }

/* registers: model.c */
int regmap_read(struct regmap *m, u32 reg, u32 *val);
int regmap_write(struct regmap *m, u32 reg, u32 val);
static inline int regmap_update_bits(struct regmap *m, u32 r, u32 mask, u32 v)
{ u32 o; regmap_read(m, r, &o); return regmap_write(m, r, (o & ~mask) | (v & mask)); }
u32 readl(const void *p);
void writel(u32 v, void *p);
#define read_poll_timeout(op, val, cond, sl, to, before, args...) ({ int n_ = 0; \
	for (;;) { (val) = op(args); if (cond) break; if (++n_ > 20) break; } \
	(cond) ? 0 : -ETIMEDOUT; })
#define readx_poll_timeout(op, addr, val, cond, sl, to) read_poll_timeout(op, val, cond, sl, to, false, addr)

/* memory, every allocation counted */
extern int live_allocs, fail_after;
static inline bool alloc_ok(void) { return fail_after < 0 || fail_after-- > 0; }
static inline void *kzalloc(size_t n, int f) { (void)f; if (!alloc_ok()) return NULL; live_allocs++; return calloc(1, n); }
static inline void *kcalloc(size_t c, size_t n, int f) { return kzalloc(c * n, f); }
static inline void kfree(void *p) { if (p) { live_allocs--; free(p); } }
static inline void *dma_alloc_coherent(struct device *d, size_t n, dma_addr_t *a, int f)
{ void *p = kzalloc(n, f); (void)d; *a = p ? 0x80000000u + (u32)live_allocs * 0x100000u : 0; return p; }
static inline void dma_free_coherent(struct device *d, size_t n, void *p, dma_addr_t a) { (void)d; (void)n; (void)a; kfree(p); }
static inline struct page *__dev_alloc_page(int f) { return kzalloc(sizeof(struct page), f); }
static inline void __free_page(struct page *p) { kfree(p); }
#define page_to_virt(p) ((void *)(p))
#define dma_map_page(d, p, o, n, dir) ((void)(p), 0x90000000u)
#define dma_mapping_error(d, a) 0
#define dma_unmap_page(d, a, n, dir) do {} while (0)
#define dma_sync_single_for_cpu(d, a, n, dir) do {} while (0)
#define dma_sync_single_for_device(d, a, n, dir) do {} while (0)
#define dma_set_mask_and_coherent(d, m) 0
#define DMA_BIT_MASK(n) 0

/* probe helpers */
extern int modrefs;
static inline bool try_module_get(void *m) { (void)m; modrefs++; return true; }
static inline void module_put(void *m) { (void)m; modrefs--; }
#define IS_ERR(p) ((uintptr_t)(p) > (uintptr_t)-4096)
#define PTR_ERR(p) ((int)(intptr_t)(p))
bool of_device_is_available(struct device_node *n);
static inline bool of_device_is_compatible(struct device_node *n, const char *c) { (void)n; (void)c; return true; }
struct platform_device *of_find_device_by_node(struct device_node *n);
static inline int platform_get_irq(struct platform_device *p, int i) { (void)p; (void)i; return 34; }
struct regmap *syscon_regmap_lookup_by_phandle(struct device_node *n, const char *p);
void *of_iomap(struct device_node *n, int i);
void *ioremap(u32 a, u32 n);
static inline void iounmap(void *p) { (void)p; }
int of_address_to_resource(struct device_node *n, int i, struct resource *r);
extern int noderefs;
static inline void of_node_put(struct device_node *n) { (void)n; noderefs--; }
static inline void put_device(struct device *d) { (void)d; }
static inline void debugfs_remove(struct dentry *d) { (void)d; }
