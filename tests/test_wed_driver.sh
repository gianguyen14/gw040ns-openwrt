#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs the real airoha_wed.c in userspace against a register model: gate,
# register values, reset, detach, allocation failures, engines that do not stop.
# Needs three headers of Linux 6.18: LINUX_SRC, or downloaded.
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
M=drivers/net/ethernet/mediatek
mkdir -p "$T/k/$M" "$T/k/include/linux/soc/mediatek" "$T/i/linux/soc/mediatek" "$T/i/linux/mfd"
for f in $M/mtk_wed.h $M/mtk_wed_regs.h include/linux/soc/mediatek/mtk_wed.h; do
	if [ -n "${LINUX_SRC:-}" ] && ! grep -q WED_COMMON "$LINUX_SRC/$f"; then cp "$LINUX_SRC/$f" "$T/k/$f"
	else curl -fsSL -m 60 "https://raw.githubusercontent.com/gregkh/linux/v6.18/$f" -o "$T/k/$f"; fi
done
python3 - "$T" <<'PY'
import glob, re, subprocess, sys
t = open(glob.glob("overlay/target/linux/airoha/patches-6.18/950-43-*")[0]).read()
for f in ("drivers/net/ethernet/mediatek/mtk_wed.h", "include/linux/soc/mediatek/mtk_wed.h"):
    m = re.search(r"^--- a/%s.*?(?=^--- |\Z)" % re.escape(f), t, re.M | re.S)
    subprocess.run(["patch", "-s", sys.argv[1] + "/k/" + f], input=m[0], text=True, check=True)
PY
for h in kernel platform_device slab module bitfield dma-mapping skbuff mfd/syscon of_platform pci of_address \
	debugfs io regmap netdevice pci rcupdate mutex of; do echo '#include "shim.h"' >"$T/i/linux/$h.h"; done
cp "$T/k/include/linux/soc/mediatek/mtk_wed.h" "$T/i/linux/soc/mediatek/"
mkdir -p "$T/d/airoha" "$T/d/mediatek"; cp "$T/k/$M/"*.h "$T/d/mediatek/"
cp overlay/target/linux/airoha/files/drivers/net/ethernet/airoha/airoha_wed.[ch] tests/wed/* "$T/d/airoha/"
printf '#pragma once\nstruct airoha_eth;\nvoid airoha_ppe_en7523_wdma_drop(struct airoha_eth *eth, int wdma_idx, int wcid);\n' >"$T/d/airoha/airoha_eth.h"
gcc -std=gnu11 -g -O1 -Wall -Wno-unused-function -Wno-unused-value -Wno-unused-variable -Wno-unused-but-set-variable -fsanitize=address,undefined -fno-sanitize-recover=undefined \
	-I"$T/i" -I"$T/d/airoha" "$T/d/airoha/model.c" -o "$T/wed"
ASAN_OPTIONS=detect_leaks=0 "$T/wed"
echo "[PASS] EN7523 WED driver lifecycle"
