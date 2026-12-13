# Reversible one-RTT Hysteria2 pacing, 2026-12-13

## Decision

Keep [Bounded](forwarding-boundedcore-20261213.md) unchanged. With
clean capacity steps, probe P95 improved in all three pairs by
6.207 to 7.171 ms, but download goodput declined 0.35 to 2.99%.
Weak P95 changed by -5.576, +6.185 and -4.337 ms. Pooled P99 rose
on all three profiles. The upload variance also occurred in steady
trials without pulses. This evidence does not establish a repeatable
overall improvement or a public speedup.

The sender tried 46 small pulses. All 31 whose entire observation
was inside reduced capacity failed both delivery and delay checks.
Of 12 entirely after restoration within the first second, all passed
the delay check and only three reached the 102% delivery requirement.
Three observations overlapped a capacity change and two were accepted.
Classifying the last two by start time alone would incorrectly
suggest a decision while the cap was still low.

The peak planned extra budget was 16,383 bytes. The greatest observed
surplus against a constant pre-probe rate was 23,973 bytes. This
includes callback timing, packet batching and the final packet.
The largest observed interval to reset the pacing target was
41.173 ms. The confirmation took about 81 ms. These are observations
on a simulated 40 ms access path and do not guarantee a hard limit.

The final table applies alternative delivery tests to the same
observations, retaining the delay check. A 101% threshold would
have admitted 11 of 12 observations just after restoration. The
historical sequence would change after an earlier decision, so
this gives no latency or throughput estimate. Compare it against
the original controller in fresh trials and vary restoration timing.
The observed rate uses an interval spanning two RTTs, including ACKs
for packets sent before the pulse. Directly correlating delivered
bytes with the probe's packet range may give a less diluted signal.

## Scope and reproduction

