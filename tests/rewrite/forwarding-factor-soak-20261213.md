# Combined forwarding stability and regression checks, 2026-12-13

Reference main 7504db7. [Short factorial study](forwarding-factor-20261213.md).
The last read-only dmit-la inventory recorded rust-user-connections-7faiuhqa,
Xray 26.10.21 at 1b1647c and Hysteria2 force-brutal at 60 Mbps.
The results below use temporary loopback-only namespaces on that host
and stock Xray clients. All destinations, users, payloads and fixed
exit credentials were synthetic. Independent namespaces ran concurrently
on one host. Scheduling and sampling can affect timing and resource
comparisons. There are no WAN measurements in this report.

## Sustained fixed-budget comparison

[Procedure](benchmark_edge.md#sustained-combined-comparison) at d8661c4.
Linux amd64 Go 1.27.5 binary from f16c7e2, SHA-256
`46e30965fc43bfe6ec6eb00c74076b809c41fec0a9dff9052de592a32e05889d`.
Stock uses the original sender, rapid changes only the sender and
both adds the original recovery exit policy. All arms explicitly
disable loss compensation. This isolates the fixed-budget workload.
It does not reproduce the default loss compensation setting.

Each arm runs a continuous client and server pair over 45 windows
of 40 seconds. A single sentinel is opened before the first window.
Subsequent markers and replies use that connection without reconnects.
Each window downloads 64 MiB and uploads 64 MiB at t=20 s, including
setup and acknowledgement. There are idle gaps. Each download faces
a 100 to 35 to 100 to 25 to 100 Mbps schedule changing at seconds
2, 4, 6 and 8. Access and exit each have 40 ms simulated RTT and
no injected random loss. This tests recurrent bursts on warm QUIC.

Each row pools 3240 fresh application requests. Percentiles are ms
from local TCP open to first response byte. Goodput is the median
of 45 transfers per direction in Mbps. CPU sums client and server
process seconds. RSS is the peak sampled sum in MiB. Drops are
downstream queue counters including protocol traffic. FD ranges
use the last sample of each window. First and last five RSS values
are medians of window peaks. Windows share history and cannot be
counted as 45 independent pairs.

Arm | Seconds | P50/P95/P99 ms | Over 500 ms | Down/up Mbps | CPU s | RSS MiB | Drops
---|---:|---:|---:|---:|---:|---:|---:
soak-stock | 1803.696 | 354.788 / 1480.597 / 2079.68 | 1271 | 46.62 / 89.881 | 203.39 | 107.11 | 140596
soak-rapid | 1803.699 | 242.331 / 263.984 / 294.101 | 0 | 45.936 / 89.877 | 208.32 | 86.0 | 0
soak-both | 1803.703 | 161.96 / 213.672 / 241.743 | 0 | 46.117 / 89.879 | 209.89 | 86.75 | 0

Arm | Handshakes | Accepts | Hits | Misses | Expired | Peak RSS first/last five | Final FD ranges client/core | Max dispatch lag ms
---|---:|---:|---:|---:|---:|---:|---:|---:
soak-stock | 3331 | 3331 | - | - | - | 101.19 / 103.28 | 8-8 / 7-7 | 0.958
soak-rapid | 3331 | 3331 | - | - | - | 83.68 / 84.79 | 8-8 / 7-7 | 1.686
soak-both | 3331 | 3377 | 3152 | 179 | 46 | 85.02 / 85.55 | 8-8 / 7-7 | 1.868

All three client and server pairs ran through
completion. Across the three arms 9720 fresh requests, 21600 persistent
echoes and 8640 MiB per direction completed. No failed authentication,
payload mismatch, observed disconnect or CPU throttle. Every arm
recorded 3331 completed handshakes. The combined arm incurred 46
extra unused preparations, a 1.38% increase in accepts. There were
no preparation failures. Nothing in this test proves real provider
tolerance for idle connections.

Relative to the fixed stock control, the combined treatment reduced
P95 by 85.57% (6.93x), with 1.08% lower download goodput, 0.002%
lower upload goodput, 3.20% more CPU time and 19.01% less peak sampled
RSS. Relative to Rapid alone the incremental P95 reduction was 19.06%.
There were still 179 combined requests over 200 ms. Aggregate hits
cannot be matched to individual request IDs. The three independent
short fixed-profile comparisons reduced P95 by 89.68%, 85.47% and
89.85%. Together these meet the latency and duration targets in this
profile. The 100x target would require 14.81 ms, less than one access
RTT. No such gain is established.

## Cross-path short controls

[Reproduce the paths](benchmark_edge.md#cross-path-controls-for-the-combined-binary)
at d013da2 with the f16c7e2 binary. Six 30 s runs on each path
compared the same executable with the features off and on, in
AB BA AB order. Stock clients ran at four fresh echoes per second.
Each row shows medians of three per-run percentiles in ms, medians
of setup-inclusive rates in Mbps and combined process CPU seconds,
and the largest sampled combined RSS in MiB. P95 reductions are by
pair. Rates cover alternating 1 MiB transfers. They cannot establish
long-transfer throughput.

Path | Arm | P50/P95/P99 | Down/up | CPU | RSS | P95 reduction %
---|---|---:|---:|---:|---:|---:
hysteria | stock | 241.356 / 241.746 / 242.727 | 16.325 / 17.203 | 0.41 | 76.86 | -
hysteria | warm | 160.991 / 161.378 / 161.991 | 18.224 / 20.592 | 0.42 | 76.18 | 33.35 / 33.13 / 33.24
reality | stock | 123.077 / 123.681 / 124.19 | 22.321 / 22.408 | 0.52 | 84.31 | -
reality | warm | 123.156 / 123.777 / 124.541 | 22.412 / 22.422 | 0.56 | 84.39 | -0.23 / -0.02 / -0.1
websocket | stock | 363.753 / 364.559 / 365.593 | 13.752 / 13.799 | 0.62 | 87.11 | -
websocket | warm | 283.394 / 283.951 / 284.339 | 15.086 / 15.915 | 0.64 | 86.66 | 22.11 / 22.08 / 22.1

Reality direct never entered the SOCKS fixture. All six runs had
empty exit counters. The P95 change was below 0.3% in each pair.
Median CPU rose by 0.04 s over 30 s, a small absolute difference
with only three pairs. The controls test the effect of toggling
the features in the overlay. They do not test upgrade compatibility
with a production binary. The HTTP exit and unrelated client
configurations were not retested here.

## Repeated arrivals after idle

[Separate experiment](benchmark_edge.md#a-second-request-after-idle)
at ebfc808. Rebuilt SHA-256
`f8c5c58d6775d38b7208389be1f6840cd060a2ca9b042618b9f359c625314186`.
The regular exit admission policy makes no refill after a long idle
gap. It groups requests within 100 ms. In this workload the bulk
request begins at zero and the first fresh request follows at
62.5 ms, so both can miss without preparing for the request at
187.5 ms. Rebound admits at most one refill on the second arrival
in this group, outside failure cooldown. Both arms use Rapid with
compensation off, one second expiry and the same synthetic endpoint.

Each of six runs had three 40 s windows on the same sentinel.
Exclude the first window of each run from after-idle percentiles,
leaving 432 fresh requests per policy. The second-request P95
uses only six samples and is the maximum. Count accepts and hits
over all three windows per run. CPU values are medians of whole
120 s runs, RSS is the largest sample. Rates are medians of
per-run medians over all three windows.

Arm | After idle P50/P95/P99 ms | Second P95 ms | Over 200 ms | Hits/accepts | Down/up Mbps | CPU s | RSS MiB
---|---:|---:|---:|---:|---:|---:|---:
recovery | 161.922 / 213.706 / 241.722 | 241.722 | 24 | 636 / 681 | 45.97 / 89.876 | 13.91 | 85.69
rebound | 161.997 / 183.835 / 241.736 | 161.596 | 18 | 642 / 681 | 46.206 / 89.879 | 14.19 | 85.38

Pair | Recovery P95 ms | Rebound P95 ms | Reduction % | Change in accepts
---|---:|---:|---:|---:
1 | 214.17 | 182.984 | 14.56 | 0
2 | 213.583 | 184.176 | 13.77 | 0
3 | 213.639 | 183.673 | 14.03 | 0

The extra admission improved the second fresh request and reduced
after-idle P95 in all three pairs. P99 was essentially unchanged.
The same number of accepts served more requests from prepared slots.
This result covers one arrival pattern, with at least one near-term
follow-up. If the burst stops after two requests the extra slot can
expire unused. Rebound passed the SOCKS and Hysteria2 Go package race
tests and matched a repeat build. It has no 30-minute result. Do not
attribute the preceding soak to Rebound.

## Decision and scope

Retain the original combined treatment as a fixed-budget lab candidate.
The largest practical benefit is lower delay for short transactions
while a bulk transfer contends with them. On an uncongested connection,
the short factorial study attributes nearly all of the improvement
to overlapping the exit setup. The default-compensation download
penalty remains unresolved. A production decision would also require
provider compatibility, user isolation across real routes and client
checks outside the synthetic fixture. No trial permits treating
unrelated users as one congestion group.

There were no production config edits, restarts or pushes. Roll back
the test selection by omitting the trial executable and selecting
a standard mode. The experiments require no change to subscriptions,
DNS, user rights or fixed destinations. The laboratory builds target
a synthetic address only.
