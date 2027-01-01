/* SPDX-License-Identifier: GPL-2.0-only */
/* Just enough of the kernel API to run airoha_npu_en7523.c in user space */
#pragma once
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef unsigned long long u64;
typedef u32 __le32; typedef u32 dma_addr_t; typedef u64 phys_addr_t; typedef unsigned gfp_t;
#define __iomem
#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((~0U << (l)) & (~0U >> (31 - (h))))
#define FIELD_PREP(m, v) (((u32)(v) << __builtin_ctz(m)) & (m))
#define FIELD_GET(m, v) (((u32)(v) & (m)) >> __builtin_ctz(m))
#define IS_ENABLED(x) 1
#define PAGE_SIZE 4096
#define SKB_DATA_ALIGN(x) (((x) + 63) & ~63)
#define USEC_PER_MSEC 1000
#define USEC_PER_SEC 1000000
#define GFP_KERNEL 0
#define NUMA_NO_NODE -1
#define READ_ONCE(x) (*(volatile __typeof__(x) *)&(x))
#define WRITE_ONCE(x, v) (*(volatile __typeof__(x) *)&(x) = (v))
#define cpu_to_le32(x) (x)
#define le32_to_cpu(x) (x)
#define lower_32_bits(x) ((u32)(x))
#define upper_32_bits(x) ((u32)((u64)(x) >> 32))
#define wmb() __sync_synchronize()
#define dma_wmb wmb
#define dma_rmb wmb
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define EXPORT_SYMBOL_GPL(x)
#define MODULE_DEVICE_TABLE(a, b)
#define MODULE_FIRMWARE(x)
#define MODULE_LICENSE(x)
#define MODULE_DESCRIPTION(x)
#define ERR_PTR(e) ((void *)(long)(e))
#define PTR_ERR(p) ((long)(p))
#define IS_ERR(p) ((uintptr_t)(p) > (uintptr_t)-4096)

struct device { void *of_node; void *drvdata; int refs; };
struct platform_device { struct device dev; };
struct device_node { int unused; };
struct resource { u64 start, end; };
#define resource_size(r) ((r)->end - (r)->start + 1)
#define dev_name(d) "npu"
#define dev_dbg(d, ...) do { } while (0)
extern int verbose;
#define dev_info(d, ...) ((void)(d), verbose ? printf("    " __VA_ARGS__) : 0)
#define dev_err dev_info
#define dev_err_probe(d, e, ...) (e)

struct mutex { int held; };
#define mutex_init(m) ((m)->held = 0)
#define mutex_lock(m) (assert(!(m)->held), (m)->held = 1)
#define mutex_unlock(m) (assert((m)->held), (m)->held = 0)
typedef struct mutex spinlock_t;
#define spin_lock_init mutex_init
#define spin_lock_bh mutex_lock
#define spin_unlock_bh mutex_unlock
struct work_struct { bool pending; void (*fn)(struct work_struct *); };
#define INIT_WORK(w, f) ((w)->pending = false, (w)->fn = (f))
#define schedule_work(w) ((w)->pending = true)
#define cancel_work_sync(w) ((w)->pending = false)
#define lockdep_assert_held(m) assert((m)->held)

/* memory: count what is alive */
extern int live_dma, live_pages, live_skbs, fail_pages;
void *dma_alloc_coherent(struct device *d, size_t n, dma_addr_t *h, gfp_t g);
void dma_free_coherent(struct device *d, size_t n, void *p, dma_addr_t h);
void *dma_to_virt(u32 a);
#define devm_kzalloc(d, n, g) calloc(1, n)
#define dma_set_mask_and_coherent(d, m) 0
#define DMA_BIT_MASK(n) 0
struct page { char mem[PAGE_SIZE] __attribute__((aligned(64))); u32 dma; bool cpu; };
struct page_pool { int unused; };
struct napi_struct { bool on, sched; int (*poll)(struct napi_struct *, int); };
struct page_pool_params { int order, flags, pool_size, nid; struct device *dev; struct napi_struct *napi;
	int dma_dir, offset, max_len; };
#define PP_FLAG_DMA_MAP 1
#define PP_FLAG_DMA_SYNC_DEV 2
#define DMA_FROM_DEVICE 2
#define page_pool_create(p) ((void)(p), (struct page_pool *)calloc(1, sizeof(struct page_pool)))
#define page_pool_destroy(p) free(p)
struct page *page_pool_dev_alloc_pages(struct page_pool *p);
void page_pool_put_full_page(struct page_pool *p, struct page *pg, bool direct);
#define page_pool_get_dma_addr(p) ((p)->dma)
/* who owns the buffer: after the sync for the CPU the NPU must not get it again
 * without a sync for the device */
#define page_pool_dma_sync_for_cpu(p, pg, o, l) ((pg)->cpu = true)
void dma_sync_single_range_for_device(struct device *d, dma_addr_t a, unsigned long o, size_t n, int dir);
#define page_address(p) ((void *)(p)->mem)

