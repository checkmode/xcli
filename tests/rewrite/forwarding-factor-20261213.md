# Fixed exit preparation crossed with Rapid, 2026-12-13

Reference main 7504db7. Round start ebefaaa. The prior read-only
dmit-la inventory recorded rust-user-connections-7faiuhqa, Xray
26.10.21 at 1b1647c and a 60 Mbps force-brutal sender. This study
used only temporary private network namespaces with synthetic
identities and a loopback authenticated SOCKS exit. The host ran
several independent blocks concurrently. Scheduling can affect
measurements. No public endpoint, provider, deployed client or
production service was exercised.

[Short-run procedure](benchmark_edge.md#factorial-comparison-of-exit-preparation-and-rapid)
at 26ec348. [Combined build](benchmark_edge.md#combined-lab-build-for-exit-preparation-and-sender-feedback)
at f16c7e2. The Go 1.27.5 linux/amd64 build matched its rebuild.
All arms used SHA-256
`46e30965fc43bfe6ec6eb00c74076b809c41fec0a9dff9052de592a32e05889d`.
The two overlay packages passed separate Go race tests.

## Design

Each of three blocks runs all four treatments in a rotated order
with fresh processes. The first label selects stock or Rapid sender
feedback. The second selects a regular or prepared SOCKS exit. Warm
prepares only the TCP connection and SOCKS method selection. Every
application request still performs fresh authentication and CONNECT.
Each 40 s trial includes 64 MiB in each direction, 72 new TCP requests
during download and 160 live echoes. Access and exit RTT are each
40 ms. Steady holds 100 Mbps. The other profiles step to 35 and
25 Mbps for two seconds each, restoring 100 Mbps after each drop.
Weak adds 0.25% random loss and fixed disables sender loss compensation.
These profiles are separate experiments.

## Delivery and cost

A cell pools 216 first-byte samples, measured in ms from local open
to the first response byte over an established QUIC transport. Rates
in Mbps are medians of three full transfers. CPU is median combined
client and server seconds per 40 s. RSS is peak sampled combined MiB.
Slow counts samples over 500 ms. Drops count all downstream queue
drops including artificial loss across three trials.

Profile | Sender-exit | P50/P95/P99 | Slow | Down/up | CPU | RSS | Drops
---|---|---:|---:|---:|---:|---:|---:
steady | stock-stock | 241.913 / 242.769 / 243.463 | 0 | 59.144 / 91.27 | 4.73 | 79.92 | 0
steady | stock-warm | 161.458 / 162.534 / 241.479 | 0 | 59.674 / 91.27 | 4.5 | 81.07 | 0
steady | rapid-stock | 241.82 / 242.978 / 243.651 | 0 | 59.144 / 91.255 | 4.74 | 80.69 | 0
steady | rapid-warm | 161.421 / 162.407 / 241.459 | 0 | 59.673 / 91.28 | 4.73 | 79.65 | 0
step | stock-stock | 333.678 / 1728.522 / 2408.568 | 87 | 49.348 / 87.677 | 4.71 | 100.51 | 9542
step | stock-warm | 249.016 / 1608.343 / 1923.065 | 73 | 49.675 / 87.693 | 4.61 | 108.44 | 9111
step | rapid-stock | 242.397 / 264.98 / 295.594 | 0 | 46.101 / 87.724 | 4.78 | 81.0 | 0
step | rapid-warm | 162.106 / 184.075 / 251.428 | 0 | 45.861 / 87.679 | 4.74 | 79.85 | 0
weak | stock-stock | 359.865 / 1487.1 / 2040.338 | 87 | 49.416 / 87.688 | 4.4 | 109.28 | 10394
weak | stock-warm | 251.239 / 1441.123 / 1848.279 | 66 | 49.781 / 91.255 | 4.33 | 105.13 | 9193
weak | rapid-stock | 242.213 / 264.756 / 307.32 | 0 | 45.886 / 87.683 | 4.59 | 80.62 | 275
weak | rapid-warm | 161.94 / 184.049 / 250.783 | 0 | 45.983 / 87.676 | 4.53 | 79.87 | 304
fixed | stock-stock | 375.996 / 1635.457 / 2102.468 | 87 | 46.776 / 91.242 | 4.63 | 101.49 | 10054
fixed | stock-warm | 227.512 / 1423.599 / 1933.58 | 68 | 46.508 / 87.765 | 4.49 | 100.76 | 8581
fixed | rapid-stock | 242.373 / 264.521 / 310.383 | 0 | 45.79 / 87.716 | 4.64 | 81.19 | 0
fixed | rapid-warm | 161.819 / 182.272 / 250.715 | 0 | 46.138 / 87.804 | 4.62 | 79.04 | 0

## Within-block contrasts

Each cell gives the three block values. Savings and percentage
reductions are positive for faster responses. Positive throughput
changes mean more payload per second. Each comparison holds the
profile and executable fixed.

Profile | Treatment change | P95 saved ms | P95 reduction % | Down change % | Up change %
---|---|---:|---:|---:|---:
steady | stock-stock to stock-warm | 79.868 / 80.452 / 80.327 | 32.91 / 33.13 / 33.08 | 0.89 / 0.9 / 0.88 | 0.0 / -0.11 / -0.03
steady | stock-stock to rapid-stock | -0.411 / 0.0 / -0.146 | -0.17 / 0.0 / -0.06 | -0.02 / 0.01 / 0.0 | -0.03 / -0.02 / -0.01
steady | stock-stock to rapid-warm | 80.334 / 80.582 / 80.318 | 33.11 / 33.18 / 33.07 | 0.87 / 0.89 / 0.9 | 0.03 / -0.14 / 0.01
steady | rapid-stock to rapid-warm | 80.745 / 80.582 / 80.464 | 33.22 / 33.18 / 33.11 | 0.89 / 0.88 / 0.9 | 0.05 / -0.11 / 0.03
steady | stock-warm to rapid-warm | 0.466 / 0.13 / -0.009 | 0.29 / 0.08 / -0.01 | -0.02 / -0.01 / 0.02 | 0.03 / -0.03 / 0.05
step | stock-stock to stock-warm | 201.571 / -12.873 / 274.664 | 11.14 / -0.79 / 15.89 | -0.01 / 0.63 / 1.84 | 0.02 / 0.14 / 0.01
step | stock-stock to rapid-stock | 1544.829 / 1374.469 / 1463.542 | 85.35 / 83.86 / 84.67 | -7.93 / -6.58 / -6.32 | 0.05 / 0.13 / 0.03
step | stock-stock to rapid-warm | 1625.839 / 1453.162 / 1546.153 | 89.83 / 88.66 / 89.45 | -7.73 / -7.04 / -7.03 | -0.02 / 0.15 / -0.0
step | rapid-stock to rapid-warm | 81.01 / 78.693 / 82.611 | 30.56 / 29.74 / 31.18 | 0.21 / -0.5 / -0.75 | -0.07 / 0.02 / -0.04
step | stock-warm to rapid-warm | 1424.268 / 1466.035 / 1271.489 | 88.55 / 88.75 / 87.46 | -7.72 / -7.62 / -8.71 | -0.04 / 0.01 / -0.01
weak | stock-stock to stock-warm | 371.0 / -395.207 / 614.474 | 22.98 / -30.47 / 32.6 | 0.18 / 0.21 / 0.78 | 4.09 / 4.07 / 0.19
weak | stock-stock to rapid-stock | 1350.036 / 1026.228 / 1620.166 | 83.61 / 79.12 / 85.95 | -7.6 / -6.68 / -7.56 | -0.25 / -0.01 / 4.63
weak | stock-stock to rapid-warm | 1433.505 / 1083.433 / 1700.873 | 88.78 / 83.53 / 90.24 | -8.17 / -5.89 / -6.95 | -0.64 / -0.01 / 0.55
weak | rapid-stock to rapid-warm | 83.469 / 57.205 / 80.707 | 31.54 / 21.13 / 30.48 | -0.61 / 0.85 / 0.66 | -0.39 / -0.01 / -3.9
weak | stock-warm to rapid-warm | 1062.505 / 1478.64 / 1086.399 | 85.43 / 87.38 / 85.51 | -8.33 / -6.09 / -7.66 | -4.54 / -3.92 / 0.37
fixed | stock-stock to stock-warm | 205.339 / 61.526 / 395.73 | 11.79 / 4.94 / 21.75 | 0.25 / 0.34 / -0.68 | -3.81 / -3.79 / -3.95
fixed | stock-stock to rapid-stock | 1477.06 / 983.136 / 1554.808 | 84.81 / 78.9 / 85.46 | -1.41 / -2.22 / -0.83 | -3.86 / -3.88 / -3.88
fixed | stock-stock to rapid-warm | 1561.815 / 1065.035 / 1634.607 | 89.68 / 85.47 / 89.85 | -0.13 / -1.48 / -1.82 | -3.9 / -3.77 / 0.0
fixed | rapid-stock to rapid-warm | 84.755 / 81.899 / 79.799 | 32.03 / 31.15 / 30.17 | 1.3 / 0.76 / -1.0 | -0.04 / 0.12 / 4.04
fixed | stock-warm to rapid-warm | 1356.476 / 1003.509 / 1238.877 | 88.3 / 84.72 / 87.02 | -0.38 / -1.81 / -1.14 | -0.09 / 0.03 / 4.11

## Connection accounting

Each row covers 225 authenticated requests including the sentinels
and transfers. Extra accepts are unused preparations. A hit saves
initial setup only. Download first byte is median ms from phase start.

Profile | Arm | Hits | TCP accepts | Download first byte | Worst dispatch lag ms
---|---|---:|---:|---:|---:
steady | stock-stock | 0 | 225 | 243.061 | 0.607
steady | stock-warm | 216 | 231 | 162.781 | 1.018
steady | rapid-stock | 0 | 225 | 243.246 | 0.742
steady | rapid-warm | 216 | 231 | 162.923 | 0.446
step | stock-stock | 0 | 225 | 242.915 | 1.502
step | stock-warm | 216 | 231 | 162.878 | 1.249
step | rapid-stock | 0 | 225 | 243.166 | 0.43
step | rapid-warm | 216 | 231 | 162.594 | 0.428
weak | stock-stock | 0 | 225 | 243.254 | 0.53
weak | stock-warm | 216 | 231 | 162.866 | 0.807
weak | rapid-stock | 0 | 225 | 243.053 | 0.381
weak | rapid-warm | 216 | 231 | 162.489 | 0.291
fixed | stock-stock | 0 | 225 | 242.894 | 0.422
fixed | stock-warm | 216 | 231 | 162.571 | 1.12
fixed | rapid-stock | 0 | 225 | 242.969 | 0.356
fixed | rapid-warm | 216 | 231 | 162.39 | 0.382

## Interpretation

The mechanism that helps depends on load. At steady capacity,
preparing the exit alone saved 79.9 to 80.5 ms of first-byte P95,
consistent with removing two 40 ms setup round trips from the
critical path. Rapid alone changed P95 by less than 0.5 ms.
In each of the six steady warm runs, the first of the 72 fresh
requests was the sole observation above 200 ms. The first wave
still needs attention. Per-arm P99 remains near 241 ms.

When bandwidth changed, Rapid reduced pooled P95 from 1728.522
to 264.980 ms. Preparing the exit on top of Rapid saved another
78.7 to 82.6 ms in each matched block. The combined P95 was
184.075 ms, a 9.39x ratio to stock. This is a direct comparison,
not a sum of separate gains. With injected loss that incremental
saving ranged from 57.2 to 83.5 ms. The improvement from preparing
the exit alone was inconsistent in both dynamic profiles.

The cost is material. With normal compensation the combined download
rate fell 7.03% to 7.73% under the steps and 5.89% to 8.17% with
added loss. When compensation was disabled on every arm, the penalty
under steps was 0.13% to 1.82%. In those fixed runs two upload
comparisons lost about 3.8%. The smaller download gap is consistent
with different above-nominal behavior after a loss. This study did
not trace sender internals to prove its cause. Keep the setting
explicit and separate when comparing long runs.

All 48 short runs completed 3456 fresh requests, 7680 persistent
echoes and 3072 MiB per direction. Every warm run used 77 TCP accepts
for 75 authenticated connections. Reserve counters recorded 72 hits,
three misses and two unused expirations per run. Counters include
bulk and sentinel requests, so they cannot identify which individual
request was a hit. There was no observed disconnect, failed payload,
CPU throttle or authentication shortfall.

The steady stock ceiling allows at most 60/59.144 or 1.015 times
the observed download rate. A 100-fold reduction from 1728.522 ms
would require 17.285 ms, below the 40 ms simulated access RTT.
The result establishes neither 100x nor a WAN claim. Keep both
features in the isolated overlay. For rollback use the stock
executable and standard profiles. The experiment made no live
changes to roll back.
