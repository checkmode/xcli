# Hysteria2 delivery after a capacity increase, 2026-12-13

## Findings

The [previous study](forwarding-threshold-20261213.md) reported a
56.267 ms difference between pooled median controller recovery times
for Bounded and the 101% probe. Pairing restoration events within each
of those 15 blocks instead gives a median lead of 3.962 ms after
35 Mbps and 163.587 ms after 25 Mbps. To reproduce these two numbers
from the prior bundle, subtract each rttloose first nominal decision
offset from the corresponding rttbase offset, separately for the
first and second restoration, then take medians. A pooled difference
does not describe either recovery reliably.

In the new instrumented series, the corresponding paired leads
were 3.575 and 87.280 ms over nine blocks. After the 25 Mbps drop
the 101% arm selected an average 263 KiB more stream data in the
first second and the client read 277 KiB more. Application completion
marks advanced by 341 KiB on average, with 256 KiB quantization.
At one second the cumulative read lead including prior history
was positive in eight of nine blocks. Earlier recovery did reach
the client in this comparison.

The median finish time improved only 41 ms on a roughly eleven-second
transfer. In clean trials both probes lost read volume in all three
blocks in the following second. For the 101% arm the last 8 MiB took
over 110 ms longer in two clean blocks. The same pattern did not
hold across weak trials. With early or late restoration under loss,
both probes raised pooled first-byte P95 over Bounded. Keep the
existing standalone candidate unchanged. Next isolate the recovery
credit balance, time at the premium rate and delivery over the last
8 MiB. Earlier acceleration might simply consume the same credit
sooner. These offsets alone cannot prove that explanation.

Loss also exposes in-order delivery delays. In the weak profiles
the median per-trial P95 wait for gap closure was 33–35 ms across
arms. During the first second of recoveries 482 of 3,484 sampled
weak-link offsets waited at least 10 ms, versus zero of 1,757 clean
offsets. Once contiguous, the median per-trial P95 to the QUIC read
cursor stayed below 0.22 ms. The corresponding final application
interval was under 1 ms. Stream gap delay is a concrete weak-link
cost, but does not establish a cause for P95 on separate short streams.

## Conditions and replication

