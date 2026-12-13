# Restoring QUIC stream credit on deep reordering, 2026-12-13

## Decision

Retain as an opt-in benchmark only. The [long run](forwarding-glidesoak-20261213.md)
showed Glide returning to the large target on every weak upload.
Restore tests whether doing that earlier improves interactions
during upload. On weak links Restore changed prefix P95 against
Glide by −37.49, +9.41 and −24.43 ms. Mean changes were only
−2.38, +0.40 and −0.82 ms. The large tail improvement is
inconsistent. Versus Base, weak upload goodput fell 2.39% in
round three. There is no reproducible win over both controls.

All 12 weak uploads on each experimental policy triggered growth.
Restore moved local update counts from 336 to 367, close to
Base's 370. Neither experimental policy recorded startup credit
below 64 KiB during these weak rotations. Pauses exceeding
100 ms through the first 16 MiB affected 6/8/7 weak uploads
and 6/7/7 clean uploads for Base/Glide/Restore. Earlier growth
alone did not remove the pauses. Reordering can include duplicate
frames. The local counter does not measure sender blocking.

No clean upload promoted on either experimental policy. They
therefore followed the same refill algorithm. Restore cut clean
prefix P95 against Base by 12–18 ms but differed from Glide by
at most 3.1 ms. Both still used over ten times as many stream
limit updates as Base. The next target is the first peer open
after idle, which remained slow in the sustained trial.

## Scope and method

