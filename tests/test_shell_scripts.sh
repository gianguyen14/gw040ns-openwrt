#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Syntax + mock sandbox tests for shell scripts, gw040ns-bootflag, and HDR2 platform.sh
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BDIR="$REPO_DIR/overlay/target/linux/airoha/en7523/base-files"
TMP_DIR="$(mktemp -d /tmp/gw040ns-sh-test.XXXXXX)"
trap 'rm -rf "$TMP_DIR"' EXIT

# 0. The image carries the newest gw040ns-validate (v1.3.0-rc1 and rc2 had the one of v1.2.0)
NEWEST="$(ls "$REPO_DIR"/scripts/gw040ns-validate-v*.sh | sort -V | tail -1)"
cmp "$NEWEST" "$BDIR/usr/sbin/gw040ns-validate"
echo "[PASS] gw040ns-validate in the image is $(basename "$NEWEST")"

# 1. POSIX sh -n / bash -n syntax validation across all scripts
for f in \
	"$REPO_DIR/scripts/apply-overlay.sh" \
	"$REPO_DIR/scripts/build.sh" \
	"$REPO_DIR/scripts/gw040ns-validate-v1.2.0.sh" \
	"$REPO_DIR/overlay/target/linux/airoha/base-files/lib/upgrade/platform.sh" \
	"$REPO_DIR/upstream/series/05-dual-slot-sysupgrade/platform-gw040ns.sh" \
	"$BDIR/etc/board.d/02_network" \
	"$BDIR/etc/init.d/gw040ns-gpon" \
	"$BDIR/etc/uci-defaults/99_gw040ns_defaults" \
	"$BDIR/lib/preinit/81_gw040ns_overlay_guard" \
	"$BDIR/sbin/gw040ns-bootflag" \
	"$BDIR/sbin/gw040ns-wanport" \
	"$BDIR/usr/sbin/gw040ns-gpon-guard" \
	"$BDIR/usr/sbin/gw040ns-validate" \
	"$BDIR/usr/sbin/gw040ns-ppe-diag" \
	"$REPO_DIR/tests/hw/h01-measure.sh" \
	"$REPO_DIR/tests/twin/guest_ppe_initfail_check.sh" \
	"$REPO_DIR/tests/test_guest_initfail.sh" \
	"$REPO_DIR/tests/test_h01_measure.sh"; do
	if head -n1 "$f" | grep -q 'bash'; then
		bash -n "$f"
	else
		sh -n "$f"
	fi
done
echo "[PASS] Syntax check passed for all 13 shell scripts"

# 2. Mock sandbox tests for gw040ns-bootflag
mkdir -p "$TMP_DIR/dev" "$TMP_DIR/sys/mtd8" "$TMP_DIR/bin"
if ! command -v hexdump >/dev/null 2>&1; then
	cat > "$TMP_DIR/bin/hexdump" <<'PYSHIM'
#!/usr/bin/env python3
import struct, sys
args = sys.argv[1:]
fmt = ""
nbytes = None
files = []
i = 0
while i < len(args):
    if args[i] == "-v":
        i += 1
    elif args[i] == "-e":
        fmt = args[i + 1]; i += 2
    elif args[i] == "-n":
        nbytes = int(args[i + 1]); i += 2
    else:
        files.append(args[i]); i += 1
data = open(files[0], "rb").read() if files else sys.stdin.buffer.read()
if nbytes is not None:
    data = data[:nbytes]
if "%02x" in fmt:
    sys.stdout.write("".join(f"{b:02x}" for b in data))
elif "%u" in fmt:
    vals = [str(struct.unpack("<I", data[j:j+4])[0]) for j in range(0, len(data) - (len(data) % 4), 4)]
    sys.stdout.write(" ".join(vals) + (" " if fmt.endswith(" ") else ""))
PYSHIM
	chmod +x "$TMP_DIR/bin/hexdump"
	export PATH="$TMP_DIR/bin:$PATH"
fi
# the crc32 of busybox: standard input, eight digits
cat > "$TMP_DIR/bin/crc32" <<'PYSHIM'
#!/usr/bin/env python3
import sys, zlib
print("%08x" % zlib.crc32(sys.stdin.buffer.read()))
PYSHIM
chmod +x "$TMP_DIR/bin/crc32"
export PATH="$TMP_DIR/bin:$PATH"
cat > "$TMP_DIR/proc_mtd" <<'EOF'
dev:    size   erasesize  name
mtd8: 00020000 00020000 "bootflag"
EOF
echo "/dev/root / squashfs ro 0 0" > "$TMP_DIR/proc_mounts"
echo "0x06fc0000" > "$TMP_DIR/sys/mtd8/offset"
echo "0x400" > "$TMP_DIR/sys/mtd8/flags"

# Initialize mock 128 KiB eraseblock with '1' + 0xff tail
python3 - "$TMP_DIR/dev/mtd8" <<'PY'
import sys
open(sys.argv[1], "wb").write(b"1" + b"\xff" * (131072 - 1))
PY

