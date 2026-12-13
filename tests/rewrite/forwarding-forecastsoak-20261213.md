# Forecast across changing idle intervals, 2026-12-13

## Decision

The [regular burst comparison](forwarding-forecast-20261213.md)
showed consistent gains after learning. Under changing intervals
Forecast prepared only 5 of 15 upload heads in either profile.
Regular timing recovered to 15 of 15. This limits the value of
using only the latest interval to place the next dial.

Across 45 windows per arm, prefix P95 fell 5.555 ms clean and
6.398 ms weak. All-position P95 rose 1.228 ms clean and fell
1.146 ms weak. Upload head P95 remained above 253 ms. Accepted
socket costs rose by 6 clean and 15 weak, both under 0.2%.
The earlier weak pause count increase did not recur. The worst
weak pause did increase from 286.701 to 344.416 ms. Keep the
policy experimental. See the separate [centered lease study](forwarding-center-20261213.md).

## Scope and validity

Reference main 7504db7. The [historical inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa at
Xray 26.10.21, 1b1647c. All requests used synthetic identities
in transient private loopback networks on that host. No real
exit provider, production service traffic or public-path test.

Use the [sustained Forecast procedure](benchmark_edge.md#forecast-under-shifting-idle-intervals)
from e64538b. Both arms used the same unmodified Hysteria2
clients, distinct authenticated synthetic exits, Lease sender,
40 ms access RTT, 40 ms exit RTT, 100 Mbps upload and stepped
100/35/100/25/100 Mbps download. Weak adds 0.25% independent
access loss per direction. Each measured window lasts 40 s.
An additional 100/300/480 ms quiet interval cycles five times
during the middle block. The other two blocks use ordinary
spacing. Active schedules are identical. Single continuous
sessions share transport history across blocks.

One initial weak Cadence SSH handshake timed out before any
experiment output and was retried. The first clean pair ran
to completion but the Forecast switch scheduled at 6 s in
window 31 finished at 6.014013570 s. This violated the 10 ms
limit. Both raw files are included with an excluded prefix.
The verification script checks that the timing gate rejects
them. The clean numbers below use an entirely new pair at the
same revision with the identical binary. No splicing or change
to the gate. The clean repeat and weak trials ran at different
times. Other isolated jobs shared host scheduling. Compare
policies within each link.

The four accepted runs completed 38,880 fresh requests, 57,600
timed persistent replies and 360 verified 64 MiB transfers.
No failed preparations, stream replacement or lost connections.
All final socket balances settled to zero. Each run had 24 open
descriptors after draining, including both persistent sessions.

## Entire sessions

Upload heads are 45 first peer opens. Prefix covers the first 40
peer opens per upload, including the head. All covers all 72.
Triples give P50/P95/P99 first-byte times in ms. Goodput uses
total verified bytes over summed transfer durations in decimal Mbps.

| Link | Arm | Upload heads | Prefix | All | Down | Up |
|---|---|---|---|---|---|---|
| clean | cadence | 253.8/254.2/255.3 | 171.5/192.8/253.8 | 167.3/186.6/253.4 | 48.66 | 91.08 |
| clean | forecast | 173.0/253.5/254.1 | 173.0/187.2/199.4 | 168.2/187.8/198.7 | 48.63 | 91.06 |
| weak | cadence | 253.2/254.4/256.3 | 166.0/183.4/253.5 | 164.1/176.5/253.0 | 48.66 | 90.95 |
| weak | forecast | 172.8/254.1/255.8 | 166.0/177.0/251.4 | 164.2/175.4/208.0 | 48.66 | 91.11 |

## Timing changes

Each block has 15 windows. Prepared counts first opens whose
method reached the exit before dispatch. Heads give the upload
head distribution. Prefix and All show P95 in ms. Pauses count
uploads with a gap over 100 ms between consecutive chunks through
16 MiB. Stale counts unused preparations resolved in the block.

| Link | Arm | Block | Prepared down | Prepared up | Heads | Prefix | All | Pauses | Stale |
|---|---|---|---|---|---|---|---|---|---|
| clean | cadence | regular | 1 | 0 | 253.5/254.2/254.2 | 183.33 | 180.75 | 10 | 46 |
| clean | cadence | shift | 0 | 0 | 254.0/254.3/254.3 | 195.9 | 188.0 | 7 | 45 |
| clean | cadence | return | 0 | 0 | 253.8/255.3/255.3 | 193.17 | 190.83 | 12 | 45 |
| clean | forecast | regular | 14 | 14 | 173.0/241.6/241.6 | 184.13 | 185.44 | 12 | 46 |
| clean | forecast | shift | 1 | 5 | 253.1/254.1/254.1 | 193.08 | 193.8 | 8 | 50 |
| clean | forecast | return | 14 | 15 | 172.5/173.5/173.5 | 184.26 | 186.41 | 9 | 46 |
| weak | cadence | regular | 1 | 0 | 253.1/254.1/254.1 | 177.49 | 174.88 | 11 | 47 |
| weak | cadence | shift | 0 | 0 | 253.4/254.5/254.5 | 174.92 | 174.27 | 8 | 48 |
| weak | cadence | return | 0 | 0 | 253.2/256.3/256.3 | 192.3 | 186.35 | 9 | 49 |
| weak | forecast | regular | 14 | 14 | 172.8/241.9/241.9 | 173.88 | 173.34 | 9 | 52 |
| weak | forecast | shift | 1 | 5 | 253.0/255.8/255.8 | 175.78 | 174.11 | 10 | 55 |
| weak | forecast | return | 14 | 15 | 172.7/173.4/173.4 | 192.25 | 181.47 | 8 | 52 |

## Matched prefix

Forecast minus Cadence across matched request positions.
Common P95 uses only positions starting before both last
payload chunks. Deltas are in ms. Extra dials count accepted
sockets across both synthetic exits.

| Link | Prefix mean | Prefix P95 | Common P95 | All P95 | Extra dials |
|---|---|---|---|---|---|
| clean | -0.08 | -5.555 | -3.943 | 1.228 | 6 |
| weak | -1.282 | -6.398 | -5.77 | -1.146 | 15 |

## Continuity and cost

CPU seconds, peak sampled RSS in MiB and file descriptors
sum both clients and the core. The last two columns show
descriptors at the final workload sample and after settling.
Worst is the largest early upload gap in ms. Slow counts
fresh requests over 500 ms across both directions.

| Link | Arm | Seconds | Dials | Pauses | Worst | Slow | CPU | Peak | FDs | Settled |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | cadence | 1815.354 | 9948 | 29 | 262.647 | 0 | 223.46 | 125.39 | 24 | 24 |
| clean | forecast | 1815.331 | 9954 | 29 | 287.185 | 0 | 220.71 | 124.95 | 25 | 24 |
| weak | cadence | 1815.363 | 9956 | 28 | 286.701 | 0 | 217.93 | 126.02 | 24 | 24 |
| weak | forecast | 1815.357 | 9971 | 27 | 344.416 | 0 | 216.02 | 125.18 | 25 | 24 |

## Verification and rollback

Go 1.27.5 linux/amd64, Xray 1b1647c. Build with --pacing --meter
--cohort --split-exit. The e64538b rebuild matched this SHA-256.

    aeb7f52f0f0c9336d77d36e964744566f5d399bc8cb0f6e8e65c3b5330c0434f

Run shasum -a 256 -c SHA256SUMS and sh verify.sh in the extracted
bundle. The 158 Python tests and SOCKS and sender race tests passed.
Select Cadence in the fixture to remove timer predictions. No
production rollback is necessary.
