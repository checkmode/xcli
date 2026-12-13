# Exit preparation after idle and across arrival offsets, 2026-12-13

Reference main 7504db7. [Prior single-window study](forwarding-pending-20261213.md).
Earlier inventory recorded dmit-la rust-user-connections-7faiuhqa
and Xray 26.10.21 at 1b1647c. All runs use private loopback-only
namespaces, synthetic identities and a fixed synthetic SOCKS exit.
The original Xray client is unchanged. No production traffic or real
provider was exercised. Linux amd64 Go 1.27.5 paired build from
ff852b2. A second build from main matched SHA-256
`60ce93064d1a2864e32d1d0d389fe2c9e8747fe328c8d72ad4ff4741a2ff332e`.

## Hypothesis

The sentinel creates a spare before the first bulk request. The
bulk request can consume it and start a replacement. Join can
wait for that replacement near completion. After a long idle gap
recovery admission instead suppresses the initial fill. A waiter
without a pending fill cannot improve the next request.

Cadence keeps Join and remembers one interval of 1.1 to 60 seconds
followed by a second arrival no earlier than the start of the Join
wait range and less than one second later. A new request after a
gap within 20% of the remembered interval may start one preparation
if normal admission would start none. The prediction is consumed
even if no follow-up arrives. It expires after two minutes.
The state belongs to the synthetic outbound. A closed spare,
retry, cooldown or missing setup estimate clears the history.
No scheduled or authenticated connection is cached. Each request
performs its own authentication and CONNECT.

## Continuous comparison

[Procedure](benchmark_edge.md#continuous-exit-preparation-after-idle)
at ff852b2. The three runs overlap on one host with starts staggered
by seven seconds. Each has one sentinel and 45 successive 40 s
windows. All use the bounded sender. The bounded row uses recovery
admission. Each leg adds 40 ms RTT. Downstream capacity changes
from 100 Mbps to 35/100/25/100 at seconds 2/4/6/8. Each window has
64 MiB down at the origin and 64 MiB up at second 20, plus 160
persistent echoes and 72 new requests starting at 62.5 ms and
spaced 125 ms apart during download. There is no artificial loss.

Times are ms from local open to first reply over warm QUIC.
Percentiles pool 3,240 fresh requests per arm. Rates are median
effective Mbps per transfer. CPU is combined client and server
process seconds. RSS is sampled peak summed MiB. Scheduling can
affect resource results. Windows share history.

Arm | Seconds | P50 | P95 | P99 | Down | Up | CPU | RSS | Drops | Hits | Stale | Accepts
---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
bounded | 1803.705 | 161.991 | 213.758 | 241.901 | 48.733 | 89.879 | 211.8 | 86.45 | 0 | 3152 | 46 | 3377
join | 1803.698 | 162.023 | 213.837 | 241.738 | 48.841 | 89.876 | 207.4 | 86.23 | 0 | 3153 | 45 | 3376
cadence | 1803.699 | 161.94 | 183.31 | 239.977 | 48.896 | 89.882 | 208.71 | 85.77 | 0 | 3239 | 45 | 3376

The first window has the sentinel setup. Window two is the first
return after the upload. Report the remaining 43 windows separately.
The last column pools all requests in those windows including
both early probes.

Arm | Window 1 probes | Window 2 probes | Remaining first P50/P95 | Remaining second P50/P95 | Remaining pooled P95
---|---|---|---|---|---:
bounded | 241.834 / 161.175 | 241.334 / 241.807 | 241.575 / 242.181 | 241.839 / 242.203 | 213.769
join | 179.361 / 160.98 | 241.368 / 241.278 | 241.376 / 241.556 | 241.726 / 241.933 | 213.848
cadence | 179.093 / 160.719 | 241.43 / 241.877 | 180.05 / 180.793 | 161.076 / 161.406 | 183.31

## Arrival sensitivity

[Procedure](benchmark_edge.md#first-request-offset-and-exit-delay)
at f5cea70. Each row compares recovery and Join on the same
bounded sender over three independent AB, BA, AB pairs. Cadence
is excluded from this single-window test. Access RTT is 40 ms.
Only the first fresh request offset and the exit RTT vary. The
remaining 71 fresh requests retain their original start times.
The second starts at 187.5 ms. Idle echoes check the total RTT
and the first dispatch must be less than 5 ms late.

Paired savings are control minus Join in ms. Positive is faster.
Counts sum three runs per policy. Throughput is median Mbps.

Exit RTT | Offset ms | Control first | Join first | Paired savings | Accepts control/join | Download control/join | Upload control/join
---|---|---|---|---|---|---|---
20 | 30.0 | 141.321 / 141.877 / 141.664 | 111.539 / 111.871 / 111.667 | 29.782 / 30.006 / 29.997 | 231 / 228 | 50.622 / 50.322 | 88.012 / 88.021
20 | 62.5 | 101.35 / 101.36 / 100.93 | 101.169 / 100.925 / 100.979 | 0.181 / 0.435 / -0.049 | 228 / 228 | 50.435 / 50.173 | 88.093 / 87.974
40 | 30.0 | 241.502 / 241.542 / 241.343 | 241.456 / 241.228 / 241.144 | 0.046 / 0.314 / 0.199 | 231 / 231 | 49.296 / 48.841 | 87.649 / 87.687
40 | 62.5 | 241.722 / 241.664 / 241.211 | 179.299 / 179.726 / 179.191 | 62.423 / 61.938 / 62.02 | 231 / 228 | 48.815 / 49.332 | 87.776 / 87.695
40 | 95.0 | 161.181 / 161.158 / 161.083 | 160.943 / 161.01 / 161.182 | 0.238 / 0.148 / -0.099 | 228 / 228 | 48.476 / 48.904 | 87.672 / 87.778

## Interpretation and decision

Against Join, Cadence reduced pooled P95 by 14.28%. P99 moved
by only 1.761 ms. All 86 first and second probes in the final 43
Cadence windows finished under 200 ms. All 86 Join probes exceeded
200 ms. The additional 86 preparations matched 86 additional hits.
Both recorded 3,376 accepts and 45 expired slots. CPU increased
0.63% and peak sampled RSS fell by 0.46 MiB. Throughput changed by
less than 0.2% in both directions. No arm had a preparation failure,
sentinel disconnect or fresh response over 500 ms. The last sampled
client and server FD counts stayed at 8 and 7 in every window.
Each arm verified 7,200 persistent replies, 3,240 new replies and
2,880 MiB per direction. The remote files matched the retrieved
SHA-256 digests. All three processes returned zero.

Join alone helped on startup but lost that advantage after long
idle periods. The separate 30 short trials show why the timing
matters. When TCP and method negotiation take about 40 ms, the
30 ms probe saved about 30 ms. With 80 ms setup, that arrival is
too early to wait. The 62.5 ms probe instead saved about 62 ms.
When preparation was already complete the policies were within
0.5 ms on every pair. The short schedules overlapped on the host
after the continuous workload ended. They account for 2,160 fresh
probes, 4,800 sentinel replies and 1,920 MiB per direction.

Keep Cadence experimental. These repeated windows share history
and do not establish independent replication of the Cadence gain.
The timing sweep tests Join only. A mistaken prediction can waste
one connection. The sparse and failed-spare history checks are Go
tests. The earlier peer closure trial did not exercise Cadence.
Vary the idle gap, omit follow-ups and inject peer closures before
generalizing. No deployment, routing, user rights, subscriptions,
DNS or provider settings changed. Drop the trial executable and
choose the original mode to revert.
