# Mihomo upload timing under sustained access loss, 2026-12-13

## Decision

Keep the original Mihomo client and the standalone Bounded candidate.
The [previous weak short pairs](forwarding-mihomo-hy2-20261213.md)
showed a 3.88–4.18% upload regression with the candidate. This rerun
found a strong timing effect in both modes. The data do not establish
a persistent server-induced upload penalty. Do not delay real uploads.
Artificial waits are excluded from reported rates and would cost far
more than the observed gaps.

In fresh processes at second 20, five of six uploads had a gap above
200 ms between consecutive 256 KiB completions within the first
16 MiB. None of twelve at seconds 23 and 27 did. In continuous sessions
the corresponding counts were 13/30 and 0/60. At second 20 stock had
eight such windows and Bounded had five. At second 27 one Bounded
window still crossed 100 ms. More idle time also means more heartbeats
before the upload, so the mechanism is unresolved. No Mihomo internal
congestion phase was measured. A diagnostic Xray observation cannot
identify the client state here.

Under continuous weak access, upload medians differed by 0.03%.
First-byte P95 during download fell 83.46% (6.04x) and all nine
short comparisons improved by at least 77.92%. CPU rose 2.41% and
peak RSS fell 16.92%. Whole download goodput fell 1.70% and middle
32 MiB goodput fell 24.59%. Prioritize capacity recovery and the
latency cost of the middle transfer before widening deployment.
A 100x target would require 15.99 ms P95 or 4.94 Gbps on this
80 ms path with 100 Mbps peak access capacity.

## Design and verification

