#!/bin/sh
# v1.3.0: "Hardware flow offloading" can be taken away and set again without a restart.
# Replaces three scripts, and loop-guard.sh if it is installed. Undo: sh tick.sh undo
U=https://raw.githubusercontent.com/gianguyen14/gw040ns-openwrt/download/v1.3.0-rc4
L="usr/sbin/gw040ns-accel usr/sbin/gw040ns-hwnat etc/init.d/gw040ns-hwnat"
if [ "$1" = undo ]; then for f in $L; do cp -p /rom/$f /$f.new && mv /$f.new /$f || exit 1; done; sync; echo "DA TRA LAI BAN CU"; exit 0; fi
grep -q '^BUILD=v1.3.0$' /usr/sbin/gw040ns-accel || { echo "LOI: chi danh cho v1.3.0"; exit 1; }
mkdir -p /tmp/tick && cd /tmp/tick || exit 1
for f in $L; do n=$(echo $f | tr / _); rm -f $n; wget -q -T 20 -O $n $U/$n || { echo "LOI: khong tai duoc $n, chua doi gi"; exit 1; }; done
rm -f loop-guard.sh; wget -q -T 20 -O loop-guard.sh $U/loop-guard.sh || { echo "LOI: khong tai duoc loop-guard.sh, chua doi gi"; exit 1; }
sha256sum -c >/dev/null 2>&1 <<E || { echo "LOI: file tai ve sai, chua doi gi"; exit 1; }
aff019d3fc11360df150b330cc685ba950333dd8852fc783e7916d6892294b6d  usr_sbin_gw040ns-accel
fe025c47e20323949bcbc605ab6578d5a06b62d399af88a3036571320d78e2b3  usr_sbin_gw040ns-hwnat
35dac12640b3548e36492df6e47c6a046ef70b05296a40bd2f5516f1c9ca76b1  etc_init.d_gw040ns-hwnat
a849beb66d60441960b2eafc230724db7a5bbca461464765305065b9a98a142c  loop-guard.sh
E
# a new file each: the old ones may be running
for f in $L; do cp $(echo $f | tr / _) /$f.new && chmod 755 /$f.new && mv /$f.new /$f || { echo "LOI: khong ghi duoc $f"; exit 1; }; done
# the two that run all the time start over with the new files; nothing is switched off
[ ! -e /var/run/gw040ns-accel/watch ] || /etc/init.d/gw040ns-trial restart
if [ -e /etc/loop-guard.sh ]; then cp loop-guard.sh /etc/loop-guard.sh.new && mv /etc/loop-guard.sh.new /etc/loop-guard.sh && /etc/init.d/loop-guard restart; fi
sync; echo "DA VA XONG"