struct skb_shared_info { char pad[320]; };
struct sk_buff { u8 *data; u32 len, tail_room; struct page *page; void *mem; };
struct sk_buff *napi_build_skb(void *data, u32 n);
struct sk_buff *napi_alloc_skb(struct napi_struct *n, u32 len);
void dev_kfree_skb_any(struct sk_buff *s);
#define skb_reserve(s, n) ((s)->data += (n))
#define __skb_put(s, n) ((s)->len += (n))
#define skb_mark_for_recycle(s) do { } while (0)
#define skb_tailroom(s) ((s)->tail_room)
#define skb_put_data(s, p, n) (assert((s)->tail_room >= (n)), memcpy((s)->data + (s)->len, p, n), \
			       (s)->len += (n), (s)->tail_room -= (n))

struct net_device { int unused; };
#define alloc_netdev_dummy(n) calloc(1, sizeof(struct net_device))
#define free_netdev free
#define netif_napi_add(d, n, p) ((n)->poll = (p))
#define netif_napi_del(n) do { } while (0)
#define napi_enable(n) (assert(!(n)->on), (n)->on = true)
#define napi_disable(n) (assert((n)->on), (n)->on = false)
#define napi_schedule(n) ((n)->sched = (n)->on)
#define napi_complete_done(n, d) ((n)->sched = false, true)
typedef int irqreturn_t;
enum { IRQ_NONE, IRQ_HANDLED };
#define synchronize_irq(i) do { } while (0)
#define platform_get_irq(p, i) (118 + (i))
#define seq_puts(m, s) seq_printf(m, "%s", s)
#define IRQF_NO_AUTOEN 1
extern int irqs_on, irq_flags;
#define devm_request_irq(d, i, f, fl, n, p) (irq_flags |= (fl), 0)
static inline void enable_irq(int i) { irqs_on++; }

/* registers and firmware */
u32 mmio_read(void *a);
void mmio_write(u32 v, void *a);
#define readl(a) mmio_read(a)
#define writel(v, a) mmio_write(v, a)
extern u64 now_us;
#define msleep(ms) (now_us += (ms) * 1000)
#define usleep_range(a, b) (now_us += (a))
#define read_poll_timeout(op, val, cond, delay, timeout, before, args...) ({ \
	u64 __e = now_us + (timeout); int __r = 0; \
	for (;;) { (val) = op(args); if (cond) break; \
		if (now_us > __e) { __r = -ETIMEDOUT; break; } now_us += (delay); } __r; })
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define ioremap_wc(a, n) malloc(n)
void *wifi_regs(u32 a);
#define ioremap(a, n) wifi_regs(a)
#define iounmap free
#define memcpy_toio memcpy
#define memset_io memset
struct firmware { size_t size; const u8 *data; };
int firmware_request_nowarn(const struct firmware **fw, const char *name, struct device *d);
#define release_firmware(f) free((void *)(f))
struct regmap { int unused; };
#define regmap_read(m, r, v) ((void)(m), *(v) = (r) == 0x280 ? 0x40000 : (r) == 0x284 ? scu_284 : ~0u, 0)
extern u32 scu_284;
extern struct regmap scu;
#define syscon_regmap_lookup_by_phandle(n, s) (&scu)
int of_reserved_mem_region_to_resource_byname(void *n, const char *s, struct resource *r);
extern struct platform_device the_pdev;
#define devm_platform_ioremap_resource(p, i) mmio_base
extern void *mmio_base;
#define of_parse_phandle(n, s, i) ((struct device_node *)1)
#define of_node_put(n) do { } while (0)
#define of_find_device_by_node(n) (the_pdev.dev.refs++, &the_pdev)
#define put_device(d) ((d)->refs--)
#define platform_get_drvdata(p) ((p)->dev.drvdata)
#define platform_set_drvdata(p, v) ((p)->dev.drvdata = (v))
#define DL_FLAG_AUTOREMOVE_CONSUMER 0
#define device_link_add(a, b, f) true
struct of_device_id { const char *compatible; };
struct device_driver { const char *name; const struct of_device_id *of_match_table; bool suppress_bind_attrs; };
struct platform_driver { int (*probe)(struct platform_device *); struct device_driver driver; };
#define builtin_platform_driver(d)

/* counters and debugfs */
struct u64_stats_sync { unsigned seq; };
typedef struct { u64 v; } u64_stats_t;
#define u64_stats_init(s) ((s)->seq = 0)
#define u64_stats_update_begin(s) (assert(!((s)->seq & 1)), (s)->seq++)	/* no writer in a writer */
#define u64_stats_update_end(s) ((s)->seq++)
#define u64_stats_inc(p) ((p)->v++)
#define u64_stats_add(p, n) ((p)->v += (n))
#define u64_stats_read(p) ((p)->v)
#define u64_stats_fetch_begin(s) ((s)->seq)
#define u64_stats_fetch_retry(s, n) (assert(!((n) & 1)), (s)->seq != (n))
struct seq_file { void *private; char buf[2048]; int n; };
#define seq_printf(m, ...) ((m)->n += snprintf((m)->buf + (m)->n, sizeof((m)->buf) - (m)->n, __VA_ARGS__))
struct file_operations { int unused; };
#define DEFINE_SHOW_ATTRIBUTE(x) static const struct file_operations x##_fops
struct dentry;
extern int dbg_mode;
#define debugfs_create_dir(n, p) ((struct dentry *)NULL)
#define debugfs_create_file(n, m, p, d, f) (dbg_mode = (m), (void)(p), (void)(d), (void)(f))
