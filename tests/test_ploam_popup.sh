#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# PLOAM duplicate filter against a signal loss: runs the real filter, LOS and
# Popup functions of airoha_ploam.c (overlay file plus patches) in userspace.
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
python3 - "$T" <<'PY'
import glob, re, subprocess, sys
T, F = sys.argv[1], "drivers/net/ethernet/airoha/airoha_ploam.c"
src = open("overlay/target/linux/airoha/files/" + F).read()
def patched(skip=None):
    open(T + "/f.c", "w").write(src)
    for p in sorted(glob.glob("overlay/target/linux/airoha/patches-6.18/*.patch")):
        if skip and skip in p:
            continue
        t = open(p).read()
        for m in re.finditer(r"^--- a/%s.*?(?=^--- |\Z)" % re.escape(F), t, re.M | re.S):
            subprocess.run(["patch", "-s", "-F0", T + "/f.c"], input=m[0], text=True, check=True)
    return open(T + "/f.c").read()
def fn(s, name):
    m = re.search(r"^(?:static )?(?:bool|void) %s\(.*?^}\n" % name, s, re.M | re.S)
    return m[0]
for out, skip in (("new", None), ("old", "950-45")):
    s = patched(skip)
    open("%s/%s.inc" % (T, out), "w").write("\n".join(
        fn(s, n) for n in ("ploam_filter_suppress", "handle_popup", "ploam_notify_los")))
PY
cat >"$T/t.c" <<'EOF'
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
typedef uint8_t u8; typedef uint32_t u32;
enum gpon_state { GPON_O4_RANGING = 4, GPON_O5_OPERATION, GPON_O6_POPUP };
#define PLOAM_ONU_BCAST 0xff
#define PLOAM_DOWN_RANGING_TIME 4
struct ploam_msg { u32 value[3]; };
struct ploam_priv { enum gpon_state state; u8 onu_id; struct ploam_msg dedup_prev;
	bool dedup_prev_valid; u32 dedup_same_cnt; };
static void ploam_set_state(struct ploam_priv *pp, enum gpon_state s) { pp->state = s; }
void ploam_notify_los(struct ploam_priv *pp);
#include INC
static void popup(struct ploam_priv *p)
{
	struct ploam_msg m = { { 0x050c0000, 0, 0 } };
	if (!ploam_filter_suppress(p, &m, 0x0c))
		handle_popup(p, 5);
}
int main(void)
{
	int early, stuck = 0;
	/* how many of the three copies the ONU sees before it notices the loss */
	for (early = 0; early < 3; early++) {
		struct ploam_priv p = { .state = GPON_O5_OPERATION, .onu_id = 5 };
		int i;
		for (i = 0; i < early; i++) popup(&p);
		ploam_notify_los(&p);
		for (; i < 3; i++) popup(&p);
		stuck += p.state != GPON_O5_OPERATION;
	}
	printf("%d of 3 cases stay in O6\n", stuck);
	return stuck;
}
EOF
for v in new old; do gcc -Wall -DINC="\"$v.inc\"" -I"$T" "$T/t.c" -o "$T/$v"; done
"$T/new"
if "$T/old"; then echo "FAIL: the control without 950-45 no longer shows the defect"; exit 1; fi
echo "[PASS] PLOAM Popup after a signal loss"
