#!/bin/sh
# Sourced by PID 1 only, never on the host.
set -eu
test "$$" = 1 && test "$(ls /sys/class/net)" = lo || exit 2
echo "mtu $(cat /sys/class/net/lo/mtu)"
case "$rep" in
    0|2) order="shared separate" ;;
    1|3) order="separate shared" ;;
    *) exit 2 ;;
esac
for policy in $order; do
    /sbin/tc qdisc add dev lo root handle 1: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
    /sbin/tc qdisc add dev lo parent 1:2 handle 20: netem delay 20ms loss 0.25% rate 100mbit
    down=2
    if [ "$policy" = separate ]; then
        /sbin/tc qdisc add dev lo parent 1:3 handle 30: netem delay 20ms loss 0.25% rate 100mbit
        down=3
    fi
    /sbin/tc filter add dev lo parent 1: protocol ip prio 1 u32 match ip dport 18443 0xffff flowid 1:2
    /sbin/tc filter add dev lo parent 1: protocol ip prio 2 u32 match ip sport 18443 0xffff flowid 1:"$down"
    python3 -B /bench_ws_duplex.py /lab "$rep" "$policy"
    /sbin/tc qdisc del dev lo root handle 1:
done
echo FINISHED
