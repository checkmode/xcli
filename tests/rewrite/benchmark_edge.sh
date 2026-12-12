#!/bin/sh
# Run on a Linux test host with systemd. The transient unit owns its network
# namespace. Only its isolated loopback is shaped. The workload runs as nobody.
set -eu
cd "$(dirname "$0")"
mihomo=
run_case() {
        streams=$1 layer=$2 mux=$3 loss=$4 soak=$5
        systemd-run --quiet --wait --collect --pipe \
            -p PrivateNetwork=yes -p NoNewPrivileges=yes \
            -p ProtectSystem=strict -p ProtectHome=yes \
            -p 'CapabilityBoundingSet=CAP_NET_ADMIN CAP_SETUID CAP_SETGID CAP_DAC_OVERRIDE' \
            -p TemporaryFileSystem=/tmp:rw,mode=1777 -p "RuntimeMaxSec=$((soak+240))s" \
            -p CPUWeight=5 -p MemoryMax=512M \
            -p "WorkingDirectory=$PWD" /bin/sh -ec '
                test "$(ls /sys/class/net)" = lo
                ip link set dev lo mtu 1500
                cat /proc/sys/net/ipv4/tcp_congestion_control >&2
                tc qdisc add dev lo root handle 1: prio bands 2 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
                tc qdisc add dev lo parent 1:2 handle 20: netem delay 20ms loss "$5"
                tc filter add dev lo parent 1: protocol ip prio 1 u32 match ip dport 19443 0xffff flowid 1:2
                tc filter add dev lo parent 1: protocol ip prio 2 u32 match ip sport 19443 0xffff flowid 1:2
                exec setpriv --reuid=nobody --regid=nogroup --clear-groups \
                    env BENCH_EDGE=1 BENCH_PROFILE=1 XRAY="$1" BENCH_STREAMS="$2" BENCH_LAYER="$3" \
                    BENCH_WS_MUX="$4" BENCH_SOAK_SECONDS="$6" BENCH_MIHOMO="$7" BENCH_EARLY="$8" \
                    python3 -Bu benchmark_forward.py
            ' sh "${XRAY:-/usr/local/lib/xcli/xray}" "$streams" "$layer" "$mux" "$loss" "$soak" "$mihomo" "${6:-0}"
}
case "${1:-baseline}" in
    baseline)
        for streams in 1 4; do
            for layer in reality websocket hysteria; do
                run_case "$streams" "$layer" 0 0% 0
            done
        done ;;
    mux|weak)
        loss=0%
        order="4 0 0 4 4 0"
        if [ "$1" = weak ]; then
            loss=0.25%
            order="0 4 4 0 0 4"
        fi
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
    soak-base) run_case 4 websocket 0 0% 1800 ;;
    soak-mux) run_case 4 websocket 4 0% 1800 ;;
    *) echo "usage: $0 [baseline|mux|weak|mihomo|mihomo-weak|soak-base|soak-mux]" >&2; exit 2 ;;
esac
