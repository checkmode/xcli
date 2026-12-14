#!/bin/sh
# Executed by PID 1 inside an isolated initramfs with only loopback.
set -eu
test "$$" = 1 && test "$(ls /sys/class/net)" = lo || exit 2
for m in sch_netem sch_prio cls_u32; do insmod "/$m.ko"; done
export LD_LIBRARY_PATH=/ssdeps:/usr/local/lib
/sbin/tc qdisc add dev lo root handle 1: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
priority=1
for port in 18443 18444; do
    band=$((priority+1))
    /sbin/tc qdisc add dev lo parent 1:"$band" handle "${band}0:" netem delay 20ms limit 4096
    for dir in sport dport; do
        /sbin/tc filter add dev lo parent 1: protocol ip prio "$priority" u32 \
            match ip protocol 6 0xff match ip "$dir" "$port" 0xffff flowid 1:"$band"
    done
    priority=$((priority+1))
done
python3 -B /tests/rewrite/hy2_mihomo_mixed.py /binlab/stock /lab/mihomo "$arm" "$seed"
/sbin/tc -s qdisc show dev lo
