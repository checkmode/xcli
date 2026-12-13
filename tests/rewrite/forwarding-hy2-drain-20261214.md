# HY2 flight limits during abrupt capacity reductions

## Scope and design

Reference 7504db7. Each candidate is measured against its own unmodified
scoped Bounded control (7e92496). The stock Xray client stays unchanged.
The [previous cycle study](forwarding-hy2-cycles-20261214.md) showed
faster recovery but more simulated discards. This study tests flight
limits independently of those recovery overlays.

Drain uses one minimum RTT of the current base pacing rate instead of
1.25 when rate is at least a third of nominal and smoothed excess RTT
exceeds both 8 ms and 20% of minimum RTT. Otherwise the ordinary cap
applies. Reserve additionally reduces the normal 1.25 multiplier toward
1.125 from half nominal rate upward. A plateau keeps this cap monotone
in the absence of high delay. Neither policy directly changes pacing.
Both retain the unmodified selector, fallback and datagram minimum.
The shaper schedule is only in the test harness.

[Method](benchmark_edge.md#flight-limits-at-sudden-capacity-cuts).
Three matched pairs per profile with alternating order. Each 72 MiB
stream is verified block by block. Separate synthetic accounts share
one 40 ms propagation RTT FIFO. Service changes from 40 to 16 Mbps
four times on cycles, once on hold. Each user issues 160 short requests
in the first 20 seconds, including the downloader. The 12 MiB steady
control uses 40 Mbps throughout, with 40 probes per user. Local offline
Linux arm64 containers share the same host. No upstream provider, random
loss, real account or public path. Compare within series only.

A service peak is the admitted queue backlog in milliseconds including
the newest packet. The 105 ms queue discards arrivals that would exceed
that backlog. Ten millisecond bins report timing to that granularity.
No claim is made that a queue discard equals a lost application request.

## Repeated changes

Control → treatment, full payload summed over transfer times. P95/P99
use 480 probes per user role in each arm. CPU is summed process time
of clients and server. RSS is the largest sampled combined resident set.

Metric | Drain | Reserve
---|---:|---:
Mbps | 25.7096 → 25.6717 | 25.9920 → 26.1053
Peer P95 ms | 71.60 → 67.47 | 73.59 → 65.09
Peer P99 ms | 93.31 → 86.37 | 101.00 → 82.55
Bulk user P95 ms | 72.98 → 69.43 | 75.86 → 66.67
Bulk user P99 ms | 94.87 → 88.15 | 102.93 → 83.95
Largest block gap ms | 90.85 → 83.18 | 91.82 → 57.19
Discards | 19 → 10 | 35 → 0
Cuts with discards out of 12 | 1 → 2 | 2 → 0
Peak backlog median over cuts, ms | 80.74 → 85.68 | 79.27 → 79.94
Bins reaching 80 ms in first 500 ms after cuts | 28 → 21 | 26 → 9
Median offered Mbps during first 60 ms | 36.29 → 36.99 | 35.59 → 33.20
CPU seconds | 28.36 → 28.42 | 29.02 → 28.84
RSS MiB | 99.23 → 99.05 | 99.29 → 99.11

Every observed discard in these cycling runs fell 40 to under 80 ms
after a reduction. Backlog medians did not fall. The main difference
was in the high end of the queue distribution. The 12 cuts share
three connections per arm, so zero losses in this sample cannot
establish loss-free operation. Scheduling and different starting
states at each reduction may explain part of the variation.

## Sustained constraint

Metric | Drain | Reserve
---|---:|---:
Mbps | 15.3089 → 15.3944 | 15.3249 → 15.4025
Peer P95 ms | 59.91 → 61.55 | 58.05 → 59.05
Peer P99 ms | 87.37 → 74.11 | 87.19 → 81.07
Downloader P95 ms | 63.39 → 62.76 | 59.52 → 61.80
Downloader P99 ms | 91.16 → 77.11 | 90.29 → 82.74
Longest block gap ms | 84.92 → 59.55 | 99.84 → 62.22
Discards | 0 → 0 | 19 → 0
Combined CPU seconds | 46.16 → 46.46 | 46.74 → 46.87
RSS MiB | 98.64 → 98.91 | 98.70 → 98.91

All three original Drain hold pairs failed the simulator P99 bound
of 5 ms (worst 5.983). They were repeated in full. Original hold
Mbps was 15.0078 → 15.0834, with four trial discards and none on
control. All original data and retry files are included. Maximum
accepted cycle/hold simulator P99 was 4.260 ms. No Reserve pair
needed replacement. Reserve paired payload-rate changes were
−0.47%, approximately 0% and +1.80% on cycles, −0.61%, +0.72% and
+1.41% on hold. No consistent throughput gain is established.

## Steady path and decision

Three paired 12 MiB steady trials per build. Median payload Mbps was
37.138 → 37.011 for Drain and 37.160 → 37.436 for Reserve. Peer P99
was 83.619 → 68.901 ms and 85.115 → 67.415 ms respectively. No steady
queue drops occurred. These probe distributions include the idle tail
of the five-second schedule and cannot be compared directly with the
continuous 72 MiB runs.

All 36 accepted downloads and 8,640 scheduled echoes passed. Reserve
merits further evaluation against the stock sender and on other RTTs,
especially where a smaller flight window could reduce utilization.
The existing Bounded candidate remains unchanged. Upload, long-term
stability, competing bulk flows and public performance are unverified
for these two experiments. No service was modified. Omit the test
flags to build the scoped control. The evidence archive can be checked
with shasum -a 256 -c SHA256SUMS and sh verify.sh.
