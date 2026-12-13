# A second spare after intermittent idle shutdown, 2026-12-13

The [two-exit measurements](forwarding-splitpeer-20261213.md)
showed that an idle shutdown costs two extra exit round trips
on the next fresh request. At a 40 ms exit RTT each preparation
takes about 80 ms. Waiting for a failed preparation before starting
another can take 160 ms between arrivals spaced 125 ms apart.

## Design and scope

Guard uses the existing checkout check to learn of a dead socket.
It does not poll idle sockets. For the next two seconds, a successful
checkout can refill two slots on an otherwise empty route if the
previous request arrived less than 500 ms ago and the original
recovery policy allows both fills. This keeps an extra spare across
regular requests until consumed or expired. No timer initiates a
dial. The admission window limits new extra fills. It does not
evict a spare that is still within its one-second lifetime.
Each user has an independent fixed route. The pool never holds
an authenticated socket. Both arms run the Bounded sender.

Project baseline 7504db7. The [inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa and Xray 26.10.21
at 1b1647c. The [procedure](benchmark_edge.md#second-spare-after-intermittent-idle-shutdown)
at 3bb25bb uses two stock clients with synthetic identities in
private network namespaces on that host. Profiles ran concurrently
and could compete for CPU. No production traffic or provider was
used. Go 1.27.5 linux/amd64 trial SHA-256
`5cd8847b8ae71140e007e8518cb4477239ebae8c9864548c607f46d40b10e7e7`.
The rebuild matched byte for byte. Both Go race suites and 151
local regression tests passed.

User 0 transfers 64 MiB each way with 72 fresh opens during
download. User 1 makes 72 fresh opens in each phase. Access RTT
is 40 ms and download capacity follows 100/35/100/25/100 Mbps
in two-second steps. Recovery and Guard alternate AB, BA, AB.
Clean has no shutdown. Cut shuts every tenth preparation per
slot immediately after method selection. Down shuts all of them.
An ordinary dial remains available throughout. Fault timing and
exposure depend on which slots fill. This does not model an
unreachable provider or an outage during an authenticated stream.

## Observations

Fresh first-byte P50/P95/P99 in ms pooled over three runs per arm.
User columns cover download. Upload samples start before the last
verified upload chunk. Rates and CPU seconds are medians. Memory
is the largest sampled combined RSS of the three processes.

| Workload | Arm | User 0 | User 1 | User 1 during upload | Down / up Mbps | CPU s | Peak MiB |
|---|---|---|---|---|---|---|---|
| cut | recovery | 162.1/250.7/255.1 | 161.7/244.0/250.5 | 176.7/250.4/262.5 | 48.75 / 87.68 | 5.11 | 116.5 |
| cut | guard | 162.1/183.4/251.1 | 161.7/182.9/250.7 | 174.7/241.5/242.5 | 49.12 / 87.65 | 5.24 | 115.94 |
| clean | recovery | 162.1/184.8/250.4 | 161.6/178.4/250.1 | 174.0/201.5/242.0 | 48.62 / 87.64 | 5.08 | 116.69 |
| clean | guard | 162.3/184.2/250.9 | 161.8/178.6/250.3 | 173.5/201.3/242.1 | 49.06 / 87.7 | 5.22 | 116.46 |
| down | recovery | 242.4/264.1/313.6 | 242.0/263.3/312.7 | 251.3/265.6/282.0 | 48.77 / 91.22 | 5.2 | 115.75 |
| down | guard | 242.5/263.8/313.2 | 242.2/263.2/312.8 | 252.8/267.0/281.9 | 48.54 / 87.67 | 5.13 | 116.3 |

Positive values indicate a reduction in P95. Each column lists the
three chronological paired changes in percent.

| Workload | User 0 download | User 1 download | User 1 during upload |
|---|---|---|---|
| cut | 15.61, 26.95, 26.06 | 26.05, 25.14, 13.45 | 3.5, 3.63, 3.25 |
| clean | -0.87, -0.29, 4.02 | -1.38, 3.07, -0.03 | 0.13, 0.01, 0.1 |
| down | 0.04, -0.31, -0.03 | 0.24, -0.29, -0.01 | -0.03, 2.37, -1.01 |

## Connection accounting

Each row covers 660 requests. Unused sockets include deliberate
shutdowns and ordinary expiry. The last column attributes them
to the two fixed listeners in user order.

| Scenario | Arm | Hits | Misses | Prepared | Forced closes | Unused | By user |
|---|---|---|---|---|---|---|---|
| cut | recovery | 582 | 78 | 654 | 63 | 72 | 24 / 48 |
| cut | guard | 634 | 26 | 714 | 68 | 80 | 26 / 54 |
| clean | recovery | 642 | 18 | 654 | 0 | 12 | 6 / 6 |
| clean | guard | 642 | 18 | 654 | 0 | 12 | 6 / 6 |
| down | recovery | 0 | 660 | 52 | 52 | 52 | 21 / 31 |
| down | guard | 0 | 660 | 50 | 50 | 50 | 20 / 30 |

## Decision

Keep Guard as an isolated candidate. Cut misses fell from 78 to
26 despite five more forced shutdowns. The cost was eight more
unused connections across 660 requests and 0.13 s higher median
CPU per run. The interactive user's pooled download P95 fell
25.0% while P99 moved from 250.5 to 250.7 ms. The three paired
upload P95 improvements during active transfer were below 4%.
Persistent echo P95 moved by less than 1 ms in either direction
under intermittent shutdown. No pair met the 30% latency goal
for either user's download. These gains cannot be compounded
with prior fresh connection results.

Clean showed no extra dials. In Down there were zero hits and
50 forced closes across three Guard runs against 52 for Recovery.
The ordinary path completed every request. Two Down pairs lost
3.89% and 3.88% of upload throughput. Clean upload changes ranged
from -3.95% to +4.47%. This comparison cannot attribute the
upload variation to a specific phase. No throughput win is established.

The 18 separate 40 s runs completed 3,960 routed requests including
3,888 fresh echoes, plus 5,760 persistent echoes, with no observed
application errors, wrong exits or disconnects. This is short-run
evidence. No sustained dual-user stability claim follows.

## Tail timing

All 36 download series have a slow request at zero-based index 47.
Subtract peers[i].fresh[47][0] from changes[2][1] in each raw row.
This open began 62.20 to 62.48 ms before the 100 to 25 Mbps change
and took 249.78 to 313.93 ms. In all six clean interactive downloads
it was the only fresh open reaching 240 ms. Removing the first two
opens from each Guard Cut download leaves the pooled P99 unchanged
for both users. During clean active upload, by contrast, only indices
0 and 1 reached 240 ms in each of the six runs. Excluding those two
lowers Guard clean upload P99 from 242.13 to 201.27 ms. These are
diagnostic slices. The primary metrics include every sample.
Timing alone cannot identify a reserve miss or prove causality.

Next vary the probe offset across the change and separate queueing
from checkout misses. Match shutdown exposure by request sequence
in a follow-up before choosing a default policy. Omit the temporary
trial core to roll back. No production changes were made.
