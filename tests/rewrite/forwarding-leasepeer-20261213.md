# Credit-backed QUIC flight expansion, 2026-12-13

The [fixed margin experiment](forwarding-marginpeer-20261213.md)
reduced queue peaks but lost download goodput in all nine changing
capacity pairs. This trial compares a new policy against the same
Bounded reference. The earlier Trim runs are historical context.
The paired estimates below compare Base and Lease only.

## Policy

Base allows flight of 1.25 times the current delivery rate times
minimum RTT. Lease ordinarily caps the extra allowance at 2 ms
of delivery. It permits the full Base window when the existing
sender spends earned credit at a 25% pacing premium. A renewal
needs two consecutive clean loaded delivery samples, nominal rate
and at least a quarter sampling interval in credit. An ACK batch
with smoothed RTT above minimum by at least the greater of 3 ms
and one twelfth of minimum RTT immediately revokes the premium
and resets the clean history. Exhausted credit also ends the
premium. Consecutive renewals are allowed. There is no schedule
input to the algorithm. This comparison tests the coupled window
and revocation policy, without isolating each component.

The [procedure](benchmark_edge.md#credit-backed-flight-expansion)
is at 903593a. The project baseline is 7504db7. The prior
[inventory](forwarding-results-20261212.md) recorded dmit-la
rust-user-connections-7faiuhqa with Xray 26.10.21 at 1b1647c.
This experiment ran in transient private network namespaces on
that host with synthetic traffic and no production service access.
The profiles overlapped and shared host CPU. The Go 1.27.5 amd64
Linux trial core SHA-256 is
`0ea60f364b41d4c9e25d4b0e6c706167f2d53646898bfbdacad7cfe39745e487`.
The rebuild matched byte for byte. Both Go race test packages,
153 regression tests and the earlier Margin datasets passed.

In Xray 1b1647c, infra/conf/transport_method.go defines Megabyte
as 1024 squared. Bandwidth.Bps multiplies by that value for mbps
and divides by eight. The configured 60 mbps thus sets a nominal
7,864,320 bytes/s and a premium of 9,830,400 bytes/s. Both values
are visible in the extended trace. This corrects the distinction
between the decimal Go unit-test example and the actual fixture
in the earlier report. Application rates are measured directly
and still use decimal megabits per second.

## Results

Two original Hysteria2 clients share a 40 ms RTT access link and
reach distinct 40 ms RTT SOCKS exits using Recovery preparation.
One transfers 64 MiB per direction. Both issue 72 fresh requests
during download and send persistent echoes throughout. The second
user makes 72 more opens during upload. Step switches downstream
capacity through 100/35/100/25/100 Mbps at two-second intervals.
Far delays the second reduction and restoration by 31 ms. Weak
adds 0.25% loss to Step. Steady holds 100 Mbps. Trace instruments
Step separately. Each comparison alternates AB, BA, AB.

Download first-byte P50/P95/P99 in ms are pooled within each arm.
Rates and CPU seconds are medians. RSS is the highest sampled sum
across the three processes.

| Workload | Arm | Bulk user | Interactive user | Down / up Mbps | CPU s | MiB |
|---|---|---|---|---|---|---|
| step | base | 162.4/184.1/250.9 | 161.7/182.1/250.5 | 49.35 / 87.72 | 5.13 | 116.09 |
| step | lease | 162.9/168.3/241.6 | 162.0/167.0/229.5 | 48.89 / 87.67 | 5.1 | 116.02 |
| far | base | 162.0/212.9/251.1 | 161.6/182.7/249.7 | 49.15 / 87.70 | 5.07 | 115.98 |
| far | lease | 162.4/194.9/251.5 | 161.7/166.2/250.5 | 48.99 / 87.65 | 5.11 | 115.62 |
| weak | base | 162.2/205.8/251.0 | 161.8/178.9/249.5 | 48.63 / 91.15 | 5.03 | 117.57 |
| weak | lease | 162.8/177.2/241.5 | 162.3/166.3/222.9 | 48.73 / 87.69 | 5.06 | 117.19 |
| trace | base | 162.1/182.5/251.4 | 161.6/180.6/250.6 | 48.73 / 91.22 | 5.46 | 116.36 |
| trace | lease | 162.4/167.6/241.5 | 161.7/166.1/229.6 | 49.23 / 87.67 | 5.4 | 116.12 |
| steady | base | 161.6/162.9/241.5 | 161.4/162.1/162.5 | 59.67 / 91.24 | 4.94 | 115.95 |
| steady | lease | 161.6/162.7/241.3 | 161.4/162.2/162.8 | 59.67 / 91.23 | 4.89 | 115.95 |

## Paired changes

Positive values mean lower latency or higher throughput. The
three numbers in each column follow chronological pair order.

| Workload | Interactive P95 reduction % | Download change % | Upload change % |
|---|---|---|---|
| step | 8.67, 7.37, 8.1 | -0.74, -0.89, -0.94 | -0.02, -0.06, -3.86 |
| far | 8.99, 9.28, 9.0 | -0.94, -0.31, -0.9 | 0.01, -0.13, -0.07 |
| weak | 2.24, 6.74, 22.2 | 0.2, 2.59, -0.06 | -3.83, 3.55, -3.95 |
| trace | 6.92, 8.41, 7.88 | 1.84, 0.3, 1.03 | -3.93, -3.89, -0.02 |
| steady | -0.22, -0.05, -0.0 | 0.02, -0.01, -0.0 | -0.04, 0.02, -0.01 |

## Aligned samples in Trace

Values are per run in decimal kB and ms. The first two columns
of measurements are medians in the 100 ms before the second
reduction. Queue peaks come from the subsequent 30 netem samples.
The RTT peak uses the first 300 ms of congestion callbacks.
The last column times the interactive open just before the drop.

| Arm | Flight | Cap | Queue peak | Peak at | Peak smoothed RTT | Fresh |
|---|---|---|---|---|---|---|
| base | 395.0 | 394.4 | 352.4 | 40.62 | 130.505 | 251.044 |
| lease | 395.0 | 394.1 | 341.2 | 40.49 | 128.547 | 229.895 |
| lease | 395.0 | 394.2 | 340.9 | 50.531 | 128.32 | 229.609 |
| base | 394.7 | 394.3 | 346.9 | 70.381 | 130.347 | 250.605 |
| base | 394.7 | 393.9 | 345.5 | 60.812 | 130.493 | 251.004 |
| lease | 394.7 | 393.7 | 346.9 | 50.44 | 128.03 | 229.757 |

## Recovery samples

For each trace, each recovery column gives boosted / total samples
and the ACK delivery rate in decimal Mbps. Pre counts boosted
observations in the last 100 ms before the 25 Mbps change. End is
the first sampled target at or below the nominal rate in the
300 ms after that change, relative to command start. This is
sampled timing, not an exact state transition timestamp.

| Arm | First recovery | Second recovery | Pre | End ms |
|---|---|---|---|---|
| base | 269/372 at 67.4 | 175/372 at 56.481 | 19/19 | 106.8 |
| lease | 300/374 at 69.004 | 187/373 at 59.072 | 20/20 | 51.32 |
| lease | 271/377 at 67.076 | 186/369 at 59.698 | 20/20 | 53.26 |
| base | 255/373 at 67.006 | 201/368 at 58.534 | 19/19 | 114.11 |
| base | 235/370 at 64.067 | 172/369 at 57.405 | 19/19 | 110.06 |
| lease | 223/375 at 65.612 | 188/371 at 59.174 | 19/19 | 52.95 |

## Decision

Retain Lease as an experimental candidate. In nine uninstrumented
changing-capacity pairs the interactive download P95 fell 2.24%
to 22.20%. The worst download loss was 0.94%. In Step the median
number of completed 256 KiB chunks between the first restoration
and the second reduction was 63 for each arm. The final restoration
to completion still took 2,979 ms versus 2,876 ms for Base.
Steady download throughput was unchanged to two decimal places.
The Far interactive P99 rose from 249.7 to 250.5 ms even as P95
fell. The data do not establish a uniform tail improvement.

Every pre-change sample in Trace showed an active premium. Median
prior flight was about 395 kB for both arms. Lease returned to at
most nominal target after a median 52.95 ms versus 110.06 ms in
Base. The median sampled queue peak moved only from 346.9 to
341.2 kB. Earlier revocation is consistent with faster draining
after the initial queue forms. The design cannot recall already
transmitted packets. Separate the revocation effect from the cap
in a follow-up with independent switches and varied drop timing.

## Upload regressions

Three uninstrumented pairs lost more than 3% upload throughput.
In each, the Base upload had no inter-chunk gap above 100 ms,
while Lease had one before 16 MiB. Take the upload stream from
peers[0].events[1].streams[0]. Position 65 is the 64th verified
chunk and the penultimate position is the last verified chunk.
Times below use differences of raw nanosecond timestamps rounded
to ms. The first interval includes setup.

| Pair | First 16 MiB Base / Lease | Remaining 48 MiB Base / Lease |
|---|---|---|
| Step 3 | 1603 / 1840 | 4242 / 4241 |
| Weak 1 | 1604 / 1842 | 4246 / 4242 |
| Weak 3 | 1598 / 1883 | 4242 / 4199 |
| Weak 2, reverse sign | 1842 / 1604 | 4243 / 4272 |

The reverse sign in Weak 2 is consistent with a sporadic early
gap. These measurements alone do not show what triggered the gap
or exclude an interaction with download duration. Keep this cost
visible in full-transfer results.

The 30 separate 40 s windows completed 6,600 routed requests
including 6,480 fresh echoes, 9,600 persistent echoes and 60 bulk
transfers. No application failures, disconnects or crossed exits
were observed. No 30-minute dual-user claim follows from this
series. Roll back by omitting the trial binary. No production,
client, permission, subscription, fixed exit or DNS changes.
