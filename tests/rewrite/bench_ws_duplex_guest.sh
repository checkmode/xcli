#!/bin/sh
# PID 1 in the disposable initramfs sources this file after mounting proc and sys.
set -eu
test "$$" = 1 && test "$(ls /sys/class/net)" = lo || exit 2
insmod /sch_tbf.ko
ip link set lo mtu 1500
echo "mtu $(cat /sys/class/net/lo/mtu)"
case "$rep" in
    0) order="fifo down fair both" ;;
    1) order="down both fifo fair" ;;
    2) order="both fair down fifo" ;;
    3) order="fair fifo both down" ;;
    *) exit 2 ;;
esac
for policy in $order; do
    /sbin/tc qdisc add dev lo root handle 1: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
    for lane in 2 3; do
        field=dport
        if [ "$lane" = 3 ]; then field=sport; fi
        /sbin/tc filter add dev lo parent 1: protocol ip prio "$lane" u32 match ip "$field" 18443 0xffff flowid 1:"$lane"
        /sbin/tc qdisc add dev lo parent 1:"$lane" handle "${lane}0:" netem delay 20ms loss 0.25%
        /sbin/tc qdisc add dev lo parent "${lane}0:1" handle "${lane}1:" tbf rate 100mbit burst 96kb limit 4194304
        case "$policy-$lane" in
            fair-*) set -- fq_codel limit 1000 flows 1024 target 5ms interval 10s noecn ;;
            down-3|both-*) set -- fq_codel limit 1000 flows 1024 target 5ms interval 100ms noecn ;;
            *) set -- pfifo limit 1000 ;;
        esac
        /sbin/tc qdisc add dev lo parent "${lane}1:1" handle "${lane}2:" "$@"
    done
    python3 -B /bench_ws_duplex.py /lab "$rep" "$policy" ${smoke:-}
    /sbin/tc qdisc del dev lo root handle 1:
done
echo FINISHED
