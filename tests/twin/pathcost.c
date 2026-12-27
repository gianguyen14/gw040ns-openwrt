/* SPDX-License-Identifier: GPL-2.0-or-later
 * QEMU plugin: what the guest executes, by address, in a file that can be read
 * at any time. Instructions per translated block and accesses to devices.
 * It counts work of the code path. It knows nothing of caches or of time.
 *
 * -plugin libpathcost.so,out=FILE
 * FILE: u64 insns[N], u64 rd[N], u64 wr[N]  N = 4M words from 0xc0000000
 *       then u64 other_insns, then u64 dev_rd[64K], dev_wr[64K] (0x1fb50000 up, by word)
 */
#include <glib.h>
#include <stdint.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>
#include <qemu-plugin.h>
QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
#define N (4u << 20)
#define D (64u << 10)
struct shared { uint64_t insns[N], rd[N], wr[N], other, drd[D], dwr[D]; };
static struct shared *s;
#define ADD(x, n) __atomic_fetch_add(&(x), (n), __ATOMIC_RELAXED)

static void tb_exec(unsigned int cpu, void *u)
{
    uint64_t v = (uintptr_t)u; uint32_t idx = v >> 16, n = v & 0xffff;
    if (idx == 0xffffffff) ADD(s->other, n); else ADD(s->insns[idx], n);
}
static void mem(unsigned int cpu, qemu_plugin_meminfo_t info, uint64_t va, void *u)
{
    struct qemu_plugin_hwaddr *h = qemu_plugin_get_hwaddr(info, va);
    uint32_t idx = (uintptr_t)u; uint64_t pa; int st = qemu_plugin_mem_is_store(info);
    if (!h || !qemu_plugin_hwaddr_is_io(h)) return;
    pa = qemu_plugin_hwaddr_phys_addr(h);
    if (idx < N) { if (st) ADD(s->wr[idx], 1); else ADD(s->rd[idx], 1); }
    if (pa >= 0x1fb50000 && pa < 0x1fb50000 + 4ull * D) {
        pa = (pa - 0x1fb50000) / 4;
        if (st) ADD(s->dwr[pa], 1); else ADD(s->drd[pa], 1);
    }
}
static void trans(qemu_plugin_id_t id, struct qemu_plugin_tb *tb)
{
    size_t i, n = qemu_plugin_tb_n_insns(tb);
    uint64_t pc = qemu_plugin_tb_vaddr(tb) & 0xffffffff;
    uint64_t idx = pc >= 0xc0000000 && pc < 0xc0000000 + 4ull * N ? (pc - 0xc0000000) / 4 : 0xffffffff;
    qemu_plugin_register_vcpu_tb_exec_cb(tb, tb_exec, QEMU_PLUGIN_CB_NO_REGS, (void *)(uintptr_t)(idx << 16 | n));
    if (idx == 0xffffffff) return;
    for (i = 0; i < n; i++) {
        struct qemu_plugin_insn *in = qemu_plugin_tb_get_insn(tb, i);
        qemu_plugin_register_vcpu_mem_cb(in, mem, QEMU_PLUGIN_CB_NO_REGS, QEMU_PLUGIN_MEM_RW,
            (void *)(uintptr_t)((qemu_plugin_insn_vaddr(in) - 0xc0000000) / 4));
    }
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id, const qemu_info_t *info, int argc, char **argv)
{
    int fd;
    if (argc != 1 || strncmp(argv[0], "out=", 4)) return -1;
    fd = open(argv[0] + 4, O_RDWR | O_CREAT | O_TRUNC, 0600);
    if (fd < 0 || ftruncate(fd, sizeof(*s))) return -1;
    s = mmap(NULL, sizeof(*s), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (s == MAP_FAILED) return -1;
    qemu_plugin_register_vcpu_tb_trans_cb(id, trans);
    return 0;
}
