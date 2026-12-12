# Directional tail loss on a reused WebSocket, 2026-12-13

Round start 5878125, original reference 7504db7. Read-only deployment
check on dmit-la showed rust-user-connections-7faiuhqa, stock Xray
26.10.21 (1b1647c), Linux 7.0.0-43-generic and default minimum RTO
200 ms. No production changes. This is an opt-in Xray client and an
isolated listener experiment. It does not measure deployed client traffic.

## Design

Use the [directional runner](benchmark_edge.md#directional-tcp-loss).
Each private network namespace uses loopback, BBR, synthetic identities,
a fresh Xray client and core, Nginx, 40 ms access RTT and 20 ms exit RTT.
Single-stream idle reuse with WS early data, 4 scheduled requests/s, no
concurrent bulk traffic. Both arms verify each 8-byte echo after opening
a new application connection. Times include the full echo, measured
from dispatch. Scheduled P99 also includes dispatch lag. First eight
requests excluded per process. Seeds 17, 43, 77 in AB, BA, AB order.
Independent namespaces overlapped on the same host, so resource counts
are descriptive. A preliminary upstream series that read the reference
count in place of RTO is excluded. Both formal series use field 12
(zero-based) in [/proc/net/tcp](https://docs.kernel.org/networking/proc_net_tcp.html).

At 3% one-way loss, the sender alone gets TCP_RTO_MIN_US 60000 in B.
For upstream use [Xray socket options](https://github.com/XTLS/Xray-core/blob/1b1647cd9ddf0abc34b981d4611fc03bcac1ca74/transport/internet/sockopt_linux.go).
For downstream both arms inherit a private Nginx listening socket, with
the option set before bind only in B. No sysctl or route changes.

## Results

Each row has 100 warm observations, times in ms, nearest ranks. The
timer column shows median sender RTO. CPU seconds and end RSS (KiB)
sum client, core and Nginx over the entire trial including warmup.

| Loss | Seed | Arm | Timer | P50 | P95 | P99 | Scheduled P99 | >200 | >350 | CPU | RSS |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| up | 17 | A | 240.0 | 141.556 | 388.365 | 394.275 | 429.01 | 6 | 6 | 0.2 | 78100 |
| up | 17 | B | 100.0 | 141.798 | 251.911 | 255.807 | 257.974 | 6 | 0 | 0.21 | 78348 |
| up | 43 | B | 100.0 | 141.833 | 194.679 | 252.944 | 253.026 | 4 | 0 | 0.2 | 77848 |
| up | 43 | A | 240.0 | 141.857 | 181.926 | 391.255 | 391.332 | 2 | 2 | 0.21 | 77916 |
| up | 77 | A | 240.0 | 141.813 | 181.724 | 194.012 | 530.66 | 1 | 1 | 0.2 | 77712 |
| up | 77 | B | 100.0 | 141.975 | 142.751 | 252.32 | 253.522 | 3 | 1 | 0.24 | 77940 |
| down | 17 | A | 260.0 | 141.634 | 183.478 | 408.003 | 454.755 | 5 | 5 | 0.19 | 77980 |
| down | 17 | B | 140.0 | 141.905 | 142.542 | 298.279 | 298.406 | 5 | 0 | 0.23 | 78180 |
| down | 43 | B | 140.0 | 141.725 | 142.2 | 143.111 | 187.056 | 1 | 0 | 0.2 | 77988 |
| down | 43 | A | 260.0 | 141.812 | 142.233 | 142.414 | 303.343 | 1 | 1 | 0.2 | 77668 |
| down | 77 | A | 260.0 | 141.771 | 181.762 | 408.111 | 408.201 | 3 | 3 | 0.21 | 77960 |
| down | 77 | B | 140.0 | 141.874 | 142.299 | 142.37 | 191.175 | 1 | 0 | 0.22 | 78088 |

Pooled by arm, 300 requests each. Loss probes and retransmitted segments
are namespace-wide deltas across warm response windows.

| Loss | Arm | P50 | P95 | P99 | Scheduled P99 | >200 | >350 | Probes | Retransmits |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| up | A | 141.744 | 182.121 | 394.275 | 429.01 | 9 | 9 | 9 | 24 |
| up | B | 141.868 | 194.679 | 254.855 | 255.89 | 13 | 1 | 21 | 28 |
| down | A | 141.728 | 181.626 | 408.111 | 410.085 | 9 | 9 | 19 | 26 |
| down | B | 141.838 | 142.321 | 296.301 | 298.353 | 7 | 0 | 25 | 25 |

## Decision

All 1,296 echoes verified on one carrier per run, zero CPU throttles.
All 38 warm requests above 200 ms shared a measurement window with a
loss probe. Each upstream arm had one TCP timeout, neither downstream
arm had any. No spurious RTO counts. These are associations within this
fixture. The previous mixed-load outliers had no per-window counters.

Upstream pooled P99 dropped 35.4%, but P95 rose 6.9%, retransmissions
rose from 24 to 28 and seed 77 dispatch P99 regressed. The worst
request fell from 638 to 360 ms. Downstream pooled P99 fell 27.4%
and P95 fell 21.6%, with a small P99 regression at seed 43. Scheduled
P99 improved in all six pairs. Low sample counts, different packet
patterns and host sharing limit inference. Mean process CPU per trial
rose from 0.203 to 0.217 s upstream and 0.200 to 0.217 s downstream.
No throughput, public-network, high-jitter or soak claim.

Keep the Linux client flag experimental and off by default. Revert by
returning to the original profile. The listener experiment expires
with its private unit. No deployment recommendation. Before wider use,
compare higher jitter and bidirectional losses with concurrent transfers,
including probe cost and long-run stability. These measurements do not
satisfy the three-pair P95 gate or imply a 100-fold forwarding gain.
