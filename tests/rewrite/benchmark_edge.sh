#!/bin/sh
# Run on a Linux test host with systemd. The transient unit owns its network
# namespace. Only its isolated loopback is shaped. The workload runs as nobody.
set -eu
cd "$(dirname "$0")"
for streams in 1 4; do
    for layer in reality websocket hysteria; do
        systemd-run --quiet --wait --collect --pipe \
            -p PrivateNetwork=yes -p NoNewPrivileges=yes \
            -p ProtectSystem=strict -p ProtectHome=yes \
            -p 'CapabilityBoundingSet=CAP_NET_ADMIN CAP_SETUID CAP_SETGID CAP_DAC_OVERRIDE' \
            -p TemporaryFileSystem=/tmp:rw,mode=1777 -p RuntimeMaxSec=180s \
            -p CPUQuota=75% -p CPUQuotaPeriodSec=5ms -p MemoryMax=512M \
            -p "WorkingDirectory=$PWD" /bin/sh -ec '
                test "$(ls /sys/class/net)" = lo
                tc qdisc add dev lo root handle 1: prio bands 2 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
                tc qdisc add dev lo parent 1:2 handle 20: netem delay 20ms
                tc filter add dev lo parent 1: protocol ip prio 1 u32 match ip dport 19443 0xffff flowid 1:2
                tc filter add dev lo parent 1: protocol ip prio 2 u32 match ip sport 19443 0xffff flowid 1:2
                exec setpriv --reuid=nobody --regid=nogroup --clear-groups \
                    env BENCH_EDGE=1 BENCH_PROFILE=1 XRAY="$1" BENCH_STREAMS="$2" BENCH_LAYER="$3" \
                    python3 -Bu benchmark_forward.py
            ' sh "${XRAY:-/usr/local/lib/xcli/xray}" "$streams" "$layer"
    done
done
