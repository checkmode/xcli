# Equal-volume Hysteria2 transfers, 2026-12-13

XCLI reference 7504db7. Round start 8e9f113.
[Reproduction](benchmark_edge.md#equal-volume-hysteria2-transfers).
Last read-only production inventory recorded dmit-la release
rust-user-connections-7faiuhqa, Xray 26.10.21 1b1647c and server
force-brutal at 60 Mbps. These trials ran in private, loopback-only
network namespaces on dmit-la. The stock Xray client used BBR. All
traffic terminated at a synthetic authenticated SOCKS fixture. There
was no real provider, destination TLS or production endpoint involved.

## Accounting

Each mode launched six fresh processes per side in AB BA AB order.
Trials in different modes could overlap on one host. A persistent
connection opened first, warming the access transport. It sent 160
verified echoes at 250 ms intervals. Each run downloaded 4 MiB, then
uploaded 4 MiB 20 seconds later. All payload bytes were checked.
The weak profile requested unseeded 0.25% access loss in both
directions. The actual dropped packets were not counted.

Total Mbps uses scheduled start through completion, including setup,
dispatch and upload acknowledgment. Receive Mbps uses first byte
through last byte at the receiver. Both count application bytes once
and exclude the idle interval between directions. First byte for
upload is measured at the synthetic exit, before the acknowledgment.
UDP packet counters cover the namespace and cannot establish wire
goodput or loss. Rates are directional. The configured server sending
rate does not imply that the client's upload has the same limit.

The tables give medians of three runs per arm, except that RSS is
the maximum sampled sum in MiB. CPU seconds are summed across client
and server, excluding the Python driver. RSS can miss transient peaks
and double count shared pages. Each direction has just one transfer
per process. Tail quantiles from three runs would be uninformative.

## Stock client and server

One 4 MiB stream versus four independent concurrent 1 MiB streams on
one Hysteria2 outbound. This changes the number of SOCKS connections,
not the underlying transport count. Access RTT is 40 ms throughout.
First ms is the earliest payload byte from scheduled start.

| Exit RTT | Loss | Streams | Down | Up | Receive down | Receive up | First down ms | First up ms | CPU s | RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 40 | 0% | 1 | 36.380 | 59.060 | 49.356 | 102.923 | 242.306 | 201.747 | 0.36 | 76.12 |
| 40 | 0% | 4 | 39.752 | 68.334 | 55.816 | 134.630 | 242.920 | 201.911 | 0.36 | 74.56 |
| 40 | 0.25% | 1 | 36.377 | 59.095 | 49.348 | 102.924 | 242.323 | 201.441 | 0.35 | 75.60 |
| 40 | 0.25% | 4 | 39.746 | 68.654 | 55.774 | 136.108 | 242.552 | 201.858 | 0.36 | 75.92 |
| 20 | 0% | 1 | 45.758 | 90.757 | 56.781 | 147.309 | 142.494 | 111.659 | 0.35 | 72.71 |
| 20 | 0% | 4 | 48.262 | 90.400 | 60.688 | 146.183 | 142.320 | 111.614 | 0.35 | 74.04 |

At 40 ms exit RTT without loss, total download gains were 9.26%,
9.20% and 9.29%, and upload gains 15.92%, 15.54% and 15.62%.
At 20 ms they were 5.53%, 5.45% and 5.46% down and -0.39%,
+1.64% and -2.50% up. Upload did not consistently benefit.

The time from first payload byte until every download stream reached
a quarter fell from 271.98 to 194.96 ms at 40 ms exit RTT. Completion
fell from 679.85 to 601.16 ms on that same clock. Almost all the
improvement appeared early. At 20 ms the corresponding times were
182.95 to 146.40 and 590.95 to 552.90 ms. Faster streams may already
be past a boundary. The milestones do not locate a particular kernel
or transport bottleneck. No long-lived throughput claim follows.

## Two prerequisite requests and one payload

One 4 MiB payload on one connection follows two verified sequential
two-byte exchanges, each on a fresh application connection. No stream
splitting. Compare reserve disabled and the [recovery policy](forwarding-recovery-budget-20261213.md)
on the same trial binary with a 40 ms exit RTT. Both arms use a stock
client. First ms includes the prerequisites and is measured from
scheduled start. The transfer-only clock is reported separately in
the archive. Both use the full 4 MiB numerator.

| Loss | Reserve | Down | Up | Receive down | Receive up | First down ms | First up ms | CPU s | RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0% | Off | 23.864 | 31.901 | 49.395 | 102.923 | 726.507 | 685.375 | 0.42 | 77.59 |
| 0% | Recovery | 28.831 | 34.537 | 49.391 | 103.011 | 484.345 | 605.018 | 0.42 | 75.12 |
| 0.25% | Off | 23.850 | 31.883 | 49.409 | 102.915 | 727.720 | 685.896 | 0.41 | 77.52 |
| 0.25% | Recovery | 28.873 | 34.545 | 49.477 | 102.908 | 483.883 | 604.750 | 0.37 | 75.90 |

Clean paired gains in total payload Mbps were 20.85%, 20.71% and
20.76% down, 8.27%, 8.31% and 8.26% up. Median completion times
fell from 1406.055 to 1163.823 ms and 1051.823 to 971.538 ms.
The corresponding transfer-only rates went from 36.409 to 39.906
and 59.092 to 68.853 Mbps. Receiver rates hardly changed.
With access loss, gains in total Mbps were 21.06%, 25.16%, 19.98%
down and 8.29%, 8.36%, 8.16% up. No claim of a loss-specific
benefit follows from unpaired random loss sequences.

Each reserve run accepted nine exit connections versus seven in the
control. Four sockets were used from the reserve and two expired.
The heartbeat opened before the download and could prime preparation.
The upload followed nearly 20 seconds later with no intervening
new connections. Its first two requests were slow again. This order
confounds direction and idle history. Do not extrapolate the larger
download gain to all downloads. The trial server SHA-256 is
`536c08355ef2c68fc0641867460eece861dfd86f99f0fc2a9171b3cb1338a5e0`.

## Stability and decision

Across 30 runs the fixtures verified a total of 120 MiB in each
direction and 4,800 persistent echo replies. No observed throttling or disconnects.
Only 228 heartbeats began between the scheduled start and operation
completion, including setup. This is a low-duty-cycle workload.
Clean stock 40 ms exit active echo P95 was 80.80 ms for one stream
and 81.63 ms for four. Under loss, the dependent workload active P99
was 82.53 ms with reserve off and 121.88 ms for recovery. The largest echo
times across the full 40 seconds were 148.04 and 149.06 ms respectively.
Do not dismiss the active tail difference or infer a systematic
regression from this sample.

Keep the new transfer accounting in the lab. Never split an arbitrary
application TCP stream into independent target connections. No new
parallel mode or change to production rates is justified. The best
clean total rate gain from the dependent setup experiment is about
1.21x. Even eliminating all pre-payload delay with the measured
49.4 Mbps receive rate would give only about 2.07x over 23.864 Mbps
in that download workload. A 100x target would require about 2,386
Mbps of useful payload at the same size. Further work should address
early transfer ramp-up and sustained throughput separately. Use a
standard runner mode to omit the experiment. No production rollback
is needed.
