#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Unit tests for optional Layout H /mnt/ext data partition (gw040ns-extdata)
set -eu

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
INIT="$REPO_DIR/overlay/target/linux/airoha/en7523/base-files/etc/init.d/gw040ns-extdata"
CLI="$REPO_DIR/overlay/target/linux/airoha/en7523/base-files/usr/sbin/gw040ns-extdata"

sh -n "$INIT"
sh -n "$CLI"

# Invariants: default off, late userspace START=95, no preinit/extroot/pivot,
# exact 28 MiB size guard, fail-soft boot behavior
grep -q '^START=95$' "$INIT"
grep -q 'gw040ns-extdata.enabled' "$INIT"
grep -q 'continuing boot normally without /mnt/ext' "$INIT"
grep -q 'EXPECTED_SZ=29360128' "$CLI"
grep -q 'MNT="/mnt/ext"' "$CLI"
! grep -q 'pivot_root\|fopivot\|extroot' "$INIT" "$CLI"

# Verify no preinit extroot hook remains
[ ! -e "$REPO_DIR/overlay/target/linux/airoha/en7523/base-files/lib/preinit/82_gw040ns_extroot" ]

echo "[PASS] Layout H /mnt/ext data partition safety invariants verified"

# A service with its program on /mnt/ext starts again after the mount; nobody else does
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; mkdir "$T/d"
svc() { printf '#!/bin/sh\n%s\ncase $1 in enabled) exit %s ;; *) echo "%s $1" >> %s/calls; exit %s ;; esac\n' "$2" "$3" "$1" "$T" "$4" > "$T/d/$1"; chmod +x "$T/d/$1"; }
svc adblock 'PROG=/mnt/ext/bin/x' 0 0; svc broken 'PROG=/mnt/ext/bin/y' 0 1; svc off 'PROG=/mnt/ext/bin/z' 1 0
svc other 'PROG=/usr/bin/x' 0 0; svc remark '# not /mnt/ext/bin' 0 0; svc gw040ns-extdata 'X=/mnt/ext/' 0 0
sed 's#/etc/gw040ns-extdata.enabled#'"$T"'/on#; s#/usr/sbin/gw040ns-extdata#'"$T"'/cli#' "$INIT" > "$T/init"
go() { : > "$T/calls"; printf '#!/bin/sh\nexit %s\n' "$1" > "$T/cli"; chmod +x "$T/cli"; GW040NS_INITD="$T/d" sh -eu -c 'logger() { :; }; . "$1"; start' x "$T/init"; tr '\n' ';' < "$T/calls"; }
[ "$(go 0)" = "" ]
: > "$T/on"
[ "$(go 0)" = "adblock restart;broken restart;" ]
[ "$(go 1)" = "" ]
echo "[PASS] services on /mnt/ext start after the mount, only the enabled ones"