XCLI reference main 7504db7. [Build and rerun](benchmark_edge.md#align-stream-delivery-to-restoration-decisions)
at 4f22646. Linux amd64, Go 1.27.5, Xray 1b1647c and apernet/quic-go
184d081eef3e. Rebuild matched SHA-256
`d595afc50368a2aad583a17b58c9b4ffd9366aeccf8d4c5fc869f2f92d7311b2`.
Targeted race tests for the milestone recorder and sender passed,
as did 167 Python tests. The offline bundle contains all three inputs.
Verify SHA256SUMS and run sh verify.sh to replay the audits and tables.

Private loopback networks on dmit-la shared host scheduling. Both
ends used the same instrumented executable, with unchanged client
congestion control. This differs from earlier original-client runs.
Access and authenticated synthetic SOCKS exit RTT were each 40 ms.
The downstream schedule was 100/35/100/25/100 Mbps, changing every
two seconds. Early and late moved both restorations by -250 or
+250 ms and added 0.25% loss per access direction. Compare within
a profile. Timing and loss are confounded across profiles. No public
path, real provider or production service was exercised or changed.
Use the original client and standalone binary to omit the overlay.

All three commands exited zero. Three rotating blocks per profile
gave 27 independent 40 s trials. Checks covered 1,944 application
opens over warm QUIC, 4,320 persistent echoes and 54 transfers of
64 MiB, including 27,648 matched download stream offsets across
four QUIC stages. No observed disconnects or missing responses.
The diagnostic workload does not establish production performance
or endurance.

## Interpretation

rttbase is Bounded, rttprobe requires 102% delivery and rttloose
requires 101%. First-byte percentiles in ms pool 216 samples per arm.
Rates are median decimal Mbps. CPU is median combined seconds, RSS
peak sampled sum and drops summed downstream queue counts.

The delay table gives medians of per-trial percentiles in ms.
Source lead measures synthetic write completion to frame selection.
It includes queueing and buffering. Transit spans new frame selection
through processing the frame containing the offset, including any
loss recovery. Gap spans arrival to a contiguous prefix. Read spans
contiguity to the stream read cursor. App ends at verified payload
consumption. The latter and source comparisons have small response
header skew. Offset samples are dependent within each trial.

Nominal is the first underlying rate decision at 62.91456 Mbps.
Selected, ready and read times are median completion times of two
successive 768 KiB ranges each above 95% of nominal within one second,
with attained counts in parentheses. They can refer to different
offset ranges. The KiB columns give median source backlog estimate
and mean first-second volumes. Deltas are probe minus Bounded except
that a positive nominal lead means earlier. Paired KiB deltas cover
the first 250, 500 and 1,000 ms. The final completion comparison
uses the same entire transfer in both recovery rows. The last 8 MiB
uses the QUIC read cursor.

Profile | Mode | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | rttbase | 242.247 | 264.055 | 310.208 | 0 | 49.081 | 43.662 | 87.675 | 4.68 | 82.31 | 0
step | rttprobe | 242.19 | 255.981 | 310.519 | 0 | 49.19 | 43.705 | 87.721 | 4.72 | 80.96 | 0
step | rttloose | 242.321 | 256.719 | 312.213 | 0 | 48.972 | 44.098 | 87.672 | 4.66 | 80.75 | 0
early-weak | rttbase | 242.009 | 264.803 | 309.107 | 0 | 49.812 | 45.466 | 91.207 | 4.32 | 81.27 | 301
early-weak | rttprobe | 242.134 | 269.117 | 307.337 | 0 | 50.861 | 46.452 | 87.636 | 4.52 | 81.88 | 309
early-weak | rttloose | 241.998 | 269.442 | 312.709 | 0 | 50.477 | 45.865 | 90.863 | 4.45 | 81.65 | 305
late-weak | rttbase | 242.464 | 265.356 | 309.672 | 0 | 47.424 | 41.663 | 87.707 | 4.47 | 81.32 | 325
late-weak | rttprobe | 242.638 | 268.669 | 314.673 | 0 | 47.414 | 41.614 | 87.662 | 4.57 | 82.21 | 327
late-weak | rttloose | 242.523 | 270.395 | 314.992 | 0 | 47.637 | 41.938 | 87.687 | 4.52 | 82.11 | 311

Profile | Mode | Source lead P50 | Transit P50 | Transit P95 | Gap P95 | Gap P99 | Read P95 | App P95 | Gap >=10 ms / samples
---|---|---:|---:|---:|---:|---:|---:|---:|---:
step | rttbase | 492.225 | 20.48 | 31.916 | 0.001 | 0.003 | 0.023 | 0.545 | 0/585
step | rttprobe | 491.988 | 20.464 | 29.105 | 0.001 | 0.003 | 0.022 | 0.998 | 0/581
step | rttloose | 538.073 | 20.475 | 27.163 | 0.002 | 0.003 | 0.022 | 0.395 | 0/591
early-weak | rttbase | 466.863 | 20.49 | 31.858 | 33.022 | 40.201 | 0.193 | 0.657 | 72/546
early-weak | rttprobe | 455.44 | 20.503 | 27.57 | 34.016 | 40.49 | 0.205 | 0.153 | 80/592
early-weak | rttloose | 454.762 | 20.514 | 27.143 | 34.077 | 49.587 | 0.213 | 0.138 | 46/576
late-weak | rttbase | 563.355 | 20.56 | 33.806 | 34.114 | 42.442 | 0.2 | 0.126 | 85/583
late-weak | rttprobe | 575.874 | 20.598 | 30.99 | 34.466 | 41.599 | 0.207 | 0.422 | 88/581
late-weak | rttloose | 565.586 | 20.563 | 28.135 | 33.047 | 40.137 | 0.216 | 0.585 | 111/606

From Mbps | Mode | Nominal ms | Selected ms | Ready ms | Read ms | Source ahead KiB | Selected KiB | Read KiB | App KiB
---|---|---:|---:|---:|---:|---:|---:|---:|---:
35 | rttbase | 442.862 | 554.26 (9/9) | 562.51 (9/9) | 562.52 (9/9) | 4224 | 6826.667 | 6727.111 | 6684.444
35 | rttprobe | 448.127 | 564.29 (9/9) | 579.41 (9/9) | 579.41 (9/9) | 4416 | 6912 | 6833.778 | 6826.667
35 | rttloose | 438.389 | 552.31 (9/9) | 567.21 (9/9) | 567.22 (9/9) | 4160 | 6976 | 6883.556 | 6912
25 | rttbase | 565.821 | 690.41 (5/9) | 724.08 (5/9) | 724.09 (5/9) | 4224 | 5532.444 | 5425.778 | 5376
25 | rttprobe | 479.34 | 593.54 (9/9) | 616.16 (8/9) | 616.17 (8/9) | 4160 | 5745.778 | 5596.444 | 5632
25 | rttloose | 477.078 | 590.16 (7/9) | 610.52 (7/9) | 610.53 (7/9) | 4160 | 5795.556 | 5703.111 | 5717.333

From Mbps | Probe | Earlier nominal | Median lead ms | Selected 250 | Selected 500 | Selected 1000 | Read 250 | Read 500 | Read 1000 | App 1000
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:
35 | rttprobe | 5 | 4.077 | 0 | 0 | 85.333 | -7.111 | -28.444 | 106.667 | 142.222
35 | rttloose | 5 | 3.575 | 42.667 | 135.111 | 149.333 | 0 | 99.556 | 156.444 | 227.556
25 | rttprobe | 7 | 86.481 | 14.222 | 99.556 | 213.333 | -7.111 | 120.889 | 170.667 | 256
25 | rttloose | 7 | 87.28 | 28.444 | 184.889 | 263.111 | 56.889 | 177.778 | 277.333 | 341.333

From Mbps | Probe | Pre-drop delta KiB | During drop delta | First second delta | Net by +1 s | Net positive / 9 | Completion delta ms
---|---|---:|---:|---:|---:|---:|---:
35 | rttprobe | -35.556 | 85.333 | 106.667 | 156.444 | 5 | -115.926
35 | rttloose | -28.444 | 85.333 | 156.444 | 213.333 | 7 | -41.022
25 | rttprobe | 277.333 | 21.333 | 170.667 | 469.333 | 6 | -115.926
25 | rttloose | 256 | 78.222 | 277.333 | 611.556 | 8 | -41.022

Profile | Mode | Complete delta ms by block | Read KiB delta at 1–2 s after final recovery | Last 8 MiB delta ms by block
---|---|---:|---:|---:
step | rttprobe | 225.64, -74.27, -115.93 | -512, -128, -256 | 113.49, -0.65, -118.86
step | rttloose | 117.46, -4.05, 48.72 | -128, -192, -320 | 113.54, 114.62, 2.36
early-weak | rttprobe | -244.09, -321.31, -147.49 | 448, 192, -64 | -81.96, -115.36, 1.85
early-weak | rttloose | -141.98, -369.06, -41.02 | 0, 256, 320 | -121.22, -138.4, -22.82
late-weak | rttprobe | 109.1, -213.03, 25.05 | -64, 128, 128 | 103.88, -164.61, 14.33
late-weak | rttloose | 100.25, -168.24, -135.99 | -128, 384, 0 | 114.15, 12.16, -88.91
