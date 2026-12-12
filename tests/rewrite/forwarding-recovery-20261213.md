# Recovery during active fixed-exit traffic, 2026-12-13

## Decision

Keep the [passive selector](../../rewrite/client/README.md#passive-transport-selection-for-short-operations)
opt-in. A caller with two authorized equivalent transports and a short
reply deadline can direct new work to WebSocket when Hysteria2 stops
making progress. Do not retry a write, switch identities, change exits
or choose a direct path. A pending operation can still fail. Existing
Clash and Shadowrocket profiles do not run this Python code.

The [idle experiment](forwarding-idle-20261213.md) left a long gap
before replacement. Here the disposable peer disappears immediately
after a verified echo, with an active QUIC association at the client.
This exposes a roughly 30 s wait for a successful new echo on the
primary alone. The primary can recover later than the application.

## Scope and method

Original reference `7504db7`, local start `f06e3b9`, implementation
`4d54889`. The earlier read-only inventory recorded live release
`rust-user-connections-7faiuhqa`. No production deployment, restart
or live traffic test in this experiment. Xray 26.10.21 on dmit-la
used temporary private network namespaces, synthetic credentials,
40 ms simulated access RTT, 20 ms simulated authenticated SOCKS exit RTT
and the same fixed exit on both routes. Some trials shared host CPU.
No inference about public links, actual residential providers or mobile
clients follows from the artificial delays.

Follow the [reproduction commands](benchmark_edge.md#active-peer-replacement-and-passive-recovery).
Each mode has three fresh process pairs in AB, BA, AB order. Adaptive
trials include 24 successful primary warmups in both arms. Fixed trials
start without history. Early fixed records omit the optional frequency,
adaptive and warmup fields, interpreted as 4/s, false and empty.
Control and candidate are matched within each mode. No direct comparison
of fixed versus adaptive thresholds under identical warmup is claimed.

Measure 40 s of scheduled new eight-byte echoes after a 160 ms startup
allowance. First reply is elapsed time from the first scheduled request
to the earliest complete verified echo, including dispatch lag. The
initial stream is lost on replacement and excluded from both arms.
Each latency percentile uses nearest rank over successes in one run.
Tables give medians of three run statistics in ms unless marked otherwise.

## Replacement results

| Mode | Requests per run | Failures A → B in every pair | First reply A → B | Successful P95 A → B |
|---|---:|---:|---:|---:|
| breaker-loss | 160 | 121 → 2 | 30475 → 766 | 142.7 → 264.4 |
| adaptive-loss | 160 | 120 → 1 | 30224 → 516 | 141.8 → 264.0 |
| adaptive-busy | 400 | 299 → 3 | 30124 → 565 | 142.0 → 263.8 |

A uses only the primary. B uses a plain WebSocket secondary during
recovery. All three adaptive-loss first replies in B were between 515
and 517 ms. At 4/s the first operation fails and the second can use the
secondary. At 10/s three operations start before the soft threshold.
The 120-fold ratio applies only to failed operation counts at 4/s.
First successful reply improved about 59-fold there. The low control
P95 omits 120 failures. Plain fallback has a material latency cost.

## Peer remains healthy

| Mode | Control P50 / P95 / P99 | Passive P50 / P95 / P99 |
|---|---:|---:|
| breaker-clean | 141.37 / 141.73 / 142.18 | 141.52 / 141.96 / 142.28 |
| breaker-weak | 141.37 / 141.74 / 141.88 | 141.48 / 142.01 / 142.96 |
| adaptive-clean | 141.47 / 141.89 / 142.15 | 141.37 / 141.73 / 142.17 |
| adaptive-weak | 141.38 / 141.84 / 142.02 | 141.33 / 141.75 / 142.11 |

Across these 3,840 operations there were no failures or fallback
selections. Weak applies 0.25% random loss in each access direction.
The sentinel stream passed its final echo. An initial fixture timeout
closed silent healthy streams at ten seconds. The completed trials use
a 55 s fixture timeout for this case. A slow origin or correlated packet
loss can still trigger unnecessary switches.

## Reusing fallback connections

Both arms now run the adaptive policy during replacement. Only B
enables the existing single-stream WebSocket mux profile. The table
reports P95 for successful fallback exchanges only, in pair order.

| Mode | Fallback count per arm | Plain P95 | Reuse P95 | Failures per arm |
|---|---:|---:|---:|---:|
| secondary-reuse | 130 | 264.24 / 264.48 / 264.41 | 141.94 / 141.88 / 142.03 | 1 |
| secondary-busy | 325 | 263.93 / 264.22 / 264.23 | 141.78 / 141.76 / 142.05 | 3 |

Median fallback P95 fell by about 46% at both loads. Successful P99
across both routes with reuse was still 263.9 ms at 4/s and 224.1 ms
at 10/s. This tail includes the cost of cold connections.

A cold secondary still pays connection establishment. Reuse speeds up
later exchanges while leaving the initial failed operations and cold
reply delay essentially unchanged. Both arms returned to successful
primary exchanges throughout the last second of every run.

## Limits and rollback

The selector depends on caller feedback. It cannot repair an existing
stream or rescue an already submitted operation. Neither arm tests
simultaneous failure of both routes. The recovery trials measure
availability and echo latency only. They do not establish sustained
throughput, 30-minute stability, CPU or memory cost for this new
combination. [Earlier soaks](forwarding-pools-20261213.md) cover
different client configurations. Before wider use, test repeated
failures, delayed application replies and long mixed transfers with
resource accounting. A 100-fold forwarding speedup remains unproven.

For rollback, stop invoking the selector on new operations, drain
existing requests and restore the original client config without mux.
There is no live configuration change to undo.
