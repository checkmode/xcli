# XCLI forwarding stage evidence, 2026-12-13

## Scope

Project baseline main 7504db7. The [read-only inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa and Xray
26.10.21 at 1b1647c. It identified Reality direct, WebSocket and
Hysteria2, with authenticated SOCKS and HTTP exits. This report
models those path types with synthetic endpoints. The inventory is
historical. No provider traffic, production load, configuration
changes, restarts or public Internet measurements were involved.

[Run and verify](benchmark_edge.md#direct-sender-replication-and-cross-path-checks)
at 8b20a2a. All arms use the same Go 1.27.5 Linux amd64 trial core
from 3d0d55d. A clean rebuild from that revision passed the two
Go race suites and matched the measured executable byte for byte.
SHA-256 `c512555fa7b47e4c3be7f40590b0c6891bec2d259bfe680db3d65ea2c140a281`. The original
client remains unchanged. All short pairs used independent processes
in AB BA AB order. Series overlapped on one host in separate private
network namespaces with CPUWeight 5. Use the pairs within each
series. This design cannot remove host scheduling effects.

## Hysteria2 sender only

The control uses the original sender logic in the instrumented build.
Both arms use recovery admission on a synthetic SOCKS exit, fresh
authentication and CONNECT, with the same 60 Mbps sender setting.
[Bounded](forwarding-bounded-20261213.md) separates pacing recovery
from the flight limit. Access and exit each add 40 ms RTT. Downstream
capacity starts at 100 Mbps, then changes to 35/100/25/100 at
2/4/6/8 seconds. Weak adds 0.25% loss per access direction.
Steady holds 100 Mbps and adds no loss. Repeat uses the step profile
again after the first set, prompted by lower upload rates.

Each 40 s trial has 64 MiB each way, 160 persistent echoes and 72
fresh requests on warm QUIC during download. Latencies are pooled
local-open to first-byte ms, 216 samples per row. Rates are medians
of whole transfers in Mbps. CPU is median client plus core seconds,
RSS is maximum sampled sum in MiB. Drops count the downstream queue.
The last column counts replies above 500 ms.

Profile | Sender | P50 | P95 | P99 | Down | Up | CPU | RSS | Drops | Slow
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | stock | 241.633 | 1638.824 | 2074.681 | 49.757 | 91.25 | 4.68 | 106.51 | 9436 | 75
step | bounded | 161.945 | 180.564 | 251.739 | 48.54 | 87.723 | 4.97 | 80.43 | 0 | 0
steady | stock | 161.435 | 162.47 | 241.45 | 59.674 | 91.275 | 4.83 | 81.05 | 0 | 0
steady | bounded | 161.393 | 162.52 | 241.429 | 59.679 | 91.255 | 4.88 | 80.42 | 0 | 0
weak | stock | 241.551 | 1329.751 | 2255.057 | 49.518 | 87.668 | 4.84 | 105.97 | 9726 | 74
weak | bounded | 161.722 | 210.234 | 250.904 | 48.688 | 87.721 | 4.66 | 79.95 | 310 | 0
step-repeat | stock | 241.836 | 1311.529 | 2319.493 | 49.548 | 87.793 | 4.69 | 100.37 | 8621 | 68
step-repeat | bounded | 161.817 | 181.979 | 250.861 | 48.592 | 87.693 | 4.97 | 80.0 | 0 | 0

Signed changes in percent. Each cell keeps all three pairs in
chronological order. Negative P95 changes mean lower latency.
Scheduled P95 includes dispatch lag.

Profile | P95 | Scheduled P95 | Down | Up
---|---|---|---|---
step | -89.377 / -87.252 / -88.916 | -89.37 / -87.244 / -88.907 | -2.445 / 0.618 / -3.136 | -3.874 / -3.864 / -3.877
steady | 0.022 / 0.126 / -0.234 | 0.027 / 0.057 / -0.219 | 0.063 / 0.01 / -0.008 | -0.06 / 0.0 / -0.027
weak | -89.377 / -85.985 / -83.139 | -89.37 / -85.98 / -83.132 | -2.662 / -0.713 / -2.418 | 0.06 / 3.917 / -3.979
step-repeat | -86.312 / -86.125 / -85.169 | -86.305 / -86.116 / -85.164 | -1.113 / -3.567 / -2.69 | 0.029 / -0.0 / -0.163

## Continuous evidence

Rechecked the [earlier two 30 minute arms](forwarding-bounded-soak-20261213.md)
with the same executable digest and tracing disabled. Each completed
45 windows, 7,200 persistent replies, 3,240 independent opens and
2,880 MiB each way. No failed preparations, cuts or missing replies.
Windows share session history and count as one run per arm.

Sender | Seconds | P50 | P95 | P99 | Down | Up | CPU | RSS | Drops | Slow
---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
stock | 1803.706 | 293.282 | 1568.244 | 2133.081 | 49.582 | 89.878 | 206.82 | 108.56 | 141571 | 1037
bounded | 1803.701 | 161.989 | 213.773 | 241.673 | 48.781 | 89.873 | 206.82 | 86.21 | 0 | 0

## Upload timing

Durations in ms from phase origin to 16 MiB, then from 16 MiB to
64 MiB at the synthetic receiver. Each value is a median. Gap counts
are transfers with any interval over 100 ms between consecutive
verified 256 KiB chunks. This diagnostic excludes startup and the
last acknowledgement. A gap alone does not establish a disconnect.

Series | Arm | First 16 MiB | Last 48 MiB | Gaps | Transfers
---|---|---:|---:|---:|---:
step | stock | 1602.859 | 4239.947 | 0 | 3
step | bounded | 1840.006 | 4239.842 | 3 | 3
steady | stock | 1601.715 | 4239.942 | 0 | 3
steady | bounded | 1602.313 | 4239.835 | 0 | 3
weak | stock | 1867.302 | 4230.264 | 2 | 3
weak | bounded | 1840.131 | 4241.246 | 2 | 3
step-repeat | stock | 1835.2 | 4239.987 | 3 | 3
step-repeat | bounded | 1842.369 | 4239.534 | 3 | 3
continuous | stock | 1693.416 | 4239.706 | 39 | 45
continuous | bounded | 1693.692 | 4239.722 | 36 | 45

## Separate path controls

Each 30 s run has 120 fresh echoes, 30 persistent echoes and six
alternating 1 MiB transfers. Medians of three run percentiles and
rates, median CPU seconds, maximum sampled RSS. CPU and RSS include
nginx where present. These rates include setup on short transfers.
Warm selects Bounded on Hysteria2 and exit preparation on SOCKS.
WebSocket exercises only exit preparation. Reality exercises neither.
HTTP uses ordinary authenticated CONNECT in both arms. Its warm label
selects the sender only. These controls check for interaction with
other paths. They cannot isolate sender effects on the SOCKS route.

Path | Arm | P50 | P95 | P99 | Down | Up | CPU | RSS
---|---|---:|---:|---:|---:|---:|---:|---:
hysteria | stock | 241.569 | 242.036 | 242.287 | 16.321 | 17.193 | 0.47 | 76.99
hysteria | warm | 161.175 | 161.556 | 161.907 | 18.217 | 20.578 | 0.49 | 76.16
reality | stock | 123.205 | 123.91 | 124.269 | 22.399 | 22.427 | 0.58 | 84.03
reality | warm | 123.295 | 123.808 | 124.119 | 22.309 | 22.41 | 0.61 | 83.99
websocket | stock | 364.238 | 364.828 | 365.214 | 13.749 | 13.788 | 0.69 | 87.0
websocket | warm | 283.822 | 284.444 | 285.111 | 15.068 | 15.908 | 0.71 | 86.5
hysteria-http | stock | 161.518 | 161.948 | 162.16 | 18.821 | 19.975 | 0.53 | 76.88
hysteria-http | warm | 161.641 | 162.111 | 162.281 | 18.82 | 19.968 | 0.57 | 76.96

* hysteria paired P95 reductions (%) 33.25 / 33.26 / 33.16
* reality paired P95 reductions (%) 0.14 / -0.11 / -0.03
* websocket paired P95 reductions (%) 22.08 / 21.94 / 22.05
* hysteria-http paired P95 reductions (%) -0.04 / -0.13 / -0.05

## Decision and remaining limits

The isolated latency criterion is met for Hysteria2 over a prepared
fixed SOCKS exit with changing access capacity. All six no-loss
pairs reduced P95 by 85.17–89.38%. All three weak pairs cleared
83%. Steady capacity provided no comparable gain. No profile
delivered a repeatable 50% throughput improvement. The cross-path
controls showed no substantial latency or throughput regression.
These are engineering judgments about these workloads. Short CPU
samples varied, including a 0.04 s increase on HTTP and 0.29 s on
the first step series. Sustained CPU was equal at 206.82 s per
arm and peak sampled memory fell 20.59%. The sustained download
cost was 1.62%. The largest individual clean download loss was 3.57%.

The new 48 short trials verified 4,608 fresh replies and 4,560
persistent echoes. All five remote commands exited successfully.
The first step series lost about 3.9% upload speed in every pair.
The second series differed by at most 0.17%. In that series both
arms had an early upload gap in every transfer. Across the sustained
runs 39/45 stock and 36/45 bounded uploads contained such a gap.
The last 48 MiB took about 4.24 s in both arms. Instrument the
client send queue, server read progress and synthetic exit writes
for the first 16 MiB before assigning the delay to a component.

In the sustained case the P95 ratio was 7.34x. Reaching 100x would
require another 13.63x, down to 15.68 ms. Even one application echo
traversing the 40 ms access and 40 ms exit legs needs at least 80 ms
under this model. That caps this ratio at 19.60x without changing
the path or semantics. A 100x download from 49.582 Mbps requires
4.958 Gbps through a simulated 100 Mbps link. Neither result implies
a public network speedup. Next examine the early upload gap and
independent users sharing a bottleneck. Keep Bounded experimental.

[Cold starts](forwarding-first-wave-20261213.md) and [idle exit
failures](forwarding-irregular-20261213.md) are separate studies
with distinct treatments. The main stability evidence covers the
loaded Hysteria2 SOCKS workload for 30 minutes. The tests do not
establish long-duration HTTP, Reality or WebSocket performance.
Rollback consists of omitting the trial binary. No client, user
permissions, fixed routes, subscriptions or DNS settings changed.
