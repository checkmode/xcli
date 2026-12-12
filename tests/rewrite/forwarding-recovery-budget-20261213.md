# Recovery after correlated spare failures, 2026-12-13

Reference 7504db7. Round start fb234d4.
[Reproduce](benchmark_edge.md#separating-idle-expiry-from-failed-spares).
The [previous experiment](forwarding-joint-20261213.md) left two
problems. Early closure of all four slots caused a second slow group,
and long idle intervals wasted preparations. The previous handler
reported both as stale. Its demand policy only saw a miss.

## Candidate

Keep the one-second expiry, four slots, 100 ms grouping and fresh
per-request SOCKS authentication. Record whether an unexpired socket
failed the idle check before handoff. If there is no other usable
socket, permit a full refill on demand after the first such failure.
A second failure without an intervening hit suspends preparation for
two seconds. Foreground dials do not wait. When the pause ends, admit
a single spare on a new group with recent demand. A good checkout
restores the full budget. Another dead probe starts a new pause.
No request data is retried.

For ordinary misses the first group still permits up to four fills.
A gap of 1 to less than 1.1 seconds permits one exploratory spare.
A longer gap permits none until demand returns. This margin is
experimental and does not extend socket lifetime. The first prototype
reset to full capacity after the pause. After seeing its dial cost,
we reran every schedule with the single-probe change.

## Evidence boundary

Stock client, temporary server overlay on Xray 1b1647c, Linux amd64,
Go 1.27.5. Each arm runs in a private network namespace on dmit-la
with synthetic accounts, a fixed local SOCKS5 echo fixture, 40 ms RTT
on each leg, Hysteria2 at 60 Mbps force-brutal and no injected loss.
No public destination, provider or production service participated.
The same 120 ms ingress lead applies in every arm. Within each build
the old observed policy and new recovery policy alternate AB BA AB.
Each run uses fresh processes. Schedules overlap on the same host.
Times below are application socket open to verified first byte in ms.
Group P95 is the maximum of four observations. Dial count includes
discarded preparations after draining. This study covers short bursts,
not bulk throughput or a long soak of the new policy.

## Results

Across the two builds 72 runs completed with 2,448 verified requests,
no failed preparations and no observed throttling. The table is the
final build only. Entries show observed then recovery, summed across
three runs per arm. Slow means above 200 ms after the initial burst.

| Schedule | Requests per arm | TCP accepts | Repeat slow | Last group hits out of 12 |
|---|---:|---:|---:|---:|
| Four closures, exact second | 144 | 168 / 168 | 15 / 12 | 9 / 12 |
| Four closures, 20 ms slip | 144 | 168 / 168 | 21 / 12 | 3 / 12 |
| Repeated peer closes | 144 | 159 / 183 | 108 / 93 | 0 / 12 |
| Quiet 1.6 s | 60 | 75 / 72 | 48 / 48 | 0 / 0 |
| Regular 1 s | 60 | 72 / 72 | 0 / 0 | 12 / 12 |
| Quiet then 1.02 s | 60 | 75 / 84 | 48 / 45 | 0 / 3 |

In both isolated closure schedules, each slot was shut down after
its tenth preparation. Every run verified four closures, 36 hits
in groups 2–10 and four misses in group 11. Across both schedules
group 12 had 24/24 hits with recovery and 12/24 with observed. For
the 20 ms slip, group 12 P95 changed from 242.36/242.63/242.45 to
161.60/161.84/161.53. At exact seconds the control was already fast
in two runs. The policy does not remove the initial four misses.

In the sustained fault, the synthetic peer closed idle sockets after
250 ms for accepts between seconds 2 and 8. Each run sent 48 requests
in groups 1.02 seconds apart. The original observed policy stopped
preparing after five closures and did not recover before the test
ended. The first prototype incurred 16 closures and 68 dials per run.
The single-probe revision incurred nine closures and 61 dials per run,
including four unused spares at shutdown. Observed needed 53 dials.
The revised policy hit one spare in group 11 and all four in group 12.
The last group P95 fell from 242.10/241.83/242.05 to 161.80/162.20/161.51.
Across the entire last four groups the P95 stayed around 242 ms for
both policies. This test does not exercise live stream interruption.

## Decision

Retain the new policy as a test option. On the final build 612
requests per policy led to 717 versus 747 exit TCP accepts. The
reduction from 240 to 210 slow repeats costs 30 extra dials in this
particular mix. CPU totals for client plus core were 1.01 and 0.99 s
and maximum sampled summed RSS was 71.93 and 72.05 MiB. Both metrics
are coarse for these short trials. Heap and stream stability over
time remain untested here. Avoid assuming a benefit on a real
provider or changing production defaults. Roll back by omitting the
trial server or choosing observed in the comparison. No production
rollback is required.

Both builds matched on repeat compilation. Go race tests passed.
The archive includes the initial overlay fragment to explain the
superseded result. Linux amd64 SHA-256 identities follow.

- Initial `979bebdb7c07671862b0044aa8e4e2cba7bd962bb1faf587a70195f48dc60e1a`
- Final `536c08355ef2c68fc0641867460eece861dfd86f99f0fc2a9171b3cb1338a5e0`