Reference main 7504db7. The [historical inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa with Xray
26.10.21 at 1b1647c. This test used transient low-priority
private loopback networks on that host. No real users, external
providers or production endpoints participated. No public path
results or production changes. Scheduling was shared with the
sustained trial during part of this experiment.

Follow the [same short-session workload](forwarding-earlyrx-20261213.md)
with two distinct synthetic authenticated exits, Lease sender,
Cadence preparation, 40 ms access and 40 ms exit RTT, stepped
download, 100 Mbps upload and 0.25% per-direction access loss
only in weak trials. The unchanged clients share an access link.
Each profile uses ABC BCA CAB across nine fresh process sets
with four consecutive 40 s windows per set. All arms advertise
8 MiB. A keeps that target, B uses Glide's 704 KiB until the
next eligible update after a deep late frame, C restores the
8 MiB target immediately at the same trigger. The advertised
offset still advances only through the normal update path.

All 15,552 fresh requests and 23,040 timed persistent echoes
completed. No observed stream loss, failed preparations or cuts.
There is no separate 30-minute endurance result for Restore.
The results do not qualify the change for deployment.

## Per-session results

Prefix and echo show P50/P95/P99 in ms for 160 fresh peer
opens and 80 persistent peer replies in the first five seconds
of upload. Bulk and peer P95 cover fresh opens during download.
Down and up are decimal Mbps over summed transfer durations,
including completion. CPU seconds and sampled peak RSS in MiB
sum two clients and one core, excluding synthetic endpoints.

| Link | Round | Arm | Prefix | Echo | Bulk P95 | Peer P95 | Down | Up | CPU | Peak |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 176.1/196.5/253.6 | 94.4/108.6/121.3 | 199.1 | 173.6 | 48.97 | 91.11 | 20.28 | 123.26 |
| clean | 1 | glide | 163.0/178.2/253.9 | 81.9/90.3/120.6 | 198.9 | 173.4 | 49.05 | 91.09 | 20.37 | 122.4 |
| clean | 1 | restore | 162.5/178.5/253.9 | 82.0/91.5/121.3 | 198.8 | 174.0 | 49.00 | 90.10 | 19.73 | 122.67 |
| clean | 2 | glide | 162.6/177.5/254.0 | 82.0/90.6/121.2 | 198.8 | 175.3 | 48.45 | 90.13 | 19.11 | 122.75 |
| clean | 2 | restore | 162.8/180.5/253.5 | 82.1/91.4/121.2 | 199.6 | 173.8 | 49.14 | 90.16 | 19.7 | 122.22 |
| clean | 2 | base | 175.3/196.1/253.6 | 93.8/108.2/120.9 | 199.2 | 174.2 | 48.76 | 91.09 | 20.52 | 122.58 |
| clean | 3 | restore | 162.2/174.4/253.5 | 81.7/90.6/121.1 | 198.6 | 175.0 | 49.10 | 92.05 | 20.18 | 122.55 |
| clean | 3 | base | 172.4/186.6/253.3 | 90.9/99.0/121.1 | 198.7 | 173.4 | 49.13 | 91.10 | 20.19 | 123.21 |
| clean | 3 | glide | 162.3/176.8/253.4 | 81.6/88.8/120.9 | 199.1 | 174.7 | 48.65 | 90.09 | 20.68 | 122.39 |
| weak | 1 | base | 166.6/201.3/252.9 | 85.9/92.9/120.6 | 202.4 | 198.7 | 48.67 | 90.15 | 19.39 | 122.48 |
| weak | 1 | glide | 165.8/212.8/258.1 | 84.9/97.2/120.8 | 198.3 | 174.2 | 48.83 | 89.94 | 19.77 | 123.35 |
| weak | 1 | restore | 166.1/175.3/253.0 | 85.3/94.8/149.7 | 199.6 | 197.8 | 48.73 | 91.07 | 19.16 | 122.6 |
| weak | 2 | glide | 166.6/191.8/253.9 | 85.9/102.6/161.6 | 199.3 | 173.8 | 48.55 | 89.80 | 19.72 | 123.34 |
| weak | 2 | restore | 166.5/201.2/253.7 | 85.6/97.8/120.6 | 199.6 | 176.5 | 48.76 | 90.15 | 19.31 | 122.68 |
| weak | 2 | base | 167.1/200.9/254.1 | 86.1/92.6/120.7 | 198.5 | 180.9 | 48.60 | 90.11 | 20.1 | 122.86 |
| weak | 3 | restore | 165.2/175.6/253.5 | 83.9/91.7/121.4 | 197.4 | 174.8 | 48.70 | 90.66 | 20.1 | 122.98 |
| weak | 3 | base | 165.8/178.8/253.5 | 84.6/96.6/197.0 | 198.8 | 184.8 | 48.70 | 92.88 | 20.34 | 121.77 |
| weak | 3 | glide | 165.3/200.1/253.7 | 84.6/94.5/185.6 | 198.5 | 174.4 | 48.76 | 90.73 | 20.36 | 122.29 |

## Matched changes

Restore minus the named reference within a round. Negative
latency deltas and positive throughput changes favor Restore.
Common pairs only positions started before the last upload
payload chunk on both arms. All includes 72 positions per
window. First and rest are differences in median time to
16 MiB and median duration from there to the last chunk.
All time differences are milliseconds.

| Link | Round | Ref | Prefix P95 | Prefix mean | Common P95 | All P95 | Down % | Up % | First | Rest |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -17.93 | -11.52 | -18.37 | -21.70 | +0.06 | -1.11 | +48.05 | +2.31 |
| clean | 1 | glide | +0.30 | -0.29 | -2.66 | -0.93 | -0.10 | -1.09 | +120.09 | +1.01 |
| clean | 2 | base | -15.62 | -10.60 | -19.77 | -24.22 | +0.77 | -1.03 | +120.31 | +1.15 |
| clean | 2 | glide | +3.02 | +0.21 | -0.52 | +0.01 | +1.41 | +0.03 | -1.30 | +0.26 |
| clean | 3 | base | -12.24 | -7.67 | -12.58 | -12.27 | -0.07 | +1.04 | -48.31 | +0.43 |
| clean | 3 | glide | -2.46 | -0.05 | -2.51 | +0.49 | +0.92 | +2.17 | -168.02 | -1.79 |
| weak | 1 | base | -25.96 | -2.12 | -23.52 | -0.54 | +0.12 | +1.02 | -115.34 | +17.29 |
| weak | 1 | glide | -37.49 | -2.38 | -24.49 | -5.79 | -0.22 | +1.26 | -122.28 | +4.16 |
| weak | 2 | base | +0.36 | +0.93 | +6.07 | +2.59 | +0.33 | +0.04 | -10.62 | -30.21 |
| weak | 2 | glide | +9.41 | +0.40 | -3.93 | -4.25 | +0.43 | +0.38 | -2.64 | -29.22 |
| weak | 3 | base | -3.17 | -0.52 | -1.33 | +1.14 | +0.00 | -2.39 | +129.94 | +22.90 |
| weak | 3 | glide | -24.43 | -0.82 | -3.47 | +0.54 | -0.13 | -0.08 | -29.13 | +22.94 |

## Receive observations

Low counts advancing non-final frame offsets leaving less than
64 KiB until the current local stream limit. Zero counts streams
whose minimum headroom hit zero. Late and deep count offsets
behind the running maximum and the subset behind by at least
128 KiB. Growth reports streams promoted out of four. At and
delay are the median promotion offset and median additional
high-water advance between trigger and promotion, both in KiB.
Gaps count uploads with a completion interval over 100 ms among
the first 64 chunks. Drops include injected access loss.

| Link | Round | Arm | Advances | Low | Zero | Late | Deep | Growth | At | Delay | Gaps | Drops |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 196817 | 0 | 0 | 1 | 0 | 0 | – | – | 2 | 0 |
| clean | 1 | glide | 196728 | 0 | 0 | 15 | 0 | 0 | – | – | 2 | 0 |
| clean | 1 | restore | 197083 | 0 | 0 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | glide | 196862 | 0 | 0 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | restore | 196725 | 0 | 0 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | base | 196772 | 0 | 0 | 0 | 0 | 0 | – | – | 2 | 0 |
| clean | 3 | restore | 196784 | 0 | 0 | 0 | 0 | 0 | – | – | 1 | 0 |
| clean | 3 | base | 196698 | 0 | 0 | 4 | 1 | 0 | – | – | 2 | 0 |
| clean | 3 | glide | 196926 | 0 | 0 | 0 | 0 | 0 | – | – | 2 | 0 |
| weak | 1 | base | 196238 | 0 | 0 | 494 | 494 | 0 | – | – | 3 | 846 |
| weak | 1 | glide | 196335 | 0 | 0 | 436 | 435 | 4 | 7666.5 | 6200.9 | 3 | 836 |
| weak | 1 | restore | 196366 | 0 | 0 | 446 | 443 | 4 | 2185.0 | 0.0 | 2 | 870 |
| weak | 2 | glide | 196228 | 0 | 0 | 573 | 570 | 4 | 7813.2 | 6024.6 | 3 | 849 |
| weak | 2 | restore | 196146 | 0 | 0 | 542 | 542 | 4 | 3174.9 | 0.0 | 3 | 865 |
| weak | 2 | base | 196211 | 0 | 0 | 544 | 539 | 0 | – | – | 3 | 847 |
| weak | 3 | restore | 196229 | 0 | 0 | 499 | 495 | 4 | 752.0 | 0.0 | 2 | 841 |
| weak | 3 | base | 196375 | 0 | 0 | 466 | 462 | 0 | – | – | 0 | 881 |
| weak | 3 | glide | 196176 | 0 | 0 | 515 | 511 | 4 | 7667.1 | 5042.7 | 2 | 833 |

## Totals by policy

Timed echo and fresh counts include both users and all scheduled
positions. Max fresh and echo report milliseconds. Final FDs
sum three process samples per session. Low rate uses the total
number of advancing frame offsets as denominator.

| Link | Arm | Fresh | Max fresh | Echo | Max echo | Low % | Zero | Growth | Final FDs |
|---|---|---|---|---|---|---|---|---|---|
| clean | base | 2592 | 253.8 | 3840 | 163.77 | 0.0 | 0 | 0 | 24/24/24 |
| clean | glide | 2592 | 254.47 | 3840 | 165.29 | 0.0 | 0 | 0 | 24/24/24 |
| clean | restore | 2592 | 254.18 | 3840 | 164.6 | 0.0 | 0 | 0 | 24/24/24 |
| weak | base | 2592 | 271.2 | 3840 | 196.96 | 0.0 | 0 | 0 | 24/24/24 |
| weak | glide | 2592 | 279.52 | 3840 | 185.6 | 0.0 | 0 | 12 | 24/24/24 |
| weak | restore | 2592 | 267.82 | 3840 | 184.55 | 0.0 | 0 | 12 | 24/24/24 |

## Startup segments

Each cell averages four transfers in ms. Segments are disjoint,
so the row sums to mean application transfer duration before
rounding. The initial segment includes launch and setup. The
last column is the mean time through 8 MiB.

| Link | Round | Arm | 0–2 | 2–4 | 4–8 | 8–16 | 16–64 | Ack | Through 8 |
|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 490.36 | 41.18 | 252.32 | 826.91 | 4241.46 | 40.18 | 783.86 |
| clean | 1 | glide | 489.43 | 41.32 | 312.89 | 766.79 | 4242.90 | 40.21 | 843.64 |
| clean | 1 | restore | 489.41 | 42.57 | 312.92 | 826.70 | 4246.60 | 40.17 | 844.89 |
| clean | 2 | glide | 489.55 | 42.49 | 332.40 | 808.01 | 4244.09 | 40.15 | 864.44 |
| clean | 2 | restore | 489.26 | 42.02 | 313.11 | 827.04 | 4243.19 | 40.19 | 844.39 |
| clean | 2 | base | 489.13 | 42.44 | 253.56 | 826.72 | 4241.54 | 40.21 | 785.13 |
| clean | 3 | restore | 489.87 | 41.18 | 312.33 | 706.99 | 4242.04 | 40.16 | 843.39 |
| clean | 3 | base | 489.32 | 42.48 | 252.83 | 826.84 | 4241.53 | 40.19 | 784.63 |
| clean | 3 | glide | 522.31 | 73.49 | 253.03 | 826.98 | 4243.29 | 40.18 | 848.83 |
| weak | 1 | base | 489.35 | 42.55 | 372.74 | 786.23 | 4224.23 | 40.17 | 904.64 |
| weak | 1 | glide | 489.69 | 50.73 | 255.45 | 889.78 | 4243.60 | 40.20 | 795.87 |
| weak | 1 | restore | 489.37 | 43.11 | 312.99 | 768.96 | 4240.68 | 40.19 | 845.47 |
| weak | 2 | glide | 489.79 | 42.23 | 447.08 | 705.88 | 4253.08 | 40.19 | 979.10 |
| weak | 2 | restore | 489.78 | 60.95 | 252.30 | 894.66 | 4217.60 | 40.21 | 803.04 |
| weak | 2 | base | 489.84 | 59.32 | 372.77 | 762.36 | 4233.13 | 40.22 | 921.93 |
| weak | 3 | restore | 489.89 | 43.17 | 378.59 | 711.78 | 4258.30 | 40.18 | 911.65 |
| weak | 3 | base | 490.04 | 42.00 | 259.18 | 700.22 | 4248.72 | 40.19 | 791.23 |
| weak | 3 | glide | 489.82 | 41.92 | 270.83 | 832.74 | 4241.70 | 40.23 | 802.58 |

## Local stream update cost

Counts sum the four uploads in each session. Early is the
subset of positive updates issued with the shorter threshold.
Startup low covers advances at or below 8 MiB that left under
64 KiB of local credit. Later low covers the remaining advances.
Growth offsets use KiB. A dash denotes no observed promotion.

| Link | Round | Arm | Updates | Early | Startup low | Later low | First growth | Last growth |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 1 | glide | 1314 | 0 | 0 | 0 | – | – |
| clean | 1 | restore | 1308 | 0 | 0 | 0 | – | – |
| clean | 2 | glide | 1311 | 0 | 0 | 0 | – | – |
| clean | 2 | restore | 1313 | 0 | 0 | 0 | – | – |
| clean | 2 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 3 | restore | 1314 | 0 | 0 | 0 | – | – |
| clean | 3 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 3 | glide | 1311 | 0 | 0 | 0 | – | – |
| weak | 1 | base | 122 | 0 | 0 | 0 | – | – |
| weak | 1 | glide | 112 | 0 | 0 | 0 | 7664.2 | 8113.3 |
| weak | 1 | restore | 124 | 0 | 0 | 0 | 1485.6 | 2516.3 |
| weak | 2 | glide | 112 | 0 | 0 | 0 | 7666.0 | 8029.4 |
| weak | 2 | restore | 120 | 0 | 0 | 0 | 1151.5 | 6230.1 |
| weak | 2 | base | 124 | 0 | 0 | 0 | – | – |
| weak | 3 | restore | 123 | 0 | 0 | 0 | 607.5 | 1263.3 |
| weak | 3 | base | 124 | 0 | 0 | 0 | – | – |
| weak | 3 | glide | 112 | 0 | 0 | 0 | 7664.2 | 7918.9 |

## Matched changes in startup time

Change in ms for Restore minus the named reference. Use each
session's mean at a given cumulative payload size. Final
includes acknowledgement. The last column counts positions
among four uploads where the 8 MiB milestone arrived earlier.

| Link | Round | Ref | 2 MiB | 4 MiB | 8 MiB | 16 MiB | Final | Earlier |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -0.95 | +0.44 | +61.03 | +60.82 | +65.95 | 0 |
| clean | 1 | glide | -0.02 | +1.22 | +1.25 | +61.16 | +64.82 | 1 |
| clean | 2 | base | +0.13 | -0.29 | +59.26 | +59.58 | +61.20 | 2 |
| clean | 2 | glide | -0.29 | -0.76 | -20.05 | -1.03 | -1.88 | 4 |
| clean | 3 | base | +0.55 | -0.74 | +58.76 | -61.09 | -60.61 | 1 |
| clean | 3 | glide | -32.44 | -64.75 | -5.44 | -125.43 | -126.70 | 2 |
| weak | 1 | base | +0.02 | +0.58 | -59.17 | -76.44 | -59.97 | 3 |
| weak | 1 | glide | -0.32 | -7.94 | +49.60 | -71.22 | -74.15 | 3 |
| weak | 2 | base | -0.06 | +1.58 | -118.89 | +13.42 | -2.11 | 3 |
| weak | 2 | glide | -0.00 | +18.72 | -176.06 | +12.73 | -22.73 | 3 |
| weak | 3 | base | -0.16 | +1.01 | +120.42 | +131.98 | +141.55 | 2 |
| weak | 3 | glide | +0.06 | +1.31 | +109.07 | -11.89 | +4.66 | 1 |

## Reproduce and roll back

Use main df33b51, Go 1.27.5 linux/amd64, Xray 1b1647c and
apernet/quic-go 184d081eef3e. Follow [Restore instructions](benchmark_edge.md)
with build_reserve.py --pacing --meter --cohort --split-exit --credit.
The rebuilt binary matched the measured SHA-256.

    f811ff578ecb33d4c3552e8fcd541c76119f29e4c33bcd6364cddfecaefa0964

All 158 Python tests passed. Race tests covered SOCKS, sender
and added QUIC tests only. Run shasum -a 256 -c SHA256SUMS
and sh verify.sh in the extracted archive. For the prior comparison
use the Glide modes at 17846e2. The overlay affects temporary
builds only. Discard the test binary to remove it.
