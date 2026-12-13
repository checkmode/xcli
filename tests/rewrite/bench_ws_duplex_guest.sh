#!/bin/sh
# PID 1 in the disposable initramfs sources this file after mounting proc and sys.
set -eu
test "$$" = 1 && test "$(ls /sys/class/net)" = lo || exit 2
insmod /sch_tbf.ko
ip link set lo mtu 1500
echo "mtu $(cat /sys/class/net/lo/mtu)"
recovery=
bands=3
case "${experiment:-}" in
    downstream|upstream|limits) test -n "${sender:-}" || exit 2 ;;
esac
case "${experiment:-}" in
    reserve|upstream|downstream|limits)
        case "${sender:-}" in
            "") fallback=--reserve ;;
            cubic|bbr) fallback="--reserve --sender $sender" ;;
            *) exit 2 ;;
        esac ;;
esac
case "${experiment:-}" in
    cycleplain|cycleauto|cycleon|cycleoff|guard|guardloss|blackhole|fixed|reserve|upstream|downstream|limits)
        for module in inet_diag tcp_diag tcp_bbr; do insmod "/$module.ko"; done
        case "$experiment" in downstream|limits) insmod /sch_fq.ko ;; esac
        echo 3 > /proc/sys/net/ipv4/tcp_fastopen
        bands=4
        if [ "$experiment" != fixed ] && [ -n "${sender:-}" ]; then
            /ipfull route add local 127.0.0.3/32 dev lo table local src 127.0.0.1 congctl lock "$sender"
        fi ;;
esac
if [ "${experiment:-queues}" = cc ] || [ "${experiment:-queues}" = bbr ]; then
    for module in inet_diag tcp_diag tcp_bbr; do insmod "/$module.ko"; done
    recovery=--recovery
    if [ "$experiment" = bbr ]; then
        experiment=phases
        recovery="--recovery --bbr-listener"
    fi
fi
case "${experiment:-queues}-$rep" in
    cycleplain-[0123]) order="base-on" ;;
    cycleauto-[0123]) order="fast-guard-on" ;;
    cycleon-[0123]) order="fast-guard-on" ;;
    cycleoff-[0123]) order="fast-on" ;;
    limits-0|limits-2) order="hostfq-on fq-on" ;;
    limits-1|limits-3) order="fq-on hostfq-on" ;;
    downstream-0) order="fq-on fifo-on downaqm-on downflow-on" ;;
    downstream-1) order="fifo-on downflow-on fq-on downaqm-on" ;;
    downstream-2) order="downflow-on downaqm-on fifo-on fq-on" ;;
    downstream-3) order="downaqm-on fq-on downflow-on fifo-on" ;;
    upstream-0) order="fifo-on flow-on dual-on aqm-on" ;;
    upstream-1) order="flow-on aqm-on fifo-on dual-on" ;;
    upstream-2) order="aqm-on dual-on flow-on fifo-on" ;;
    upstream-3) order="dual-on fifo-on aqm-on flow-on" ;;
    recovery-0|recovery-2) order="clean-on loss-on"; recovery=--recovery ;;
    recovery-1|recovery-3) order="loss-on clean-on"; recovery=--recovery ;;
    reserve-0) order="base-off base-on warm-on warm-off" ;;
    reserve-1) order="base-on warm-off base-off warm-on" ;;
    reserve-2) order="warm-off warm-on base-on base-off" ;;
    reserve-3) order="warm-on base-off warm-off base-on" ;;
    guard-0|guard-2|guardloss-0|guardloss-2) order="fast-on fast-guard-on" ;;
    guard-1|guard-3|guardloss-1|guardloss-3) order="fast-guard-on fast-on" ;;
    blackhole-0|blackhole-2) order="base-on fast-on" ;;
    blackhole-1|blackhole-3) order="fast-on base-on" ;;
    fixed-0) order="base-off base-on fast-on fast-off" ;;
    fixed-1) order="base-on fast-off base-off fast-on" ;;
    fixed-2) order="fast-off fast-on base-on base-off" ;;
    fixed-3) order="fast-on base-off fast-off base-on" ;;
    cc-0) order="clean-cubic clean-bbr loss-bbr loss-cubic" ;;
    cc-1) order="clean-bbr loss-cubic clean-cubic loss-bbr" ;;
    cc-2) order="loss-cubic loss-bbr clean-bbr clean-cubic" ;;
    cc-3) order="loss-bbr clean-cubic loss-cubic clean-bbr" ;;
    phases-0) order="clean-off clean-on loss-on loss-off" ;;
    phases-1) order="clean-on loss-off clean-off loss-on" ;;
    phases-2) order="loss-off loss-on clean-on clean-off" ;;
    phases-3) order="loss-on clean-off loss-off clean-on" ;;
    queues-0) order="fifo down fair both" ;;
    queues-1) order="down both fifo fair" ;;
    queues-2) order="both fair down fifo" ;;
    queues-3) order="fair fifo both down" ;;
    *) exit 2 ;;
