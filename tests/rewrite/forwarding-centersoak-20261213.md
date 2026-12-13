# Center under sustained weak access, 2026-12-13

## Decision

Center kept the lease useful through timing changes. During the
shifted block, method selection preceded dispatch on 15/15
upload heads versus 5/15 with Forecast. Across 45 upload heads
P95 fell from 253.5 to 173.6 ms, about 31.5%. The first cold
open remains visible at P99. Median head latency barely changed
because most heads were already prepared by both policies.

For all 3,240 upload-phase opens the tradeoff is mixed. P99 fell
from 217.0 to 187.1 ms and P95 rose 2.232 ms. Removing the 45
heads leaves later P95 and P99 higher on Center. Persistent
peer echo P95 also rose about 3 ms. This warrants measuring
shared queue delay alongside setup before attributing differences
in later requests to prediction. No evidence here supports a
general 30% P95 gain or 100x speedup.

Center used nine fewer accepted sockets and slightly less CPU.
Uploads with early pauses fell from 26 to 18 but the largest
pause rose by 17.7 ms. One pair cannot establish a reliable
change in pause risk. Keep the overlay isolated. The three
[rotated short comparisons](forwarding-center-20261213.md)
measure different spacing orders and should remain separate.

## Scope

Reference main 7504db7. The [read-only inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa and Xray
26.10.21 at 1b1647c. No production traffic or public path was
tested. Two isolated low-priority units used private loopback
networks on that host, overlapping the clean repeat of the
[Forecast experiment](forwarding-forecastsoak-20261213.md).
This comparison starts fresh processes on the Center build for
both arms. It does not reuse the preceding Forecast measurements.

Both arms used unmodified clients, one shared Hysteria2 access
link with 40 ms RTT and 0.25% loss per direction, two distinct
authenticated synthetic 40 ms RTT exits, Lease sender, 100 Mbps
upload and stepped 100/35/100/25/100 Mbps download. Each phase
dispatches its first fresh request at 30 ms. The 15 regular,
15 shifted and 15 recovery windows share the same processes
and persistent connections. Extra time before shifted windows
cycles through 100, 300 and 480 ms. 19,440 fresh requests,
28,800 timed persistent replies and 180 verified 64 MiB transfers
completed. No disconnects, failed preparations or replacement
streams were observed. The final spare expired in both runs.

## Entire sessions

Upload heads are 45 first peer opens. Prefix covers the first 40
peer opens per upload, including the head. All covers all 72.
Triples give P50/P95/P99 first-byte times in ms. Goodput uses
total verified bytes over summed transfer durations in decimal Mbps.

| Link | Arm | Upload heads | Prefix | All | Down | Up |
|---|---|---|---|---|---|---|
| weak | forecast | 172.9/253.5/254.8 | 165.3/174.5/248.1 | 163.5/173.5/217.0 | 48.80 | 91.17 |
| weak | center | 172.7/173.6/241.4 | 166.8/176.9/200.7 | 164.2/175.8/187.1 | 48.71 | 91.78 |

## Timing changes

Each block has 15 windows. Prepared counts first opens whose
method reached the exit before dispatch. Heads give the upload
head distribution. Prefix and All show P95 in ms. Pauses count
uploads with a gap over 100 ms between consecutive chunks through
16 MiB. Stale counts unused preparations resolved in the block.

| Link | Arm | Block | Prepared down | Prepared up | Heads | Prefix | All | Pauses | Stale |
|---|---|---|---|---|---|---|---|---|---|
| weak | forecast | regular | 14 | 14 | 172.9/241.5/241.5 | 172.95 | 172.54 | 7 | 50 |
| weak | forecast | shift | 1 | 5 | 253.1/254.8/254.8 | 174.44 | 173.53 | 9 | 58 |
| weak | forecast | return | 14 | 15 | 172.8/173.4/173.4 | 175.96 | 174.67 | 10 | 52 |
| weak | center | regular | 14 | 14 | 172.8/241.4/241.4 | 178.66 | 176.55 | 9 | 53 |
| weak | center | shift | 15 | 15 | 172.6/184.1/184.1 | 177.47 | 177.44 | 3 | 47 |
| weak | center | return | 15 | 15 | 172.6/173.5/173.5 | 174.34 | 173.57 | 6 | 51 |

## Matched prefix

Center minus Forecast across matched request positions.
Common P95 uses only positions starting before both last
payload chunks. Deltas are in ms. Extra dials count accepted
sockets across both synthetic exits.

| Link | Prefix mean | Prefix P95 | Common P95 | All P95 | Extra dials |
|---|---|---|---|---|---|
| weak | 1.196 | 2.378 | 2.777 | 2.232 | -9 |

## Continuity and cost

CPU seconds, peak sampled RSS in MiB and file descriptors
sum both clients and the core. The last two columns show
descriptors at the final workload sample and after settling.
Worst is the largest early upload gap in ms. Slow counts
fresh requests over 500 ms across both directions.

| Link | Arm | Seconds | Dials | Pauses | Worst | Slow | CPU | Peak | FDs | Settled |
|---|---|---|---|---|---|---|---|---|---|---|
| weak | forecast | 1815.356 | 9972 | 26 | 290.511 | 0 | 220.62 | 124.47 | 25 | 24 |
| weak | center | 1815.405 | 9963 | 18 | 308.25 | 0 | 219.55 | 124.64 | 25 | 24 |

## Separating later requests

Triples are P50/P95/P99 in ms. Exclude the first position of
each upload, comparing the same 3,195 remaining positions per arm.
The persistent echo uses the peer's upload phase.

| Arm | Later opens | Echo | Later >210 ms | Later >240 ms |
|---|---|---|---|---|
| forecast | 163.4/173.3/181.7 | 80.6/89.1/97.5 | 25 | 19 |
| center | 164.1/175.8/187.1 | 80.5/92.1/98.5 | 24 | 17 |

## Verification and rollback

Use the [sustained weak procedure](benchmark_edge.md#center-under-sustained-weak-access)
at f297c65 with Xray 1b1647c and Go 1.27.5 linux/amd64. Build with
--pacing --meter --cohort --split-exit. The rebuilt binary matched
the measured SHA-256 and the short Center trial.

    735fa44b6741364b0e4aedb815052a3357f1a0f7fd76ef3b42f51c77c0d9722a

Run shasum -a 256 -c SHA256SUMS and sh verify.sh in the extracted
bundle. All 158 Python tests and the Go race checks for SOCKS and
the sender passed. Select Forecast for the prior policy or discard
the disposable build. No production configuration was changed.
