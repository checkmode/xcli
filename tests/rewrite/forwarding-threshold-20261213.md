# Does a lower Hysteria2 recovery threshold improve delivery?

## Decision, 2026-12-13

Keep Bounded as the standalone candidate. Reducing the delivery
requirement from 102% to 101% let the probe detect 27 of 30 restorations
within one second, up from 10 of 30. Neither arm accepted a probe
observed wholly inside the reduced-capacity period. All three arms
returned to nominal within one second at every restoration. The time
to the first nominal controller decision fell from a pooled median
of 522.813 ms with Bounded to 480.192 ms at 102% and 466.546 ms at 101%.
Yet mean first-second delivery changed only from 23.967 to 24.000 and
24.167 completed 256 KiB chunks respectively. These counts include a
possibly partial first chunk.

Compared with Bounded, 101% reduced P95 in 13 of 15 blocks, raised
download goodput in 11 and improved both in nine. Both probe versions
reduced P95 in every clean block. Both regressed in two of three
early-weak blocks. Compared directly with 102%, 101% had a median
paired P95 increase of 0.905 ms and download change of -0.1%. Only
two of 15 blocks improved both. Some upload pairs varied by roughly
4% in either direction. These short trials support the timing effect
but do not establish a reliable end-to-end advantage for 101%.

Stop tuning this threshold. The next question is how much an earlier
nominal decision actually advances sender bytes and receiver milestones.
Align the sender and receiver clocks and separate the rate decision,
first sustained nominal sending, delivery and application reads. The
current 100 ms sender bins are relative to the first packet, so the
tables below do not infer a precise send-to-delivery lag.

## Scope and evidence

