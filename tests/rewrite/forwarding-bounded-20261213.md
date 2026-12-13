# Decoupling flight size from recovery pacing, 2026-12-13

Reference main 7504db7. The last read-only [production inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa with Xray 26.10.21
at 1b1647c. No production client, provider or service was exercised.
All trials used synthetic credentials and temporary private loopback
namespaces. Profiles ran concurrently on the same host and overlapped
the start of the separate cross-path comparison. CPU scheduling and
random loss can affect the observations.

## Mechanism and controls

The [compensated soak](forwarding-ledger-soak-20261213.md) localized
a tail penalty to the last open before the second capacity drop.
Ledger increases pacing and flight together. Bounded preserves the
pacing decision but limits the congestion window using the unboosted
rate. At the configured 60 and a 40 ms minimum RTT the resulting
maximum during a premium falls by 98,304 bytes. At 25 Mbps that
difference would take 31.46 ms to serialize if the full difference
were queued. This is a scale estimate. We did not measure occupancy
or use the scheduled change times as controller inputs.

[Procedure](benchmark_edge.md#separating-recovery-pacing-from-the-flight-limit)
at 3d0d55d. Linux amd64 Go 1.27.5 rebuild matched SHA-256
`c512555fa7b47e4c3be7f40590b0c6891bec2d259bfe680db3d65ea2c140a281`.

Each profile rotates Rapid, Ledger and bounded over three triplets.
All use the unmodified Xray client, recovery exit policy and the
same authenticated SOCKS endpoint model. Each leg adds 40 ms RTT.
Step changes downstream capacity from 100 Mbps to 35/100/25/100
at 2/4/6/8 seconds. Weak adds 0.25% loss. Narrow restores 65 Mbps.
Steady holds 100. Each trial uses 64 MiB per direction over 40 s.

Pooled local-open to first response times in ms for 216 fresh requests
per row on warm QUIC. Rates are median full-transfer Mbps. CPU is
median client and server process seconds. RSS is sampled peak MiB.
Drops are summed downstream queue drops. The last column shows the
three individual times in ms for the 48th scheduled open at 5.9375 s,
including the steady control with no change. All samples count.

Case | P50 | P95 | P99 | Down | Up | CPU | RSS | Drops | Probe 48
---|---:|---:|---:|---:|---:|---:|---:|---:|---
step rapid | 161.896 | 184.058 | 251.043 | 45.88 | 87.789 | 4.98 | 78.82 | 0 | 251.84 / 251.04 / 251.16
step ledger | 161.997 | 192.547 | 284.196 | 49.297 | 87.782 | 4.75 | 81.02 | 0 | 285.26 / 284.6 / 284.2
step bounded | 161.932 | 184.418 | 251.003 | 48.853 | 87.769 | 4.87 | 79.23 | 0 | 251.79 / 251.0 / 251.11
weak rapid | 162.022 | 206.149 | 251.068 | 45.891 | 87.67 | 4.62 | 80.91 | 293 | 251.6 / 251.3 / 251.07
weak ledger | 161.857 | 202.313 | 283.428 | 49.631 | 87.691 | 4.56 | 81.04 | 306 | 283.43 / 284.16 / 284.38
weak bounded | 161.949 | 182.922 | 249.346 | 48.841 | 87.684 | 4.81 | 80.71 | 333 | 250.95 / 249.35 / 249.38
narrow rapid | 162.256 | 181.413 | 251.025 | 45.944 | 87.716 | 4.81 | 79.42 | 0 | 252.22 / 251.56 / 251.03
narrow ledger | 162.859 | 182.096 | 241.555 | 45.745 | 87.72 | 4.68 | 79.36 | 0 | 249.08 / 240.51 / 249.65
narrow bounded | 162.57 | 182.788 | 241.509 | 45.88 | 87.769 | 4.72 | 79.51 | 0 | 251.69 / 250.78 / 240.96
steady rapid | 161.401 | 162.634 | 241.059 | 59.674 | 91.284 | 4.66 | 80.43 | 0 | 161.7 / 162.0 / 161.02
steady ledger | 161.425 | 162.373 | 241.264 | 59.672 | 91.263 | 4.54 | 79.48 | 0 | 161.58 / 161.66 / 161.35
steady bounded | 161.383 | 162.421 | 241.128 | 59.675 | 91.3 | 4.5 | 79.87 | 0 | 161.35 / 160.81 / 161.49

Paired changes in percent for bounded in each rotated triplet.
Positive means improved performance in the indicated metric.

Profile | Baseline | P95 reduction | Download change | Upload change
---|---|---|---|---
step | rapid | 1.77 / -0.27 / -0.89 | 6.55 / 5.09 / 6.8 | -0.14 / -0.02 / 4.17
step | ledger | 5.69 / 3.22 / 3.86 | -0.84 / -2.2 / -0.83 | -0.13 / 0.04 / 4.08
weak | rapid | -1.96 / 11.63 / 4.12 | 7.21 / 6.43 / 4.69 | 0.02 / 3.97 / 0.4
weak | ledger | 13.45 / 5.37 / 3.95 | 1.01 / -2.08 / -2.77 | -0.01 / 0.01 / -0.07
narrow | rapid | -0.65 / 0.8 / -0.49 | -0.96 / 0.22 / -0.34 | 0.5 / 4.06 / -0.14
narrow | ledger | -0.51 / 1.36 / -0.4 | 0.01 / 0.33 / 0.19 | -3.81 / 4.06 / -0.04
steady | rapid | 0.15 / -0.13 / 0.18 | 0.01 / -0.0 / 0.0 | -0.02 / 0.08 / 0.03
steady | ledger | -0.14 / -0.42 / 0.06 | 0.01 / -0.01 / 0.01 | 0.01 / 0.11 / -0.06

## Decision on the flight limit

All 36 trials completed, including 2,592 fresh replies, 5,760
sentinel echoes and 2,304 MiB in each direction. The second drop
probe improves in each of the step and weak triplets against Ledger.
Step pooled P99 improves by 33.193 ms. The corresponding goodput cost
is 0.444 Mbps (0.90%). Against Rapid the same arm gains 6.48% in
median download and keeps essentially the same P99. Weak pooled
P99 improves by 34.082 ms versus Ledger but CPU rises from 4.56 to
4.81 process seconds and median download falls 1.59%. Weak queue
drops include random losses. Narrow and steady show no consistent
latency benefit. The change is a candidate for further testing,
not a proven universal improvement.

This isolates the effect of the flight decision in the tested
workload. The short trials have only three samples per transition.
A separate sustained test and tests with other RTTs and bottleneck
timings are needed. Do not transfer the Ledger soak to bounded.

## Separate cross-path check for Ledger

[Runner](benchmark_edge.md#ledger-cross-path-controls) at a27b83a.
These are separate 30 s trials with the **0925b31 Ledger binary**
used by the compensated soak. SHA-256
`d941f8bb167cc095bee0a04d96686f3eabe0c3b18de406c951df9e256ceae690`.
Stock selects the original sender and ordinary exits. Warm selects
Ledger and the recovery exit policy. Reality uses neither feature.
WebSocket only uses exit preparation. The fixed exit is synthetic
SOCKS, with fresh authentication and CONNECT per request.

Each path runs stock/warm, warm/stock, stock/warm. Each row shows
medians of three run percentiles in ms, median effective Mbps from
alternating 1 MiB transfers, median process CPU seconds and maximum
sampled RSS in MiB. P95 reductions are paired in run order. These
short-transfer rates are not comparable to the 64 MiB bulk results.

Path | Arm | P50 | P95 | P99 | Down | Up | CPU | RSS | Hits | P95 reductions %
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---
hysteria | stock | 241.428 | 241.932 | 243.086 | 16.319 | 17.195 | 0.45 | 76.25 | 0 | –
hysteria | warm | 161.154 | 161.644 | 162.079 | 18.23 | 20.583 | 0.49 | 76.5 | 375 | 33.18 / 33.17 / 33.19
reality | stock | 123.381 | 123.982 | 124.31 | 22.347 | 22.403 | 0.59 | 84.05 | 0 | –
reality | warm | 123.429 | 124.026 | 124.426 | 22.365 | 22.422 | 0.63 | 84.03 | 0 | 0.42 / -0.04 / -0.29
websocket | stock | 364.373 | 364.938 | 365.369 | 13.734 | 13.793 | 0.7 | 86.71 | 0 | –
websocket | warm | 283.92 | 284.586 | 285.293 | 15.826 | 15.909 | 0.73 | 86.83 | 375 | 22.01 / 22.06 / 22.03

All 18 path trials completed. They cover 2,160 fresh requests, 540
persistent echoes and 108 bulk transfers. The direct control had
no reserve events. Its median P95 changed by +0.044 ms. All paired
P95 reductions on the fixed paths were positive. The WebSocket
improvement and [earlier factorial study](forwarding-factor-20261213.md)
support attributing most of the light-load effect to the exit.
No evidence here shows a 33% gain from the sender alone. CPU
medians rose 0.03 to 0.04 process seconds per 30 s across paths,
including the direct control. Absolute RSS differences were below
0.3 MiB. These short profiles do not establish CPU cost at saturation.

## Stage assessment

The [short Ledger comparison](forwarding-ledger-20261213.md) clears
the 30% P95 threshold on three independent step triplets against
the stock sender with exit setup held constant. The continuous
comparison confirms 86.55% lower P95 over 30 minutes with a 1.61%
loss in download goodput and 0.48% more CPU. The separate cross-path
controls show no large loss in latency or payload rate on those paths.
This is evidence for Ledger in the isolated workload. The bounded
variant still needs its own endurance run. Neither candidate is an
installed XCLI feature.

The measured 7.43x P95 ratio still falls short of 100x. The target
15.88 ms is below the 40 ms simulated access RTT. A 100x increase
over the 49.554 Mbps sustained stock median would require 4.96 Gbps
through a 100 Mbps access ceiling. Remaining work includes testing
the bounded policy at other RTTs and loss patterns, checking
independent users sharing a bottleneck, and measuring the CPU cost
of exit preparation at higher request rates. No claim applies to
a public path, a real residential provider or the separate HTTP exit.
All changes are laboratory-only. Omit the trial executable to roll
back. No live routing, clients, DNS, subscriptions or rights changed.
