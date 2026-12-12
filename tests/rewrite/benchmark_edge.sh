#!/bin/sh
# Run on a Linux test host with systemd. The transient unit owns its network
# namespace. Only its isolated loopback is shaped. The workload runs as nobody.
set -eu
cd "$(dirname "$0")"
mihomo=
fault=0
exit_edge=0
paced=0
run_case() {
        streams=$1 layer=$2 mux=$3 loss=$4 soak=$5
        systemd-run --expand-environment=no --quiet --wait --collect --pipe \
            -p PrivateNetwork=yes -p NoNewPrivileges=yes \
            -p ProtectSystem=strict -p ProtectHome=yes \
            -p 'CapabilityBoundingSet=CAP_NET_ADMIN CAP_SETUID CAP_SETGID CAP_DAC_OVERRIDE' \
            -p TemporaryFileSystem=/tmp:rw,mode=1777 -p "RuntimeMaxSec=$((soak+paced+240))s" \
            -p CPUWeight=5 -p MemoryMax=512M \
            -p "WorkingDirectory=$PWD" /bin/sh -ec '
                test "$(ls /sys/class/net)" = lo
                ip link set dev lo mtu 1500
                cat /proc/sys/net/ipv4/tcp_congestion_control >&2
                tc qdisc add dev lo root handle 1: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
                tc qdisc add dev lo parent 1:2 handle 20: netem delay 20ms loss "$5"
                tc filter add dev lo parent 1: protocol ip prio 1 u32 match ip dport 19443 0xffff flowid 1:2
                tc filter add dev lo parent 1: protocol ip prio 2 u32 match ip sport 19443 0xffff flowid 1:2
                case "${10}" in 0|1) ;; *) exit 2 ;; esac
                if [ "${10}" = 1 ]; then
                    tc qdisc add dev lo parent 1:3 handle 30: netem delay 10ms
                    tc filter add dev lo parent 1: protocol ip prio 3 u32 match ip dport 19444 0xffff flowid 1:3
                    tc filter add dev lo parent 1: protocol ip prio 4 u32 match ip sport 19444 0xffff flowid 1:3
                fi
                exec setpriv --reuid=nobody --regid=nogroup --clear-groups \
                    env BENCH_EDGE=1 BENCH_PACED="${11}" BENCH_EXIT_EDGE="${10}" BENCH_PROFILE=1 XRAY="$1" BENCH_STREAMS="$2" BENCH_LAYER="$3" \
                    BENCH_WS_MUX="$4" BENCH_SOAK_SECONDS="$6" BENCH_MIHOMO="$7" BENCH_EARLY="$8" BENCH_CARRIER_LOSS="$9" \
                    python3 -Bu benchmark_forward.py
            ' sh "${XRAY:-/usr/local/lib/xcli/xray}" "$streams" "$layer" "$mux" "$loss" "$soak" "$mihomo" "${6:-0}" "$fault" "$exit_edge" "$paced"
}
case "${1:-baseline}" in
    baseline)
        for streams in 1 4; do
            for layer in reality websocket hysteria; do
                run_case "$streams" "$layer" 0 0% 0
            done
        done ;;
    mux|weak|reuse|reuse-weak)
        loss=0%
        order="4 0 0 4 4 0"
        if [ "$1" = weak ] || [ "$1" = reuse-weak ]; then
            loss=0.25%
            order="0 4 4 0 0 4"
        fi
        case "$1" in
            reuse) order="1 0 0 1 1 0" ;;
            reuse-weak) order="0 1 1 0 0 1" ;;
        esac
        for mux in $order; do
            run_case 4 websocket "$mux" "$loss" 0
        done ;;
    mihomo|mihomo-weak)
        mihomo=${BENCH_MIHOMO:?pass an absolute path to the Mihomo binary}
        loss=0%
        if [ "$1" = mihomo-weak ]; then loss=0.25%; fi
        for early in 0 1 1 0 0 1; do
            run_case 4 websocket 0 "$loss" 0 "$early"
        done
        run_case 4 hysteria 0 "$loss" 0 ;;
    sustained)
        exit_edge=1
        paced=300
        for limit in 1 0; do
            run_case 4 websocket "$limit" 0% 0
        done ;;
    chain|paced)
        exit_edge=1
        if [ "$1" = paced ]; then paced=60; fi
        for limit in 0 1 1 0 0 1; do
            run_case 4 websocket "$limit" 0% 0
        done
        if [ "$1" = chain ]; then run_case 4 hysteria 0 0% 0; fi ;;
    fault)
        fault=1
        for mux in 0 1 2 4; do
            run_case 4 websocket "$mux" 0% 0
        done ;;
    soak-base) run_case 4 websocket 0 0% 1800 ;;
    soak-reuse) run_case 4 websocket 1 0% 1800 ;;
    soak-mux) run_case 4 websocket 4 0% 1800 ;;
    *) echo "usage: $0 [baseline|mux|weak|reuse|reuse-weak|mihomo|mihomo-weak|chain|paced|sustained|fault|soak-base|soak-reuse|soak-mux]" >&2; exit 2 ;;
esac
