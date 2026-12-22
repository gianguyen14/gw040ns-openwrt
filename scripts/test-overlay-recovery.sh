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
for f in libfstools.h mount.c overlay.c common.h volume.h; do
    cp "$SRC/libfstools/$f" "$TMP/fixed/libfstools/"
done
(cd "$TMP/fixed" && patch --fuzz=0 -p1 < "$ROOT/overlay/package/system/fstools/patches/900-fstools-overlay-mount-error-recovery.patch")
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