# Mock mtd write binary
cat > "$TMP_DIR/bin/mtd" <<EOF
#!/bin/sh
if [ "\$1" = "write" ]; then
	cp "\$2" "$TMP_DIR/dev/mtd8"
	exit 0
fi
exit 1
EOF
chmod +x "$TMP_DIR/bin/mtd"

export GW040NS_PROC_MTD="$TMP_DIR/proc_mtd"
export GW040NS_PROC_MOUNTS="$TMP_DIR/proc_mounts"
export GW040NS_SYS_MTD_DIR="$TMP_DIR/sys"
export GW040NS_DEV_DIR="$TMP_DIR/dev"
export GW040NS_MTD_BIN="$TMP_DIR/bin/mtd"
export GW040NS_RAMBOOT_MARKER="$TMP_DIR/no-such-ramboot-marker"

# 2a. Must refuse writes in RAM-boot mode
if GW040NS_RAMBOOT=1 sh "$BDIR/sbin/gw040ns-bootflag" stock >/dev/null 2>&1; then
	echo "[FAIL] gw040ns-bootflag MUST refuse write in RAM-boot mode!" >&2
	exit 1
fi
# 2b. Must refuse wrong offset
echo "0x06dc0000" > "$TMP_DIR/sys/mtd8/offset"
if sh "$BDIR/sbin/gw040ns-bootflag" stock >/dev/null 2>&1; then
	echo "[FAIL] gw040ns-bootflag MUST refuse wrong MTD offset!" >&2
	exit 1
fi
echo "0x06fc0000" > "$TMP_DIR/sys/mtd8/offset"
# 2c. Valid switch 1 -> 0 -> 1 must succeed and verify full 128 KiB
sh "$BDIR/sbin/gw040ns-bootflag" stock >/dev/null
[ "$(head -c 1 "$TMP_DIR/dev/mtd8")" = "0" ]
sh "$BDIR/sbin/gw040ns-bootflag" openwrt >/dev/null
[ "$(head -c 1 "$TMP_DIR/dev/mtd8")" = "1" ]
echo "[PASS] gw040ns-bootflag mock sandbox tests (RAM-boot guard, offset guard, 128 KiB RMW verify)"

# 3. Mock test for platform.sh HDR2 CRC32 checker (both overlay & upstream Series 05)
python3 - "$TMP_DIR/good.bin" "$TMP_DIR/badcrc.bin" "$TMP_DIR/nofit.bin" <<'PY'
import struct, sys, zlib
body = b"\xd0\x0d\xfe\xed" + b"A" * 1024
crc = (~zlib.crc32(body)) & 0xFFFFFFFF
hdr = bytearray(256)
struct.pack_into("<4sIII", hdr, 0, b"HDR2", 256, 256 + len(body), crc)
open(sys.argv[1], "wb").write(bytes(hdr) + body)

bad = bytearray(bytes(hdr) + body)
bad[300] ^= 0xFF
open(sys.argv[2], "wb").write(bad)
open(sys.argv[2].replace("badcrc", "short"), "wb").write((bytes(hdr) + body)[:-1])

nofit_body = b"\x00\x00\x00\x00" + b"A" * 1024
crc2 = (~zlib.crc32(nofit_body)) & 0xFFFFFFFF
hdr2 = bytearray(256)
struct.pack_into("<4sIII", hdr2, 0, b"HDR2", 256, 256 + len(nofit_body), crc2)
open(sys.argv[3], "wb").write(bytes(hdr2) + nofit_body)
PY

for psh in \
	"$REPO_DIR/overlay/target/linux/airoha/base-files/lib/upgrade/platform.sh" \
	"$REPO_DIR/upstream/series/05-dual-slot-sysupgrade/platform-gw040ns.sh"; do
	sh -c ". \"$psh\"; gw040ns_check_hdr2_image \"$TMP_DIR/good.bin\""
	# "! command" does not stop a script with set -e
	for bad in badcrc:mismatch nofit:FIT short:exceed\\\|invalid; do
		if out=$(sh -c ". \"$psh\"; gw040ns_check_hdr2_image \"$TMP_DIR/${bad%%:*}.bin\"" 2>&1); then
			echo "[FAIL] $psh accepts ${bad%%:*}.bin" >&2; exit 1
		fi
		echo "$out" | grep -q "${bad#*:}" || { echo "[FAIL] $psh, ${bad%%:*}.bin: $out" >&2; exit 1; }
	done
done
# without the applet nothing may pass
if PATH="${PATH#"$TMP_DIR/bin:"}" sh -c "crc32() { return 127; }; . \"$REPO_DIR/overlay/target/linux/airoha/base-files/lib/upgrade/platform.sh\"; gw040ns_check_hdr2_image \"$TMP_DIR/good.bin\"" 2>/dev/null; then
	echo "[FAIL] platform.sh accepts an image without a checksum" >&2; exit 1
fi
echo "[PASS] platform.sh HDR2+FIT+CRC32 verification (accepts valid, rejects bad CRC & missing FIT)"

# everything in Python must at least compile
for pyf in $(find "$REPO_DIR/scripts" "$REPO_DIR/tests" -name "*.py"); do
	python3 -I -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' "$pyf"
done
echo "[PASS] all Python files compile"
