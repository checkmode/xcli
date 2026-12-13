# QUIC stream startup and refill credit, 2026-12-13

## Scope

Project reference main 7504db7. The [historical read-only inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa with Xray
26.10.21 at 1b1647c. The [late-frame study](forwarding-elasticrx-20261213.md)
found that most residual upload delay occurred before 16 MiB.
Rechecking its sequential 256 KiB delivery timestamps showed
little difference through 2 MiB and a substantial difference by
8 MiB. Both new comparisons address this early interval.

All traffic used synthetic identities and endpoints on loopback
in transient private network namespaces on that host. Profiles
overlapped and shared host scheduling with CPUWeight 5. No access
to the production proxy service or real provider was needed.
No public path measurements, configuration changes or restarts.

## Design and controls

Both experiments use two unchanged Hysteria2 clients behind
a shared 40 ms RTT link and distinct synthetic authenticated
40 ms RTT SOCKS exits. Each uses the same Lease sender, Cadence
preparation and 60 mbps server setting. Download capacity steps
through 100/35/100/25/100 Mbps at two-second intervals. The last
two changes alternate between the usual schedule and 31 ms later.
Upstream capacity stays at 100 Mbps. Weak adds independent 0.25%
loss in each access direction. Each experiment has three fresh
ABC BCA CAB rotations per link. Each session starts new processes
and runs four consecutive windows on persistent sockets. Windows
within a session are repeated observations.

Each 40 s window transfers 64 MiB each way. Both users send 72
fresh requests during the download phase. The peer sends another
72 in the upload phase. First dispatch is due at 30 ms, second
at 187.5 ms and subsequent dispatches 125 ms apart. Measure
the same first 40 upload positions per window, checking actual
overlap in both arms. Report mean time to 8 and 16 MiB alongside
full transfer goodput and this peer first-byte P95. Do not
extrapolate milestone improvements to transfer completion.

A uses 8 MiB initial and refill credit. B starts at 704 KiB and
can grow to 2 MiB once a non-final frame ends at least 128 KiB
behind the highest end offset seen on that stream. Growth occurs
at the next eligible update. Late frames include possible duplicate
or reordered data. They do not directly measure loss. Local
remaining credit does not establish how long the sender stalled.

Both Linux amd64 Go 1.27.5 binaries were rebuilt from their
respective main revisions and matched byte for byte. The 158
Python tests passed. Race-enabled tests covered SOCKS, the sender
and added receiver tests in the temporary quic-go module. The
upstream dependency suite was excluded. The independent runs use
the same pinned apernet/quic-go 184d081eef3e. Each experiment
has new controls. Do not pool arms across the builds.

# Early updates

[Reproduction](benchmark_edge.md#early-stream-credit-updates)
at 5032e07. SHA-256
`3b047f1063a3f25effb0dd2ddd106151cc8c83fb0f0616d622512953ec1b21d4`.
C retains B's initial and maximum credit. Until promotion or
the previous grant's read position reaches 8 MiB, the update
threshold is 44 KiB instead of 176 KiB. Use the previous position
to keep a queued update valid across the boundary.

## Per-session results

Prefix and echo show P50/P95/P99 in ms for 160 fresh peer
opens and 80 persistent peer replies in the first five seconds
of upload. Bulk and peer P95 cover fresh opens during download.
Down and up are decimal Mbps over summed transfer durations,
including completion. CPU seconds and sampled peak RSS in MiB
sum two clients and one core, excluding synthetic endpoints.

| Link | Round | Arm | Prefix | Echo | Bulk P95 | Peer P95 | Down | Up | CPU | Peak |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 172.3/187.4/253.7 | 91.2/104.0/120.5 | 198.2 | 174.6 | 48.86 | 90.18 | 20.77 | 123.92 |
| clean | 1 | adaptive | 162.0/172.7/253.9 | 81.5/90.0/95.1 | 199.4 | 174.0 | 48.79 | 87.29 | 20.04 | 117.86 |
| clean | 1 | early | 162.2/174.4/253.4 | 81.5/89.4/98.2 | 199.3 | 172.4 | 48.91 | 87.38 | 19.82 | 117.62 |
| clean | 2 | adaptive | 162.2/171.9/253.8 | 81.7/89.3/98.9 | 197.8 | 173.5 | 49.01 | 87.22 | 20.15 | 117.07 |
| clean | 2 | early | 162.2/171.5/253.1 | 81.5/90.4/97.8 | 198.9 | 175.7 | 48.90 | 88.23 | 19.82 | 117.2 |
| clean | 2 | base | 171.5/188.5/253.5 | 90.0/100.0/120.9 | 199.0 | 175.6 | 48.92 | 89.20 | 20.4 | 122.4 |
| clean | 3 | early | 162.9/174.9/253.7 | 82.0/91.4/97.8 | 198.3 | 173.5 | 48.81 | 88.20 | 20.4 | 117.09 |
| clean | 3 | base | 174.6/190.1/253.1 | 93.7/102.7/120.9 | 198.7 | 175.8 | 48.77 | 90.18 | 19.8 | 123.54 |
| clean | 3 | adaptive | 162.5/180.0/253.3 | 81.9/97.6/101.1 | 198.8 | 173.9 | 48.78 | 87.21 | 20.1 | 116.3 |
| weak | 1 | base | 164.4/176.3/253.6 | 83.9/92.5/120.3 | 198.2 | 180.5 | 48.84 | 90.16 | 20.19 | 122.71 |
| weak | 1 | adaptive | 165.6/177.9/253.4 | 84.7/95.2/154.9 | 199.0 | 176.2 | 48.90 | 87.67 | 20.23 | 118.66 |
| weak | 1 | early | 164.2/174.0/253.5 | 83.7/89.9/197.8 | 202.9 | 181.3 | 48.84 | 88.11 | 19.76 | 119.78 |
| weak | 2 | adaptive | 166.8/178.9/253.0 | 86.2/94.3/127.6 | 198.3 | 173.2 | 48.95 | 86.95 | 19.71 | 118.27 |
| weak | 2 | early | 166.0/184.0/252.8 | 84.6/97.8/120.6 | 199.5 | 181.4 | 48.61 | 86.94 | 19.84 | 119.75 |
| weak | 2 | base | 165.4/176.3/252.8 | 84.9/94.1/191.1 | 200.2 | 175.3 | 49.17 | 91.02 | 19.67 | 122.03 |
| weak | 3 | early | 166.3/241.8/253.3 | 85.2/95.6/152.8 | 200.7 | 175.7 | 49.11 | 88.83 | 20.26 | 119.07 |
| weak | 3 | base | 165.9/241.3/253.9 | 84.9/93.3/120.7 | 199.0 | 197.7 | 49.27 | 91.00 | 19.41 | 123.31 |
| weak | 3 | adaptive | 166.8/180.2/253.4 | 85.5/95.1/98.7 | 199.1 | 175.3 | 48.76 | 85.81 | 19.8 | 119.21 |

## Matched changes

Early minus the named reference within a round. Negative
latency deltas and positive throughput changes favor Early.
Common pairs only positions started before the last upload
payload chunk on both arms. All includes 72 positions per
window. First and rest are differences in median time to
16 MiB and median duration from there to the last chunk.
All time differences are milliseconds.

| Link | Round | Ref | Prefix P95 | Prefix mean | Common P95 | All P95 | Down % | Up % | First | Rest |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -13.00 | -8.99 | -15.41 | -15.24 | +0.11 | -3.11 | +227.08 | +0.30 |
| clean | 1 | adaptive | +1.71 | +0.35 | +0.11 | -0.07 | +0.25 | +0.10 | -5.35 | -0.54 |
| clean | 2 | base | -17.05 | -7.79 | -18.06 | -13.35 | -0.05 | -1.09 | +95.86 | +0.74 |
| clean | 2 | adaptive | -0.47 | +0.46 | -0.54 | -0.29 | -0.23 | +1.15 | -129.51 | -1.43 |
| clean | 3 | base | -15.17 | -9.66 | -15.24 | -15.51 | +0.07 | -2.20 | +108.35 | +2.81 |
| clean | 3 | adaptive | -5.08 | -1.23 | -7.62 | -9.02 | +0.04 | +1.13 | -123.50 | +1.82 |
| weak | 1 | base | -2.29 | -0.71 | +0.20 | -0.12 | +0.01 | -2.27 | +116.11 | -5.25 |
| weak | 1 | adaptive | -3.94 | -2.38 | -3.94 | -2.75 | -0.12 | +0.50 | -16.80 | -16.92 |
| weak | 2 | base | +7.73 | +2.30 | +8.17 | +8.38 | -1.14 | -4.49 | +362.14 | -1.87 |
| weak | 2 | adaptive | +5.06 | +0.73 | +8.17 | +5.72 | -0.70 | -0.01 | +7.09 | +4.81 |
| weak | 3 | base | +0.47 | +0.32 | -0.72 | +4.56 | -0.34 | -2.38 | +59.05 | +33.63 |
| weak | 3 | adaptive | +61.57 | +1.27 | +21.09 | +1.72 | +0.70 | +3.52 | -255.36 | +14.02 |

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
| clean | 1 | base | 196703 | 0 | 0 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 1 | adaptive | 196884 | 240 | 3 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 1 | early | 196871 | 147 | 3 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | adaptive | 196852 | 262 | 3 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | early | 196829 | 147 | 3 | 1 | 0 | 0 | – | – | 2 | 0 |
| clean | 2 | base | 196696 | 0 | 0 | 1 | 0 | 0 | – | – | 4 | 0 |
| clean | 3 | early | 196991 | 149 | 3 | 0 | 0 | 0 | – | – | 2 | 0 |
| clean | 3 | base | 196698 | 0 | 0 | 1 | 0 | 0 | – | – | 3 | 0 |
| clean | 3 | adaptive | 196994 | 254 | 3 | 4 | 2 | 1 | 16472.5 | 176.0 | 3 | 0 |
| weak | 1 | base | 196252 | 0 | 0 | 545 | 540 | 0 | – | – | 3 | 899 |
| weak | 1 | adaptive | 196387 | 283 | 4 | 467 | 467 | 4 | 3929.8 | 0.7 | 2 | 845 |
| weak | 1 | early | 196340 | 196 | 4 | 531 | 525 | 4 | 4031.3 | 0.0 | 2 | 899 |
| weak | 2 | adaptive | 196242 | 348 | 4 | 499 | 488 | 4 | 2183.8 | 0.0 | 3 | 846 |
| weak | 2 | early | 196201 | 147 | 3 | 474 | 470 | 4 | 1059.8 | 5.2 | 3 | 864 |
| weak | 2 | base | 196152 | 0 | 0 | 529 | 528 | 0 | – | – | 2 | 835 |
| weak | 3 | early | 196282 | 197 | 4 | 487 | 485 | 4 | 1949.1 | 0.0 | 1 | 837 |
| weak | 3 | base | 196196 | 0 | 0 | 569 | 568 | 0 | – | – | 2 | 891 |
| weak | 3 | adaptive | 196376 | 224 | 3 | 426 | 418 | 4 | 2961.1 | 2.1 | 4 | 820 |

## Totals by policy

Timed echo and fresh counts include both users and all scheduled
positions. Max fresh and echo report milliseconds. Final FDs
sum three process samples per session. Low rate uses the total
number of advancing frame offsets as denominator.

| Link | Arm | Fresh | Max fresh | Echo | Max echo | Low % | Zero | Growth | Final FDs |
|---|---|---|---|---|---|---|---|---|---|
| clean | base | 2592 | 254.28 | 3840 | 166.33 | 0.0 | 0 | 0 | 24/24/24 |
| clean | adaptive | 2592 | 254.2 | 3840 | 162.9 | 0.128 | 9 | 1 | 24/24/24 |
| clean | early | 2592 | 254.74 | 3840 | 167.76 | 0.075 | 9 | 0 | 24/24/24 |
| weak | base | 2592 | 268.04 | 3840 | 239.29 | 0.0 | 0 | 0 | 24/24/24 |
| weak | adaptive | 2592 | 260.49 | 3840 | 268.08 | 0.1452 | 11 | 12 | 24/24/24 |
| weak | early | 2592 | 269.24 | 3840 | 197.83 | 0.0917 | 11 | 12 | 24/24/24 |

## Startup segments

Each cell averages four transfers in ms. Segments are disjoint,
so the row sums to mean application transfer duration before
rounding. The initial segment includes launch and setup. The
last column is the mean time through 8 MiB.

| Link | Round | Arm | 0–2 | 2–4 | 4–8 | 8–16 | 16–64 | Ack | Through 8 |
|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 490.00 | 41.81 | 312.52 | 826.55 | 4242.37 | 40.25 | 844.33 |
| clean | 1 | adaptive | 489.90 | 196.57 | 413.50 | 766.97 | 4243.01 | 40.24 | 1099.97 |
| clean | 1 | early | 489.97 | 131.76 | 413.48 | 826.85 | 4242.07 | 40.22 | 1035.21 |
| clean | 2 | adaptive | 489.39 | 142.11 | 353.72 | 886.52 | 4243.26 | 40.21 | 985.22 |
| clean | 2 | early | 489.70 | 132.33 | 413.53 | 766.99 | 4242.26 | 40.24 | 1035.57 |
| clean | 2 | base | 489.35 | 42.89 | 262.60 | 942.45 | 4241.39 | 40.19 | 794.85 |
| clean | 3 | early | 489.36 | 132.61 | 353.35 | 827.21 | 4244.27 | 40.21 | 975.31 |
| clean | 3 | base | 489.64 | 42.46 | 312.70 | 826.54 | 4241.47 | 40.21 | 844.81 |
| clean | 3 | adaptive | 489.46 | 137.15 | 419.54 | 827.12 | 4242.31 | 40.21 | 1046.15 |
| weak | 1 | base | 489.62 | 55.82 | 309.31 | 829.72 | 4230.16 | 40.23 | 854.75 |
| weak | 1 | adaptive | 491.05 | 221.52 | 418.51 | 714.01 | 4238.56 | 40.23 | 1131.09 |
| weak | 1 | early | 489.83 | 119.62 | 397.08 | 821.98 | 4224.70 | 40.29 | 1006.53 |
| weak | 2 | adaptive | 489.64 | 148.64 | 511.90 | 757.46 | 4226.78 | 40.24 | 1150.18 |
| weak | 2 | early | 491.51 | 158.79 | 428.01 | 822.08 | 4234.90 | 40.21 | 1078.32 |
| weak | 2 | base | 489.73 | 59.60 | 242.49 | 829.46 | 4237.03 | 40.20 | 791.82 |
| weak | 3 | early | 491.53 | 131.69 | 432.94 | 691.03 | 4256.25 | 40.18 | 1056.16 |
| weak | 3 | base | 489.58 | 42.81 | 261.73 | 840.14 | 4225.08 | 40.19 | 794.11 |
| weak | 3 | adaptive | 490.02 | 165.62 | 420.83 | 893.74 | 4246.04 | 40.23 | 1076.48 |

## Local stream update cost

Counts sum the four uploads in each session. Early is the
subset of positive updates issued with the shorter threshold.
Startup low covers advances at or below 8 MiB that left under
64 KiB of local credit. Later low covers the remaining advances.
Growth offsets use KiB. A dash denotes no observed promotion.

| Link | Round | Arm | Updates | Early | Startup low | Later low | First growth | Last growth |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 1 | adaptive | 1468 | 0 | 240 | 0 | – | – |
| clean | 1 | early | 1930 | 631 | 147 | 0 | – | – |
| clean | 2 | adaptive | 1475 | 0 | 262 | 0 | – | – |
| clean | 2 | early | 1935 | 640 | 147 | 0 | – | – |
| clean | 2 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 3 | early | 1928 | 635 | 149 | 0 | – | – |
| clean | 3 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 3 | adaptive | 1290 | 0 | 254 | 0 | 16472.5 | 16472.5 |
| weak | 1 | base | 124 | 0 | 0 | 0 | – | – |
| weak | 1 | adaptive | 527 | 0 | 283 | 0 | 2554.9 | 6582.8 |
| weak | 1 | early | 642 | 188 | 196 | 0 | 704.0 | 4891.0 |
| weak | 2 | adaptive | 495 | 0 | 348 | 0 | 704.0 | 5500.5 |
| weak | 2 | early | 518 | 53 | 147 | 0 | 904.4 | 3190.6 |
| weak | 2 | base | 123 | 0 | 0 | 0 | – | – |
| weak | 3 | early | 538 | 81 | 197 | 0 | 704.0 | 3795.7 |
| weak | 3 | base | 123 | 0 | 0 | 0 | – | – |
| weak | 3 | adaptive | 517 | 0 | 224 | 0 | 1998.3 | 7918.0 |

## Matched changes in startup time

Change in ms for Early minus the named reference. Use each
session's mean at a given cumulative payload size. Final
includes acknowledgement. The last column counts positions
among four uploads where the 8 MiB milestone arrived earlier.

| Link | Round | Ref | 2 MiB | 4 MiB | 8 MiB | 16 MiB | Final | Earlier |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -0.03 | +89.92 | +190.88 | +191.18 | +190.85 | 0 |
| clean | 1 | adaptive | +0.06 | -64.74 | -64.76 | -4.87 | -5.82 | 4 |
| clean | 2 | base | +0.35 | +89.79 | +240.72 | +65.25 | +66.18 | 0 |
| clean | 2 | adaptive | +0.32 | -9.46 | +50.35 | -69.19 | -70.15 | 3 |
| clean | 3 | base | -0.29 | +89.87 | +130.51 | +131.17 | +133.98 | 1 |
| clean | 3 | adaptive | -0.11 | -4.64 | -70.84 | -70.75 | -68.78 | 3 |
| weak | 1 | base | +0.20 | +64.00 | +151.78 | +144.04 | +138.63 | 1 |
| weak | 1 | adaptive | -1.23 | -103.12 | -124.56 | -16.59 | -30.39 | 4 |
| weak | 2 | base | +1.78 | +100.98 | +286.50 | +279.12 | +276.98 | 0 |
| weak | 2 | adaptive | +1.88 | +12.03 | -71.86 | -7.24 | +0.85 | 3 |
| weak | 3 | base | +1.95 | +90.84 | +262.05 | +112.94 | +144.11 | 0 |
| weak | 3 | adaptive | +1.50 | -32.43 | -20.32 | -223.02 | -212.86 | 2 |

## Early decision

Relative to Adaptive, low-headroom advances through 8 MiB fell
from 756 to 443 on clean and 855 to 540 on weak. Clean local
updates rose from 4,233 to 5,793. The early policy reached
8 MiB sooner on average in five of six rotations. This did not
consistently survive to completion. For instance, weak round two
gained 71.86 ms through 8 MiB but finished 0.85 ms later.

Against Base the clean interactive prefix P95 fell by 13.00,
17.05 and 15.17 ms. Upload goodput fell in all six comparisons,
by 1.09–3.11% on clean and 2.27–4.49% on weak. This rules out
a default change based on earlier updates alone.

In clean round three, Adaptive window one (zero-based) recorded
four late frames, two deep, and grew after a maximum lag of
518,652 bytes. Both access queues reported zero drops and no
loss was injected. This illustrates the limits of using deep
offsets as evidence of loss. The trial cannot distinguish all
possible sources of late frames.


# Glide

[Reproduction](benchmark_edge.md#separate-initial-and-refill-credit)
at 59b0678. SHA-256
`5af16cbecc84850044d8171777ebf88256ac447bcb92b0264cb53674dadc7b9e`.
This follow-up was motivated by the early segment data.
C advertises 8 MiB initially but uses a 704 KiB local refill
target. It waits until at most 528 KiB remains before adding
credit. The previous limit never decreases. After a qualifying
late frame, restore the 8 MiB target once at the next eligible
update. This changes both the initial allowance and the target
after growth relative to B. The early threshold is disabled.
A promotion can occur after the credit high-water offset has
advanced well beyond the first trigger. Delay in the tables
measures that additional offset in KiB, not elapsed time.

## Per-session results

Prefix and echo show P50/P95/P99 in ms for 160 fresh peer
opens and 80 persistent peer replies in the first five seconds
of upload. Bulk and peer P95 cover fresh opens during download.
Down and up are decimal Mbps over summed transfer durations,
including completion. CPU seconds and sampled peak RSS in MiB
sum two clients and one core, excluding synthetic endpoints.

| Link | Round | Arm | Prefix | Echo | Bulk P95 | Peer P95 | Down | Up | CPU | Peak |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 174.0/201.2/253.3 | 92.1/115.0/121.7 | 198.7 | 173.8 | 48.96 | 89.29 | 19.82 | 123.0 |
| clean | 1 | adaptive | 162.3/172.4/253.0 | 81.8/91.7/97.6 | 198.2 | 176.5 | 49.02 | 88.14 | 19.85 | 117.16 |
| clean | 1 | glide | 162.5/175.4/254.3 | 81.9/91.2/120.6 | 198.3 | 175.2 | 48.74 | 92.00 | 19.68 | 121.8 |
| clean | 2 | adaptive | 162.3/172.6/253.8 | 81.7/90.8/97.7 | 199.2 | 175.5 | 48.65 | 87.24 | 20.16 | 117.89 |
| clean | 2 | glide | 162.4/174.5/253.5 | 81.7/90.3/121.1 | 198.9 | 173.4 | 49.11 | 91.01 | 19.23 | 121.88 |
| clean | 2 | base | 174.8/188.7/253.6 | 93.0/103.4/120.5 | 198.9 | 175.3 | 48.66 | 90.12 | 20.35 | 123.32 |
| clean | 3 | glide | 162.3/177.2/253.5 | 81.8/91.1/120.5 | 197.7 | 176.3 | 48.82 | 91.10 | 19.95 | 122.0 |
| clean | 3 | base | 171.3/201.6/253.5 | 89.7/115.1/120.9 | 199.1 | 173.8 | 48.92 | 90.18 | 19.94 | 122.71 |
| clean | 3 | adaptive | 162.3/171.8/253.3 | 81.6/90.5/99.3 | 199.1 | 174.9 | 49.12 | 89.01 | 20.31 | 117.46 |
| weak | 1 | base | 166.1/200.3/253.6 | 85.2/97.0/105.5 | 199.8 | 175.8 | 48.90 | 90.93 | 19.93 | 122.67 |
| weak | 1 | adaptive | 166.6/233.2/253.5 | 85.9/92.9/98.0 | 198.9 | 180.6 | 48.89 | 89.09 | 20.27 | 119.27 |
| weak | 1 | glide | 166.1/182.8/253.5 | 85.2/94.0/120.1 | 199.1 | 173.0 | 48.52 | 89.81 | 20.44 | 122.3 |
| weak | 2 | adaptive | 166.0/180.9/253.7 | 85.1/96.5/195.1 | 198.2 | 175.8 | 48.67 | 87.98 | 20.47 | 119.38 |
| weak | 2 | glide | 166.8/186.7/253.5 | 86.1/96.8/120.6 | 197.8 | 173.2 | 48.70 | 88.93 | 19.75 | 123.02 |
| weak | 2 | base | 166.2/201.1/253.8 | 85.4/94.9/156.5 | 199.7 | 198.5 | 48.93 | 88.92 | 20.37 | 123.38 |
| weak | 3 | glide | 165.3/176.8/253.7 | 84.8/93.3/148.0 | 198.2 | 181.2 | 48.64 | 90.01 | 20.22 | 122.39 |
| weak | 3 | base | 165.2/176.0/253.6 | 84.3/91.3/115.0 | 198.9 | 179.6 | 48.67 | 90.93 | 19.47 | 123.09 |
| weak | 3 | adaptive | 164.5/186.7/253.0 | 84.1/93.2/120.9 | 197.7 | 174.1 | 48.57 | 88.31 | 20.51 | 119.36 |

## Matched changes

Glide minus the named reference within a round. Negative
latency deltas and positive throughput changes favor Glide.
Common pairs only positions started before the last upload
payload chunk on both arms. All includes 72 positions per
window. First and rest are differences in median time to
16 MiB and median duration from there to the last chunk.
All time differences are milliseconds.

| Link | Round | Ref | Prefix P95 | Prefix mean | Common P95 | All P95 | Down % | Up % | First | Rest |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -25.77 | -10.96 | -26.27 | -25.67 | -0.45 | +3.04 | -239.12 | +1.22 |
| clean | 1 | adaptive | +3.00 | +0.50 | +2.80 | +0.18 | -0.58 | +4.39 | -354.50 | +0.40 |
| clean | 2 | base | -14.24 | -9.90 | -15.01 | -14.73 | +0.92 | +0.98 | -131.74 | +1.54 |
| clean | 2 | adaptive | +1.84 | +0.69 | +1.95 | +2.07 | +0.95 | +4.31 | -348.65 | +0.65 |
| clean | 3 | base | -24.38 | -10.48 | -25.92 | -26.00 | -0.21 | +1.02 | -118.97 | +0.39 |
| clean | 3 | adaptive | +5.35 | +0.65 | +3.48 | +2.75 | -0.61 | +2.35 | -116.08 | -0.58 |
| weak | 1 | base | -17.50 | -1.82 | -5.54 | -6.04 | -0.78 | -1.23 | +86.38 | +18.63 |
| weak | 1 | adaptive | -50.34 | -1.92 | -44.34 | -0.12 | -0.75 | +0.81 | -17.94 | +12.00 |
| weak | 2 | base | -14.38 | +0.68 | +2.54 | +4.62 | -0.47 | +0.01 | +39.35 | -18.89 |
| weak | 2 | adaptive | +5.75 | +0.88 | -2.10 | -0.21 | +0.05 | +1.09 | -61.53 | +4.56 |
| weak | 3 | base | +0.89 | +0.42 | +0.14 | +1.91 | -0.05 | -1.00 | +136.89 | -0.63 |
| weak | 3 | adaptive | -9.85 | +0.23 | -11.56 | +0.51 | +0.14 | +1.93 | -90.06 | +0.51 |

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
| clean | 1 | base | 196824 | 0 | 0 | 0 | 0 | 0 | – | – | 4 | 0 |
| clean | 1 | adaptive | 196926 | 243 | 3 | 0 | 0 | 0 | – | – | 2 | 0 |
| clean | 1 | glide | 196885 | 0 | 0 | 0 | 0 | 0 | – | – | 1 | 0 |
| clean | 2 | adaptive | 196812 | 316 | 4 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | glide | 196877 | 0 | 0 | 0 | 0 | 0 | – | – | 2 | 0 |
| clean | 2 | base | 196752 | 0 | 0 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 3 | glide | 196892 | 0 | 0 | 0 | 0 | 0 | – | – | 2 | 0 |
| clean | 3 | base | 197004 | 0 | 0 | 5 | 0 | 0 | – | – | 3 | 0 |
| clean | 3 | adaptive | 196944 | 220 | 3 | 0 | 0 | 0 | – | – | 1 | 0 |
| weak | 1 | base | 196332 | 0 | 0 | 508 | 508 | 0 | – | – | 2 | 828 |
| weak | 1 | adaptive | 196287 | 242 | 4 | 575 | 572 | 4 | 1551.0 | 0.0 | 1 | 884 |
| weak | 1 | glide | 196246 | 33 | 0 | 468 | 468 | 4 | 7666.8 | 5781.4 | 3 | 816 |
| weak | 2 | adaptive | 196332 | 300 | 4 | 493 | 488 | 4 | 2040.0 | 0.0 | 2 | 847 |
| weak | 2 | glide | 196216 | 49 | 1 | 491 | 489 | 4 | 7851.5 | 5885.6 | 4 | 863 |
| weak | 2 | base | 196300 | 0 | 0 | 436 | 431 | 0 | – | – | 4 | 860 |
| weak | 3 | glide | 196385 | 0 | 0 | 459 | 457 | 4 | 7714.5 | 4278.6 | 3 | 810 |
| weak | 3 | base | 196409 | 0 | 0 | 507 | 503 | 0 | – | – | 2 | 877 |
| weak | 3 | adaptive | 196175 | 205 | 3 | 523 | 521 | 4 | 820.2 | 0.0 | 2 | 858 |

## Totals by policy

Timed echo and fresh counts include both users and all scheduled
positions. Max fresh and echo report milliseconds. Final FDs
sum three process samples per session. Low rate uses the total
number of advancing frame offsets as denominator.

| Link | Arm | Fresh | Max fresh | Echo | Max echo | Low % | Zero | Growth | Final FDs |
|---|---|---|---|---|---|---|---|---|---|
| clean | base | 2592 | 254.15 | 3840 | 163.93 | 0.0 | 0 | 0 | 24/24/24 |
| clean | adaptive | 2592 | 254.14 | 3840 | 164.32 | 0.1319 | 10 | 0 | 24/24/24 |
| clean | glide | 2592 | 254.62 | 3840 | 164.46 | 0.0 | 0 | 0 | 24/24/24 |
| weak | base | 2592 | 269.82 | 3840 | 181.2 | 0.0 | 0 | 0 | 24/24/24 |
| weak | adaptive | 2592 | 286.77 | 3840 | 200.6 | 0.1269 | 11 | 12 | 24/24/24 |
| weak | glide | 2592 | 254.46 | 3840 | 183.34 | 0.0139 | 1 | 12 | 24/24/24 |

## Startup segments

Each cell averages four transfers in ms. Segments are disjoint,
so the row sums to mean application transfer duration before
rounding. The initial segment includes launch and setup. The
last column is the mean time through 8 MiB.

| Link | Round | Arm | 0–2 | 2–4 | 4–8 | 8–16 | 16–64 | Ack | Through 8 |
|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 489.92 | 41.32 | 312.94 | 886.40 | 4241.61 | 40.24 | 844.18 |
| clean | 1 | adaptive | 489.40 | 138.65 | 413.79 | 766.88 | 4242.45 | 40.18 | 1041.83 |
| clean | 1 | glide | 489.56 | 42.71 | 253.05 | 766.82 | 4242.97 | 40.21 | 785.32 |
| clean | 2 | adaptive | 489.80 | 135.07 | 353.64 | 892.91 | 4242.10 | 40.23 | 978.52 |
| clean | 2 | glide | 489.57 | 40.62 | 378.85 | 707.01 | 4243.04 | 40.19 | 909.04 |
| clean | 2 | base | 489.76 | 40.50 | 252.80 | 892.63 | 4241.43 | 40.20 | 783.06 |
| clean | 3 | glide | 489.28 | 41.73 | 312.95 | 766.51 | 4242.52 | 40.19 | 843.96 |
| clean | 3 | base | 490.00 | 42.57 | 372.15 | 766.65 | 4241.87 | 40.19 | 904.71 |
| clean | 3 | adaptive | 489.09 | 139.14 | 413.12 | 707.28 | 4242.99 | 40.24 | 1041.35 |
| weak | 1 | base | 489.65 | 42.66 | 327.08 | 769.20 | 4235.32 | 40.16 | 859.39 |
| weak | 1 | adaptive | 497.30 | 126.53 | 418.76 | 705.42 | 4238.22 | 40.19 | 1042.59 |
| weak | 1 | glide | 489.51 | 54.44 | 266.69 | 870.63 | 4256.27 | 40.23 | 810.64 |
| weak | 2 | adaptive | 490.85 | 150.64 | 410.85 | 773.45 | 4236.55 | 40.17 | 1052.33 |
| weak | 2 | glide | 489.59 | 45.37 | 330.91 | 888.91 | 4241.75 | 40.18 | 865.87 |
| weak | 2 | base | 489.78 | 51.02 | 303.72 | 889.07 | 4263.73 | 40.23 | 844.52 |
| weak | 3 | glide | 489.70 | 52.48 | 312.50 | 826.92 | 4242.46 | 40.21 | 854.67 |
| weak | 3 | base | 489.73 | 61.27 | 369.55 | 697.29 | 4246.51 | 40.18 | 920.55 |
| weak | 3 | adaptive | 489.71 | 141.32 | 402.06 | 761.35 | 4244.90 | 40.22 | 1033.09 |

## Local stream update cost

Counts sum the four uploads in each session. Early is the
subset of positive updates issued with the shorter threshold.
Startup low covers advances at or below 8 MiB that left under
64 KiB of local credit. Later low covers the remaining advances.
Growth offsets use KiB. A dash denotes no observed promotion.

| Link | Round | Arm | Updates | Early | Startup low | Later low | First growth | Last growth |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 1 | adaptive | 1473 | 0 | 243 | 0 | – | – |
| clean | 1 | glide | 1311 | 0 | 0 | 0 | – | – |
| clean | 2 | adaptive | 1471 | 0 | 316 | 0 | – | – |
| clean | 2 | glide | 1313 | 0 | 0 | 0 | – | – |
| clean | 2 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 3 | glide | 1312 | 0 | 0 | 0 | – | – |
| clean | 3 | base | 124 | 0 | 0 | 0 | – | – |
| clean | 3 | adaptive | 1472 | 0 | 220 | 0 | – | – |
| weak | 1 | base | 122 | 0 | 0 | 0 | – | – |
| weak | 1 | adaptive | 489 | 0 | 242 | 0 | 626.3 | 3490.7 |
| weak | 1 | glide | 112 | 0 | 33 | 0 | 7664.7 | 8171.7 |
| weak | 2 | adaptive | 485 | 0 | 300 | 0 | 704.0 | 3013.6 |
| weak | 2 | glide | 112 | 0 | 49 | 0 | 7668.8 | 8192.0 |
| weak | 2 | base | 124 | 0 | 0 | 0 | – | – |
| weak | 3 | glide | 113 | 0 | 0 | 0 | 7664.8 | 8109.4 |
| weak | 3 | base | 124 | 0 | 0 | 0 | – | – |
| weak | 3 | adaptive | 480 | 0 | 205 | 0 | 704.0 | 1775.3 |

## Matched changes in startup time

Change in ms for Glide minus the named reference. Use each
session's mean at a given cumulative payload size. Final
includes acknowledgement. The last column counts positions
among four uploads where the 8 MiB milestone arrived earlier.

| Link | Round | Ref | 2 MiB | 4 MiB | 8 MiB | 16 MiB | Final | Earlier |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -0.35 | +1.04 | -58.85 | -178.43 | -177.10 | 1 |
| clean | 1 | adaptive | +0.16 | -95.77 | -256.51 | -256.56 | -256.00 | 4 |
| clean | 2 | base | -0.20 | -0.07 | +125.98 | -59.64 | -58.04 | 1 |
| clean | 2 | adaptive | -0.23 | -94.68 | -69.48 | -255.37 | -254.47 | 2 |
| clean | 3 | base | -0.71 | -1.56 | -60.75 | -60.89 | -60.24 | 2 |
| clean | 3 | adaptive | +0.19 | -97.22 | -197.39 | -138.16 | -138.67 | 3 |
| weak | 1 | base | -0.13 | +11.64 | -48.75 | +52.69 | +73.70 | 3 |
| weak | 1 | adaptive | -7.78 | -79.87 | -231.95 | -66.73 | -48.65 | 4 |
| weak | 2 | base | -0.19 | -5.84 | +21.35 | +21.19 | -0.84 | 1 |
| weak | 2 | adaptive | -1.25 | -106.53 | -186.46 | -71.00 | -65.80 | 3 |
| weak | 3 | base | -0.03 | -8.82 | -65.88 | +63.75 | +59.73 | 2 |
| weak | 3 | adaptive | -0.02 | -88.86 | -178.42 | -112.85 | -115.30 | 3 |

## Glide decision

Compared with Base on clean access, Glide reduced matched
prefix P95 by 25.77, 14.24 and 24.38 ms. Mean prefix delay fell
by 9.90–10.96 ms. Goodput rose by 3.04%, 0.98% and 1.02% on
upload. Download changed by -0.45%, +0.92% and -0.21%. Peer
P99 stayed near 254 ms. The number of windows with an early
upload completion gap over 100 ms fell from ten to five of
twelve. The median duration of the final 48 MiB increased by
less than 2 ms per pair. The small throughput gain is sensitive
to early gaps. It is not evidence of higher steady link capacity.

Glide improved clean upload goodput over Adaptive by 2.35–4.39%.
Its clean prefix P95 was 1.84–5.35 ms higher than Adaptive.
All twelve clean Glide uploads kept the 704 KiB refill target.
No low-headroom advances were observed. On weak access all
twelve restored the full 8 MiB target. One reached zero headroom
versus eleven on Adaptive. Weak upload goodput improved against
Adaptive in all three rotations, by 0.81–1.93%.

Weak results against Base are mixed. Prefix P95 changed by
-17.50, -14.38 and +0.89 ms. The second rotation's common and
all-position P95 rose by 2.54 and 4.62 ms despite the prefix
gain. Early upload gaps affected ten versus eight windows.
Upload goodput changed by -1.23%, +0.01% and -1.00%.
Keep Glide for isolated endurance and irregular-loss tests.
Retain the default 8 MiB behavior. Neither experiment achieved
a repeatable 30% P95 reduction or 50% throughput increase against
Base. The 100-fold challenge remains open.

## Validation and rollback

All four runners exited successfully. Across 36 process groups
and 144 windows, 31,464 routed opens included 31,104 fresh opens.
The two persistent sockets per session delivered 46,080 timed
echoes. The workload transferred 9,216 MiB in each direction.
No observed missing reply, reconnect, failed preparation or
fresh request over 500 ms. The longest fresh request took
286.771 ms. These sessions lasted about 161 seconds each.
No new continuous 30 minute stability claim follows.

Run `shasum -a 256 -c SHA256SUMS` and `sh verify.sh` in the
archive. The top level reconstructs Early and the glide directory
reconstructs Glide. Verification checks the distinct pinned
binary digests, all four raw series, per-session audits and
both sets of report tables.

Omit the two experimental modes to leave normal behavior intact.
For source rollback review dependent commits, then revert
59b0678 followed by 5032e07. No production rollback, client
changes, account changes, fixed route, subscription or DNS edits
are required.
