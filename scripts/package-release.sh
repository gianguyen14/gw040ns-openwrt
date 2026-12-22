#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Offline release artifact packager: validates filenames, excludes subdirectories,
# generates NUL-safe SHA256SUMS, and verifies checksums fail-closed.
set -euo pipefail

RELEASE_DIR="${1:?Usage: package-release.sh <release_dir>}"

if [ ! -d "$RELEASE_DIR" ]; then
    echo "Release directory not found: $RELEASE_DIR" >&2
    exit 1
fi

cd "$RELEASE_DIR"
rm -f SHA256SUMS

mapfile -d '' -t FILES < <(find . -maxdepth 1 -type f ! -name 'SHA256SUMS' -printf '%P\0' | LC_ALL=C sort -z)
if [ "${#FILES[@]}" -eq 0 ]; then
    echo "No release artifacts found in $RELEASE_DIR" >&2
    exit 1
fi

for f in "${FILES[@]}"; do
    case "$f" in
        *#* | *$'\n'*)
            echo "Unsupported filename in release artifacts (contains '#' or newline): $f" >&2
            exit 1
            ;;
    esac
done

sha256sum -- "${FILES[@]}" > SHA256SUMS
sha256sum -c SHA256SUMS
