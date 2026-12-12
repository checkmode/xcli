# Cold fallback, connection turnover and warmup jitter, 2026-12-13

## Scope

Reference `7504db7`, round start `2ac5091`. The previous inventory
recorded live release `rust-user-connections-7faiuhqa`. No production
service change, live load test or public link measurement. Synthetic
Xray, Nginx, Hysteria2 and WebSocket clients in private loopback
namespaces on dmit-la use an authenticated fixed SOCKS fixture and
40 ms access plus 20 ms exit RTT. Several trials shared host CPU.
No user traffic was sent through the fixture.

[Reproduce](benchmark_edge.md#first-requests-after-an-active-peer-replacement)
using `522692b`. Each pair uses fresh processes in AB, BA, AB order.
Both arms use idle-only reuse. B alone enables WebSocket early data.
The prior [mixed soak](forwarding-continuity-20261213.md) showed that
all 30 fallback replies over 200 ms in the 15 replacement windows
were the first two on each switch. This prompted a direct test.

## Cold path

Medians of three trial statistics in ms. First reply starts at the first
scheduled operation after the disposable server has been replaced.
WS1 and WS2 are the first two new fallback operations in dispatch order.
Percentiles cover successful fallback requests only.

| Rate | Early | First reply | WS1 / WS2 | WS P50 / P95 / P99 |
|---|---|---:|---:|---:|
| 4/s | off | 517.01 | 266.65 / 264.31 | 141.52 / 142.13 / 264.31 |
| 4/s | on | 476.06 | 225.70 / 141.40 | 141.72 / 142.16 / 223.71 |
| 10/s | off | 565.62 | 265.32 / 263.56 | 141.28 / 141.78 / 143.06 |
| 10/s | on | 526.41 | 226.00 / 223.76 | 141.44 / 141.97 / 143.22 |

Both rates passed the cold gate. All 4/s trials lost one new operation
and completed 129 on fallback. At 10/s the counts were three and 323.
The initial active stream is destroyed in both arms. No writes replayed.
At 4/s the first reply on WS now precedes the second dispatch. The TCP
samples at 2, 5, 20 and 30 seconds changed from two carriers to one in
all pairs. At 10/s the first three operations still overlap. Three
carriers were observed except for one four-carrier control sample.
Three cold operations among 323 can fall outside P99. Warm P95 did
not materially improve.

**The original weak comparison failed the gate.** The last B trial
lost two operations, with first success at 726.062 ms versus 514.965
in A. Before any fallback, the second highest of 24 primary warmup
durations reached 191.747 ms. The implied soft threshold of about
288 ms exceeds the 250 ms spacing. The next request also used the
lost primary. A separate B trial included a 411.122 ms WS reply,
above the maximum control observation of 266.069 ms. The small
random-loss sample does not establish a weak-network tail improvement.

## Connection turnover

In a separate healthy control, 390 verified sequential exchanges on a
dedicated idle reuse port at each rate produced new TCP socket IDs at
requests 1, 129, 257 and 385 at both 3/s and 4/s. Replies on the first
observed use of each socket took 223.9–226.8 ms. Median replies took
141.6 and 141.5 ms. This count-based pattern explains the remaining
cold exchange on the 129th fallback request at 4/s in this fixture.
It is an observation for this build, not a guaranteed protocol limit.

## Controlled latency spikes

At `9287169`, add 50 ms to warmup 12 of 24. Compare unbounded
adaptive timing with a cap at 1.1 times P90 on the P95 estimate,
before the 1.5 multiplier. In the loss-free and 0.25% per-direction
loss scenarios, all six peer replacement pairs changed from two
failed new requests to one. First verified success in the loss-free
trials changed from 726.7 to 475.7 ms (median). In the lossy trials
it changed from 726.1 to 476.2 ms. Healthy controls passed all three
pairs with no failed operations or diversions.

**The separate jitter-backup check failed the count gate.** Both
arms used the P90 cap. In the last ordinary WS control the three
slowest warmups took 191.409, 192.755 and 229.927 ms. Now P90
itself was 191.409 ms, raising the threshold above 250 ms. Two
attempts failed versus one on early WS. The difference occurred
before WS selection. Keep these data separate from the later trials.

## Double-spike follow-up and decision

[Reproduce](benchmark_edge.md#two-warmup-spikes) at `8327564`.
Delay warmups 12 and 19 by 50 ms each, in addition to a cold first
connection. Hold early data on and compare the previous P90 cap
against P75. Both use the same multipliers and hard cooldown.
The candidate reduces the influence of a few slow responses but can
divert more work during legitimate application delays.

| Workload | Median first success A / B ms | Failures per run A / B |
|---|---:|---:|
| Replace peer | 725.380 / 475.655 | 2 / 1 |
| Replace peer, random loss | 725.992 / 475.798 | 2 / 1 |
| Healthy, random loss | 141.822 / 142.242 | 0 / 0 |

All nine pairs passed. Each successful change saved approximately
one 250 ms scheduling interval. All 960 scheduled healthy requests
succeeded on the primary and all six healthy streams remained open.
In a separate three-pair comparison, hold the P75 cap constant on
the lossy path. Early data reduced median time to first success
from 516.216 to 475.766 ms, with 129 successful fallback operations
and one lost primary operation per arm in every pair. These two
effects come from different controls and must not be added together.

Keep both options disabled by default. See the [client guide](../../rewrite/client/README.md).
Use early data only on an explicitly trusted path that excludes the
upgrade header from logging. Limit jitter only for short requests
where the caller can verify transport progress. To roll back, reload
the original client profile and omit limit_jitter. No subscription,
permissions, DNS or server change is needed. Existing Clash and
Shadowrocket clients do not run the Python selector. These short
experiments have no sustained throughput, long-run resource or public
network result for the new combination. Earlier soaks used different
options. A 100-fold forwarding speedup remains unproven.