Project reference main 7504db7, [reproduce at a0e2dbb](benchmark_edge.md#delivery-threshold-under-shifted-restorations).
The [prior offline sensitivity analysis](forwarding-rttprobe-20261213.md)
predicted more accepted observations. Its denominator was observed
pulses, while the restoration count here includes every capacity return.
All 45 trials used fresh processes, original clients, metered Xray
1b1647c servers and synthetic authenticated SOCKS exits. Go 1.27.5
Linux amd64 trial SHA-256
`41313d72b4b4ecf8fccbae88734f090cd978854fc14b2407b375b4fe7b03ec9a`.
A rebuild from main matched both this and the previous probe binary
when selecting the corresponding build options. Go race tests and
166 Python tests passed. Check SHA256SUMS and run sh verify.sh in
the evidence bundle to replay the decisions and regenerate all tables.

The five series overlapped in private loopback networks on dmit-la
with shared host scheduling. All commands exited zero. Across 45
windows of 40 s, the checker verified 3,240 new applications over
warm QUIC, 7,200 persistent echoes, 90 transfers of 64 MiB and 6,007
recorded controller decisions. No missing replies or observed disconnects.
No production settings, public paths, providers or actual user traffic
participated. To omit this experiment use the existing standalone
binary. No live rollback is required.

Access and exit RTT were 40 ms each. Downstream capacity started at
100 Mbps and fell to 35 and 25 Mbps at 2 and 6 s. The step series
restored 100 Mbps at 4 and 8 s. Early moved both restorations 250 ms
earlier, late moved both 250 ms later. Weak added 0.25% loss in each
access direction. Each series used three rotating blocks with all
three modes per block. Compare within each profile. The shared
placement and independent loss draws allow scheduling and loss noise.

## Reading the tables

rttbase uses Bounded. rttprobe requires 102% of the pre-pulse rate
and rttloose requires 101%. The credit mechanism is unchanged. Rates
are decimal Mbps. First byte in ms pools 216 observations per arm.
Whole download, middle 32 MiB and upload rates are medians. CPU is
median combined seconds, RSS peak sampled sum and drops summed
downstream queue drops. Sender peaks use aligned windows. Surplus
counts maximum contiguous bytes beyond nominal 62.91456 Mbps.
Positive paired P95 deltas indicate higher latency.

During and after count probe starts excluding observations spanning
a capacity change. Crossing includes those overlaps. No start counts
restorations with no new pulse during the first second. Reached counts
restorations with an accepted decision in that second, including a
pulse already underway. Bounded has no probe. Time to nominal uses
the first post-restoration decision setting the underlying rate to
nominal, regardless of the separate pacing premium. It measures a
controller state, not sustained wire throughput.

Profile | Mode | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | rttbase | 242.389 | 263.456 | 307.655 | 0 | 48.886 | 43.294 | 87.689 | 4.84 | 79.49 | 0
step | rttprobe | 242.447 | 255.724 | 310.216 | 0 | 49.123 | 43.573 | 87.755 | 4.77 | 79.25 | 0
step | rttloose | 242.212 | 257.13 | 309.715 | 0 | 49.053 | 43.578 | 87.693 | 4.94 | 79.13 | 0
early | rttbase | 242.247 | 264.148 | 310.527 | 0 | 50.62 | 46.137 | 87.715 | 4.94 | 79.44 | 0
early | rttprobe | 242.011 | 257.946 | 310.183 | 0 | 50.707 | 46.16 | 87.679 | 4.74 | 79.21 | 0
early | rttloose | 242.06 | 257.637 | 310.548 | 0 | 50.776 | 46.147 | 87.694 | 4.93 | 79.84 | 0
late | rttbase | 242.672 | 264.055 | 313.795 | 0 | 47.358 | 40.827 | 87.673 | 4.89 | 79.27 | 0
late | rttprobe | 242.777 | 256.233 | 313.985 | 0 | 47.546 | 41.749 | 87.685 | 4.88 | 79.38 | 0
late | rttloose | 242.71 | 257.674 | 314.615 | 0 | 47.83 | 41.529 | 87.682 | 4.9 | 79.49 | 0
early-weak | rttbase | 242.172 | 264.824 | 313.653 | 0 | 50.021 | 46.111 | 87.684 | 4.71 | 79.79 | 337
early-weak | rttprobe | 242.189 | 268.404 | 312.647 | 0 | 50.012 | 45.731 | 87.658 | 4.8 | 80.24 | 340
early-weak | rttloose | 242.22 | 269.309 | 309.791 | 0 | 50.43 | 45.722 | 87.313 | 4.87 | 80.07 | 279
late-weak | rttbase | 242.667 | 270.69 | 312.361 | 0 | 46.894 | 41.12 | 87.726 | 4.77 | 80.14 | 311
late-weak | rttprobe | 242.593 | 257.075 | 309.904 | 0 | 47.674 | 41.626 | 87.396 | 4.66 | 80.19 | 352
late-weak | rttloose | 242.798 | 258.119 | 310.076 | 0 | 47.363 | 41.472 | 87.762 | 4.88 | 80.04 | 302

Profile | Mode | 100 ms | 1 s | 5 s | Boost bins | Max surplus KiB | Chunks after recovery
---|---|---:|---:|---:|---:|---:|---:
step | rttbase | 79.441 | 78.368 | 53.225 | 40 | 3089.055 | 27/22
step | rttprobe | 79.439 | 78.369 | 52.993 | 38 | 3262.432 | 26/21
step | rttloose | 79.277 | 78.368 | 53.355 | 38 | 3247.337 | 27/21
early | rttbase | 79.382 | 78.371 | 56.482 | 42 | 3386.807 | 29/20
early | rttprobe | 79.437 | 78.436 | 55.246 | 41 | 3131.325 | 26/22
early | rttloose | 79.549 | 78.346 | 55.512 | 41 | 3240.147 | 27/22
late | rttbase | 79.432 | 78.479 | 50.525 | 37 | 3511.045 | 27/20
late | rttprobe | 79.003 | 78.41 | 50.569 | 38 | 3623.729 | 26/22
late | rttloose | 79.231 | 78.413 | 51.19 | 38 | 3525.223 | 27/21
early-weak | rttbase | 80.332 | 78.168 | 56.573 | 39 | 3129.261 | 29/20
early-weak | rttprobe | 79.897 | 78.253 | 55.227 | 41 | 3232.532 | 26/21
early-weak | rttloose | 79.692 | 78.254 | 55.167 | 39 | 3293.4 | 26/22
late-weak | rttbase | 79.231 | 78.054 | 50.478 | 38 | 3619.666 | 27/20
late-weak | rttprobe | 79.554 | 78.17 | 50.831 | 37 | 3569.226 | 26/22
late-weak | rttloose | 79.232 | 78.235 | 50.857 | 37 | 3504.624 | 26/22

Profile | Change | P95 delta ms | Down change % | Up change %
---|---|---:|---:|---:
step | rttbase to rttprobe | -8.496, -7.732, -7.329 | 1.19, 1.12, 0.48 | 0.11, 0.05, 4.21
step | rttbase to rttloose | -8.651, -5.511, -5.736 | 1.65, 0.42, -0.3 | 0.4, 4.02, -0.0
step | rttprobe to rttloose | -0.155, 2.221, 1.593 | 0.46, -0.69, -0.78 | 0.29, 3.97, -4.04
early | rttbase to rttprobe | -5.964, -8.826, -6.202 | -0.16, -0.03, 0.37 | -0.12, -0.05, -0.03
early | rttbase to rttloose | -6.405, -5.692, -9.238 | -0.43, 0.31, 0.87 | -0.11, -0.02, -0.03
early | rttprobe to rttloose | -0.441, 3.134, -3.036 | -0.28, 0.34, 0.5 | 0.01, 0.02, 0.0
late | rttbase to rttprobe | -7.929, -7.822, -7.233 | 0.4, 0.97, 0.92 | 0.55, -0.03, -0.06
late | rttbase to rttloose | -7.26, -7.229, -5.681 | 1.48, -0.59, 2.54 | 0.41, -0.0, -0.03
late | rttprobe to rttloose | 0.669, 0.593, 1.552 | 1.08, -1.54, 1.61 | -0.15, 0.02, 0.03
early-weak | rttbase to rttprobe | 4.404, -8.681, 4.772 | -0.24, -0.56, 0.84 | 0.02, -0.51, -3.72
early-weak | rttbase to rttloose | 5.42, -7.154, 5.677 | 1.15, 0.82, 0.74 | -0.29, -0.73, -4.1
early-weak | rttprobe to rttloose | 1.016, 1.527, 0.905 | 1.4, 1.38, -0.1 | -0.31, -0.21, -0.39
late-weak | rttbase to rttprobe | -6.364, -15.957, -28.013 | 0.11, 1.14, 3.03 | -0.04, -0.4, -3.96
late-weak | rttbase to rttloose | -5.853, -17.169, -14.292 | -0.19, 0.86, 1.72 | 0.12, 4.13, -3.84
late-weak | rttprobe to rttloose | 0.511, -1.212, 13.721 | -0.3, -0.28, -1.27 | 0.15, 4.55, 0.12

P95 ms | Mode | Initial | Drop 1 | Restore 1 | Drop 2 | Restore 2
---|---|---:|---:|---:|---:|---:
step | rttbase | 269.251 | 258.274 | 307.655 | 263.015 | 242.867
step | rttprobe | 270.248 | 252.575 | 310.216 | 252.863 | 242.512
step | rttloose | 269.559 | 253.303 | 309.715 | 252.694 | 242.189
early | rttbase | 269.798 | 256.324 | 310.527 | 263.846 | 243.526
early | rttprobe | 270.062 | 252.292 | 310.183 | 250.229 | 242.114
early | rttloose | 268.946 | 251.573 | 310.548 | 251.134 | 242.506
late | rttbase | 269.614 | 253.104 | 313.795 | 263.355 | 243.064
late | rttprobe | 269.488 | 253.238 | 313.985 | 252.434 | 243.036
late | rttloose | 269.853 | 254.758 | 314.615 | 249.152 | 241.95
early-weak | rttbase | 269.581 | 264.173 | 313.653 | 263.343 | 242.529
early-weak | rttprobe | 269.707 | 252.538 | 310.49 | 251.632 | 242.538
early-weak | rttloose | 270.984 | 251.984 | 309.791 | 250.306 | 242.829
late-weak | rttbase | 270.69 | 255.224 | 312.361 | 263.14 | 283.292
late-weak | rttprobe | 269.958 | 252.958 | 309.904 | 254.336 | 242.295
late-weak | rttloose | 269.0 | 254.186 | 310.076 | 251.746 | 242.992

Profile | Mode | Decisions | Pulses | During accepted / attempts | Crossing accepted / attempts | After accepted / attempts | No start / 6 | Recoveries reached / 6 | Median ms if reached
---|---|---:|---:|---:|---:|---:|---:|---:|---:
step | rttbase | 402 | 0 | 0/0 | 0/0 | 0/0 | 6 | 0 | -
step | rttprobe | 399 | 22 | 0/14 | 0/0 | 1/8 | 0 | 1 | 159.474
step | rttloose | 400 | 22 | 0/16 | 0/0 | 6/6 | 0 | 6 | 158.722
early | rttbase | 387 | 0 | 0/0 | 0/0 | 0/0 | 6 | 0 | -
early | rttprobe | 387 | 20 | 0/13 | 0/0 | 3/7 | 0 | 3 | 161.215
early | rttloose | 386 | 18 | 0/12 | 0/0 | 5/6 | 0 | 5 | 162.078
late | rttbase | 414 | 0 | 0/0 | 0/0 | 0/0 | 6 | 0 | -
late | rttprobe | 412 | 23 | 0/16 | 0/0 | 2/7 | 0 | 2 | 150.76
late | rttloose | 410 | 23 | 0/17 | 0/0 | 6/6 | 0 | 6 | 169.813
early-weak | rttbase | 392 | 0 | 0/0 | 0/0 | 0/0 | 6 | 0 | -
early-weak | rttprobe | 391 | 24 | 0/18 | 0/0 | 3/6 | 0 | 3 | 176.012
early-weak | rttloose | 389 | 24 | 0/18 | 0/0 | 5/6 | 0 | 5 | 160.415
late-weak | rttbase | 416 | 0 | 0/0 | 0/0 | 0/0 | 6 | 0 | -
late-weak | rttprobe | 410 | 29 | 0/20 | 0/1 | 1/8 | 0 | 1 | 156.74
late-weak | rttloose | 412 | 30 | 0/24 | 0/0 | 5/6 | 0 | 5 | 156.875

Change | P95 lower / 15 | Median P95 delta ms | Down higher / 15 | Median down delta % | Both / 15
---|---|---:|---:|---:|---:
rttbase to rttprobe | 13 | -7.732 | 11 | 0.48 | 10
rttbase to rttloose | 13 | -6.405 | 11 | 0.82 | 9
rttprobe to rttloose | 4 | 0.905 | 7 | -0.1 | 2

Profile | Mode | Restores | Nominal within 1 s | Median ms to nominal | Median 1 s chunks | Combined decisions
---|---|---:|---:|---:|---:|---:
step | rttbase | 6 | 6 | 449.116 | 25.0 | 402
step | rttprobe | 6 | 6 | 466.916 | 24.0 | 399
step | rttloose | 6 | 6 | 456.698 | 24.0 | 400
early | rttbase | 6 | 6 | 469.757 | 24.0 | 387
early | rttprobe | 6 | 6 | 449.971 | 24.0 | 387
early | rttloose | 6 | 6 | 468.092 | 24.0 | 386
late | rttbase | 6 | 6 | 542.535 | 23.5 | 414
late | rttprobe | 6 | 6 | 474.003 | 24.5 | 412
late | rttloose | 6 | 6 | 449.497 | 24.5 | 410
early-weak | rttbase | 6 | 6 | 589.284 | 23.0 | 392
early-weak | rttprobe | 6 | 6 | 516.289 | 23.5 | 391
early-weak | rttloose | 6 | 6 | 481.92 | 23.5 | 389
late-weak | rttbase | 6 | 6 | 519.753 | 24.0 | 416
late-weak | rttprobe | 6 | 6 | 521.45 | 24.5 | 410
late-weak | rttloose | 6 | 6 | 469.175 | 24.0 | 412

Mode | Pulses | During accepted / attempts | Decisions | Restores detected | Nominal within 1 s | Median ms to nominal | Mean chunks in 1 s
---|---|---:|---:|---:|---:|---:|---:
rttbase | 0 | 0/0 | 2011 | 0 | 30 | 522.813 | 23.967
rttprobe | 118 | 0/81 | 1999 | 10 | 30 | 480.192 | 24.0
rttloose | 117 | 0/87 | 1997 | 27 | 30 | 466.546 | 24.167
