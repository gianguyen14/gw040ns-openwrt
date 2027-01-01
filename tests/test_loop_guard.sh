#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# scripts/loop-guard.sh against made-up port counters
set -u; cd "$(dirname "$0")/.."; . tests/ash.sh
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0; mkdir "$T/bin"
is() { if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1: '$2', not '$3'"; bad=$((bad + 1)); fi; }
# prints what "nft list table" prints on the modem
cat > "$T/bin/nft" <<X
#!/bin/sh
case "\$1" in
-f) cat > $T/table ;;
list) [ -s $T/table ] || exit 1
	echo "table netdev loop_guard {"
	for p in lan1 lan2 lan3 lan4; do printf '\tchain %s {\n\t\ttype filter hook ingress device "%s" priority -500; policy accept;\n\t\tether daddr & 01:00:00:00:00:00 == 01:00:00:00:00:00 counter packets %s bytes 99\n\t}\n' \$p \$p \$(cat $T/\$p); done; echo "}" ;;
esac
X
# one second: a looped pair counts up only while neither of the two is down
cat > "$T/bin/sleep" <<X
#!/bin/sh
echo \$((\$(cat $T/clock) + 1)) > $T/clock
for p in lan1 lan2 lan3 lan4; do
	s=\$(cat $T/s_\$p); [ ! -e $T/down_lan2 ] && [ ! -e $T/down_lan4 ] || s=0
	echo \$((\$(cat $T/\$p) + s)) > $T/\$p
done
X
printf '#!/bin/sh\necho "$3 $4" >> %s/ip\n[ $4 = up ] && rm -f %s/down_$3 || : > %s/down_$3\n' "$T" "$T" "$T" > "$T/bin/ip"
printf '#!/bin/sh\n:\n' > "$T/bin/logger"; chmod +x "$T"/bin/*
sed "s,< /proc/uptime,< $T/clock," scripts/loop-guard.sh > "$T/g.sh"; grep -q "$T/clock" "$T/g.sh" || exit 1
go() { # rounds rate2 rate4
	rm -f "$T"/down_* ; : > "$T/ip"; echo 100 > "$T/clock"
	for p in lan1 lan2 lan3 lan4; do echo 0 > "$T/$p"; echo 20 > "$T/s_$p"; done; echo $2 > "$T/s_lan2"; echo $3 > "$T/s_lan4"
	PATH="$T/bin:$PATH" ROUNDS=$1 HOLD=10 $SH "$T/g.sh" run > "$T/out" 2>&1; ip=$(tr '\n' ';' < "$T/ip"); }
go 9 85000 85000; is "loop lan2-lan4: one port goes down, once" "$ip" "lan4 down;"
go 20 85000 85000; is "still there after the wait: tried, down again" "$ip" "lan4 down;lan4 up;lan4 down;"
go 20 4000 300; is "busy but below the limit: nothing" "$ip" ""
go 1 85000 85000; is "one look is not enough" "$ip" ""
is "no errors" "$(grep -c 'line\|not found\|arith' "$T/out")" 0
go 9 85000 85000; grep -q 'device lan4 priority' "$T/table"; is "a counter on each port" "$?" 0
echo "RESULT: $bad failed"; [ "$bad" = 0 ]
