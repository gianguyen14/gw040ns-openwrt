// SPDX-License-Identifier: GPL-2.0-only
/* Prints settings of the EN7523 frame engine, the QDMAs and the CPU clock.
 *
 * Changes no setting. To read the reserved pages of an output queue, the number of the
 * queue has to be written to the index register first; the write bit stays 0.
 * Register names as in airoha_regs.h; package and CPU clock as in the cpufreq work of
 * Matheus Sampaio Queiroga (airoha_kernel, commit 1551e953).
 */
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/ktime.h>
#include <linux/module.h>

static void __iomem *fe, *scu, *np;

static unsigned int loop_mhz(void)
{
	u64 best = U64_MAX;
	int i;

	for (i = 0; i < 20; i++) {
		unsigned long flags;
		u32 n = 200000;
		u64 t;

		local_irq_save(flags);
		t = ktime_get_ns();
		/* one turn is one cycle on a Cortex-A53 */
		asm volatile("	.align 4\n1:	subs %0, %0, #1\n	bne 1b\n" : "+r" (n) : : "cc");
		t = ktime_get_ns() - t;
		local_irq_restore(flags);
		best = min(best, t);
		cond_resched();
	}
	return div64_u64(200000ULL * 1000, best);
}

static int __init fe_read_init(void)
{
	static const u16 q[] = { 0x0004, 0x1000, 0x1004, 0x1008, 0x1028, 0x102c, 0x1090, 0x10a0,
				 0x10a4, 0x10a8, 0x10ac, 0x10bc, 0x10d0, 0x10d4, 0x10d8, 0x10dc };
	static const u8 nq[] = { 6, 6, 32, 6, 4, 6, 8, 10, 4, 2, 2 };
	u32 sum = 0, v;
	int i, j;

	fe = ioremap(0x1fb50000, 0x8000);
	scu = ioremap(0x1fa20000, 0x400);
	np = ioremap(0x1fb00000, 0x1000);
	if (!fe || !scu || !np)
		goto out;

	v = readl(scu + 0x254) & BIT(19) ? 25 : 20;
	pr_info("fe-read: soc rev %#x hir %#x package %#x\n", readl(np + 0x5c), readl(np + 0x64), readl(np + 0x284));
	pr_info("fe-read: cpu pll %u MHz, mux %#x, measured %u MHz\n",
		((readl(scu + (v == 25 ? 0x2a8 : 0x2ac)) >> 24) & 0x7f) * v / 2,
		readl(scu + 0x1e0), loop_mhz());
	pr_info("fe-read: int %#x pool %#x rsv %#x share %#x fc0 %#x\n", readl(fe + 0x8),
		readl(fe + 0x8c), readl(fe + 0x90), readl(fe + 0x94), readl(fe + 0x1b0));
	for (i = 0; i < ARRAY_SIZE(nq); i++) {
		char s[200];
		int n = 0;

		for (j = 0; j < nq[i]; j++) {
			writel((i << 24) | (j << 16) | 1, fe + 0x80);
			readl(fe + 0x80);
			v = readl(fe + 0x84) & GENMASK(13, 0);
			sum += v;
			n += scnprintf(s + n, sizeof(s) - n, " %u", v);
		}
		pr_info("fe-read: port %d pages%s\n", i, s);
	}
	pr_info("fe-read: pages reserved in all: %u\n", sum);
	for (i = 0; i < 2; i++) {
		void __iomem *b = fe + 0x4000 + i * 0x2000;

		pr_info("fe-read: qdma%d fc %08x %08x %08x %08x\n", i, readl(fe + 0x1b0 + i * 0x2000),
			readl(fe + 0x1b4 + i * 0x2000), readl(fe + 0x1b8 + i * 0x2000), readl(fe + 0x1bc + i * 0x2000));
		for (j = 0; j < ARRAY_SIZE(q); j++)
			pr_info("fe-read: qdma%d %04x %08x\n", i, q[j], readl(b + q[j]));
	}
out:
	if (fe)
		iounmap(fe);
	if (scu)
		iounmap(scu);
	if (np)
		iounmap(np);
	return 0;
}
static void __exit fe_read_exit(void) { }
module_init(fe_read_init);
module_exit(fe_read_exit);
MODULE_DESCRIPTION("EN7523 frame engine settings, read only");
MODULE_LICENSE("GPL");
