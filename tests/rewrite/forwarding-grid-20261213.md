# Hysteria2 pacing rate and recovery step, 2026-12-13

## Decision

Retain the [standalone Bounded candidate](forwarding-boundedcore-20261213.md)
for further evaluation on paths where temporary excess pacing is acceptable.
It is unsuitable for enforcing a hard decimal 60 Mbps ceiling.
Do not enable the faster step. In all 16 matched comparisons under
variable capacity the faster step raised first-byte P95 by 5.368 to
29.140 ms and improved whole download throughput by 0.31 to 3.14%.
With either step, removing the boost reduced download throughput in
all 16 variable-capacity comparisons by 4.62 to 7.95%.
These contrasts reuse the same four arms in each block.

This separates the two changes in the [previous experiment](forwarding-ceiling-20261213.md).
With the original step alone, disabling boost changed clean step
P95 by less than 1 ms in every block. On the lossy link it lowered
P95 in every block. Its one-second peak was about 63 Mbps, with a
worst observed aligned surplus under 29 KiB across both variable
profiles. This is a possible policy for users who prioritize limited
bursts over throughput. It still permits token bucket bursts.

The largest P95 change under acceleration appears in the second drop
to 25 Mbps. The next hypothesis is that repeated aggressive probes
overshoot a bottleneck that is still constrained. Compare recovery
with a probe that waits for delivery and delay feedback before
another increase. Measure the trade-off against mode 00 and log the
decision sequence around the drop. The current data do not prove
the cause of the queue growth.

## Evidence

