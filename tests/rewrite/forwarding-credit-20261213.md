# Hysteria2 recovery allowance, 2026-12-13

Reference 7504db7, round start eb41bdf.
[Reproduction](benchmark_edge.md#bounded-recovery-allowance).
[Prior rapid controller results](forwarding-waves-20261213.md).
The prior read-only dmit-la inventory recorded rust-user-connections-7faiuhqa,
Xray 26.10.21 1b1647c and 60 Mbps server force-brutal. This round used
an isolated Xray overlay in temporary loopback-only network namespaces
on that host with the stock BBR client and synthetic authenticated
SOCKS exit. No public path, actual provider or production client
participated. No production settings were changed.

## Question

Can the sender accelerate after the bottleneck clears while limiting
how long it sends above the nominal rate? Rapid limits its rate at
the configured setting. Stock compensates for loss and can temporarily
send above that setting. The candidates change the reason for allowing
a higher rate. They are unsuitable when an instantaneous hard ceiling
is required. The fixed control disables the feature completely.

- Credit estimates unused nominal pacing time while an active flow
  runs below its nominal rate. A 100 ms sample at half rate accrues
  up to 200 ms of sending at a 25% premium. Two clean loaded samples
  must support the return to nominal. One boost can last up to four
  seconds and ends early on delay, sparse ACKs or insufficient delivery.
  Idle credit expires. Actual pacer decisions were not traced. These
  bounds describe the code and its tests, not measured wire rates.
- Carry preserves accrued time across one thin interval before a boost.
  No time accrues on that interval. A second thin interval, a sample
  below 16 KiB, or an idle timeout clears the estimate. This variant
  cannot extend a boost in progress.

The first six series used ecf0238 with server SHA-256
`985220dd2f6a46e0b77b10a236eefcc50d2b563fd9cca893c09b5b46853506ef`.
The other five used f7a0424 with server SHA-256
`cc420b89c3b4ff3169059f6d50d52fd5b0dd1e9dd4ab939ab85dfda7438ddc71`.
Both arms of each comparison ran the same executable. The first SSH
attempt for carry-pair timed out without returning a row. A check found
no remaining runner for that mode. Only the complete retry is included.

## Conditions

Access RTT 40 ms, exit RTT 40 ms. The downlink starts at 100 Mbps,
falls to 35 at 2 seconds, recovers at 4, falls to 25 at 6 and
recovers at 8. Narrow restores 65 Mbps instead of 100 at both
transitions. Steady leaves the link at 100. Weak requests unseeded
0.25% random access loss both ways. Fixed disables loss compensation.
The setting remains 60 Mbps in all cases.

Each 40-second process pair verifies a 64 MiB download and upload,
160 persistent replies, and 72 fresh application connections opening
at 8/s during download on a warm transport. Each mode runs AB BA AB.
Modes can overlap on one host. Pair compares against Rapid and direct
compares against Credit. Other modes compare against stock. Compare
within each series only.

P50, P95 and P99 are pooled first-byte milliseconds over 216 fresh
opens per arm. Slow counts opens over 500 ms. Down and up are medians
of total application Mbps including setup and upload acknowledgment.
Drops counts downlink qdisc drops including random loss across three
runs. CPU is median combined Xray CPU seconds. RSS is peak sampled
sum in MiB. Both exclude the driver.

| Series | Arm | P50 | P95 | P99 | Slow | Down | Up | Drops | CPU | RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| credit | stock | 344.895 | 1396.698 | 1948.318 | 89 | 49.551 | 87.676 | 9495 | 4.69 | 100.22 |
| credit | credit | 242.568 | 264.294 | 307.485 | 0 | 47.273 | 87.793 | 0 | 4.72 | 79.84 |
| credit-weak | stock | 328.332 | 1583.312 | 2224.211 | 87 | 49.406 | 91.242 | 9385 | 4.92 | 106.4 |
| credit-weak | credit | 242.485 | 263.194 | 307.513 | 0 | 46.58 | 87.695 | 289 | 4.65 | 80.77 |
| credit-narrow | stock | 408.166 | 1199.151 | 1559.885 | 85 | 46.612 | 87.774 | 11442 | 4.23 | 101.5 |
| credit-narrow | credit | 242.718 | 264.408 | 312.693 | 0 | 45.86 | 87.756 | 0 | 4.74 | 79.63 |
| credit-steady | stock | 241.758 | 242.832 | 243.291 | 0 | 59.144 | 91.27 | 0 | 4.39 | 79.59 |
| credit-steady | credit | 241.741 | 242.808 | 243.152 | 0 | 59.144 | 91.288 | 0 | 4.71 | 80.01 |
| credit-fixed | stock | 314.128 | 1542.075 | 1894.724 | 83 | 46.753 | 87.68 | 8402 | 4.45 | 101.17 |
| credit-fixed | credit | 242.45 | 264.663 | 302.853 | 0 | 45.953 | 87.688 | 0 | 4.84 | 81.17 |
| credit-pair | rapid | 242.316 | 263.285 | 294.809 | 0 | 46.148 | 87.682 | 0 | 4.94 | 79.45 |
| credit-pair | credit | 242.35 | 263.784 | 310.034 | 0 | 47.138 | 87.718 | 0 | 4.95 | 80.87 |
| carry-direct | credit | 242.608 | 264.427 | 295.267 | 0 | 46.359 | 87.769 | 0 | 4.53 | 81.3 |
| carry-direct | carry | 242.408 | 263.641 | 297.025 | 0 | 46.261 | 87.726 | 0 | 4.73 | 79.46 |
| carry-pair | rapid | 242.356 | 263.576 | 294.116 | 0 | 46.096 | 91.225 | 0 | 4.71 | 79.52 |
| carry-pair | carry | 242.198 | 263.542 | 307.133 | 0 | 46.106 | 91.239 | 0 | 4.62 | 79.68 |
| carry | stock | 336.692 | 1604.471 | 2314.354 | 88 | 49.517 | 87.818 | 9448 | 4.58 | 101.15 |
| carry | carry | 242.255 | 264.287 | 308.055 | 0 | 46.288 | 87.753 | 0 | 4.65 | 81.07 |
| carry-weak | stock | 349.006 | 1390.873 | 2222.675 | 86 | 49.681 | 87.781 | 10222 | 4.36 | 108.4 |
| carry-weak | carry | 242.257 | 264.341 | 306.841 | 0 | 47.005 | 87.424 | 283 | 4.69 | 80.55 |
| carry-narrow | stock | 474.186 | 1354.938 | 1885.064 | 101 | 46.23 | 91.275 | 13717 | 4.47 | 103.21 |
| carry-narrow | carry | 242.877 | 264.411 | 302.149 | 0 | 45.937 | 87.783 | 0 | 4.8 | 79.08 |

The 66 runs verified 4,752 fresh replies, 10,560 live echoes and
4,224 MiB per direction. No observed disconnects, corrupt payloads
or CPU throttles. Both binaries reproduced byte for byte from
their respective commits.

Positive reductions mean lower latency. Positive throughput changes
mean higher delivered rates. Values are percentages for the three
independent pairs in chronological order.

| Series | First-byte P95 reduction | Download change | Upload change |
|---|---|---|---|
| credit | 84.53, 80.61, 80.34 | -4.95, -7.11, -4.23 | 0.13, 0.01, 0.14 |
| credit-weak | 83.84, 85.58, 77.69 | -5.1, -7.34, -6.03 | -0.01, -3.95, -4.05 |
| credit-narrow | 74.45, 79.23, 78.45 | -1.61, -1.08, -3.67 | -3.82, -0.38, 0.0 |
| credit-steady | -0.02, 0.16, -0.04 | -0.01, 0.01, 0.0 | 0.02, -0.04, 0.02 |
| credit-fixed | 83.44, 77.63, 85.24 | -1.71, -2.48, -1.64 | 0.1, 0.01, -0.03 |
| credit-pair | -0.83, 0.83, -0.19 | -0.25, 2.3, 2.64 | 0.01, 4.1, -0.03 |
| carry-direct | 0.3, 0.16, 0.27 | -0.08, -0.23, -0.18 | 0.01, -0.13, 0.08 |
| carry-pair | -0.36, 0.01, 0.06 | 0.26, -0.24, 1.0 | -0.04, 0.02, -0.02 |
| carry | 80.2, 84.37, 84.05 | -6.69, -6.42, -6.28 | -3.95, -0.04, -0.05 |
| carry-weak | 83.07, 83.95, 78.16 | -5.66, -5.9, -4.32 | -0.61, -3.76, -0.13 |
| carry-narrow | 84.17, 83.15, 75.67 | -0.89, -1.48, -0.42 | -3.83, -3.93, 0.14 |

## Interpretation

The initial hypothesis was that a limited allowance could close the
download gap after a bandwidth reduction. In credit-pair the median
64 MiB completion fell from 11,634 to 11,389 ms. However, paired
throughput changes were -0.25%, +2.30% and +2.64%. Median verified
delivery during [4, 6) seconds increased from 57.672 to 63.963 Mbps.
Delivery during [8, 9) was 44.040 Mbps for both. These windows
count completed 256 KiB chunks and can reflect buffered data.
The direct comparison does not establish a repeatable improvement.

The stock comparison retained a large latency benefit under load.
Credit reduced P95 by 80.34% to 84.53% on the changing link, with
4.23% to 7.11% lower download throughput. On the narrower restoration
the download penalty was smaller, but median CPU rose from 4.23
to 4.74 seconds. With requested random loss, two of three uploads
lost about 4%. Steady-link median downloads were 59.144 Mbps in both
arms. The new policy did not improve the steady control.

The second hypothesis was that a single thin ACK interval discarded
useful allowance. Carry versus Credit changed download throughput by
-0.08%, -0.23% and -0.18%. Their P95 differences were below 1%.
The data do not support adopting the extra state. These are small
samples and the aim is reproducibility across all three pairs.

The queue counters include ACKs and artificial losses over the entire
trial. No inference about any single lost datagram follows. Neither
controller has completed a separate 30-minute stability test. The
[earlier soak](forwarding-wave-soak-20261213.md) applies to Rapid only.
No public performance, multi-user fairness or 100x gain is established.
Keep the variants in the lab for reproduction. Use the stock executable
and a standard runner mode to omit them. No production rollback is
needed. Future comparisons should measure the effects of competing
clients sharing a bottleneck before tuning the boost further.
