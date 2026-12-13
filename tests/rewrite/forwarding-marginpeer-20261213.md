# Bounding QUIC flight headroom by time, 2026-12-13

The [transition experiment](forwarding-timingpeer-20261213.md)
isolated about 90 ms of additional delay on a sudden capacity
reduction. Here the sender changes while application demand and
the queue schedule stay fixed within each pair.

## Architecture

The existing Bounded sender permits a congestion window equal to
1.25 times the current rate times minimum RTT. Trim caps the extra
time at 2 ms. At a decimal 60 Mbps and 40 ms minimum RTT the window drops
from 375,000 to 315,000 bytes in the Go unit test. Xray 1b1647c
interprets the fixture setting `60 mbps` as 7,864,320 bytes/s.
At exactly 40 ms that yields 393,216 and 330,301 bytes respectively.
The observed caps below use the measured minimum RTT. Both arms retain the same rate
estimator, accounting for recovery credit and pacing algorithm.
The flight limit can constrain delivery even while the pacing
target allows a premium. The algorithm sees no future changes.
The new setting is confined to the temporary lab overlay.

Project baseline 7504db7. The [inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa and Xray 26.10.21
at 1b1647c. The [procedure](benchmark_edge.md#flight-window-margin-under-a-sudden-rate-change)
at bd2b88 uses temporary private network namespaces on that host,
synthetic identities, two stock Hysteria2 clients and two separate
authenticated SOCKS listeners with warm Recovery preparation.
Profiles overlapped in wall time and shared host CPU. No production
or public traffic was measured. The Go 1.27.5 linux/amd64 lab core
rebuilt byte-identically with SHA-256
`d18d30bb410ecf94e4ef578b2b12fa1483df249035537ba7ab3043a1ea428beb`.
Both Go race suites and 153 regression tests passed.

## Application results

Access and exit each have 40 ms RTT. Step applies 100/35/100/25/100
Mbps at two-second intervals downstream. Far shifts the last two
changes 31 ms later. Weak adds 0.25% loss to Step. Steady stays at
100 Mbps. Trace repeats Step with additional instrumentation and
is analyzed separately. Each profile alternates AB, BA, AB with
A = Base and B = Trim.

The bulk client transfers 64 MiB in each direction. Both clients
make 72 fresh requests during download. The interactive user also
makes 72 during the upload phase. Both keep persistent echoes.
Latencies are pooled download first-byte P50/P95/P99 in ms. Rates
and combined CPU seconds are medians. Peak RSS is the highest
sampled total for the three processes.

| Workload | Arm | Bulk user | Interactive user | Down / up Mbps | CPU s | MiB |
|---|---|---|---|---|---|---|
| step | base | 162.2/181.7/251.2 | 161.6/179.7/251.2 | 48.68 / 87.67 | 5.09 | 116.28 |
| step | trim | 162.3/168.5/241.5 | 161.7/166.0/228.8 | 47.01 / 87.66 | 5.0 | 116.06 |
| far | base | 162.2/211.7/251.6 | 161.8/183.1/250.6 | 49.47 / 87.63 | 5.08 | 116.12 |
| far | trim | 162.2/185.2/241.5 | 161.6/171.3/229.6 | 46.96 / 87.67 | 4.94 | 117.49 |
| weak | base | 162.1/184.1/249.4 | 161.7/209.3/250.4 | 48.24 / 87.48 | 4.94 | 117.43 |
| weak | trim | 162.2/174.2/241.4 | 161.8/171.1/213.6 | 46.81 / 87.17 | 5.2 | 117.09 |
| trace | base | 162.1/181.2/251.2 | 161.6/178.0/250.7 | 49.02 / 87.67 | 5.24 | 116.2 |
| trace | trim | 162.4/168.0/241.3 | 161.7/166.0/229.5 | 47.02 / 87.65 | 5.43 | 115.83 |
| steady | base | 161.5/162.7/241.7 | 161.4/162.0/162.4 | 59.67 / 91.25 | 5.03 | 116.7 |
| steady | trim | 161.6/162.9/241.7 | 161.3/162.5/164.8 | 59.67 / 91.23 | 5.03 | 116.48 |

## Paired changes

Positive values mean lower latency or higher throughput. The
three numbers in each column follow chronological pair order.

| Workload | Interactive P95 reduction % | Download change % | Upload change % |
|---|---|---|---|
| step | 6.85, 8.04, 6.76 | -3.07, -3.08, -4.98 | -3.92, -0.01, 0.04 |
| far | 5.31, 6.06, 9.51 | -5.56, -6.11, -3.27 | 0.03, -0.01, 0.55 |
| weak | 5.12, 8.85, 18.93 | -2.71, -2.77, -4.79 | -0.36, -0.42, -0.31 |
| trace | 6.57, 7.89, 6.71 | -4.08, -3.44, -4.27 | 0.07, -0.39, 0.4 |
| steady | -0.2, -0.53, -0.39 | -0.01, 0.03, -0.03 | -0.04, 4.65, -0.01 |

## Aligned samples in Trace

Values are per run in decimal kB and ms. The first two columns
of measurements are medians in the 100 ms before the second
reduction. Queue peaks come from the subsequent 30 netem samples.
The RTT peak uses the first 300 ms of congestion callbacks.
The last column times the interactive open just before the drop.

| Arm | Flight | Cap | Queue peak | Peak at | Peak smoothed RTT | Fresh |
|---|---|---|---|---|---|---|
| base | 394.7 | 394.1 | 345.3 | 90.423 | 130.61 | 250.737 |
| trim | 331.5 | 331.0 | 279.7 | 80.55 | 109.222 | 229.644 |
| trim | 331.2 | 330.9 | 280.8 | 70.455 | 109.836 | 229.503 |
| base | 395.0 | 394.1 | 346.7 | 100.567 | 130.593 | 251.152 |
| base | 395.0 | 394.1 | 346.4 | 100.52 | 130.508 | 251.342 |
| trim | 331.2 | 330.7 | 281.7 | 90.546 | 109.366 | 229.599 |

The median sampled queue peak fell from about 346.4 to 280.8 kB.
The 65.6 kB difference corresponds to about 21 ms at 25 Mbps.
This agrees in scale with the change in smoothed RTT and fresh
latency. The backlog includes delayed packets and the maximum
may fall between samples. This is not a decomposition of every
millisecond. Prior flight at ACK entry can exceed the cap by a
datagram. The six instrumented runs do not enter the main pairs.

## Where throughput went

For each Step bulk download count completed 256 KiB chunks between
successive changes, using command completion times and the
timestamps in peers[0].events[0].streams[0][2:-1]. In chronological
order the per-phase medians were 50, 31, 64, 23, 88 for Base and
50, 32, 57, 23, 94 for Trim. After the first restoration Trim
delivered seven fewer chunks before the next reduction. After the
last restoration it needed 3,419 ms to finish versus 3,026 ms.
The last 32 chunk intervals took 1,085 ms versus 875 ms. In Steady
both arms took 1,087 ms for the last 32 intervals. The reduced
window appears to limit the recovery premium. Verify the premium
and achieved ACK rate through the recovery phase before assigning
the full difference to it.

## Decision

Keep the original Bounded policy as reference. Trim reduced
interactive download P95 by 5.12–18.93% across the nine
uninstrumented changing-capacity pairs but reduced download
goodput in every one by 2.71–6.11%. One Step pair lost 3.92%
upload. Steady download was within 0.03% in every pair and
interactive P95 increased slightly. Weak median CPU rose from
4.94 to 5.20 seconds. The tradeoff does not justify a default
change. A next comparison should allow extra flight only in
short, credit-backed recovery bursts and measure their duration,
actual delivery and tail cost across different transition offsets.

The 30 separate 40 s trials completed 6,600 routed opens including
6,480 fresh echoes, 9,600 persistent echoes and 60 bulk transfers
without observed application errors, crossed exits or disconnects.
These trials do not establish sustained stability. Roll back by
omitting the temporary binary. No production service, client,
permissions, fixed routes, subscription or DNS settings changed.
