#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Offline tests for scripts/package-release.sh (no GitHub Release API calls).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# 1. Empty directory fails closed
EMPTY_DIR="$TMP/empty"
mkdir -p "$EMPTY_DIR"
if bash "$ROOT/scripts/package-release.sh" "$EMPTY_DIR" 2>/dev/null; then
    echo "FAIL: empty dir should fail" >&2; exit 1
fi
echo "[PASS] 1. Empty release-assets fails closed"

# 2. Unsupported '#' filename fails closed
HASH_DIR="$TMP/hash_assets"
mkdir -p "$HASH_DIR"
printf 'x' > "$HASH_DIR/firmware#1.bin"
if bash "$ROOT/scripts/package-release.sh" "$HASH_DIR" 2>/dev/null; then
    echo "FAIL: '#' filename should fail" >&2; exit 1
fi
echo "[PASS] 2. Unsupported '#' filename rejected fail-closed"

# 3. Spaces in filenames, non-.bin artifacts, and subdirectory exclusion
ASSETS="$TMP/assets"
mkdir -p "$ASSETS/ignored_subdir"
printf 'bin-data' > "$ASSETS/fw image.bin"
printf 'tar-data' > "$ASSETS/patches.tar.gz"
printf 'ignore-me' > "$ASSETS/ignored_subdir/nested.txt"

bash "$ROOT/scripts/package-release.sh" "$ASSETS"
[ -s "$ASSETS/SHA256SUMS" ]

PY_BIN=""
for p in python3 python; do
    if command -v "$p" >/dev/null 2>&1 && "$p" -c "import sys" >/dev/null 2>&1; then
        PY_BIN="$p"
        break
    fi
done
"$PY_BIN" - "$ASSETS/SHA256SUMS" <<'PY'
import sys
names = [l.split(None, 1)[1].rstrip('\r\n').lstrip('*') for l in open(sys.argv[1], encoding='utf-8')]
assert names == ['fw image.bin', 'patches.tar.gz'], f'Unexpected SHA256SUMS entries: {names}'
PY
echo "[PASS] 3. NUL-safe SHA256SUMS matches regular files and excludes subdirectories"
