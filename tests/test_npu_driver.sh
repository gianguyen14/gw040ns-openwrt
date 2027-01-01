#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Runs the real airoha_npu_en7523.c in user space against a stand-in NPU: boot,
# mailbox, receive rings, errors at every step, under ASan/UBSan.
set -euo pipefail
cd "$(dirname "$0")/.."
F=overlay/target/linux/airoha/files
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/i/linux/soc/airoha" "$T/i/linux/mfd" "$T/i/net/page_pool"
for h in bitfield delay dma-mapping etherdevice firmware interrupt io iopoll mfd/syscon module mutex netdevice of \
	of_platform of_reserved_mem platform_device regmap err types spinlock workqueue debugfs seq_file u64_stats_sync; do echo '#include "shim.h"' >"$T/i/linux/$h.h"; done
echo '#include "shim.h"' >"$T/i/net/page_pool/helpers.h"
cp "$F/include/linux/soc/airoha/en7523_npu.h" "$T/i/linux/soc/airoha/"
gcc -std=gnu11 -g -O1 -Wall -Wno-unused -fsanitize=address,undefined -fno-sanitize-recover=undefined \
	-Itests/npu -I"$T/i" -I"$F/drivers/net/ethernet/airoha" tests/npu/model.c -o "$T/npu"
ASAN_OPTIONS=detect_leaks=0 "$T/npu"
echo "[PASS] EN7523 NPU host driver"
# the values for the firmware are in the SCU at 0x1fb00000, not in the chip SCU
D=overlay/target/linux/airoha/dts/en7523-vnpt-gw040ns.dts
sed -n '/npu: npu@/,/};/p' "$D" | grep -q 'airoha,scu = <&scu_reg>;' && grep -A3 'scu_reg: ' "$D" | grep -q 'reg = <0x1fb00000 ' ||
	{ echo "FAIL the NPU node names another SCU"; exit 1; }
