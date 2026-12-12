# TCP timers under mixed load, 2026-12-13

Reference 7504db7, round start a5eab7d. Follow-up to the
[directional experiment](forwarding-rto-20261213.md). Same dmit-la
isolated test runner, stock Xray, synthetic authenticated SOCKS exit.
No production traffic, configuration, users or provider endpoints.
Each run starts a fresh network namespace and processes. The two
series overlapped on the host. CPU and sampled RSS are descriptive.

[Reproduction](benchmark_edge.md#bidirectional-mixed-load-tcp-timers).
Each access direction has 1% random loss, 20 ±10 ms delay and a FIFO
child. Exit RTT is 20 ms. A uses stock timers. B sets a 60 ms minimum
on the interactive client. In paired trials B also sets it on the
inherited Nginx listener. This affects every accepted connection on
that listener. The two series have independent controls. Seeds fix
random sequences but do not align drops across different packet streams.

Times in ms include cold start and full verified echoes, nearest ranks.
Throughput is active transfer Mbps including connection setup. Heartbeat
P99 is the maximum for a single run of 30 beats. Retransmits include
all sockets in each namespace, including bulk traffic. CPU seconds sum
three processes and peak RSS is the maximum sampled sum in MiB.
Pooled rows combine raw samples and sum CPU and retransmits.

| Scope | Seed | Arm | P50 | P95 | P99 | >350 | Down | Up | Heartbeat P99 | Retransmits | CPU | RSS |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| mixed | 17 | A | 143.294 | 234.196 | 402.527 | 6 | 11.979 | 14.954 | 74.932 | 359 | 0.34 | 79.23 |
| mixed | 17 | B | 143.234 | 179.453 | 409.133 | 2 | 14.151 | 16.881 | 74.832 | 231 | 0.35 | 79.46 |
| mixed | 43 | B | 142.275 | 154.501 | 159.614 | 0 | 8.741 | 9.629 | 553.093 | 266 | 0.29 | 79.06 |
| mixed | 43 | A | 142.996 | 156.459 | 194.657 | 0 | 14.186 | 15.452 | 321.248 | 203 | 0.31 | 78.73 |
| mixed | 77 | A | 142.46 | 159.446 | 406.412 | 3 | 13.31 | 13.972 | 72.327 | 251 | 0.29 | 79.54 |
| mixed | 77 | B | 140.946 | 155.921 | 398.917 | 3 | 11.543 | 13.479 | 77.264 | 235 | 0.34 | 79.35 |
| mixed | all | A | 142.974 | 160.702 | 402.527 | 9 | 13.094 | 14.766 | 321.248 | 813 | 0.94 | 79.54 |
| mixed | all | B | 142.121 | 157.318 | 398.917 | 5 | 11.042 | 12.643 | 553.093 | 732 | 0.98 | 79.46 |
| paired | 17 | A | 141.532 | 158.562 | 400.72 | 3 | 14.0 | 8.561 | 70.485 | 413 | 0.31 | 79.65 |
| paired | 17 | B | 143.506 | 158.001 | 254.501 | 0 | 13.017 | 14.594 | 326.707 | 283 | 0.29 | 79.38 |
| paired | 43 | B | 143.582 | 181.755 | 244.946 | 0 | 14.031 | 16.506 | 75.267 | 375 | 0.34 | 79.06 |
| paired | 43 | A | 141.961 | 157.971 | 227.85 | 1 | 10.05 | 17.107 | 321.35 | 261 | 0.27 | 79.75 |
| paired | 77 | A | 140.113 | 174.526 | 224.713 | 1 | 15.117 | 16.462 | 73.783 | 254 | 0.34 | 79.29 |
| paired | 77 | B | 142.842 | 157.198 | 230.937 | 0 | 15.584 | 16.995 | 169.945 | 244 | 0.33 | 78.77 |
| paired | all | A | 141.092 | 159.057 | 400.72 | 5 | 12.654 | 12.712 | 321.35 | 928 | 0.92 | 79.75 |
| paired | all | B | 143.471 | 161.685 | 246.224 | 0 | 14.134 | 15.962 | 326.707 | 902 | 0.96 | 79.38 |

## Decision

All 1,440 short echoes, 360 heartbeats and 72 MiB of payload verified.
No detected disconnects or CPU throttles. Each process set ran for
roughly 30 seconds. This is neither a long soak nor a public path test.

Client-only tuning reduced pooled P95 by 2.1% and P99 by 0.9%.
Download and upload were 15.7% and 14.4% lower. The seed 43 trial
contributed five of seven candidate TCP timeouts. Those counters span
all traffic, including the unmodified bulk port. The results cannot
identify a per-flow cause for the rate differences.

Paired tuning reduced pooled P99 by 38.6% and removed all five
observations above 350 ms. However, P99 increased in two pairs and
pooled P95 increased 1.7%. The apparent upload gain depends on the
8.56 Mbps control in seed 17. CPU totals increased by 0.04 seconds
per series. With only 90 heartbeats per arm the pooled heartbeat
P99 is the maximum. Neither scope supports a general rollout.

Leave the existing optional client setting disabled and use the original
listener. Omitting the flag and returning to the original client profile
removes the experiment. The inherited listener disappears with the unit.
Further latency work should target the serial fixed-exit setup measured
in the [exit trials](forwarding-results-20261212.md#matched-exit-fast-open-soak).