Reference 7504db7. [Runner and replay](benchmark_edge.md#mihomo-weak-upload-schedule)
at 48bf7a2. The prior dmit-la inventory identified Xray 26.10.21
1b1647c and a force-brutal listener set to 60 mbps. This comparison
uses the same Go 1.27.5 candidate in both arms, toggling only the
server sender. The original Linux Mihomo v1.19.33 binary and server
match the preceding report.

* Server SHA-256 41ecca6fdd70db65109749027c8005cc7664a94cfd559e74dddced98b8620777
* Client SHA-256 09c2cb429cf45fb56884ceb91a0e5b17cc8b2c866c07811bcf75dfb59fef7662

Five temporary private loopback jobs overlapped on dmit-la under low
CPU weight with shared scheduling. Synthetic authenticated SOCKS exit
and access each add 40 ms RTT. Access loss is 0.25% per direction
without paired seeds. Download capacity steps from 100 Mbps through
35/100/25/100 at seconds 2/4/6/8. Each 40 s window transfers 64 MiB
down and up. Short trials alternate AB BA AB for each start time.
Each long arm holds one session for 45 windows, repeating the same
balanced nine-offset cycle five times. Repeated windows are correlated.
Long runs lasted 1805.951 and 1805.976 s. Both ended with 10 client
and 7 core descriptors. All five jobs exited zero. Across 108 windows,
7,776 fresh opens on warm QUIC, 17,280 persistent echoes and 216
transfers passed checks without observed disconnects. No production
traffic, provider, subscriptions or public network were tested.

First-byte ms include local SOCKS setup during download. Each short
row pools 216 samples and each long row 3,240. Rates are median payload
Mbps. CPU sums client and core seconds, median per short run or total
per session. RSS is peak sampled sum. Drops count downstream queue
drops. Upload intervals are separate medians in ms. The three sections
cover 16, 32 and 16 MiB after first byte. Each gap column counts
uploads crossing the threshold at least once within the first section.

Profile | Mode | P50 | P95 | P99 | Over 500 ms | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
now-weak | stock | 375.96 | 1680.514 | 1954.491 | 97 | 48.879 | 56.786 | 87.786 | 4.15 | 137.0 | 10300
now-weak | bounded | 242.532 | 263.235 | 309.682 | 0 | 48.454 | 43.152 | 87.601 | 4.29 | 110.84 | 289
plus3-weak | stock | 359.89 | 1386.087 | 1862.42 | 94 | 49.926 | 58.36 | 91.211 | 4.09 | 137.44 | 9914
plus3-weak | bounded | 242.437 | 269.798 | 316.766 | 0 | 48.028 | 43.05 | 91.224 | 4.47 | 111.44 | 273
plus7-weak | stock | 380.722 | 1667.725 | 1932.764 | 96 | 49.36 | 57.23 | 91.22 | 4.15 | 137.38 | 10495
plus7-weak | bounded | 242.606 | 264.831 | 312.287 | 0 | 48.308 | 43.024 | 91.101 | 4.22 | 109.95 | 268
30 min | stock | 376.87 | 1599.307 | 1984.673 | 1450 | 49.373 | 57.541 | 93.526 | 185.8 | 142.68 | 154000
30 min | bounded | 242.496 | 264.604 | 313.155 | 0 | 48.535 | 43.389 | 93.553 | 190.27 | 118.54 | 4175

Profile | P95 reduction % | Down change % | Up change %
---|---|---|---
now-weak | 85.51, 81.25, 84.34 | -0.83, -1.44, -1.05 | -0.59, -3.9, -0.15
plus3-weak | 84.01, 80.55, 77.92 | -2.32, -3.99, -2.22 | 0.05, 0.01, -0.14
plus7-weak | 84.6, 81.79, 84.28 | -2.4, -2.21, -0.62 | 0.33, 0.04, -0.35

Run | Start s | Mode | N | Up Mbps | First byte ms | First 16 ms | Middle 32 ms | Final 16 + ack ms | Largest early gap ms | Over 100 | Over 200
---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:
Fresh | 20 | stock | 3 | 87.786 | 201.941 | 1634.419 | 2826.181 | 1453.399 | 218.258 | 2 | 2
Fresh | 20 | bounded | 3 | 87.601 | 201.791 | 1642.73 | 2829.713 | 1453.367 | 262.718 | 3 | 3
Fresh | 23 | stock | 3 | 91.211 | 201.946 | 1402.674 | 2826.474 | 1453.271 | 65.884 | 0 | 0
Fresh | 23 | bounded | 3 | 91.224 | 201.624 | 1402.946 | 2825.73 | 1447.908 | 61.116 | 0 | 0
Fresh | 27 | stock | 3 | 91.22 | 201.889 | 1402.002 | 2857.23 | 1453.341 | 65.093 | 0 | 0
Fresh | 27 | bounded | 3 | 91.101 | 201.62 | 1408.598 | 2826.378 | 1453.091 | 61.029 | 0 | 0
Continuous | 20 | stock | 15 | 89.841 | 202.041 | 1492.905 | 2827.498 | 1453.458 | 209.857 | 9 | 8
Continuous | 20 | bounded | 15 | 93.302 | 201.999 | 1255.418 | 2827.897 | 1454.076 | 71.646 | 7 | 5
Continuous | 23 | stock | 15 | 93.584 | 201.967 | 1252.998 | 2828.343 | 1453.195 | 61.253 | 0 | 0
Continuous | 23 | bounded | 15 | 93.539 | 202.094 | 1252.986 | 2828.758 | 1453.737 | 62.127 | 0 | 0
Continuous | 27 | stock | 15 | 93.579 | 202.082 | 1253.152 | 2828.42 | 1453.159 | 66.44 | 0 | 0
Continuous | 27 | bounded | 15 | 93.571 | 201.8 | 1255.07 | 2827.845 | 1453.523 | 64.464 | 1 | 0

## Replay and rollback

172 Python tests passed. In the offline bundle run shasum -a 256 -c
SHA256SUMS then sh verify.sh to regenerate the reports and tables.
Select the original core-weak fixture for the previous schedule.
Discard temporary binaries to remove the experiment. No deployment.