esac
for policy in $order; do
    case "$policy" in
        clean-*) loss=0% ;;
        *) loss=0.25% ;;
    esac
    case "${experiment:-}" in
        cycleplain|cycleauto|cycleon|cycleoff|blackhole|guardloss) bands=5 ;;
    esac
    case "${experiment:-}" in
        cycleplain|cycleauto|cycleon|cycleoff|guard|guardloss)
            export XCLI_LAB_TFO_GUARD=off
            if [ "$policy" = fast-guard-on ]; then export XCLI_LAB_TFO_GUARD=on; fi
            if [ "$experiment" = cycleauto ]; then export XCLI_LAB_TFO_GUARD=adaptive; fi
            if [ "$experiment" = cycleplain ]; then export XCLI_LAB_TFO_GUARD=plain; fi ;;
    esac
    /sbin/tc qdisc add dev lo root handle 1: prio bands "$bands" priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
    for lane in 2 3; do
        field=dport
        if [ "$lane" = 3 ]; then field=sport; fi
        /sbin/tc filter add dev lo parent 1: protocol ip prio "$lane" u32 match ip "$field" 18443 0xffff flowid 1:"$lane"
        /sbin/tc qdisc add dev lo parent 1:"$lane" handle "${lane}0:" netem delay 20ms loss "$loss"
        /sbin/tc qdisc add dev lo parent "${lane}0:1" handle "${lane}1:" tbf rate 100mbit burst 96kb limit 4194304
        case "$policy-$lane" in
            hostfq-on-3) set -- fq limit 10000 flow_limit 100 pacing ;;
            fq-on-3) set -- fq limit 1000 flow_limit 1000 pacing ;;
            downflow-on-3|flow-on-2|fair-*) set -- fq_codel limit 1000 flows 1024 target 5ms interval 10s noecn ;;
            downaqm-on-3|aqm-on-2|dual-on-*|down-3|both-*) set -- fq_codel limit 1000 flows 1024 target 5ms interval 100ms noecn ;;
            *) set -- pfifo limit 1000 ;;
        esac
        /sbin/tc qdisc add dev lo parent "${lane}1:1" handle "${lane}2:" "$@"
    done
    if [ "${experiment:-}" = cycleplain ] || [ "${experiment:-}" = cycleon ] || [ "${experiment:-}" = cycleoff ] || [ "${experiment:-}" = cycleauto ]; then
        /sbin/tc qdisc add dev lo parent 1:5 handle 50: netem loss 100%
    elif [ "$bands" = 5 ]; then
        # Synthetic loopback only. Drop expanded IPv4 SYNs with a TCP
        # header >=48 bytes (cached cookie), preserving normal retries.
        /sbin/tc filter add dev lo parent 1: protocol ip prio 1 u32 \
            match ip protocol 6 0xff match ip dport 19444 0xffff \
            match u8 0x45 0xff at 0 match u8 0x02 0x12 at 33 \
            match u8 0xc0 0xc0 at 32 flowid 1:5
        /sbin/tc qdisc add dev lo parent 1:5 handle 50: netem loss 100%
    fi
    if [ "$bands" -ge 4 ]; then
        for field in dport sport; do
            /sbin/tc filter add dev lo parent 1: protocol ip prio 4 u32 match ip "$field" 19444 0xffff flowid 1:4
        done
        /sbin/tc qdisc add dev lo parent 1:4 handle 40: netem delay 20ms limit 4096
        case "${experiment:-}" in
            cycleplain|cycleauto|cycleon|cycleoff) python3 -B /bench_ws_cycle.py /lab "$rep" ;;
            *) python3 -B /bench_ws_fixed.py /lab "$rep" "$policy" ${smoke:-} ${fallback:-} ;;
        esac
    else
        python3 -B /bench_ws_duplex.py /lab "$rep" "$policy" ${smoke:-} $recovery
    fi
    /sbin/tc qdisc del dev lo root handle 1:
done
echo FINISHED
