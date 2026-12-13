# Delivery feedback for Hysteria2 recovery, 2026-12-13

## Decision

Keep the [standalone Bounded candidate](forwarding-boundedcore-20261213.md)
unchanged. The feedback arm eliminated the large jumps seen under
reduced capacity with [accelerated recovery](forwarding-grid-20261213.md).
It did not consistently improve throughput over Bounded. With step
changes both had median 49.443 Mbps. Under loss feedback delivered
48.371 against 48.535 Mbps and pooled P95 rose 5.667 ms.
The feedback arm beat fast on P95 in all six changing-capacity
comparisons, but five of those six lost download throughput.

Across both changing profiles, the fast arm made 42 large jumps during
reduced capacity. Every one preceded a decrease within two updates.
Median excess RTT rose from about 1 ms to a peak of 46–47 ms.
Its 12 jumps outside those intervals were all within one second after
capacity returned. None preceded a decrease within two updates.
The experiment supports the overshoot hypothesis for this workload.

Feedback allowed four large jumps, all after restoration. It held 24
opportunities during reduced capacity and 12 outside it. Of those
12, nine failed only the remembered delivery threshold and three
failed only the current-rate threshold. The opportunities depend on
the policy's own history, so these counts cannot be subtracted from
the fast arm's counts. The sender cannot observe substantial extra
delivery while it is pacing below the previous bottleneck. Next test
a small reversible probe with a one-RTT feedback check, measuring
the bytes at risk before allowing a larger increase.

## Scope and verification

