# Mihomo with the standalone Hysteria2 sender, 2026-12-13

## Decision

The [standalone Bounded candidate](forwarding-boundedcore-20261213.md)
works with unmodified Linux Mihomo v1.19.33 on this synthetic path.
With repeated capacity drops, 30-minute first-byte P95 fell 83.34%
(6.00x), and no candidate request exceeded 500 ms. All six independent
step and weak comparisons reduced P95 by at least 80%. Steady access
showed no benefit. Keep Bounded opt-in. The 1.64% whole-download
penalty hides a 25.17% reduction over the middle 32 MiB. A blanket
rollout would be premature.

The three weak short pairs lost 3.88 to 4.18% upload goodput.
The median time from first upload byte to 16 MiB increased by 243.727 ms.
All three Bounded uploads had an early inter-chunk gap over 100 ms,
versus none for stock. Middle 32 MiB medians differed by only 1.221 ms.
On long step sessions without injected loss, both modes showed early
gaps and almost equal upload medians. This does not settle sustained
weak upload behavior. Next vary upload start time independently of
the preceding download and compare long runs with loss before attributing
the pause to the client or changing the server.

## Scope and verification

Project reference 7504db7. [Reproduction](benchmark_edge.md#standalone-hy2-with-an-unmodified-mihomo-client)
at 2a55632. The read-only dmit-la inventory found Xray 26.10.21
1b1647c with force-brutal at 60 mbps. The comparison toggles only
XCLI_HY2_PACING in a separate Go 1.27.5 build from that source.
The control does not run the deployed binary. Temporary loopback
namespaces on dmit-la overlapped and shared scheduling at CPUWeight 5.
No production users, provider traffic, public path, subscription changes
or service restarts. This does not test a phone or desktop UI.

* Candidate SHA-256 41ecca6fdd70db65109749027c8005cc7664a94cfd559e74dddced98b8620777
* Mihomo SHA-256 09c2cb429cf45fb56884ceb91a0e5b17cc8b2c866c07811bcf75dfb59fef7662

Each leg adds 40 ms RTT. The authenticated SOCKS exit is synthetic.
Step changes the download cap from 100 to 35/100/25/100 Mbps at
2/4/6/8 s. Weak adds random 0.25% access loss in each direction
without matched loss seeds. Steady has a constant 100 Mbps cap.
Each short profile ran AB BA AB. Each long step session kept a
persistent connection across 45 windows (1805.934 s stock and
1805.967 s bounded). Each 40 s window has a 64 MiB download then
a 64 MiB upload at second 20. Fresh opens use warm QUIC during
download and include local SOCKS negotiation.

All five jobs exited zero. Across 108 windows, 7,776 fresh exchanges,
17,280 persistent echoes and 216 transfers passed validation without
observed disconnects. Both long sessions ended with 10 client and
7 core descriptors. CPU increased 0.91% and sampled peak RSS fell
17.50%. A 100x P95 target of 15.83 ms is below the simulated path
RTT, and 4.97 Gbps exceeds the 100 Mbps cap. No WAN gain is claimed.

## Measurements

First-byte percentiles in ms pool 216 samples per short row or 3,240
per long row. Rates are median payload Mbps. CPU sums client and core
seconds, median per short trial or total per long run. RSS is peak
sampled sum. Drops count downstream queue drops. The upload breakdown
uses separate interval medians and counts trials with an adjacent
256 KiB completion gap above 100 ms within the first 16 MiB. First
byte starts at scheduled upload time. Ack ends at client confirmation.

Profile | Mode | P50 | P95 | P99 | Over 500 ms | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | stock | 376.012 | 1771.258 | 2042.642 | 98 | 49.734 | 58.477 | 91.261 | 4.05 | 137.39 | 10448
step | bounded | 242.458 | 264.606 | 308.187 | 0 | 48.875 | 44.036 | 87.679 | 4.4 | 109.82 | 0
weak | stock | 376.474 | 1601.209 | 2237.859 | 100 | 49.527 | 58.169 | 91.251 | 4.09 | 139.09 | 10493
weak | bounded | 242.327 | 264.013 | 313.148 | 0 | 48.844 | 43.522 | 87.635 | 4.31 | 110.49 | 273
steady | stock | 241.848 | 243.001 | 243.604 | 0 | 59.15 | 61.721 | 91.263 | 4.08 | 111.37 | 0
steady | bounded | 241.912 | 243.132 | 243.924 | 0 | 59.146 | 61.727 | 91.254 | 4.13 | 110.58 | 0
30 min | stock | 376.729 | 1582.809 | 1931.008 | 1448 | 49.694 | 58.304 | 89.874 | 189.0 | 141.96 | 151505
30 min | bounded | 242.438 | 263.683 | 313.667 | 0 | 48.877 | 43.63 | 89.868 | 190.72 | 117.12 | 0

Profile | P95 reduction % | Down change % | Up change %
---|---|---|---
step | 86.2, 85.61, 80.93 | -1.73, -2.93, -1.7 | -3.93, -4.11, -0.01
weak | 86.66, 84.1, 81.1 | -1.31, -0.79, -1.38 | -3.88, -4.0, -4.18
steady | -0.01, -0.21, -0.08 | -0.01, -0.01, -0.04 | -0.21, -0.03, 0.1

Profile | Mode | Trials | First byte ms | First 16 MiB ms | Middle 32 MiB ms | Last 16 MiB ms | Ack ms | Early gap >100 ms | Median largest early gap ms
---|---|---:|---:|---:|---:|---:|---:|---:|---:
step | stock | 3 | 201.959 | 1401.117 | 2826.222 | 1412.988 | 40.243 | 1 | 38.495
step | bounded | 3 | 201.708 | 1642.128 | 2826.462 | 1412.859 | 40.28 | 3 | 262.249
weak | stock | 3 | 201.886 | 1400.5 | 2828.258 | 1413.002 | 40.246 | 0 | 69.974
weak | bounded | 3 | 201.749 | 1644.227 | 2827.037 | 1416.0 | 40.283 | 3 | 262.993
steady | stock | 3 | 201.764 | 1400.171 | 2826.374 | 1413.004 | 40.2 | 0 | 38.542
steady | bounded | 3 | 201.984 | 1401.153 | 2826.34 | 1413.146 | 40.295 | 0 | 38.547
30 min | stock | 45 | 202.173 | 1492.194 | 2826.361 | 1412.993 | 40.299 | 23 | 183.076
30 min | bounded | 45 | 201.963 | 1492.736 | 2826.299 | 1412.979 | 40.299 | 28 | 262.488

## Replay and rollback

170 Python tests passed. Run shasum -a 256 -c SHA256SUMS and
sh verify.sh in the extracted offline bundle. The checker validates
both executable identities against the recorded digests. Remove the
pacing variable before restarting the isolated process for stock
behavior or discard the temporary executables. Production is unchanged.
