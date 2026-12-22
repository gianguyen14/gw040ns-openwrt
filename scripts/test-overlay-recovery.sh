#!/bin/sh
# Host-only fault injection for fstools 2aa16407fdedb3f1e1b915879f4d6772c5fe896c.
# Usage: sh scripts/test-overlay-recovery.sh /path/to/unpatched/fstools
# All mount and write operations used by the tested path are mocked.
set -eu
[ "$#" = 1 ] || { echo "Usage: $0 /path/to/unpatched/fstools" >&2; exit 2; }
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
SRC=$(CDPATH= cd -- "$1" && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT HUP INT TERM
mkdir -p "$TMP/fixed/libfstools" "$TMP/mocks/libubox"
cp "$SRC/mount_root.c" "$TMP/fixed/"
for f in libfstools.h mount.c overlay.c mtd.c common.h volume.h; do
    cp "$SRC/libfstools/$f" "$TMP/fixed/libfstools/"
done
for p in "$ROOT"/overlay/package/system/fstools/patches/*.patch; do
    # the unpatched tree of the second half: only 900
    case $p in */901-*) cp -r "$TMP/fixed" "$TMP/before";; esac
    (cd "$TMP/fixed" && patch --fuzz=0 -p1 < "$p")
done
cd "$TMP"
cat > mocks/libubox/blob.h <<'EOF'
#include <stdbool.h>

EOF
cat > mocks/libubox/list.h <<'EOF'
struct list_head { void *next, *prev; };

EOF
cat > mocks/libubox/ulog.h <<'EOF'
#include <stdio.h>
#define ULOG_ERR(...) fprintf(stderr, __VA_ARGS__)
#define ULOG_WARN(...) fprintf(stderr, __VA_ARGS__)
#define ULOG_NOTE(...) fprintf(stderr, __VA_ARGS__)
#define ULOG_INFO(...) fprintf(stderr, __VA_ARGS__)

EOF
cat > mocks/libubox/utils.h <<'EOF'
#include <stdlib.h>

EOF
cat > harness.c <<'EOF'
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <linux/magic.h>
#include <unistd.h>
#include "libfstools/libfstools.h"
#include "libfstools/volume.h"

