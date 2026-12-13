# Independent fixed SOCKS exits on shared Hysteria2 access, 2026-12-13

The [inventory](forwarding-results-20261212.md) recorded dmit-la
rust-user-connections-7faiuhqa and Xray 26.10.21 at 1b1647c.
The project baseline is 7504db7. These are synthetic measurements
in transient private network namespaces on that host. They do not
measure a residential provider, production service or public path.
SSH setup failures before trials produced no samples. Several
isolated profiles overlapped in wall time and shared host CPU.

[Procedure](benchmark_edge.md#independent-fixed-exits-with-shared-access)
at dc4c68d. Go 1.27.5 linux/amd64 trial SHA-256
`3ffa88f2f7ccb5626046780f043b6ac4f5c331f7ed440a1c49f739b40cf72e28`.
Rebuilding from the commit produced an identical file. The SOCKS
and Brutal race tests and 150 local regression tests passed.

## What changes

Both arms use [Bounded](forwarding-stage-20261213.md), two stock
client processes and separate synthetic users. Each user has one
fixed SOCKS listener. Stock here means ordinary outbound dialing.
Warm prepares TCP and method selection on demand per outbound.
The server consumes each prepared socket once. Credentials and
CONNECT are sent only on demand. The reserve expires after one
second and has at most four slots per outbound. Cut shuts down
every tenth preparation per slot before use. The order is AB, BA,
AB with A/B = stock/warm except for warm/cut in the fault test.

The 40 ms access RTT and 40 ms exit RTT allow a saving of roughly
80 ms for a hit. The path still needs an access round trip and
exit authentication, CONNECT and echo. The resulting 160 ms
idealized floor assumes sequential exchanges and no queueing.
A new open runs over an established Hysteria2 session. Initial
QUIC setup and DNS resolution are outside this measurement.

The shared 100 Mbps download cap changes to 35, 100, 25 and 100
Mbps at seconds 2, 4, 6 and 8 except in steady. Weak adds 0.25%
loss. Each 40 s run transfers 64 MiB per direction per bulk user.
User 0 always carries bulk data. User 1 carries bulk only in bulk.
Both make 72 fresh opens during download and keep one persistent
echo each. The interactive user makes another 72 fresh opens in
the upload phase. Upload latency below excludes opens starting
after the last verified upload chunk.

## Results

Latency is pooled P50/P95/P99 in ms. The first two columns of
times cover fresh opens during download. Rates and combined
process CPU seconds are medians across three runs. Peak is the
maximum sampled combined RSS. Bulk rates count both users.

| Workload | Arm | User 0 | User 1 | User 1 during upload | Down / up Mbps | CPU s | Peak MiB |
|---|---|---|---|---|---|---|---|
| step | stock | 242.8/264.3/311.9 | 242.2/263.6/310.7 | 251.5/268.5/281.9 | 48.62 / 87.75 | 5.32 | 115.72 |
| step | warm | 162.0/183.0/251.4 | 161.6/180.6/250.8 | 176.2/201.1/242.1 | 48.93 / 87.66 | 5.29 | 115.88 |
| weak | stock | 242.5/267.9/311.8 | 242.0/266.4/314.7 | 248.0/280.8/281.8 | 48.86 / 87.3 | 4.94 | 117.27 |
| weak | warm | 162.2/188.8/251.3 | 161.7/180.1/250.8 | 166.5/201.1/242.1 | 48.99 / 87.76 | 5.0 | 117.24 |
| steady | stock | 241.9/243.1/243.5 | 241.7/242.3/242.6 | 255.7/282.4/283.4 | 59.15 / 91.22 | 4.76 | 116.0 |
| steady | warm | 161.7/162.9/241.4 | 161.4/162.1/166.2 | 175.5/202.4/241.9 | 59.67 / 91.24 | 4.91 | 116.71 |
| cut | warm | 162.1/182.8/251.3 | 161.7/180.5/250.2 | 175.1/201.4/242.1 | 48.8 / 87.67 | 5.16 | 116.16 |
| cut | cut | 162.2/249.8/259.4 | 161.8/245.2/251.5 | 177.7/251.4/260.1 | 48.91 / 87.7 | 5.27 | 115.73 |
| bulk | stock | 244.3/297.6/336.5 | 244.7/296.8/338.4 | – | 68.47 / 90.09 | 9.6 | 120.58 |
| bulk | warm | 164.2/241.7/316.2 | 164.1/241.6/317.6 | – | 68.43 / 90.59 | 9.48 | 126.45 |

Positive values indicate a reduction in P95. Each column lists the
three chronological paired changes in percent.

| Workload | User 0 download | User 1 download | User 1 during upload |
|---|---|---|---|
| step | 31.19, 30.18, 31.39 | 31.57, 30.4, 32.04 | 24.83, 24.41, 25.66 |
| weak | 31.76, 19.67, 29.51 | 31.22, 31.29, 34.03 | 23.5, 23.03, 28.59 |
| steady | 33.07, 32.57, 33.04 | 33.13, 32.89, 32.85 | 24.99, 28.52, 25.82 |
| cut | -34.51, -37.45, -34.28 | -37.66, -35.98, -35.22 | -24.62, -25.34, -23.25 |
| bulk | 20.72, 18.78, 16.47 | 20.2, 20.29, 15.47 | – |

## Decision and limits

All five series completed. The 30 independent 40 s windows verified
6,048 fresh echoes, 9,600 persistent echoes and 72 bulk transfers.
All 6,180 requested opens reached the expected authenticated fixed
exit. No application errors or disconnects were observed. This
series does not provide continuous 30 minute coverage for two users.

Keep demand-driven preparation as an experimental option. Both
users cleared 30% in every step and steady download comparison.
Weak met that bar for the interactive user only. Active upload
and simultaneous bulk downloads missed it. During step the
interactive persistent echo P95 increased from 92.83 to 97.20 ms
during download and 100.06 to 104.06 ms during upload. One step
pair lost 3.93% upload and one bulk pair lost 3.78% download.
Bulk peak RSS increased 5.87 MiB. The data do not establish a
throughput win. Even the steady interactive P95 ratio of 1.49x
approaches the 1.51x ceiling implied by the 160 ms model.

Step and steady each consumed 642 prepared sockets across 660
opens with 12 unused sockets. Weak consumed 641 with 13 unused.
Bulk consumed 432 across 450 with 12 unused. The cut comparison
reduced hits from 642 to 582 and increased unused sockets from
12 to 72 across 660 opens per arm. Of 654 preparations 63 were
deliberately shut down. Each fault run saw 83 and 161 accepts
for 75 and 145 requested opens respectively. Normal controls
saw 77 and 147. No preparation dial failed. This exercise covers
shutdown after method selection, leaving slow or unreachable
providers untested.

The next candidate should detect an idle close before checkout
and replace it only with recent demand and a bounded retry budget.
Measure extra dials and fault P95 against cut, including a prolonged
outage to rule out self-sustaining retries. Keep the double-bulk
queueing problem separate. Roll back by omitting the temporary
binary. No production settings, clients, permissions, subscriptions
or DNS changed.