Baseline XCLI main 7504db7. [Build and rerun](benchmark_edge.md#independent-pacing-ceiling-and-recovery-step)
at 2c7f27b. Go 1.27.5 race tests and 163 Python tests passed.
A clean rebuild matched the Linux amd64 test binary SHA-256
`f725fbaa3f194e17bc773bac798e654f4704d377328849b4d2954f9d2b313f0e`.
Run SHA256SUMS verification and sh verify.sh in the evidence archive
to recompute the audits and all tables.

Three overlapping series on dmit-la used separate transient private
loopback networks sharing host scheduling, original Xray clients,
fresh synthetic authenticated SOCKS connections and 40 ms RTT per leg.
No production load, users, upstream providers or public path were tested.
No deployed service changed. To omit the experiment use the standalone
binary without the grid overlay. No service rollback is necessary.

Each profile used four counterbalanced blocks with new processes per
trial. The first bit disables temporary excess pacing. The second
bit accelerates recovery after two clean intervals. Mode 00 is Bounded,
01 adds only faster recovery, 10 removes only excess pacing, and 11
combines both changes. Every arm includes the same sender meter.
The step profile changes 100 to 35 to 100 to 25 to 100 Mbps at
2/4/6/8 seconds. Weak adds independent 0.25% loss per access direction.
Steady holds 100 Mbps throughout without added loss.

All three commands exited zero. Across 48 trials of 40 seconds the
checks covered 3,456 new application replies over warm QUIC, 7,680
persistent echoes and 96 payload transfers of 64 MiB. No missing
replies or observed disconnects. These short trials establish neither
long-term stability nor multi-user fairness for the new modes.

## Tables

First-byte times in ms pool 288 samples per row. Rates are decimal
Mbps. Whole and middle 32 MiB download and whole upload are medians.
CPU is median client plus core seconds. RSS is peak sampled sum.
Drops are summed downstream queue drops.

The sender table reports median per-run maxima over 100 ms, 1 s
and 5 s windows aligned to 100 ms. Boost bins are median counts of
bins containing a target above nominal. Surplus is the worst observed
contiguous excess over the nominal budget, across all four trials.
Chunks are median counts of 256 KiB completions in the first second
after each restoration. Sender bytes are QUIC callbacks, including
retransmissions. The pinned parser and first bin in every trial
confirm that Xray's `60 mbps` is 7,864,320 bytes/s or 62.91456
decimal Mbps. The boost target is 78.6432 Mbps. The 5 s peak is
sensitive to transfer length and capacity changes.

Signed differences follow block order. Positive latency means slower.
The last table groups requests by their start phase.

Profile | Mode | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | 00 | 242.181 | 264.379 | 313.34 | 0 | 48.498 | 43.071 | 87.682 | 4.925 | 79.5 | 0
step | 01 | 242.281 | 282.683 | 314.552 | 0 | 49.802 | 44.983 | 87.748 | 4.79 | 79.76 | 0
step | 10 | 242.375 | 264.011 | 309.233 | 0 | 45.934 | 41.547 | 89.454 | 5.01 | 79.46 | 0
step | 11 | 242.233 | 279.235 | 294.887 | 0 | 46.237 | 41.886 | 87.712 | 4.71 | 79.25 | 0
weak | 00 | 242.296 | 269.755 | 311.887 | 0 | 48.688 | 43.623 | 87.648 | 4.8 | 80.72 | 424
weak | 01 | 242.178 | 281.059 | 312.314 | 0 | 49.475 | 45.181 | 87.692 | 4.73 | 81.45 | 400
weak | 10 | 242.356 | 264.048 | 312.679 | 0 | 45.891 | 41.469 | 89.377 | 4.905 | 80.83 | 411
weak | 11 | 242.429 | 274.825 | 295.327 | 0 | 46.318 | 42.238 | 87.662 | 4.74 | 80.93 | 431
steady | 00 | 241.805 | 242.831 | 243.066 | 0 | 59.15 | 61.733 | 91.273 | 4.725 | 80.24 | 0
steady | 01 | 241.742 | 242.814 | 243.495 | 0 | 59.147 | 61.728 | 91.281 | 4.665 | 80.06 | 0
steady | 10 | 241.805 | 242.828 | 243.25 | 0 | 59.146 | 61.721 | 91.266 | 4.82 | 79.43 | 0
steady | 11 | 241.778 | 242.939 | 243.56 | 0 | 59.148 | 61.73 | 91.248 | 4.675 | 80.79 | 0

Profile | Mode | 100 ms | 1 s | 5 s | Boost bins | Max surplus KiB | Chunks after recovery
---|---|---:|---:|---:|---:|---:|---:
step | 00 | 79.112 | 78.4 | 52.329 | 39.5 | 3099.609 | 25.5/22.0
step | 01 | 79.391 | 78.414 | 54.006 | 40.0 | 3972.493 | 29.0/26.0
step | 10 | 64.484 | 63.023 | 49.242 | 0.0 | 24.882 | 25.0/22.0
step | 11 | 63.662 | 62.975 | 49.257 | 0.0 | 16.745 | 25.0/23.5
weak | 00 | 79.449 | 78.286 | 52.968 | 40.5 | 3258.212 | 26.0/21.5
weak | 01 | 79.284 | 78.28 | 53.751 | 41.0 | 3627.845 | 28.5/26.0
weak | 10 | 64.85 | 63.067 | 49.668 | 0.0 | 28.346 | 25.5/20.5
weak | 11 | 64.036 | 62.95 | 49.564 | 0.0 | 17.524 | 25.5/24.0
steady | 00 | 63.868 | 62.99 | 62.915 | 0.0 | 12.766 | -
steady | 01 | 63.676 | 62.992 | 62.92 | 0.0 | 12.762 | -
steady | 10 | 63.661 | 62.981 | 62.916 | 0.0 | 12.229 | -
steady | 11 | 63.761 | 62.985 | 62.919 | 0.0 | 13.031 | -

Profile | Change | P95 delta ms | Down change % | Up change %
---|---|---:|---:|---:
step | 00 to 10 | -0.471, 0.218, 0.297, 0.795 | -5.42, -4.62, -4.8, -5.74 | 4.08, -0.02, -0.0, 4.06
step | 01 to 11 | -1.994, -3.693, -0.474, -5.016 | -7.95, -6.93, -6.58, -7.13 | -0.08, -0.02, 4.64, -3.89
step | 00 to 01 | 20.803, 13.646, 18.106, 21.211 | 3.14, 2.8, 2.51, 2.34 | 0.0, 0.04, -0.39, 4.1
step | 10 to 11 | 19.28, 9.735, 17.335, 15.4 | 0.37, 0.31, 0.59, 0.83 | -3.99, 0.04, 4.24, -3.86
weak | 00 to 10 | -13.616, -3.533, -18.559, -1.421 | -5.37, -6.74, -5.62, -5.87 | 4.26, 0.04, 0.06, 0.03
weak | 01 to 11 | 9.023, -6.234, -22.152, -8.07 | -7.19, -7.04, -5.41, -6.03 | -0.01, -0.05, -4.05, 0.02
weak | 00 to 01 | 6.501, 12.136, 8.961, 26.517 | 2.44, 2.31, 0.99, 0.57 | 0.29, -0.07, 0.38, 0.14
weak | 10 to 11 | 29.14, 9.435, 5.368, 19.868 | 0.48, 1.98, 1.22, 0.41 | -3.81, -0.17, -3.75, 0.13
steady | 00 to 10 | -0.04, -0.054, -0.086, 0.1 | 0.0, -0.01, 0.0, -0.01 | -0.02, -0.01, 0.01, -0.03
steady | 01 to 11 | 0.26, -0.316, 0.833, -0.14 | 0.0, 0.0, -0.0, 0.01 | -0.09, -0.05, -0.03, 0.05
steady | 00 to 01 | -0.234, -0.017, -0.307, 0.349 | 0.01, -0.01, -0.0, -0.01 | 0.03, 0.05, -0.01, -0.08
steady | 10 to 11 | 0.066, -0.279, 0.612, 0.109 | 0.01, 0.0, -0.01, 0.01 | -0.04, 0.01, -0.06, -0.0

P95 ms | Mode | Initial | Drop 1 | Restore 1 | Drop 2 | Restore 2
---|---|---:|---:|---:|---:|---:
step | 00 | 269.407 | 263.555 | 312.447 | 263.903 | 242.697
step | 01 | 269.61 | 260.74 | 313.135 | 286.248 | 242.759
step | 10 | 269.89 | 255.745 | 294.936 | 263.6 | 243.017
step | 11 | 268.925 | 261.074 | 294.619 | 290.672 | 242.27
weak | 00 | 269.755 | 256.979 | 310.494 | 263.933 | 242.826
weak | 01 | 269.788 | 263.652 | 308.601 | 290.632 | 242.825
weak | 10 | 269.918 | 255.818 | 309.621 | 263.002 | 242.356
weak | 11 | 269.235 | 263.555 | 295.139 | 286.975 | 242.841
