#!/bin/sh
# v1.3.0: "Hardware flow offloading" can be taken away and set again without a restart.
# Replaces three scripts, nothing else. Undo: sh tick.sh undo
U=https://raw.githubusercontent.com/gianguyen14/gw040ns-openwrt/download/v1.3.0-rc4
L="usr/sbin/gw040ns-accel usr/sbin/gw040ns-hwnat etc/init.d/gw040ns-hwnat"
if [ "$1" = undo ]; then for f in $L; do cp -p /rom/$f /$f.new && mv /$f.new /$f || exit 1; done; sync; echo "DA TRA LAI BAN CU"; exit 0; fi
grep -q '^BUILD=v1.3.0$' /usr/sbin/gw040ns-accel || { echo "LOI: chi danh cho v1.3.0"; exit 1; }
mkdir -p /tmp/tick && cd /tmp/tick || exit 1
for f in $L; do n=$(echo $f | tr / _); rm -f $n; wget -q -T 20 -O $n $U/$n || { echo "LOI: khong tai duoc $n, chua doi gi"; exit 1; }; done
sha256sum -c >/dev/null 2>&1 <<E || { echo "LOI: file tai ve sai, chua doi gi"; exit 1; }
6686ade3a48bc44fbbf5e597eec5027f98d4247f6364c42c1ae94d7fadaeb3ad  usr_sbin_gw040ns-accel
fe025c47e20323949bcbc605ab6578d5a06b62d399af88a3036571320d78e2b3  usr_sbin_gw040ns-hwnat
35dac12640b3548e36492df6e47c6a046ef70b05296a40bd2f5516f1c9ca76b1  etc_init.d_gw040ns-hwnat
E
# a new file each: the old ones may be running
for f in $L; do cp $(echo $f | tr / _) /$f.new && chmod 755 /$f.new && mv /$f.new /$f || { echo "LOI: khong ghi duoc $f"; exit 1; }; done
sync; echo "DA VA XONG"
