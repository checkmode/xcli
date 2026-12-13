#!/bin/sh
# Run on a Linux test host with systemd. The transient unit owns its network
# namespace. Only its isolated loopback is shaped. The workload runs as nobody.
set -eu
cd "$(dirname "$0")"
mihomo=
fault=0
exit_edge=0
paced=0
http_exit=0
drain=0
mixed=0
combined=0
burst=0
gate=0
frames=0
preread=64
h2_pair=0
h2_single=0
h2_split=0
h2_bound=0
aged=0
crossload=0
native=0
requests=390
spikes=1
jitter=off
reserve=off exit_delay=10
rollover=0
rto=off floor=0 seed=0
backup=0
delay=off
cycles=1
breaker=off
learn=0
secondary=off
frequency=4
dual=off
quic_idle=off
replace_peer=0
hybrid=0
large=0
cut_tls=0
fast=off
fast_client=0
cut_bulk=0
run_case() {
        streams=$1 layer=$2 mux=$3 loss=$4 soak=$5
        systemd-run --expand-environment=no --quiet --wait --collect --pipe \
            --setenv="XRAY=${XRAY:-/usr/local/lib/xcli/xray}" \
            --setenv="BENCH_IDLE_SHIFT=${idle_shift:-0}" --setenv="BENCH_TRACE_OPEN=${trace_open:-0}" --setenv="BENCH_RX_DETAIL=${rx_detail:-0}" --setenv="BENCH_RX_MODE=${rx_mode:-off}" --setenv="BENCH_STREAM_KIB=${stream_kib:-0}" --setenv="BENCH_LEASE=${lease:-0}" --setenv="BENCH_FLIGHT_LIMIT=${margin:-off}" --setenv="BENCH_FLIGHT_TRACE=${flight_trace:-0}" --setenv="BENCH_DROP_TEST=${drop_test:-off}" --setenv="BENCH_ALL_CUT=${all_cut:-0}" --setenv="BENCH_PROBE_EVENTS=${probe_events:-0}" --setenv="BENCH_UPLOAD_MIB=${upload_mib:-0}" \
            --setenv="BENCH_PROBE_US=${probe_us:-62500}" --setenv="BENCH_PATH_PAIR=${path_pair:-0}" --setenv="BENCH_FACTOR=${factor:-0}" --setenv="BENCH_STAGGER=${stagger:-0}" --setenv="BENCH_SPLIT_EXIT=${split_exit:-0}" --setenv="BENCH_LIGHT_PEER=${light_peer:-0}" --setenv="BENCH_SHARE=${share:-0}" --setenv="BENCH_RESTORE=${restore:-100}" --setenv="BENCH_WINDOWS=${windows:-1}" --setenv="BENCH_WAVE=${wave:-0}" \
            --setenv="BENCH_RETRY_TRACE=${retry_trace:-0}" --setenv="BENCH_TIMELINE=${timeline:-0}" --setenv="BENCH_RESTORE_MS=${restore_ms:-0}" --setenv="BENCH_COMPENSATION=${compensation:-1}" --setenv="BENCH_CONTROL=${control:-off}" --setenv="BENCH_STEP=${step:-0}" \
            --setenv="BENCH_CORE_BUILD=${core_build:-0}" --setenv="BENCH_FLOW_CAP=${flow_cap:-0}" --setenv="BENCH_BRUTAL_MBPS=${flow_rate:-60}" \
            --setenv="BENCH_FLOW=${flow:-0}" --setenv="BENCH_GROUP=${group:-off}" --setenv="BENCH_PATTERN=${pattern:-0}" --setenv="BENCH_DEMAND=${demand:-off}" --setenv="BENCH_METER=${meter:-off}" --setenv="BENCH_PLAIN_PATH=${plain_path:-0}" --setenv="BENCH_RESERVE_BURST=${reserve_burst:-0}" --setenv="BENCH_TRIAL_SERVER=${BENCH_TRIAL_SERVER:-}" \
            --setenv="BENCH_NATIVE_CLIENT=${BENCH_NATIVE_CLIENT:-}" --setenv="BENCH_NATIVE_DIGEST=${BENCH_NATIVE_DIGEST:-}" \
            --setenv="BENCH_AGED=$aged" --setenv="BENCH_CROSSLOAD=$crossload" --setenv="BENCH_NATIVE=$native" --setenv="BENCH_REQUESTS=$requests" \
            --setenv="BENCH_RTO=$rto" --setenv="BENCH_FLOOR=$floor" --setenv="BENCH_SEED=$seed" \
            --setenv="BENCH_EXIT_DELAY=$exit_delay" --setenv="BENCH_RESERVE=$reserve" --setenv=BENCH_EDGE=1 --setenv=BENCH_PROFILE=1 \
            --setenv="BENCH_LAYER=$layer" --setenv="BENCH_STREAMS=$streams" \
            --setenv="BENCH_LOSS=$loss" --setenv="BENCH_WS_MUX=$mux" \
            --setenv="BENCH_SOAK_SECONDS=$soak" --setenv="BENCH_MIHOMO=$mihomo" --setenv="BENCH_TURN=${turn:-off}" --setenv="BENCH_TURN_MS=${turn_ms:-0}" --setenv="BENCH_UPLOAD_SHIFT=${upload_shift:-0}" \
            --setenv="BENCH_FAST=$fast" --setenv="BENCH_FAST_CLIENT=$fast_client" \
            --setenv="BENCH_PARENT_NET=$(readlink /proc/self/ns/net)" \
            --setenv="BENCH_SPIKES=$spikes" --setenv="BENCH_JITTER=$jitter" --setenv="BENCH_ROLLOVER=$rollover" \
            --setenv="BENCH_BACKUP=$backup" --setenv="BENCH_DELAY=$delay" --setenv="BENCH_CYCLES=$cycles" --setenv="BENCH_SECONDARY=$secondary" --setenv="BENCH_LEARN=$learn" --setenv="BENCH_FREQ=$frequency" \
            --setenv="BENCH_BREAKER=$breaker" --setenv="BENCH_REPLACE_PEER=$replace_peer" --setenv="BENCH_QUIC_IDLE=$quic_idle" \
            --setenv="BENCH_DUAL=$dual" --setenv="BENCH_LARGE=$large" --setenv="BENCH_HYBRID=$hybrid" \
            --setenv="BENCH_H2_SINGLE=$h2_single" --setenv="BENCH_H2_SPLIT=$h2_split" \
            --setenv="BENCH_H2_BOUND=$h2_bound" --setenv="BENCH_H2_PAIR=$h2_pair" --setenv="BENCH_CUT_TLS=$cut_tls" \
            --setenv="BENCH_PREREAD=$preread" --setenv="BENCH_FRAME_CHECK=$frames" \
            --setenv="BENCH_EARLY=${6:-0}" --setenv="BENCH_CARRIER_LOSS=$fault" \
            --setenv="BENCH_EXIT_EDGE=$exit_edge" --setenv="BENCH_PACED=$paced" \
            --setenv="BENCH_JOINT=${joint:-off}" --setenv="BENCH_LEAD=${lead:-off}" --setenv="BENCH_ACCESS_DELAY=${access_delay:-20}" --setenv="BENCH_FIRST_WAVE=${first_wave:-0}" \
            --setenv="BENCH_HTTP_EXIT=$http_exit" --setenv="BENCH_DRAIN=$drain" \
            --setenv="BENCH_GATE=$gate" --setenv="BENCH_BURST=$burst" \
            --setenv="BENCH_COMBINED=$combined" \
            --setenv="BENCH_MIXED=$mixed" --setenv="BENCH_CUT_BULK=$cut_bulk" \
            --setenv="BENCH_EXIT_BACKLOG=${BENCH_EXIT_BACKLOG:-128}" \
            -p PrivateNetwork=yes -p NoNewPrivileges=yes \
            -p ProtectSystem=strict -p ProtectHome=yes \
            -p 'CapabilityBoundingSet=CAP_NET_ADMIN CAP_SETUID CAP_SETGID CAP_DAC_OVERRIDE' \
            -p TemporaryFileSystem=/tmp:rw,mode=1777 -p "RuntimeMaxSec=$((40*(${windows:-1}-1)+soak+paced+drain*330+(cycles-1)*43+(requests-390)/4+240))s" \
            -p CPUWeight=5 -p MemoryMax=512M \
            -p "WorkingDirectory=$PWD" /bin/sh -ec '
                test "$(ls /sys/class/net)" = lo
                if [ "$BENCH_FAST" != off ]; then
                    test -n "$BENCH_PARENT_NET"
                    unit_net=$(readlink /proc/self/ns/net)
                    test -n "$unit_net"
                    test "$unit_net" != "$BENCH_PARENT_NET"
                    # Only inside the transient network namespace.
                    echo 3 > /proc/sys/net/ipv4/tcp_fastopen
                fi
                ip link set dev lo mtu 1500
                cat /proc/sys/net/ipv4/tcp_congestion_control >&2
                bands=3 up=2 down=2
                case "$BENCH_RTO" in
                    up) bands=4 down=4 ;;
                    down) bands=4 up=4 ;;
                    mixed|paired) bands=4 down=4 ;;
                    off) ;;
                    *) exit 2 ;;
                esac
                if [ "$BENCH_FLOW_CAP" = 100 ]; then bands=4 down=4; fi
                tc qdisc add dev lo root handle 1: prio bands "$bands" priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
                if [ "$BENCH_FLOW_CAP" = 100 ]; then
                    case "$BENCH_FACTOR/$BENCH_ACCESS_DELAY" in 6/10|6/30|*/20) ;; *) exit 2 ;; esac
                    for band in 2 4; do
                        tc qdisc add dev lo parent 1:$band handle ${band}0: netem limit 320 delay "${BENCH_ACCESS_DELAY}ms" loss "$BENCH_LOSS" rate 100mbit
                    done
                elif [ "$BENCH_RTO" = mixed ] || [ "$BENCH_RTO" = paired ]; then
                    for band in 2 4; do
                        handle=${band}0
                        tc qdisc add dev lo parent 1:$band handle $handle: netem delay 20ms 10ms loss "$BENCH_LOSS" seed "$((BENCH_SEED+band))"
                        tc qdisc add dev lo parent $handle:1 pfifo limit 1000
                    done
                elif [ "$bands" = 4 ]; then
                    tc qdisc add dev lo parent 1:4 handle 40: netem delay 20ms
                    tc qdisc add dev lo parent 1:2 handle 20: netem delay 20ms loss "$BENCH_LOSS" seed "$BENCH_SEED"
                else
                    case "$BENCH_FIRST_WAVE/$BENCH_ACCESS_DELAY" in 1/10|1/20|0/20) ;; *) exit 2 ;; esac
                    tc qdisc add dev lo parent 1:2 handle 20: netem delay "${BENCH_ACCESS_DELAY}ms" loss "$BENCH_LOSS"
                fi
                tc filter add dev lo parent 1: protocol ip prio 1 u32 match ip dport 19443 0xffff flowid 1:$up
                tc filter add dev lo parent 1: protocol ip prio 2 u32 match ip sport 19443 0xffff flowid 1:$down
                case "$BENCH_EXIT_EDGE" in 0|1) ;; *) exit 2 ;; esac
                if [ "$BENCH_EXIT_EDGE" = 1 ]; then
                    case "$BENCH_EXIT_DELAY" in 10|20) ;; *) exit 2 ;; esac
                    tc qdisc add dev lo parent 1:3 handle 30: netem delay "${BENCH_EXIT_DELAY}ms"
                    tc filter add dev lo parent 1: protocol ip prio 3 u32 match ip dport 19444 0xffff flowid 1:3
                    tc filter add dev lo parent 1: protocol ip prio 4 u32 match ip sport 19444 0xffff flowid 1:3
                    if [ "$BENCH_SPLIT_EXIT" = 1 ]; then
                        tc filter add dev lo parent 1: protocol ip prio 5 u32 match ip dport 19447 0xffff flowid 1:3
                        tc filter add dev lo parent 1: protocol ip prio 6 u32 match ip sport 19447 0xffff flowid 1:3
                    fi
                fi
                if [ "$BENCH_CONTROL" != off ]; then
                    exec python3 -IB flow_step.py
                fi
                exec setpriv --reuid=nobody --regid=nogroup --clear-groups \
                    python3 -Bu benchmark_forward.py
            '
}
case "${1:-baseline}" in
    dial-hy2-arrival-20-30000|dial-hy2-arrival-20-62500|dial-hy2-arrival-40-30000|dial-hy2-arrival-40-62500|dial-hy2-arrival-40-95000|\
    dial-hy2-join-20|dial-hy2-join-40|dial-hy2-join-60)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1
        plain_path=1 rollover=4 factor=6 reserve=warm meter=mapped control=bounded
        case "$1" in
            dial-hy2-arrival-*)
                probe_us=${1##*-}
                case "$1" in dial-hy2-arrival-20-*) exit_delay=10 ;; esac ;;
            *) access_delay=$((${1##*-} / 2)) ;;
        esac
        for group in recovery join join recovery recovery join; do
            run_case 1 hysteria 0 0% 0
        done ;;
    dial-hy2-sustain-stock|dial-hy2-sustain-rapid|dial-hy2-sustain-ledger|dial-hy2-sustain-bounded|dial-hy2-sustain-join|dial-hy2-sustain-cadence)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1
        plain_path=1 rollover=4 factor=7 windows=45 compensation=1
        control=${1##*-} reserve=warm group=recovery meter=mapped
        case "$control" in join|cadence) group=$control control=bounded ;; esac
        run_case 1 hysteria 0 0% 0 ;;
    dial-hy2-probes-step|dial-hy2-probes-steady|dial-hy2-probes-weak|\
    dial-hy2-upload-step|dial-hy2-upload-steady|dial-hy2-upload-weak)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1 loss=0%
        plain_path=1 rollover=4 factor=6 reserve=warm meter=mapped group=recovery control=bounded
        case "$1" in
            *-weak) loss=0.25% ;;
            *-steady) step=0 ;;
        esac
        case "$1" in dial-hy2-probes-*) probe_events=1 ;; esac
        for upload_mib in 8 2 2 8 8 2; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-paired-step|dial-hy2-paired-weak|dial-hy2-paired-steady|\
    dial-hy2-bounded-rtt20|dial-hy2-bounded-rtt60|dial-hy2-bounded-step|dial-hy2-bounded-weak|dial-hy2-bounded-narrow|dial-hy2-bounded-steady|\
    dial-hy2-ledger-step|dial-hy2-ledger-weak|dial-hy2-ledger-steady|dial-hy2-ledger-narrow|dial-hy2-ledger-fixed)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1 loss=0%
        plain_path=1 rollover=4 factor=6 reserve=warm meter=mapped group=recovery
        case "$1" in
            *-weak) loss=0.25% ;;
            *-steady) step=0 ;;
            *-narrow) restore=65 ;;
            *-fixed) compensation=0 ;;
            *-rtt20) access_delay=10 ;;
            *-rtt60) access_delay=30 ;;
        esac
        case "$1" in
            dial-hy2-paired-*) order="stock bounded bounded stock stock bounded" ;;
            dial-hy2-bounded-*) order="rapid ledger bounded bounded rapid ledger ledger bounded rapid" ;;
            *) order="stock rapid ledger ledger stock rapid rapid ledger stock" ;;
        esac
        for control in $order; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-rebound)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1
        plain_path=1 rollover=4 factor=5 compensation=0 windows=3
        control=rapid reserve=warm meter=mapped
        for group in recovery rebound rebound recovery recovery rebound; do
            run_case 1 hysteria 0 0% 0
        done ;;
    dial-hy2-factor-soak-stock|dial-hy2-factor-soak-rapid|dial-hy2-factor-soak-both)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1
        plain_path=1 rollover=4 factor=4 compensation=0 windows=45
        control=rapid reserve=stock group=off meter=stock
        case "$1" in
            *-stock) control=stock ;;
            *-both) reserve=warm group=recovery meter=mapped ;;
        esac
        run_case 1 hysteria 0 0% 0 ;;
    dial-hy2-factor-steady-[123]|dial-hy2-factor-step-[123]|dial-hy2-factor-weak-[123]|dial-hy2-factor-fixed-[123])
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1 wave=1
        plain_path=1 rollover=4 factor=${1##*-}
        case "$1" in
            *-steady-*) step=0 ;;
            *-weak-*) loss=0.25% ;;
            *-fixed-*) compensation=0 ;;
        esac
        case "$factor" in
            1) arms="stock-stock stock-warm rapid-warm rapid-stock" ;;
            2) arms="rapid-stock rapid-warm stock-warm stock-stock" ;;
            3) arms="rapid-warm stock-stock rapid-stock stock-warm" ;;
        esac
        for arm in $arms; do
            control=${arm%-*} reserve=${arm#*-} group=off meter=stock
            if [ "$reserve" = warm ]; then group=recovery meter=mapped; fi
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-rx-restore-clean|dial-hy2-rx-restore-weak|\
    dial-hy2-rx-glide-clean|dial-hy2-rx-glide-weak|\
    dial-hy2-rx-early-clean|dial-hy2-rx-early-weak|\
    dial-hy2-rx-verify-clean|dial-hy2-rx-verify-weak|\
    dial-hy2-rx-clean|dial-hy2-rx-weak|\
    dial-hy2-creditwide-clean|dial-hy2-creditwide-weak|\
    dial-hy2-creditpair-clean|dial-hy2-creditpair-weak|\
    dial-hy2-stage-clean|dial-hy2-stage-weak|\
    dial-hy2-center-clean|dial-hy2-center-weak|\
    dial-hy2-forecast-clean|dial-hy2-forecast-weak|\
    dial-hy2-follow-clean|dial-hy2-follow-weak|dial-hy2-recur-clean|dial-hy2-recur-weak)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1 share=1 windows=4
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1 meter=mapped reserve=warm
        drop_test=normal lease=2 margin=lease loss=0%
        case "$1" in *-weak) loss=0.25% ;; esac
        case "$1" in dial-hy2-rx-*)
            probe_us=30000 group=cadence
            order="base fixed adaptive fixed adaptive base adaptive base fixed"
            case "$1" in dial-hy2-rx-verify-*) order="base fixed adaptive" ;; esac
            case "$1" in dial-hy2-rx-early-*)
                rx_detail=1
                order="base adaptive early adaptive early base early base adaptive" ;;
            esac
            case "$1" in dial-hy2-rx-glide-*)
                rx_detail=1
                order="base adaptive glide adaptive glide base glide base adaptive" ;;
            esac
            case "$1" in dial-hy2-rx-restore-*)
                rx_detail=1
                order="base glide restore glide restore base restore base glide" ;;
            esac
            for rx_mode in $order; do
                stream_kib=704
                case "$rx_mode" in base|glide|restore) stream_kib=8192 ;; esac
                run_case 1 hysteria 0 "$loss" 0
            done
            exit 0 ;;
        esac
        case "$1" in dial-hy2-creditpair-*|dial-hy2-creditwide-*)
            probe_us=30000 group=cadence
            candidate=704
            case "$1" in dial-hy2-creditwide-*) candidate=1152 ;; esac
            for stream_kib in 8192 "$candidate" "$candidate" 8192 8192 "$candidate"; do
                run_case 1 hysteria 0 "$loss" 0
            done
            exit 0 ;;
        esac
        case "$1" in dial-hy2-stage-*)
            probe_us=30000 trace_open=1 group=center rx_detail=1 stream_kib=8192
            for idle_shift in 1 2 3; do
                case "$idle_shift" in
                    1) order="base glide step" ;;
                    2) order="glide step base" ;;
                    3) order="step base glide" ;;
                esac
                for rx_mode in $order; do
                    run_case 1 hysteria 0 "$loss" 0
                done
            done
            exit 0 ;;
        esac
        case "$1" in dial-hy2-center-*)
            probe_us=30000 trace_open=1
            for idle_shift in 1 2 3; do
                groups="forecast center"
                if [ "$idle_shift" = 2 ]; then groups="center forecast"; fi
                for group in $groups; do
                    run_case 1 hysteria 0 "$loss" 0
                done
            done
            exit 0 ;;
        esac
        case "$1" in dial-hy2-forecast-*)
            probe_us=30000 trace_open=1
            for group in cadence forecast forecast cadence cadence forecast; do
                run_case 1 hysteria 0 "$loss" 0
            done
            exit 0 ;;
        esac
        case "$1" in dial-hy2-follow-*)
            probe_us=30000
            for group in cadence follow follow cadence cadence follow; do
                run_case 1 hysteria 0 "$loss" 0
            done
            exit 0 ;;
        esac
        for pair in 30000 62500 95000; do
            probe_us=$pair
            groups="join cadence"
            if [ "$pair" = 62500 ]; then groups="cadence join"; fi
            for group in $groups; do
                run_case 1 hysteria 0 "$loss" 0
            done
        done ;;
    dial-hy2-idle-clean-cadence|dial-hy2-idle-clean-forecast|\
    dial-hy2-idle-weak-cadence|dial-hy2-idle-weak-forecast|dial-hy2-idle-weak-center)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1 share=1 windows=45
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1 meter=mapped reserve=warm group=${1##*-}
        drop_test=normal lease=2 margin=lease probe_us=30000 trace_open=1 loss=0%
        case "$1" in *-weak-*) loss=0.25% ;; esac
        run_case 1 hysteria 0 "$loss" 0 ;;
    dial-hy2-endure-clean-base|dial-hy2-endure-clean-glide|\
    dial-hy2-endure-weak-base|dial-hy2-endure-weak-glide)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1 share=1 windows=45
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1 meter=mapped reserve=warm group=cadence
        drop_test=normal lease=2 margin=lease probe_us=30000 rx_detail=1 rx_mode=${1##*-} stream_kib=8192 loss=0%
        case "$1" in *-weak-*) loss=0.25% ;; esac
        run_case 1 hysteria 0 "$loss" 0 ;;
    dial-hy2-dualrun-join|dial-hy2-dualrun-cadence|\
    dial-hy2-dualrun-base|dial-hy2-dualrun-elastic|dial-hy2-dualrun-lease)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1 share=1 windows=45
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1 meter=mapped reserve=warm group=recovery
        drop_test=normal lease=2 margin=${1##*-}
        case "$margin" in join|cadence) group=$margin margin=lease ;; esac
        run_case 1 hysteria 0 0% 0 ;;
    dial-hy2-cross-step|dial-hy2-cross-far|dial-hy2-cross-trace|dial-hy2-cross-weak|\
    dial-hy2-lease-step|dial-hy2-lease-far|dial-hy2-lease-steady|dial-hy2-lease-trace|dial-hy2-lease-weak|\
    dial-hy2-margin-step|dial-hy2-margin-far|dial-hy2-margin-steady|dial-hy2-margin-trace|dial-hy2-margin-weak)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1 wave=1 share=1
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1 meter=mapped reserve=warm group=recovery
        drop_test=normal
        case "$1" in
            *-steady) step=0 drop_test=off ;;
            *-trace) flight_trace=1 ;;
            *-weak) loss=0.25% ;;
            *-far) drop_test=far ;;
        esac
        case "$1" in
            dial-hy2-cross-*)
                lease=2
                for margin in base elastic lease revoke revoke lease elastic base elastic base revoke lease; do
                    run_case 1 hysteria 0 "$loss" 0
                done
                exit 0 ;;
        esac
        candidate=trim
        case "$1" in dial-hy2-lease-*) candidate=lease lease=1 ;; esac
        for margin in base "$candidate" "$candidate" base base "$candidate"; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-timing-shift|dial-hy2-timing-phase|dial-hy2-timing-sham)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1 wave=1 share=1
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1 meter=mapped reserve=warm group=recovery
        case "$1" in
            *-shift) a=early b=late ;;
            *-phase) a=near b=far ;;
            *-sham) a=normal b=sham ;;
        esac
        for drop_test in "$a" "$b" "$b" "$a" "$a" "$b"; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-guard-cut|dial-hy2-guard-clean|dial-hy2-guard-down)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1 wave=1 share=1
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1 meter=mapped reserve=cut
        case "$1" in
            *-clean) reserve=warm ;;
            *-down) all_cut=1 ;;
        esac
        for group in recovery guard guard recovery recovery guard; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-split-step|dial-hy2-split-weak|dial-hy2-split-steady|dial-hy2-split-cut|dial-hy2-split-bulk)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1 wave=1 share=1
        plain_path=1 rollover=4 split_exit=1 control=bounded light_peer=1
        a=stock b=warm
        case "$1" in
            *-bulk) light_peer=0 ;;
            *-weak) loss=0.25% ;;
            *-steady) step=0 ;;
            *-cut) a=warm b=cut ;;
        esac
        for reserve in "$a" "$b" "$b" "$a" "$a" "$b"; do
            group=recovery meter=mapped
            if [ "$reserve" = stock ]; then group=off meter=stock; fi
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-slope|dial-hy2-slope-step|dial-hy2-slope-weak|\
    dial-hy2-light|dial-hy2-light-step|dial-hy2-light-weak|\
    dial-hy2-duet|dial-hy2-duet-step|\
    dial-hy2-catchup|dial-hy2-catchup-late|dial-hy2-catchup-step|dial-hy2-catchup-weak|\
    dial-hy2-balance-late|dial-hy2-balance|dial-hy2-balance-weak|dial-hy2-balance-step|dial-hy2-balance-fixed|\
    dial-hy2-share|dial-hy2-share-weak|dial-hy2-share-step|dial-hy2-share-fixed)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=0 wave=1 share=1
        case "$1" in
            *-late) stagger=2 ;;
            *-weak) loss=0.25% ;;
            *-step) step=1 ;;
            *-fixed) compensation=0 ;;
        esac
        a=stock b=rapid
        case "$1" in
            dial-hy2-slope*) a=bounded b=slope ;;
            dial-hy2-light*) a=bounded b=slope light_peer=1 ;;
            dial-hy2-duet*) a=rapid b=pulse ;;
            dial-hy2-balance*) a=rapid b=balance ;;
            dial-hy2-catchup*) a=balance b=catchup ;;
        esac
        for control in "$a" "$b" "$b" "$a" "$a" "$b"; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-retransmit-step|dial-hy2-retransmit-early-weak|dial-hy2-retransmit-late-weak|\
    dial-hy2-timeline-step|dial-hy2-timeline-early-weak|dial-hy2-timeline-late-weak|\
    dial-hy2-threshold-step|dial-hy2-threshold-early|dial-hy2-threshold-late|\
    dial-hy2-threshold-early-weak|dial-hy2-threshold-late-weak|\
    dial-hy2-rttprobe-step|dial-hy2-rttprobe-weak|dial-hy2-rttprobe-steady|\
    dial-hy2-feedback-step|dial-hy2-feedback-weak|dial-hy2-feedback-steady|\
    dial-hy2-grid-step|dial-hy2-grid-weak|dial-hy2-grid-steady|\
    dial-hy2-ceiling-step|dial-hy2-ceiling-weak|dial-hy2-ceiling-steady|\
    dial-hy2-mihomo-tfo-step|dial-hy2-mihomo-tfo-weak|dial-hy2-mihomo-tfo-steady|dial-hy2-mihomo-tfo-fallback-weak|\
    dial-hy2-mihomo-turn-step|dial-hy2-mihomo-turn-early-weak|dial-hy2-mihomo-turn-late-weak|\
    dial-hy2-mihomo-cap-step|dial-hy2-mihomo-cap-weak|dial-hy2-mihomo-cap-steady|\
    dial-hy2-mihomo-lift-step|dial-hy2-mihomo-lift-weak|dial-hy2-mihomo-lift-steady|\
    dial-hy2-mihomo-cycle-stock|dial-hy2-mihomo-cycle-bounded|\
    dial-hy2-mihomo-now-weak|dial-hy2-mihomo-plus3-weak|dial-hy2-mihomo-plus7-weak|\
    dial-hy2-mihomo-step|dial-hy2-mihomo-weak|dial-hy2-mihomo-steady|dial-hy2-mihomo-stock|dial-hy2-mihomo-bounded|\
    dial-hy2-core-step|dial-hy2-core-weak|dial-hy2-core-steady|dial-hy2-core-stock|dial-hy2-core-bounded)
        test -n "${BENCH_TRIAL_SERVER:-}"
        case "$1" in
            dial-hy2-mihomo-*) mihomo=${BENCH_MIHOMO:?expected temporary Mihomo client} ;;
        esac
        case "$1" in
            dial-hy2-mihomo-cycle-*) upload_shift=cycle ;;
            dial-hy2-mihomo-plus3-weak) upload_shift=3 ;;
            dial-hy2-mihomo-plus7-weak) upload_shift=7 ;;
        esac
        core_build=1 flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1 wave=1 compensation=1
        order="stock bounded bounded stock stock bounded"
        case "$1" in
            *-weak) loss=0.25% ;;
            *-steady) step=0 ;;
            *-cycle-stock|*-cycle-bounded) windows=45 loss=0.25% order=${1##*-} ;;
            *-stock|*-bounded) windows=45 order=${1##*-} ;;
        esac
        case "$1" in
            dial-hy2-threshold-*|dial-hy2-timeline-*|dial-hy2-retransmit-*)
                case "$1" in
                    dial-hy2-timeline-*) timeline=1 ;;
                    dial-hy2-retransmit-*) timeline=1 retry_trace=1 ;;
                esac
                case "$1" in
                    *-early*) restore_ms=-250 ;;
                    *-late*) restore_ms=250 ;;
                esac
                order="rttbase rttprobe rttloose
                       rttprobe rttloose rttbase
                       rttloose rttbase rttprobe" ;;
            dial-hy2-rttprobe-*) order="rttbase rttprobe rttprobe rttbase rttbase rttprobe" ;;
            dial-hy2-feedback-*) order="fbbase fbfast fback
                                        fbfast fback fbbase
                                        fback fbbase fbfast" ;;
            dial-hy2-grid-*) order="grid00 grid01 grid11 grid10
                                    grid01 grid10 grid00 grid11
                                    grid10 grid11 grid01 grid00
                                    grid11 grid00 grid10 grid01" ;;
            dial-hy2-mihomo-tfo-*)
                control=bounded fast=exit
                if [ "$1" = dial-hy2-mihomo-tfo-fallback-weak ]; then fast=fallback; fi
                for fast_client in 0 1 1 0 0 1; do
                    run_case 1 hysteria 0 "$loss" 0
                done
                exit 0 ;;
            dial-hy2-mihomo-turn-*)
                case "$1" in
                    *-early-weak) turn_ms=-250 ;;
                    *-late-weak) turn_ms=250 ;;
                esac
                control=bounded
                for turn in fifo first first fifo fifo first; do
                    run_case 1 hysteria 0 "$loss" 0
                done
                exit 0 ;;
            dial-hy2-mihomo-cap-*) order="bounded lift lift125
                                          lift lift125 bounded
                                          lift125 bounded lift" ;;
            dial-hy2-mihomo-lift-*) order="bounded lift lift bounded bounded lift" ;;
            dial-hy2-ceiling-*) order="bounded ceiling ceiling bounded bounded ceiling" ;;
        esac
        for control in $order; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-wave-soak-stock|dial-hy2-wave-soak-rapid)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 step=1 wave=1 compensation=0 windows=45
        control=${1##*-}
        run_case 1 hysteria 0 0% 0 ;;
    dial-hy2-wave-pulse|dial-hy2-wave-pulse-weak|dial-hy2-wave-pulse-narrow|dial-hy2-wave-pulse-steady|\
    dial-hy2-wave-carry|dial-hy2-wave-carry-pair|dial-hy2-wave-carry-direct| \
    dial-hy2-wave-carry-weak|dial-hy2-wave-carry-narrow| \
    dial-hy2-wave-credit-pair|dial-hy2-wave-credit-narrow|dial-hy2-wave-credit| \
    dial-hy2-wave-credit-weak|dial-hy2-wave-credit-steady|dial-hy2-wave-credit-fixed| \
    dial-hy2-wave-adaptive|dial-hy2-wave-flight|dial-hy2-wave-rapid| \
    dial-hy2-wave-rapid-weak|dial-hy2-wave-rapid-steady|dial-hy2-wave-rapid-fixed)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1 wave=1
        baseline=stock
        candidate=${1#dial-hy2-wave-}
        candidate=${candidate%%-*}
        if [ "$candidate" = pulse ]; then baseline=rapid; fi
        case "$1" in
            *-weak) loss=0.25% ;;
            *-steady) step=0 ;;
            *-narrow) restore=65 ;;
            *-pair) baseline=rapid ;;
            *-direct) baseline=credit ;;
            *-fixed) compensation=0 ;;
        esac
        for control in "$baseline" "$candidate" "$candidate" "$baseline" "$baseline" "$candidate"; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-step|dial-hy2-step-weak|dial-hy2-steady|dial-hy2-fixed|dial-hy2-fixed-weak)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=3 flow_cap=100 exit_edge=1 exit_delay=20 loss=0% step=1
        case "$1" in *-weak) loss=0.25% ;; esac
        compensation=1
        case "$1" in dial-hy2-fixed*) compensation=0 ;; esac
        if [ "$1" = dial-hy2-steady ]; then step=0; fi
        for control in stock adaptive adaptive stock stock adaptive; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    dial-hy2-flow-chain|dial-hy2-flow-loss)
        test -n "${BENCH_TRIAL_SERVER:-}"
        flow=2 plain_path=1 exit_edge=1 exit_delay=20 rollover=4 loss=0%
        if [ "$1" = dial-hy2-flow-loss ]; then loss=0.25%; fi
        for reserve in stock warm warm stock stock warm; do
            group=off meter=stock
            if [ "$reserve" = warm ]; then group=recovery meter=mapped; fi
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    hy2-flow-cc|hy2-flow-cc-weak|hy2-flow-cap|hy2-flow-cap-weak|hy2-flow-paced|hy2-flow-paced-weak)
        flow=3 exit_edge=1 exit_delay=20 loss=0%
        case "$1" in *-weak) loss=0.25% ;; esac
        candidate=0
        case "$1" in
            hy2-flow-cap*) flow_cap=100 ;;
            hy2-flow-paced*) flow_cap=100 candidate=85 ;;
        esac
        for flow_rate in 60 "$candidate" "$candidate" 60 60 "$candidate"; do
            run_case 1 hysteria 0 "$loss" 0
        done ;;
    hy2-flow|hy2-flow-weak|hy2-flow-short|hy2-flow-long|hy2-flow-long-weak)
        flow=1 exit_edge=1 exit_delay=20 loss=0%
        if [ "$1" = hy2-flow-short ]; then exit_delay=10; fi
        case "$1" in *-weak) loss=0.25% ;; esac
        case "$1" in hy2-flow-long*) flow=3 ;; esac
        for width in 1 4 4 1 1 4; do
            run_case "$width" hysteria 0 "$loss" 0
        done ;;
    dial-hy2-joint-rhythm|dial-hy2-joint-silent|dial-hy2-joint-broken)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        joint=${1##*-} lead=120 meter=mapped reserve=warm
        for group in join cadence cadence join join cadence; do
            run_case 4 hysteria 0 0% 0
        done ;;
    dial-hy2-joint-join-spacing|dial-hy2-joint-join-peer)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        lead=120 meter=mapped reserve=warm
        case "$1" in
            *peer) shapes=peer ;;
            *spacing) shapes="quiet regular resume" ;;
        esac
        for joint in $shapes; do
            for group in recovery join join recovery recovery join; do
                run_case 4 hysteria 0 0% 0
            done
        done ;;
    dial-hy2-joint-repair|dial-hy2-joint-spacing|dial-hy2-joint-peer)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        lead=120 meter=mapped
        case "$1" in
            *peer) reserve=warm shapes="peer" ;;
            *repair) reserve=cut shapes="failure late" ;;
            *spacing) reserve=warm shapes="quiet regular resume" ;;
        esac
        for joint in $shapes; do
            for group in observed recovery recovery observed observed recovery; do
                run_case 4 hysteria 0 0% 0
            done
        done ;;
    dial-hy2-joint-cut)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        joint=cut lead=120 meter=mapped group=observed
        for reserve in warm cut cut warm warm cut; do
            run_case 4 hysteria 0 0% 0
        done ;;
    dial-hy2-joint-long-adaptive|dial-hy2-joint-long-observed)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        joint=long lead=120 reserve=warm meter=mapped group=${1##*-}
        run_case 4 hysteria 0 0% 1800 ;;
    dial-hy2-joint-feedback)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        lead=120 reserve=warm meter=mapped
        for joint in periodic sparse double; do
            for group in adaptive eager observed eager observed adaptive observed adaptive eager; do
                run_case 4 hysteria 0 0% 0
            done
        done ;;
    dial-hy2-joint-boundary)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        joint=boundary lead=120 reserve=warm meter=mapped
        for group in adaptive eager eager adaptive adaptive eager; do
            run_case 4 hysteria 0 0% 0
        done ;;
    dial-hy2-joint-pairs|dial-hy2-joint-quads)
        test -n "${BENCH_TRIAL_SERVER:-}"
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 rollover=4 plain_path=1
        joint=${1##*-}
        for arm in base ingress both exit exit both ingress base ingress exit base both; do
            lead=none reserve=stock group=off meter=stock
            case "$arm" in ingress|both) lead=120 ;; esac
            case "$arm" in exit|both) reserve=warm group=adaptive meter=mapped ;; esac
            run_case 4 hysteria 0 0% 0
        done ;;
    hy2-lead-fault)
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20 lead=fault
        for http_exit in 0 1 1 0 0 1; do
            run_case 4 hysteria 0 0% 0
        done ;;
    hy2-lead-socks|hy2-lead-http)
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20
        if [ "$1" = hy2-lead-http ]; then http_exit=1; fi
        for lead in none 0 40 120 120 40 0 none 40 none 120 0; do
            run_case 4 hysteria 0 0% 0
        done ;;
    hy2-first-wave|hy2-first-access|hy2-first-exit|hy2-first-both)
        first_wave=1 exit_edge=1 exit_delay=20 access_delay=20
        if [ "$1" = hy2-first-both ]; then access_delay=10 exit_delay=10; fi
        if [ "$1" = hy2-first-access ]; then access_delay=10; fi
        if [ "$1" = hy2-first-exit ]; then exit_delay=10; fi
        for http_exit in 0 1 1 0 0 1; do
            run_case 4 hysteria 0 0% 0
        done ;;
    native-aged|native-mixed|native-weak|native-pairs|native-soak-128|native-soak-1024|native-cut)
        mixed=1
        exit_edge=1
        test -n "${BENCH_NATIVE_CLIENT:-}"
        if [ "$1" = native-aged ]; then
            aged=1
            for native in 128 1024; do
                fault=1
                burst=0
                rollover=0
                run_case 4 websocket 1 0% 0 1
                fault=0
                burst=1
                rollover=4
                run_case 4 websocket 1 0% 0 1
            done
        elif [ "$1" = native-cut ]; then
            fault=1
            for native in 128 1024; do
                run_case 4 websocket 1 0% 0 1
            done
        else
            burst=1
            rollover=4
            if [ "$1" = native-pairs ] || [ "$1" = native-mixed ] || [ "$1" = native-weak ]; then
                loss=0%
                if [ "$1" != native-pairs ]; then crossload=1; fi
                if [ "$1" = native-weak ]; then loss=0.25%; fi
                for native in 128 1024 1024 128 128 1024; do
                    run_case 4 websocket 1 "$loss" 0 1
                done
            else
                requests=7200
                native=${1##*-}
                run_case 4 websocket 1 0% 0 1
            fi
        fi ;;
    jitter-loss|jitter-healthy|jitter-weak|jitter-backup|double-loss|double-healthy|double-weak|double-backup)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        quic_idle=default
        learn=1
        breaker=passive
        secondary=reuse
        replace_peer=1
        backup=1
        loss=0%
        case "$1" in
            *-healthy) replace_peer=0; loss=0.25% ;;
            *-weak|*-backup) loss=0.25% ;;
        esac
        case "$1" in double-*) spikes=2 ;; esac
        if [ "${1#*-}" = backup ]; then
            jitter=limited
            for early in 0 1 1 0 0 1; do
                run_case 4 websocket 0 "$loss" 0 "$early"
            done
        else
            for jitter in normal limited limited normal normal limited; do
                run_case 4 websocket 0 "$loss" 0 1
            done
        fi ;;
    dial-hy2-group|dial-hy2-group-soak|dial-hy2-group-single-soak|dial-hy2-group-pairs|dial-hy2-group-weak|dial-hy2-group-cut)
        test -n "${BENCH_TRIAL_SERVER:-}"
        plain_path=1 rollover=4 exit_delay=20 exit_edge=1 reserve=warm meter=mapped
        if [ "$1" = dial-hy2-group-soak ] || [ "$1" = dial-hy2-group-single-soak ]; then
            group=adaptive
            if [ "$1" = dial-hy2-group-single-soak ]; then group=single; fi
            run_case 4 hysteria 0 0% 1800
        elif [ "$1" != dial-hy2-group ]; then
            loss=0%
            if [ "$1" = dial-hy2-group-cut ]; then reserve=cut; fi
            if [ "$1" = dial-hy2-group-weak ]; then loss=0.25%; fi
            for group in single adaptive adaptive single single adaptive; do
                run_case 4 hysteria 0 "$loss" 0
            done
        else
            for pattern in 17 43 77; do
                case "$pattern" in
                    17) policies="single eager adaptive" ;;
                    43) policies="adaptive single eager" ;;
                    77) policies="eager adaptive single" ;;
                esac
                for group in $policies; do
                    run_case 4 hysteria 0 0% 0
                done
            done
        fi ;;
    dial-hy2-overlap)
        test -n "${BENCH_TRIAL_SERVER:-}"
        plain_path=1 rollover=4 exit_delay=20 exit_edge=1 reserve=warm meter=append
        run_case 4 hysteria 0 0% 0 ;;
    dial-hy2-predict)
        test -n "${BENCH_TRIAL_SERVER:-}"
        plain_path=1 rollover=4 exit_delay=20 exit_edge=1 reserve=warm meter=mapped
        for pattern in 17 43 77; do
            case "$pattern" in
                17) policies="eager adaptive predict" ;;
                43) policies="predict eager adaptive" ;;
                77) policies="adaptive predict eager" ;;
            esac
            for demand in $policies; do
                run_case 4 hysteria 0 0% 0
            done
        done ;;
    dial-hy2-demand)
        test -n "${BENCH_TRIAL_SERVER:-}"
        plain_path=1 rollover=4 exit_delay=20 exit_edge=1 reserve=warm meter=mapped
        for demand in eager adaptive strict strict eager adaptive adaptive strict eager; do
            run_case 4 hysteria 0 0% 0
        done ;;
    dial-hy2-meter|dial-hy2-soak-stock|dial-hy2-soak-append|dial-hy2-soak-mapped)
        test -n "${BENCH_TRIAL_SERVER:-}"
        plain_path=1 rollover=4 exit_delay=20 exit_edge=1
        order=${1##*-} duration=1800
        if [ "$order" = meter ]; then
            order="stock append mapped mapped stock append append mapped stock"
            duration=0
        fi
        for meter in $order; do
            reserve=warm
            if [ "$meter" = stock ]; then reserve=stock; fi
            run_case 4 hysteria 0 0% "$duration"
        done ;;
    dial-bounded-http)
        test -n "${BENCH_TRIAL_SERVER:-}"
        plain_path=1 rollover=4 exit_delay=20 path_pair=3 http_exit=1 exit_edge=1
        for reserve in stock warm warm stock stock warm; do
            run_case 4 hysteria 0 0% 0
        done ;;
    dial-paths|dial-combined-paths|dial-ledger-paths|dial-bounded-paths)
        if [ "$1" = dial-combined-paths ]; then path_pair=1; fi
        if [ "$1" = dial-ledger-paths ]; then path_pair=2; fi
        if [ "$1" = dial-bounded-paths ]; then path_pair=3; fi
        test -n "${BENCH_TRIAL_SERVER:-}"
        plain_path=1 rollover=4 exit_delay=20
        for layer in hysteria reality websocket; do
            exit_edge=1
            if [ "$layer" = reality ]; then exit_edge=0; fi
            for reserve in stock warm warm stock stock warm; do
                run_case 4 "$layer" 0 0% 0
            done
        done ;;
    dial-weak|dial-pairs|dial-burst|dial-cut|dial-soak-stock|dial-soak-warm)
        test -n "${BENCH_TRIAL_SERVER:-}"
        mixed=1 exit_edge=1 burst=1 rollover=4
        case "$1" in
            dial-cut) reserve=cut; run_case 4 websocket 1 0% 0 1 ;;
            dial-soak-*) reserve=${1##*-}; exit_delay=20; run_case 4 websocket 1 0% 1800 1 ;;
            dial-weak)
                exit_delay=20
                for reserve in stock warm warm stock stock warm; do
                    run_case 4 websocket 1 0.25% 0 1
                done ;;
            dial-burst)
                reserve_burst=1 exit_delay=20
                for reserve in stock warm warm stock stock warm; do
                    run_case 4 websocket 1 0% 0 1
                done ;;
            dial-pairs)
                for exit_delay in 20 10; do
                    for reserve in stock warm warm stock stock warm; do
                        run_case 4 websocket 1 0% 0 1
                    done
                done ;;
        esac ;;
    reserve-clean|reserve-long|reserve-cut)
        mixed=1 exit_edge=1 burst=1 rollover=4
        order="stock warm warm stock stock warm"
        if [ "$1" = reserve-cut ]; then order=cut; fi
        if [ "$1" = reserve-long ]; then exit_delay=20; fi
        for reserve in $order; do
            run_case 4 websocket 1 0% 0 1
        done ;;
    rto-up|rto-down|rto-mixed|rto-paired)
        mixed=1 exit_edge=1 burst=1 rollover=4 rto=${1##*-}
        case "$rto" in mixed|paired) loss=1% ;; *) loss=3% ;; esac
        for seed in 17 43 77; do
            order="0 60000"
            if [ "$seed" = 43 ]; then order="60000 0"; fi
            for floor in $order; do
                run_case 4 websocket 1 "$loss" 0 1
            done
        done ;;
    rollover-3|rollover-4)
        mixed=1
        exit_edge=1
        burst=1
        rollover=${1##*-}
        run_case 4 websocket 1 0% 0 1 ;;
    backup-cold|backup-busy|backup-weak)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        quic_idle=default
        learn=1
        breaker=passive
        secondary=reuse
        replace_peer=1
        backup=1
        loss=0%
        case "$1" in
            backup-busy) frequency=10 ;;
            backup-weak) loss=0.25% ;;
        esac
        for early in 0 1 1 0 0 1; do
            run_case 4 websocket 0 "$loss" 0 "$early"
        done ;;
    delayed-origin|delayed-fault)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        quic_idle=default
        learn=1
        breaker=passive
        secondary=reuse
        if [ "$1" = delayed-fault ]; then replace_peer=1; fi
        for delay in strict grace grace strict strict grace; do
            run_case 4 websocket 0 0% 0
        done ;;
    recovery-plain|recovery-reuse|mixed-recovery-plain|mixed-recovery-reuse)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        quic_idle=default
        learn=1
        replace_peer=1
        breaker=passive
        cycles=45
        secondary=${1##*-}
        case "$1" in mixed-recovery-*) delay=mixed ;; esac
        run_case 4 websocket 0 0% 0 ;;
    secondary-reuse|secondary-busy)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        quic_idle=default
        learn=1
        replace_peer=1
        breaker=passive
        if [ "$1" = secondary-busy ]; then frequency=10; fi
        for secondary in plain reuse reuse plain plain reuse; do
            run_case 4 websocket 0 0% 0
        done ;;
    breaker-loss|breaker-clean|breaker-weak|adaptive-loss|adaptive-clean|adaptive-weak|adaptive-busy)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        quic_idle=default
        loss=0%
        case "$1" in
            adaptive-*) learn=1 ;;
        esac
        case "$1" in
            breaker-loss|adaptive-loss) replace_peer=1 ;;
            breaker-weak|adaptive-weak) loss=0.25% ;;
            adaptive-busy) replace_peer=1; frequency=10 ;;
        esac
        for breaker in control passive passive control control passive; do
            run_case 4 websocket 0 "$loss" 0
        done ;;
    dual-fast|dual-fast-recover)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        fast=exit
        quic_idle=default
        order="0 1 1 0 0 1"
        if [ "$1" = dual-fast-recover ]; then
            replace_peer=1
            order="0 1"
        fi
        for fast_client in $order; do
            run_case 4 websocket 0 0% 0
        done ;;
    dual-recover|dual-short-recover)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        replace_peer=1
        candidate=keepalive
        if [ "$1" = dual-short-recover ]; then candidate=short; fi
        for quic_idle in default "$candidate"; do
            run_case 4 websocket 0 0% 0
        done ;;
    dual-timeout|dual-client-only|dual-keepalive|dual-keepalive-check|dual-short)
        mixed=1
        exit_edge=1
        burst=1
        dual=hy2
        if [ "$1" = dual-client-only ] || [ "$1" = dual-keepalive-check ]; then
            quic_idle=client
            if [ "$1" = dual-keepalive-check ]; then quic_idle=keepalive; fi
            run_case 4 websocket 0 0% 0
        else
            candidate=both
            if [ "$1" = dual-keepalive ]; then candidate=keepalive; fi
            if [ "$1" = dual-short ]; then candidate=short; fi
            for quic_idle in default "$candidate" "$candidate" default default "$candidate"; do
                run_case 4 websocket 0 0% 0
            done
        fi ;;
    dual-idle|dual-mixed|dual-weak)
        mixed=1
        exit_edge=1
        loss=0%
        case "$1" in
            dual-idle) burst=1 ;;
            dual-mixed) paced=60 ;;
            dual-weak) paced=60; loss=0.25% ;;
        esac
        for dual in ws hy2 hy2 ws ws hy2; do
            limit=1
            if [ "$dual" = hy2 ]; then limit=0; fi
            run_case 4 websocket "$limit" "$loss" 0
        done ;;
    hybrid-window|hybrid-window-four)
        h2_pair=1
        mixed=1
        exit_edge=1
        paced=80
        hybrid=1
        h2_split=1
        large=1
        if [ "$1" = hybrid-window-four ]; then large=4; fi
        for preread in 256 2048 2048 256 256 2048; do
            run_case 4 h2 0 0% 0
        done ;;
    hybrid-fault|hybrid-soak)
        hybrid=1
        mixed=1
        exit_edge=1
        h2_split=1
        preread=256
        if [ "$1" = hybrid-fault ]; then
            fault=1
            cut_tls=1
            for cut_bulk in 0 1; do
                run_case 4 h2 0 0% 0
            done
        else
            h2_pair=1
            paced=1800
            run_case 4 h2 0 0% 0
        fi ;;
    h2-bound|h2-bound-weak)
        h2_pair=1
        mixed=1
        exit_edge=1
        h2_split=1
        paced=60
        preread=256
        loss=0%
        if [ "$1" = h2-bound-weak ]; then loss=0.25%; fi
        for h2_bound in 0 4 4 0 0 4; do
            h2_single=0
            if [ "$h2_bound" = 0 ]; then h2_single=1; fi
            run_case 4 h2 0 "$loss" 0
        done ;;
    h2-base|h2-split-soak|h2-bound-soak)
        h2_pair=1
        mixed=1
        exit_edge=1
        paced=1800
        if [ "$1" = h2-base ]; then
            run_case 4 websocket 0 0% 0
        else
            preread=256
            h2_single=1
            h2_split=1
            if [ "$1" = h2-bound-soak ]; then
                h2_single=0
                h2_bound=4
            fi
            run_case 4 h2 0 0% 0
        fi ;;
    h2-split-fault|h2-bound-fault)
        fault=1
        mixed=1
        exit_edge=1
        cut_tls=1
        preread=256
        h2_single=1
        h2_split=1
        if [ "$1" = h2-bound-fault ]; then
            h2_single=0
            h2_bound=4
        fi
        for cut_bulk in 0 1; do
            run_case 4 h2 0 0% 0
        done ;;
    h2-fault)
        fault=1
        exit_edge=1
        cut_tls=1
        run_case 4 websocket 0 0% 0
        preread=256
        run_case 4 h2 0 0% 0
        h2_single=1
        run_case 4 h2 0 0% 0 ;;
    hybrid-4m|hybrid-4m-four|hybrid-large|hybrid-large-four|hybrid|hybrid-weak|h2-mixed|h2-weak|h2-single|h2-single-weak|h2-split|h2-split-weak)
        h2_pair=1
        mixed=1
        exit_edge=1
        paced=60
        loss=0%
        case "$1" in
            hybrid-weak|h2-weak|h2-single-weak|h2-split-weak) loss=0.25% ;;
        esac
        case "$1" in
            hybrid-4m|hybrid-large) large=1; paced=80 ;;
            hybrid-4m-four|hybrid-large-four) large=4; paced=80 ;;
        esac
        for transport in websocket h2 h2 websocket websocket h2; do
            preread=64
            h2_single=0
            h2_split=0
            hybrid=0
            if [ "$transport" = h2 ]; then
                preread=256
                case "$1" in
                    hybrid-4m|hybrid-4m-four) hybrid=1; h2_split=1; preread=4096 ;;
                    hybrid|hybrid-weak|hybrid-large|hybrid-large-four) hybrid=1; h2_split=1 ;;
                    h2-single|h2-single-weak) h2_single=1 ;;
                    h2-split|h2-split-weak) h2_single=1; h2_split=1 ;;
                esac
            fi
            run_case 4 "$transport" 0 "$loss" 0
        done ;;
    h2-window)
        exit_edge=1
        for preread in 64 256 256 64 64 256; do
            run_case 4 h2 0 0% 0
        done ;;
    combined|combined-wide|combined-weak)
        combined=1
        mixed=1
        fast=exit
        exit_edge=1
        paced=60
        width=4
        loss=0%
        case "$1" in
            combined-wide) width=16 ;;
            combined-weak) loss=0.25% ;;
        esac
        for fast_client in 0 1 1 0 0 1; do
            run_case "$width" websocket "$fast_client" "$loss" 0
        done ;;
    fast-fault)
        fast=exit
        mixed=1
        exit_edge=1
        fault=1
        for fast_client in 0 1; do
            for cut_bulk in 0 1; do
                run_case 4 websocket 1 0% 0
            done
        done ;;
    fast-base|fast-soak)
        fast=exit
        mixed=1
        paced=1800
        exit_edge=1
        if [ "$1" = fast-soak ]; then fast_client=1; fi
        run_case 4 websocket 1 0% 0 ;;
    fast-both|fast-stack|fast-fallback|fast-exit|fast-access|fast-hy2)
        exit_edge=1
        fast=${1#fast-}
        limit=1
        protocol=websocket
        ed=0
        case "$fast" in
            access|both) limit=0 ;;
            stack) limit=0; ed=1; fast=both ;;
            hy2) limit=0; protocol=hysteria; fast=exit ;;
        esac
        for fast_client in 0 1 1 0 0 1; do
            run_case 4 "$protocol" "$limit" 0% 0 "$ed"
        done ;;
    cold-fault)
        mixed=1
        exit_edge=1
        fault=1
        for cut_bulk in 0 1; do
            run_case 4 websocket 1 0% 0 1
        done ;;
    cold-ws|cold-split|cold-weak)
        frames=1
        exit_edge=1
        limit=0
        if [ "$1" = cold-split ]; then mixed=1; burst=1; limit=1; fi
        loss=0%
        if [ "$1" = cold-weak ]; then loss=0.25%; fi
        for ed in 0 1 1 0 0 1; do
            run_case 4 websocket "$limit" "$loss" 0 "$ed"
        done ;;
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
    tail-base|tail-reuse)
        mixed=1
        paced=300
        exit_edge=1
        limit=0
        if [ "$1" = tail-reuse ]; then limit=1; fi
        run_case 4 websocket "$limit" 0.25% 0 ;;
    mixed-base|mixed-reuse|cold-soak)
        mixed=1
        paced=1800
        exit_edge=1
        limit=1
        ed=0
        if [ "$1" = mixed-base ]; then limit=0; fi
        if [ "$1" = cold-soak ]; then ed=1; fi
        run_case 4 websocket "$limit" 0% 0 "$ed" ;;
    sustained|drain)
        exit_edge=1
        paced=300
        if [ "$1" = drain ]; then drain=1; paced=60; fi
        for limit in 1 0; do
            run_case 4 websocket "$limit" 0% 0
        done ;;
    chain|chain-http|paced|mixed|mixed-weak|mixed-http)
        loss=0%
        case "$1" in
            mixed|mixed-weak|mixed-http) mixed=1; paced=60 ;;
        esac
        if [ "$1" = mixed-weak ]; then loss=0.25%; fi
        case "$1" in
            chain-http|mixed-http) http_exit=1 ;;
        esac
        exit_edge=1
        if [ "$1" = paced ]; then paced=60; fi
        for limit in 0 1 1 0 0 1; do
            run_case 4 websocket "$limit" "$loss" 0
        done
        if [ "$paced" = 0 ]; then run_case 4 hysteria 0 0% 0; fi ;;
    burst-gate|burst-pairs)
        burst=1
        mixed=1
        exit_edge=1
        order=1
        if [ "$1" = burst-pairs ]; then order="0 1 1 0 0 1"; fi
        for gate in $order; do
            run_case 4 websocket 1 0% 0
        done ;;
    burst)
        burst=1
        mixed=1
        exit_edge=1
        for limit in 1 0; do
            run_case 4 websocket "$limit" 0% 0
        done ;;
    mixed-fault)
        fault=1
        mixed=1
        exit_edge=1
        for cut_bulk in 0 1; do
            run_case 4 websocket 1 0% 0
        done ;;
    fault)
        fault=1
        for mux in 0 1 2 4; do
            run_case 4 websocket "$mux" 0% 0
        done ;;
    soak-base) run_case 4 websocket 0 0% 1800 ;;
    soak-reuse) run_case 4 websocket 1 0% 1800 ;;
    soak-mux) run_case 4 websocket 4 0% 1800 ;;
    *) echo "usage: $0 [baseline|hybrid-4m|hybrid-4m-four|hybrid-window|hybrid-window-four|hybrid-large|hybrid-large-four|hybrid|hybrid-weak|hybrid-fault|hybrid-soak|h2-bound|h2-bound-weak|h2-bound-fault|h2-bound-soak|h2-base|h2-split-soak|h2-split-fault|h2-fault|h2-window|h2-mixed|h2-weak|h2-single|h2-single-weak|h2-split|h2-split-weak|combined|combined-wide|combined-weak|fast-fault|fast-base|fast-soak|fast-exit|fast-access|fast-fallback|fast-both|fast-stack|fast-hy2|cold-ws|cold-split|cold-weak|cold-fault|cold-soak|mux|weak|reuse|reuse-weak|mihomo|mihomo-weak|chain|chain-http|paced|mixed|mixed-weak|mixed-http|burst|burst-gate|burst-pairs|mixed-fault|mixed-base|mixed-reuse|tail-base|tail-reuse|sustained|drain|fault|soak-base|soak-reuse|soak-mux]" >&2; exit 2 ;;
esac
