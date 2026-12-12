# Hysteria2 fixed exit, instrumentation and demand, 2026-12-13

## Evidence boundary

Original project reference 7504db7. Round start 81edc6b. Metering and
demand fixtures a34cb97. A read-only check found dmit-la release
rust-user-connections-7faiuhqa, Xray 26.10.21 1b1647c built with
Go 1.27.3 and Linux 7.0.0-43-generic. The experiments used separate
private namespaces and synthetic SOCKS exits on the same machine.
No production client, upstream provider, service or system parameter
changed. There is no public network performance measurement here.

[Reproduce the experiments](benchmark_edge.md#hysteria2-metering-and-demand).
Same Xray revision, Linux amd64 builds from Go 1.27.5. The three new
builds matched on repeat compilation. The local Go race detector
passed the SOCKS package including exclusive handoff, expiry, admission
and 84,000 concurrent counter updates. The experiment uses the existing
client and a fixed synthetic exit. No authenticated sockets are shared.
The [earlier native design](forwarding-dial-20261213.md) documents the
one-second expiry, two setup RTTs saved, fallback and rollback.

All runs use a 40 ms access RTT, 40 ms exit RTT and Hysteria2 at 60 Mbps
force-brutal, with no injected loss. Short and long meter trials issue
four independent scheduled echoes per second on the ordinary port,
a persistent heartbeat every second and 1 MiB alternating downloads
and uploads every five seconds. The heartbeat is opened first. Times
are nearest ranks from local connection start to the first verified
response byte. Rates include setup and exclude idle gaps.

## Cost of measurement

Stock disables the reserve on the same binary. Append writes one byte
to a file per event. Mapped uses six counters in a 48-byte mapping.
Core write calls include network writes and are sampled from procfs.
CPU is measured in seconds. Peak memory is sampled summed client and
core RSS in MiB, which can count shared pages twice and miss peaks.
The Python workload is excluded. The three long trials overlapped
each other and some short runs. These are descriptive resource
comparisons with a single long run per mode.

| Seconds | Mode | P50 | P95 | P99 | Down Mbps | Up Mbps | Core writes | Core CPU | Total CPU | RSS |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 30 | stock | 241.648 | 242.279 | 242.421 | 16.315 | 17.185 | 1363 | 0.28 | 0.5 | 76.3 |
| 30 | append | 161.152 | 161.566 | 162.124 | 17.217 | 17.188 | 1647 | 0.26 | 0.48 | 75.86 |
| 30 | mapped | 161.296 | 161.76 | 242.098 | 18.221 | 18.192 | 1402 | 0.29 | 0.52 | 76.05 |
| 30 | mapped | 161.166 | 161.854 | 241.557 | 18.227 | 19.333 | 1462 | 0.27 | 0.49 | 76.23 |
| 30 | stock | 241.451 | 241.863 | 242.198 | 16.32 | 17.2 | 1393 | 0.28 | 0.49 | 76.08 |
| 30 | append | 161.114 | 161.628 | 241.934 | 16.324 | 20.584 | 1757 | 0.28 | 0.49 | 76.18 |
| 30 | append | 161.211 | 161.643 | 241.492 | 16.317 | 19.311 | 1654 | 0.3 | 0.53 | 75.8 |
| 30 | mapped | 161.163 | 161.631 | 241.608 | 16.322 | 19.302 | 1517 | 0.28 | 0.5 | 76.15 |
| 30 | stock | 241.339 | 241.923 | 242.036 | 16.326 | 17.19 | 1409 | 0.24 | 0.43 | 76.53 |
| 1800 | stock | 241.467 | 241.93 | 242.223 | 16.323 | 17.192 | 82071 | 14.64 | 26.47 | 84.41 |
| 1800 | append | 161.059 | 161.568 | 241.499 | 17.594 | 18.354 | 97339 | 14.81 | 26.94 | 83.87 |
| 1800 | mapped | 161.126 | 161.654 | 241.609 | 17.609 | 18.189 | 82542 | 14.86 | 27.32 | 84.05 |

Mapped P95 fell 33.23%, 33.08% and 33.19% against stock in the short
comparisons. Median core CPU was 0.28 seconds in all three short modes.
Each long run completed 7,200 short exchanges, 1,800 checks of one
uninterrupted stream and 180 MiB each way. No payload errors, CPU
throttles or disconnects were detected. All three runs took between
1,800.001 and 1,800.002 seconds.

Long-run mapped P95 fell 33.18% against stock. Download rose 7.9% and
upload 5.8%. Total CPU rose 3.2% and server CPU rose 1.5%. The previous
11% short-run CPU increase was not reproduced at that size. Comparing
mapped to append, write calls fell 15.2% while server CPU increased by
0.05 s. There is no demonstrated CPU gain from the instrumentation change.
Client write calls rose from 84,545 to 100,453 between stock and mapped.
All arms peaked at 14 client and 16 core descriptors, ending at 12 and
16. Five-minute median RSS sums rose from 81.54 to 83.91 MiB for mapped
and 81.34 to 83.34 for stock. The trials cannot rule out slower drift.

## Timing of slow requests

The following is a post-hoc split of the long runs by scheduled
start time. It does not attribute a specific socket to a specific echo.

| Mode | P95 heartbeat | >200 ms among 360 simultaneous starts | >200 ms among 6,840 other starts | Other P99 |
|---|---:|---:|---:|---:|
| stock | 80.699 | 360 | 6840 | 242.158 |
| append | 80.776 | 152 | 0 | 161.8 |
| mapped | 80.797 | 144 | 0 | 161.783 |

Both reserve arms recorded 7,200 hits and 361 ordinary dials across
7,561 operations. A single spare can be consumed by either transfer
when two start together. Test this separately using the earlier pinned
one- and four-slot variants with identical one-second expiry and append
instrumentation. Both builds were previously verified in the burst
study. The following AB, BA, AB series uses fresh 30-second processes,
so each has only six simultaneous starts.

| Slot cap | Hits / 127 | Unused expired | P95 | P99 | Simultaneous >200 ms | Down Mbps | Up Mbps | Core CPU |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 120 | 0 | 161.79 | 162.311 | 1 | 17.209 | 17.165 | 0.32 |
| 4 | 125 | 0 | 162.032 | 162.425 | 1 | 19.314 | 20.559 | 0.32 |
| 4 | 125 | 0 | 161.854 | 161.947 | 0 | 18.207 | 20.593 | 0.29 |
| 1 | 120 | 0 | 161.996 | 241.47 | 3 | 17.219 | 19.308 | 0.27 |
| 1 | 120 | 0 | 161.79 | 242.022 | 4 | 18.217 | 19.305 | 0.27 |
| 4 | 125 | 0 | 161.931 | 162.234 | 0 | 18.225 | 20.569 | 0.27 |

The higher cap reduced the count above 200 ms from 8/18 to 1/18 at
simultaneous starts. P99 fell in two pairs and rose 0.114 ms in the
first. All six runs had zero expired spares during the sample. The
one-slot candidate had one prepared socket left at the end and the
four-slot candidate had two. Capacity is an upper bound, not a target.
Only 18 simultaneous starts per arm limits inference. No 30-minute
result for the larger pool is claimed.

## Sparse demand

These are separate short-echo experiments without background streams.
Eager tries to replace every consumed socket. Strict requires another
request inside one second. Adaptive pauses after two consecutive
long gaps, resuming on a short gap or spare hit. Predict keeps two
saturating two-bit counters per exit. The previous gap class selects
which counter estimates the next arrival. All have one spare and a
one-second expiry. Dials include ordinary connects and prepared sockets.
The trial lets unused sockets expire after the final request.

| Schedule | Mode | Hits | Unused expired | Dials | Mean ms | P95 ms |
|---|---|---:|---:|---:|---:|---:|
| fixed | eager | 47 | 17 | 81 | 183.786 | 241.613 |
| fixed | adaptive | 46 | 10 | 74 | 185.352 | 241.942 |
| fixed | strict | 38 | 9 | 73 | 195.323 | 242.013 |
| fixed | strict | 38 | 9 | 73 | 195.367 | 241.916 |
| fixed | eager | 47 | 17 | 81 | 183.922 | 241.881 |
| fixed | adaptive | 46 | 10 | 74 | 185.299 | 241.877 |
| fixed | adaptive | 46 | 10 | 74 | 185.254 | 241.901 |
| fixed | strict | 38 | 9 | 73 | 195.316 | 242.096 |
| fixed | eager | 47 | 17 | 81 | 184.033 | 241.773 |
| 17 | eager | 62 | 36 | 134 | 191.676 | 241.991 |
| 17 | adaptive | 60 | 26 | 124 | 193.31 | 242.017 |
| 17 | predict | 52 | 14 | 112 | 199.916 | 241.999 |
| 43 | predict | 48 | 16 | 114 | 203.297 | 242.157 |
| 43 | eager | 58 | 40 | 138 | 195.045 | 241.952 |
| 43 | adaptive | 52 | 27 | 125 | 199.862 | 242.01 |
| 77 | adaptive | 53 | 28 | 126 | 199.141 | 242.011 |
| 77 | predict | 46 | 13 | 111 | 204.843 | 242.074 |
| 77 | eager | 58 | 40 | 138 | 195.031 | 242.101 |

Each fixed schedule comprises 64 requests in pairs, sparse demand,
recovery and steady traffic. Adaptive avoided seven wasted sockets
and lost one hit each run, adding about 1.4 ms on average. Strict
saved just one additional socket but lost another eight hits.

Each seeded schedule has 98 requests with shuffled phases and variable
spacing. Over three schedules, eager, adaptive and predict had 116,
81 and 43 wasted dials and 178, 165 and 146 hits respectively.
Average first byte was 193.92, 197.44 and 202.69 ms respectively.
No policy materially improved P95 here. Adaptive is a candidate for a
connection budget, with a latency cost. Keep all policies experimental.

## Decision and limit

The single-slot Hysteria2 experiment meets the isolated three-pair
P95 and 30-minute duration thresholds. The modest CPU increase and
unchanged long-run P99 remain visible costs. Keep the larger reserve
and admission heuristics in the lab pending a matched long comparison
of sparse and overlapping traffic. No policy is recommended as a
deployment default. Omit the trial server to return to the ordinary
fixture. No production rollback is needed.

The 241.93 to 161.654 ms change is a 1.50x first-byte speedup under
these conditions. The 40 ms access RTT already exceeds a 2.42 ms
100x target. The next optimization must address other costs. The
evidence does not show a 100x throughput gain or general Internet
improvement.

## SHA-256 identities

- meter `efa46073b981d7ffff9111ce338494c9b603e6a246dfda8802acbd57eca93e69`
- demand `1cf172db6ffd6f169504dd8870046e353f6bfcc6e51d8c1d081a425ae7142099`
- predict `f8ac36430f64be20ccdb4fe60a5e3305c4711b9f4618f4658e75fc3f719ddb47`
- 1 slot overlap `90189e70e67056fffea3b83593fc743b5f6f6f0cb0cfafdd96026c926db149e1`
- 4 slot overlap `ea8f679d12582b3b0e543e91f2bfe2ba6573fa95c65e5a53cddb9987731ca224`
