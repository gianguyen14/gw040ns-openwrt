# SPDX-License-Identifier: GPL-2.0-or-later
# Sets SH for tests with stand-in tools in PATH. OpenWrt runs ash, but the busybox of
# Ubuntu takes its own rmmod, ip and ping before the ones in PATH: use sh there.
SH=sh; _t=$(mktemp -d)
printf '#!/bin/sh\necho mine\n' > "$_t/rmmod"; chmod +x "$_t/rmmod"
[ "$(PATH="$_t:$PATH" busybox sh -c rmmod 2>/dev/null)" != mine ] || SH="busybox sh"
rm -rf "$_t"; unset _t
echo "shell: $SH"
