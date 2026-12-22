#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# The status of every block in the in-memory bad block table, with 32-bit words: the
# expressions of the kernel before and after patch 963.
set -euo pipefail
cd "$(dirname "$0")/.."
P=overlay/target/linux/airoha/patches-6.18/963-mtd-nand-bbt-clear-old-status-across-words.patch
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
old=$(sed -n 's/^-\tpos\[0\] \(&= .*\)$/pos[0] \1/p' "$P"); new=$(sed -n 's/^+\tpos\[0\] \(&= .*\)$/pos[0] \1/p' "$P")
[ -n "$old" ] && [ -n "$new" ]
cat >"$T/t.c" <<EOF
#include <stdint.h>
#include <stdio.h>
#define BITS 32
/* ARM: a shift by 32 or more, also a negative one, gives 0 */
static uint32_t shr(uint32_t v, unsigned n) { n &= 255; return n > 31 ? 0 : v >> n; }
#define GENMASK(h, l) ((uint32_t)(~0u << (l)) & shr(~0u, BITS - 1 - (h)))
static uint32_t c[97];
static void set(unsigned entry, uint32_t val)
{
	unsigned bits_per_block = 3, offs = entry * 3 % BITS; uint32_t *pos = c + entry * 3 / BITS;
	MASK;
	pos[0] |= val << offs;
	if (bits_per_block + offs > BITS) {
		unsigned rbits = bits_per_block + offs - BITS;
		pos[1] &= ~GENMASK(rbits - 1, 0);
		pos[1] |= val >> (bits_per_block - rbits);
	}
}
static uint32_t get(unsigned entry)
{
	unsigned offs = entry * 3 % BITS; uint32_t *pos = c + entry * 3 / BITS, s = pos[0] >> offs;
	if (3 + offs > BITS) s |= pos[1] << (BITS - offs);
	return s & 7;
}
int main(void)
{
	int bad = 0;
	for (unsigned s = 0; s < 5; s++) {
		for (unsigned e = 0; e < 1024; e++) set(e, 1);
		for (unsigned e = 0; e < 1024; e++) set(e, s);
		for (unsigned e = 0; e < 1024; e++) bad += get(e) != s;
	}
	printf("%d\n", bad);
	return 0;
}
EOF
for v in old new; do gcc -w -O1 "-DMASK=${!v}" "$T/t.c" -o "$T/$v"; echo "$v: $("$T/$v") wrong of 5120"; done
[ "$("$T/old")" != 0 ] && [ "$("$T/new")" = 0 ]
echo "[PASS] bad block table: every status is stored in every block"