Reference main 7504db7. [Run and replay](benchmark_edge.md#delivery-feedback-before-large-increases)
at 0b1e3f1. The overlay used Go 1.27.5 on pinned Xray 1b1647c.
Linux amd64 SHA-256
`1d7276090e85c574b47add6e6f6d7eea8d6a5d63604d7108b8b3c6e564bdfedb`.
Rebuilding from main reproduced this digest and the prior grid binary
with the overlay disabled. Go race tests and 164 Python tests passed.
An initial runner variable collision stopped all profiles before
the first window. It was fixed and covered by regression tests.
All three fresh commands then exited zero. The offline archive
includes raw measurements and scripts. Check SHA256SUMS and run
sh verify.sh to reconstruct the audits and tables.

All three series ran on dmit-la with overlapping host scheduling in
separate ephemeral loopback namespaces. No public link, real provider,
production service or user traffic participated. Use the unmodified
standalone binary to omit the lab overlay. No live rollback is needed.
Original clients used warm QUIC, synthetic authenticated SOCKS exits,
40 ms access and 40 ms exit RTT. The downstream rate changed through
100/35/100/25/100 Mbps at 2/4/6/8 seconds. Weak added 0.25% loss
per access direction. Steady held 100 Mbps without added loss.

There were three rotating blocks per profile with new processes per
40 s trial. The 27 trials validated 1,944 application replies, 4,320
persistent echoes and 54 transfers of 64 MiB with no observed
disconnects. The checker replayed 3,381 recorded decisions using
reported delivery and smoothed delay. All arms recorded events
synchronously, which can affect scheduling. No long-run or public
performance claim follows from this comparison.

## Tables

fbbase is Bounded, fbfast probes halfway to nominal after two clean
intervals when that exceeds the usual step, and fback adds the two
delivery checks. First-byte times in ms pool 216 samples per arm.
Rates are median decimal Mbps for complete transfers and middle
32 MiB downloads. CPU is median client plus server seconds, memory
peak sampled sum, drops summed downstream queue drops.

Sender peaks are median maxima of complete aligned windows. Boost
bins count 100 ms bins above nominal target. Surplus is the largest
observed contiguous excess over the 62.91456 Mbps nominal budget.
Recovery counts 256 KiB chunks in the first second after each
restoration. Positive P95 changes indicate longer waits.

Jumps count only increases exceeding the original step. Backoffs
count jumps followed by a rate decrease in either of the next two
decisions. Delivery values are medians at the decision and two
updates later. Peak delay is the median maximum excess RTT in the
next two updates. The final table separates delivery below 110% of
the latest congested sample from delivery below 95% of current rate.

Profile | Mode | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | fbbase | 242.211 | 264.289 | 314.054 | 0 | 49.443 | 44.113 | 91.241 | 5.06 | 79.82 | 0
step | fbfast | 242.287 | 284.826 | 311.74 | 0 | 49.925 | 44.778 | 87.7 | 4.87 | 79.66 | 0
step | fback | 242.365 | 263.949 | 308.307 | 0 | 49.443 | 44.038 | 91.232 | 5.06 | 79.54 | 0
weak | fbbase | 242.471 | 264.824 | 310.849 | 0 | 48.535 | 42.937 | 87.641 | 4.81 | 80.77 | 306
weak | fbfast | 242.124 | 284.112 | 311.469 | 0 | 49.186 | 44.453 | 87.696 | 4.73 | 80.23 | 325
weak | fback | 242.438 | 270.491 | 312.191 | 0 | 48.371 | 42.909 | 87.734 | 4.7 | 79.95 | 303
steady | fbbase | 241.808 | 242.772 | 243.181 | 0 | 59.141 | 61.717 | 91.27 | 4.76 | 79.7 | 0
steady | fbfast | 241.727 | 242.845 | 243.709 | 0 | 59.146 | 61.721 | 91.278 | 4.74 | 79.51 | 0
steady | fback | 241.804 | 242.814 | 243.242 | 0 | 59.145 | 61.729 | 91.367 | 4.71 | 80.3 | 0

Profile | Mode | 100 ms | 1 s | 5 s | Boost bins | Max surplus KiB | Chunks after recovery
---|---|---:|---:|---:|---:|---:|---:
step | fbbase | 79.235 | 78.37 | 53.385 | 39 | 3336.817 | 27/23
step | fbfast | 79.464 | 78.457 | 53.855 | 39 | 3728.412 | 29/25
step | fback | 79.663 | 78.391 | 53.054 | 40 | 3381.107 | 26/24
weak | fbbase | 79.548 | 78.315 | 52.724 | 39 | 3437.039 | 26/20
weak | fbfast | 79.12 | 78.283 | 53.884 | 40 | 3167.716 | 28/26
weak | fback | 79.438 | 78.257 | 52.922 | 40 | 3272.509 | 26/21
steady | fbbase | 63.679 | 62.986 | 62.915 | 0 | 10.526 | -
steady | fbfast | 63.642 | 62.979 | 62.916 | 0 | 11.205 | -
steady | fback | 63.641 | 62.973 | 62.918 | 0 | 11.037 | -

Profile | Change | P95 delta ms | Down change % | Up change %
---|---|---:|---:|---:
step | fbbase to fbfast | 22.517, 18.993, 20.177 | 2.94, 0.97, -0.08 | -3.85, -3.92, -0.05
step | fbbase to fback | -0.952, -1.778, 0.058 | 0.31, 0.0, -0.37 | -3.89, -0.05, 4.04
step | fbfast to fback | -23.469, -20.771, -20.119 | -2.55, -0.97, -0.3 | -0.05, 4.03, 4.09
weak | fbbase to fbfast | 22.708, 12.033, 19.288 | 1.05, 0.96, 2.33 | -0.34, 0.06, 0.44
weak | fbbase to fback | -0.592, 11.862, -7.315 | -0.18, 1.35, -0.63 | -0.6, 3.3, 0.42
weak | fbfast to fback | -23.3, -0.171, -26.603 | -1.22, 0.38, -2.89 | -0.26, 3.24, -0.02
steady | fbbase to fbfast | -0.038, 0.777, 0.084 | 0.02, 0.01, 0.0 | 0.01, -0.06, 0.01
steady | fbbase to fback | 0.002, 0.302, 0.078 | 0.01, 0.0, 0.01 | 0.01, 0.01, 0.16
steady | fbfast to fback | 0.04, -0.475, -0.006 | -0.0, -0.01, 0.01 | 0.0, 0.07, 0.15

P95 ms | Mode | Initial | Drop 1 | Restore 1 | Drop 2 | Restore 2
---|---|---:|---:|---:|---:|---:
step | fbbase | 269.842 | 264.005 | 314.054 | 263.789 | 242.78
step | fbfast | 269.313 | 261.499 | 311.74 | 286.806 | 242.515
step | fback | 269.378 | 260.477 | 308.307 | 263.303 | 242.107
weak | fbbase | 269.605 | 255.76 | 308.187 | 263.088 | 242.681
weak | fbfast | 269.441 | 261.387 | 311.469 | 286.789 | 242.466
weak | fback | 270.491 | 255.164 | 311.951 | 262.63 | 243.7

Profile | Mode | Decisions | Held | Jumps | During drops | First second back | Backoffs within two updates
---|---|---:|---:|---:|---:|---:|---:
step | fbbase | 397 | 0 | 0 | 0 | 0 | 0
step | fbfast | 392 | 0 | 27 | 21 | 6 | 21
step | fback | 398 | 19 | 2 | 0 | 2 | 0
weak | fbbase | 404 | 0 | 0 | 0 | 0 | 0
weak | fbfast | 397 | 0 | 27 | 21 | 6 | 21
weak | fback | 403 | 17 | 2 | 0 | 2 | 0
steady | fbbase | 330 | 0 | 0 | 0 | 0 | 0
steady | fbfast | 330 | 0 | 0 | 0 | 0 | 0
steady | fback | 330 | 0 | 0 | 0 | 0 | 0

Profile | Mode | During drop | Count | Prior delivery | Next delivery | Prior delay | Peak delay | Backoffs
---|---|---:|---:|---:|---:|---:|---:|---:
step | fbfast | yes | 21 | 22.898 | 24.277 | 1.08 | 47.127 | 21
step | fbfast | no | 6 | 25.976 | 46.175 | 0.228 | 0.388 | 0
step | fback | no | 2 | 36.95 | 52.134 | 0.314 | 0.487 | 0
weak | fbfast | yes | 21 | 22.908 | 24.273 | 1.144 | 46.122 | 21
weak | fbfast | no | 6 | 25.684 | 46.093 | 0.236 | 0.396 | 0
weak | fback | no | 2 | 31.084 | 48.812 | 0.34 | 0.451 | 0

Feedback | Period | Below delivery threshold only | Below current-rate threshold only | Both failed | Allowed
---|---|---:|---:|---:|---:
step | drop | 13 | 0 | 0 | 0
step | outside | 4 | 2 | 0 | 2
weak | drop | 9 | 0 | 2 | 0
weak | outside | 5 | 1 | 0 | 2