static int fs_type, init_fail, jffs_fail, ram_fail, marker_fail, marker, missing;
static int jffs_mounts, ram_mounts, pivots, switches, volume_finds;
int fstools_main(int argc, char **argv);
static int init(struct volume *v) { return init_fail ? -EIO : 0; }
static int identify(struct volume *v) { return fs_type; }
static struct driver drv = { .init=init, .identify=identify };
static struct volume vol = { .drv=&drv, .blk="/dev/mtdblock6", .name="rootfs_data" };
struct volume *volume_find(char *name) { volume_finds++; return missing && !strcmp(name,"rootfs_data") ? NULL : &vol; }
char *get_var_from_file(const char *a, const char *b, char *c, int d) { return NULL; }
int mount_extroot(const char *path) { return -1; }
int mount_snapshot(struct volume *v) { abort(); }
char *find_mount_point(char *b, int root_only) { return NULL; }
int find_overlay_mount(char *o) { return 0; }
int find_filesystem(char *f) { return 0; }
int __wrap_statfs(const char *p, struct statfs *s) { s->f_type=SQUASHFS_MAGIC; return 0; }
int __wrap_mkdir(const char *p, mode_t m) { return 0; }
int __wrap_stat(const char *p, struct stat *s) { memset(s,0,sizeof(*s)); s->st_mode=S_IFDIR|0755; return 0; }
int __wrap_mount(const char *s,const char *t,const char *f,unsigned long fl,const void *d) {
 if(f && !strcmp(f,"jffs2")) { jffs_mounts++; if(jffs_fail){errno=EIO;return -1;} }
 if(f && !strcmp(f,"tmpfs")) { ram_mounts++; if(ram_fail){errno=ENOMEM;return -1;} }
 return 0;
}
int pivot_root(const char *n,const char *o) { pivots++; return 0; }
int __wrap_open(const char *p,int f,...) { assert(!strcmp(p,OVERLAY_RECOVERY_MARKER)); if(marker_fail){errno=ENOSPC;return -1;} marker=1;return 42; }
int __wrap_close(int fd) { assert(fd==42); return 0; }
int __wrap_access(const char *p,int mode) { if(!strcmp(p,OVERLAY_RECOVERY_MARKER)) return marker?0:-1; return -1; }
ssize_t __wrap_readlink(const char *p,char *b,size_t n) { assert(n>=1); b[0]='2';return 1; }
int __wrap_unlink(const char *p) { abort(); }
int __wrap_system(const char *p) { switches++; return 0; }
static int run(char *mode) { char *argv[]={"mount_root",mode,NULL};return fstools_main(2,argv); }
static void reset(void) { fs_type=FS_JFFS2;init_fail=jffs_fail=ram_fail=marker_fail=marker=missing=0;jffs_mounts=ram_mounts=pivots=switches=volume_finds=0; }
int main(void) {
 setenv("PREINIT","1",1);
 reset(); assert(run("start")==0 && jffs_mounts==1 && ram_mounts==0 && pivots==1 && !marker);puts("PASS healthy JFFS2");
 reset(); jffs_fail=1; assert(run("start")==0 && marker && ram_mounts==1 && pivots==1); int before=volume_finds; assert(run("done")==0 && volume_finds==before && !switches);puts("PASS JFFS2 EIO -> RAM; done skips flash");
 reset(); fs_type=-EIO; assert(run("start")==0 && marker && ram_mounts==1 && !jffs_mounts);puts("PASS identify error -> RAM");
 reset(); init_fail=1; assert(run("start")==0 && marker && ram_mounts==1);puts("PASS init error -> RAM");
 reset(); jffs_fail=1; ram_fail=1; assert(run("start")!=0 && marker && pivots==0);puts("PASS tmpfs failure propagated");
 reset(); jffs_fail=1; marker_fail=1; assert(run("start")!=0 && !marker && !ram_mounts);puts("PASS marker failure propagated");
 reset(); fs_type=FS_DEADCODE; assert(run("start")==0 && !marker && ram_mounts==1);puts("PASS normal first boot marker unchanged");
 reset(); missing=1; assert(run("start")==0 && marker && ram_mounts==1);puts("PASS missing data on SquashFS -> RAM");
 reset(); fs_type=FS_NONE; assert(run("start")==0 && !marker && ram_mounts==1);puts("PASS blank overlay unchanged");
}
EOF
CFLAGS="-I mocks -I fixed -ffunction-sections -fdata-sections -O0"
gcc $CFLAGS -Dmain=fstools_main -c fixed/mount_root.c -o start.o
gcc $CFLAGS -c fixed/libfstools/overlay.c -o overlay.o
gcc $CFLAGS -c fixed/libfstools/mount.c -o mount.o
gcc $CFLAGS harness.c start.o overlay.o mount.o -Wl,--gc-sections -Wl,--wrap=mount,--wrap=mkdir,--wrap=stat,--wrap=statfs,--wrap=open,--wrap=close,--wrap=access,--wrap=readlink,--wrap=unlink,--wrap=system -o harness
./harness

# Second half: does an overlay that only lost a marker survive? Real files in a
# sandbox, and a NAND partition in a file (4 blocks of 4 KiB). Built from the
# patched source and, as a control, from the source without patch 901.
cat > keep.c <<'EOF'
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <sys/ioctl.h>
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#include OVERLAY_C
#include MTD_C
static unsigned bad, oob[8];
int __wrap_ioctl(int fd, unsigned long req, void *arg) {
 if (req == MEMGETBADBLOCK) return bad >> (*(loff_t *)arg / 4096) & 1;
 if (req == MEMREADOOB) { struct mtd_oob_buf *o = arg; memcpy(o->ptr, &oob[o->start / 4096], 4); return 0; }
 return -1;
}
int __wrap_mount(const char *s, const char *t, const char *f, unsigned long fl, const void *d) { return 0; }
int __wrap_mkdir(const char *p, mode_t m) { return 0; }
int __wrap_open(const char *p, int f, ...) { return -1; }
int pivot_root(const char *n, const char *o) { return 0; }
char *get_var_from_file(const char *a, const char *b, char *c, int d) { return NULL; }
int mount_extroot(const char *path) { return -1; }
void volume_register_driver(struct driver *d) { }
char *find_mount_point(char *b, int r) { return NULL; }
int find_overlay_mount(char *o) { return 0; }
int find_filesystem(char *f) { return 0; }
static int identify_jffs2(struct volume *v) { return FS_JFFS2; }
static struct driver jdrv = { .identify = identify_jffs2 };
static struct volume jvol = { .drv = &jdrv, .blk = "/dev/mtdblock6", .name = "rootfs_data" };