Project reference 7504db7. [Run instructions](benchmark_edge.md#reversible-one-rtt-probe)
at b7342e0. This follows the [delivery feedback study](forwarding-feedback-20261213.md).
Both modes use the same metered Linux amd64 lab binary, stock client
and synthetic authenticated SOCKS exit. The Go 1.27.5 build reproduced
SHA-256 `bacea032a9c536e754898607d0f2d6560e83df59e0f470dbe3185c6f3051d923`.
The previous feedback overlay also rebuilt byte identically.
Go race tests and 165 Python tests passed. Verify SHA256SUMS and
run sh verify.sh in the offline bundle to recompute the tables.

The three series overlapped in private loopback namespaces on dmit-la
and shared host scheduling. No live service, public provider or actual
user traffic participated. No production changes or rollback required.
Use the previous standalone binary without the test overlay to omit
the experiment. All three commands exited zero. The checks covered
2,260 recorded decisions, 1,296 new replies on warm QUIC, 2,880
persistent echoes and 36 transfers of 64 MiB. No missing replies
or observed disconnects. No endurance claim for this variant.

Each profile runs three independent AB BA AB pairs. Access and exit
RTT are 40 ms each. Downstream capacity moves through 100, 35, 100,
25 and 100 Mbps at two-second intervals. Weak adds 0.25% loss per
access direction. Steady holds 100 Mbps and has no injected loss.
The base uses the original Bounded policy. Probe increases pacing
for one minimum RTT below two thirds of nominal after a clean update.
The ordinary flight window and existing 125% recovery credit remain.

## Tables

Each arm pools 216 first-byte samples in ms. Whole download, middle
32 MiB download and upload are medians in decimal Mbps. CPU is median
client plus server seconds. RSS is peak sampled sum. Drops are summed
downstream queue drops. The sender table uses median maximum rates
on 100 ms aligned windows. Boost bins count bins above the nominal
62.91456 Mbps. Surplus is the worst contiguous excess above nominal.
Recovery counts 256 KiB chunk completions within the first second
after each restoration. Positive paired P95 changes are slower.

Pulse timing is in ms and pulse volumes in bytes relative to the
current reduced rate. During and after exclude observations touching
a capacity transition. Delay is smoothed RTT above minimum. Delivery
is relative to the pre-pulse rate. Offline threshold counts use
delivery percentages rounded to three decimal places.

Profile | Mode | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | rttbase | 242.284 | 263.886 | 310.73 | 0 | 49.195 | 44.171 | 87.679 | 4.81 | 81.14 | 0
step | rttprobe | 242.399 | 257.113 | 313.584 | 0 | 48.876 | 43.2 | 87.702 | 4.97 | 79.06 | 0
weak | rttbase | 242.364 | 263.345 | 311.156 | 0 | 49.076 | 44.07 | 87.134 | 4.83 | 80.43 | 318
weak | rttprobe | 242.23 | 257.416 | 312.471 | 0 | 48.912 | 44.106 | 91.192 | 4.91 | 79.82 | 338
steady | rttbase | 241.706 | 242.665 | 243.014 | 0 | 59.145 | 61.714 | 91.259 | 4.53 | 79.12 | 0
steady | rttprobe | 241.786 | 242.665 | 243.227 | 0 | 59.148 | 61.722 | 91.264 | 4.79 | 81.01 | 0

Profile | Mode | 100 ms | 1 s | 5 s | Boost bins | Max surplus KiB | Chunks after recovery
---|---|---:|---:|---:|---:|---:|---:
step | rttbase | 79.318 | 78.37 | 53.464 | 40 | 3371.947 | 27/24
step | rttprobe | 79.644 | 78.322 | 52.635 | 40 | 3248.308 | 25/21
weak | rttbase | 79.664 | 78.39 | 52.52 | 39 | 3460.648 | 25/23
weak | rttprobe | 79.432 | 78.222 | 53.842 | 39 | 3333.222 | 28/22
steady | rttbase | 63.487 | 62.973 | 62.915 | 0 | 8.981 | -
steady | rttprobe | 63.591 | 62.97 | 62.918 | 0 | 9.606 | -

Profile | Change | P95 delta ms | Down change % | Up change %
---|---|---:|---:|---:
step | rttbase to rttprobe | -7.171, -6.295, -6.207 | -2.99, -0.64, -0.35 | -4.03, 4.07, 0.03
weak | rttbase to rttprobe | -5.576, 6.185, -4.337 | 0.46, -1.13, 0.56 | 4.03, 0.96, 4.7
steady | rttbase to rttprobe | -0.463, -0.035, 0.367 | 0.01, -0.0, 0.01 | -0.01, -0.0, 4.38

P95 ms | Mode | Initial | Drop 1 | Restore 1 | Drop 2 | Restore 2
---|---|---:|---:|---:|---:|---:
step | rttbase | 268.868 | 253.12 | 310.73 | 263.25 | 242.765
step | rttprobe | 267.998 | 252.77 | 313.584 | 253.043 | 242.636
weak | rttbase | 269.251 | 259.988 | 311.156 | 262.469 | 242.858
weak | rttprobe | 269.662 | 252.028 | 312.471 | 253.333 | 242.772

Profile | Decisions | Pulses | During | Accepted during | First second back | Accepted back | Total accepted
---|---|---:|---:|---:|---:|---:|---:
step | 800 | 23 | 14 | 0 | 8 | 1 | 1
weak | 800 | 23 | 17 | 0 | 4 | 2 | 4
steady | 660 | 0 | 0 | 0 | 0 | 0 | 0

Profile | Phase | Pulses | Median stop | Max stop | Median decision | Peak budget B | Median excess B | Max excess B | Median delay | Median delivery % | Delay pass | Delivery pass | Accepted
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | during | 14 | 40.658 | 41.167 | 80.865 | 16383 | 14172.0 | 20198 | 4.158 | 96.682 | 0 | 0 | 0
step | crossing | 1 | 40.185 | 40.185 | 81.12 | 16383 | 14793 | 14793 | 5.837 | 94.179 | 0 | 0 | 0
step | after | 8 | 40.454 | 40.681 | 80.669 | 16383 | 16639.5 | 23973 | 0.285 | 101.634 | 8 | 1 | 1
weak | during | 17 | 40.576 | 41.173 | 80.81 | 16383 | 14306 | 18883 | 4.031 | 96.715 | 0 | 0 | 0
weak | crossing | 2 | 40.647 | 40.864 | 80.492 | 12880 | 13858.5 | 14585 | 0.321 | 102.928 | 2 | 2 | 2
weak | after | 4 | 40.364 | 40.402 | 80.657 | 16383 | 17411.0 | 18264 | 0.261 | 101.722 | 4 | 2 | 2

Offline policy | During | Crossing | After restoration
---|---|---:|---:
100% | 0 | 2 | 11
101% | 0 | 2 | 11
102% | 0 | 2 | 3
103% | 0 | 1 | 0
