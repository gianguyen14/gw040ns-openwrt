#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Compile & validate both GW040-NS Device Trees (production & R7/R8 RAM-boot)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DTS_DIR="$REPO_DIR/overlay/target/linux/airoha/dts"
TMP_DIR="$(mktemp -d /tmp/gw040ns-dts-test.XXXXXX)"
trap 'rm -rf "$TMP_DIR"' EXIT

# Locate kernel dt-bindings include directory (OpenWrt build_dir if present, else minimal stubs for CI)
INC_DIR=""
for cand in \
	"${LINUX_SRC:-}/include" \
	"$REPO_DIR/../openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-6.18.54/include" \
	"$REPO_DIR/openwrt/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_en7523/linux-6.18.54/include"; do
	if [ -f "$cand/dt-bindings/clock/en7523-clk.h" ]; then
		INC_DIR="$cand"
		break
	fi
done

if [ -z "$INC_DIR" ]; then
	echo "[INFO] Full kernel include dir not present; creating minimal dt-bindings header stubs for standalone CI DTS check"
	INC_DIR="$TMP_DIR/include"
	mkdir -p "$INC_DIR/dt-bindings/clock" "$INC_DIR/dt-bindings/reset" "$INC_DIR/dt-bindings/gpio" \
		"$INC_DIR/dt-bindings/input" "$INC_DIR/dt-bindings/leds" "$INC_DIR/dt-bindings/interrupt-controller"
	cat > "$INC_DIR/dt-bindings/clock/en7523-clk.h" <<'EOF'
#define EN7523_CLK_SLIC 0
#define EN7523_CLK_PCM 1
#define EN7523_CLK_PCIE 2
#define EN7523_CLK_XSI 3
#define EN7523_CLK_CRYPTO 4
#define EN7523_CLK_EMMC 5
#define EN7523_CLK_SPI 6
#define EN7523_CLK_BUS 7
EOF
	cat > "$INC_DIR/dt-bindings/reset/airoha,en7523-reset.h" <<'EOF'
#define EN7523_FE_RST 0
#define EN7523_FE_PDMA_RST 1
#define EN7523_FE_QDMA_RST 2
#define EN7523_DUAL_HSI0_MAC_RST 3
#define EN7523_DUAL_HSI1_MAC_RST 4
#define EN7523_HSI_MAC_RST 5
#define EN7523_GDMP_RST 6
#define EN7523_GSW_RST 7
#define EN7523_XPON_PHY_RST 8
#define EN7523_XPON_MAC_RST 9
#define EN7523_PCIE0_RST 10
#define EN7523_PCIE1_RST 11
#define EN7523_PCIE_HB_RST 12
EOF
	cat > "$INC_DIR/dt-bindings/gpio/gpio.h" <<'EOF'
#define GPIO_ACTIVE_HIGH 0
#define GPIO_ACTIVE_LOW 1
EOF
	cat > "$INC_DIR/dt-bindings/input/input.h" <<'EOF'
#define KEY_RESTART 0x198
#define KEY_WPS_BUTTON 0x211
#define KEY_RFKILL 247
EOF
	cat > "$INC_DIR/dt-bindings/leds/common.h" <<'EOF'
#define LED_COLOR_ID_RED 1
#define LED_COLOR_ID_GREEN 2
#define LED_FUNCTION_POWER "power"
#define LED_FUNCTION_WAN_ONLINE "wan-online"
EOF
	cat > "$INC_DIR/dt-bindings/interrupt-controller/irq.h" <<'EOF'
#define IRQ_TYPE_NONE 0
#define IRQ_TYPE_EDGE_RISING 1
#define IRQ_TYPE_EDGE_FALLING 2
#define IRQ_TYPE_EDGE_BOTH 3
#define IRQ_TYPE_LEVEL_HIGH 4
#define IRQ_TYPE_LEVEL_LOW 8
EOF
	cat > "$INC_DIR/dt-bindings/interrupt-controller/arm-gic.h" <<'EOF'
#include <dt-bindings/interrupt-controller/irq.h>
#define GIC_SPI 0
#define GIC_PPI 1
#define GIC_CPU_MASK_SIMPLE(num) (((1 << (num)) - 1) << 8)
EOF
fi

compile_and_check() {
	local dts="$1"
	local mode="$2"
	local pp="$TMP_DIR/$(basename "$dts").pp"
	local dtb="$TMP_DIR/$(basename "$dts").dtb"
	local decomp="$TMP_DIR/$(basename "$dts").decomp.dts"

	cpp -nostdinc -I"$DTS_DIR" -I"$INC_DIR" -undef -x assembler-with-cpp "$dts" "$pp"
	dtc -I dts -O dtb -o "$dtb" "$pp" 2>"$TMP_DIR/dtc.err"
	dtc -I dtb -O dts -o "$decomp" "$dtb" 2>/dev/null

	python3 - "$decomp" "$mode" <<'PY'
import re, sys
dts = open(sys.argv[1]).read()
mode = sys.argv[2]

assert "openwrt,fit-offset = <0x100>;" in dts
assert "0x6dc0000 0x200000" in dts
assert "0x6fc0000 0x20000" in dts
assert "0x140477 0x200" in dts
assert "0x1fb60000 0x10000" in dts
assert "0x1fb60000 0x8000" not in dts
assert 'compatible = "airoha,en7523-thermal";' in dts
assert 'type = "critical";' not in dts

protected = [
    "partition@0", "partition@80000", "partition@c0000",
    "partition@3cc0000", "partition@3dc0000", "partition@47c0000",
    "partition@6dc0000", "partition@7000000",
]
if mode == "ramboot":
    protected += ["partition@1ec0000", "partition@51c0000", "partition@6fc0000"]

for part in protected:
    m = re.search(rf"{part}\s*\{{[^}}]+\}}", dts)
    assert m and "read-only;" in m.group(0), f"{part} MUST be read-only in {mode} DTB!"

if mode == "ramboot":
    for node in ("xmac@1fb60000", "phy@1faf0000", "lddla@70", "pcie@1fa91000", "pcie@1fa92000"):
        m = re.search(rf"{node}\s*\{{(.*?)\n\t?\}};", dts, re.S)
        assert m and 'status = "disabled";' in m.group(1), f"{node} MUST be disabled in ramboot DTB!"
PY
	echo "[PASS] DTS compiled & safety-verified: $(basename "$dts") ($mode)"
}

compile_and_check "$DTS_DIR/en7523-vnpt-gw040ns.dts" "production"
compile_and_check "$DTS_DIR/en7523-vnpt-gw040ns-ramboot.dts" "ramboot"