static int kept(const char *state, int upper) {
 int r = 0;
 r |= system("rm -rf " SB "/tmp; mkdir -p " SB "/tmp/overlay/work; echo x > " SB "/tmp/overlay/sysupgrade.tgz");
 if (upper) r |= system("mkdir -p " SB "/tmp/overlay/upper/etc/config; echo mine > " SB "/tmp/overlay/upper/etc/config/network");
 if (state) r |= symlink(state, SB "/tmp/overlay/.fs_state");
 assert(!r);
 mount_overlay(&jvol);
 return access(SB "/tmp/overlay/upper/etc/config/network", F_OK) == 0;
}
static int ident(const unsigned char w[4][4], unsigned badmap, int type) {
 FILE *f = tmpfile(); struct mtd_volume p = { .chr = "x" };
 unsigned char blk[4096]; int i;
 for (i = 0; i < 4; i++) { memset(blk, 0xff, sizeof(blk)); memcpy(blk, w[i], 4); fwrite(blk, 1, sizeof(blk), f); }
 fflush(f); bad = badmap; p.fd = fileno(f); p.v.name = "rootfs_data"; p.v.type = type; p.v.size = 16384; p.v.block_size = 4096;
 i = mtd_volume_identify(&p.v); fclose(f);
 return i;
}
#define E {0xff,0xff,0xff,0xff}
#define J {0x85,0x19,0x01,0xe0}
#define D {0xde,0xad,0xc0,0xde}
#define X {0x12,0x34,0x56,0x78}
#define CHECK(name, cond) do { if (!(cond)) { bad_n++; puts("FAIL " name); } else puts("PASS " name); } while (0)
int main(int argc, char **argv) {
 int bad_n = 0;
 setbuf(stdout, NULL);
 CHECK("ready overlay is kept", kept("2", 1));
 CHECK("interrupted first setup is cleared", !kept("1", 1));
 CHECK("overlay without state is kept", kept(NULL, 1));
 CHECK("the state is repaired", fs_state_get(SB "/tmp/overlay") == FS_STATE_READY);
 kept(NULL, 0);
 CHECK("empty overlay starts as pending", fs_state_get(SB "/tmp/overlay") == FS_STATE_PENDING);
 CHECK("the saved configuration of an upgrade is kept", !access(SB "/tmp/overlay/sysupgrade.tgz", F_OK));
 memset(oob, 0xff, sizeof(oob));
 CHECK("jffs2 in the first block", ident((const unsigned char[4][4]){J,J,E,E}, 0, NANDFLASH) == FS_JFFS2);
 CHECK("end marker of a new image", ident((const unsigned char[4][4]){D,J,E,E}, 0, NANDFLASH) == FS_DEADCODE);
 CHECK("empty NAND volume", ident((const unsigned char[4][4]){E,E,E,E}, 0, NANDFLASH) == FS_NONE);
 CHECK("first block erased, data behind it", ident((const unsigned char[4][4]){E,E,J,E}, 0, NANDFLASH) == FS_JFFS2);
 oob[2] = 0x1985ffff;
 CHECK("only a clean marker behind it", ident((const unsigned char[4][4]){E,E,E,E}, 0, NANDFLASH) == FS_JFFS2);
 memset(oob, 0xff, sizeof(oob));
 CHECK("first block bad, jffs2 in the next", ident((const unsigned char[4][4]){X,J,E,E}, 1, NANDFLASH) == FS_JFFS2);
 CHECK("first block bad, new image", ident((const unsigned char[4][4]){X,D,E,E}, 1, NANDFLASH) == FS_DEADCODE);
 CHECK("magic in a bad block does not count", ident((const unsigned char[4][4]){E,J,E,E}, 2, NANDFLASH) == FS_NONE);
 CHECK("NOR is identified as before", ident((const unsigned char[4][4]){E,J,E,E}, 0, NORFLASH) == FS_NONE);
 return bad_n;
}
EOF
for t in fixed before; do
    # "/tmp/overlay" moves into the sandbox
    sed "s#\"/tmp/overlay\"#\"$TMP/$t.sb/tmp/overlay\"#" "$t/libfstools/overlay.c" > "$t/libfstools/ov_sb.c"
    gcc -I mocks -I "$t" -I "$t/libfstools" -O0 -w -ffunction-sections -fdata-sections \
        -DSB="\"$TMP/$t.sb\"" -DOVERLAY_C="\"$t/libfstools/ov_sb.c\"" -DMTD_C="\"$t/libfstools/mtd.c\"" \
        keep.c "$t/libfstools/mount.c" -Wl,--gc-sections -Wl,--wrap=mount,--wrap=mkdir,--wrap=open,--wrap=ioctl -o keep_$t
done
rc=0
./keep_fixed 2>/dev/null || rc=1
if ./keep_before > before.log 2>/dev/null; then
    echo "FAIL control: the source without 901 passes, the test proves nothing"; rc=1
else
    sed 's/^FAIL /control without 901 loses: /; /^PASS/d' before.log
fi
exit $rc
