# Recurring SOCKS preparation with two Hysteria2 users, 2026-12-13

## Scope

Baseline main 7504db7. The [previous inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa and Xray
26.10.21 at 1b1647c. These experiments used synthetic identities
and private loopback-only network namespaces on that host, with
CPUWeight 5. Several series overlapped and shared host scheduling.
No public path or production service was exercised. The original
clients, permissions, fixed routes, subscriptions and DNS remain
unchanged.

The [30 minute study](forwarding-dualsoak-20261213.md) measured
one continuous session per policy at a fixed arrival offset. This
study changes first-request timing and access loss, then evaluates
a new preparation policy at the early offset. Both comparisons
use the Lease sender, a 40 ms RTT access link and two independent
40 ms RTT synthetic authenticated SOCKS exits. The downstream cap
steps through 100/35/100/25/100 Mbps every two seconds. The
second reduction and restoration alternate between the original
schedule and 31 ms later. Weak adds 0.25% loss per access direction.
Paired trials share a configuration with independent loss draws.

Each session uses fresh processes for four consecutive 40 s
windows. Each window transfers 64 MiB in each direction and
sends 160 timed echoes per persistent socket. The transferring
user and interactive peer each open 72 fresh streams during the
download phase. The peer opens 72 more during the upload phase.
Only the first position moves. The second stays at 187.5 ms.
Start is the scheduled first offset in ms. All first sends must
fall within 5 ms of schedule.

Triples show pooled P50/P95/P99 in ms from local open to first
byte. The upload subset uses peer requests started before the
last upload payload chunk. Down and up are decimal Mbps over
summed whole transfer durations. CPU seconds and peak sampled
RSS in MiB count the two clients and core once. Rows appear in
execution order within each profile. Pair rows follow chronological
pair order. Neither windows nor individual requests count as
independent process repetitions.

## Join versus Cadence

[Procedure](benchmark_edge.md#recurring-first-request-pairs)
at e1a41e8. Linux amd64 Go 1.27.5 trial SHA-256
`ac218ca1664840798c204d4337aca908c211dc94518b90a98b4eca777e776c78`.
One AB, BA or AB pair per offset and profile respectively. Join
waits briefly for an almost-ready preparation. Cadence also
learns an idle interval followed by a usable request. The next
matching arrival can trigger one fill.

| Access | Start | Policy | Bulk opens | Peer opens | Peer during upload | Down | Up | CPU s | Peak MiB |
|---|---|---|---|---|---|---|---|---|---|
| clean | 30 | join | 162.5/197.9/242.0 | 161.7/181.4/242.2 | 176.8/200.8/253.2 | 48.99 | 91.12 | 20.18 | 122.79 |
| clean | 30 | cadence | 162.2/198.9/242.5 | 161.7/174.7/242.3 | 172.1/185.6/253.2 | 48.84 | 89.28 | 19.8 | 122.32 |
| clean | 62.5 | cadence | 162.3/179.5/242.1 | 161.6/173.3/242.1 | 171.9/186.5/250.6 | 48.88 | 89.23 | 19.56 | 122.86 |
| clean | 62.5 | join | 162.2/182.5/241.9 | 161.7/182.1/241.9 | 176.3/201.0/250.3 | 48.41 | 90.08 | 19.44 | 122.53 |
| clean | 95 | join | 162.2/182.5/241.8 | 161.7/198.9/242.0 | 180.9/243.8/247.2 | 48.89 | 92.04 | 19.88 | 123.59 |
| clean | 95 | cadence | 162.2/173.8/241.5 | 161.7/173.0/241.9 | 175.1/192.7/246.8 | 48.99 | 90.09 | 20.15 | 122.95 |
| weak | 30 | join | 162.4/198.7/242.1 | 161.7/180.7/242.4 | 165.0/200.5/253.9 | 48.88 | 92.04 | 20.32 | 123.12 |
| weak | 30 | cadence | 162.3/198.4/250.4 | 161.6/172.7/242.0 | 165.6/180.8/253.4 | 48.95 | 91.85 | 20.25 | 121.64 |
| weak | 62.5 | cadence | 162.2/180.2/241.4 | 161.7/173.3/241.5 | 165.4/176.3/250.7 | 48.65 | 89.24 | 19.45 | 122.32 |
| weak | 62.5 | join | 162.3/196.0/242.6 | 161.7/195.3/249.7 | 167.5/200.5/250.3 | 48.77 | 89.89 | 19.68 | 122.28 |
| weak | 95 | join | 162.4/195.4/242.6 | 161.8/241.2/242.5 | 165.5/244.6/247.9 | 48.85 | 89.19 | 19.84 | 123.66 |
| weak | 95 | cadence | 162.0/174.4/241.8 | 161.7/173.5/241.9 | 166.1/183.7/249.0 | 48.55 | 90.83 | 19.53 | 121.73 |

## Same-position observations

The first two positions show median first-byte ms over windows
1–3 after the initial socket setup in window zero. Last shows
the final window's first two interactive opens. Hits, misses,
unused preparations, gaps and queue drops include window zero.
Gaps count windows with an interval over 100 ms between successive
completions among the first 64 upload chunks.

| Access | Start | Policy | Bulk 1 / 2 | Peer 1 / 2 | Last 1 / 2 | Hits | Misses | Unused | Gaps | Drops |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 30 | join | 241.5/242.0 | 241.6/241.8 | 241.6/242.2 | 844 | 30 | 13 | 2 | 0 |
| clean | 30 | cadence | 241.7/241.8 | 242.1/161.5 | 242.0/161.9 | 850 | 24 | 13 | 4 | 0 |
| clean | 62.5 | cadence | 180.1/160.9 | 241.9/161.2 | 241.8/161.4 | 855 | 19 | 12 | 4 | 0 |
| clean | 62.5 | join | 241.3/241.9 | 241.5/241.7 | 241.9/241.5 | 845 | 29 | 12 | 3 | 0 |
| clean | 95 | join | 241.4/241.6 | 241.7/241.9 | 241.7/241.5 | 838 | 36 | 12 | 1 | 0 |
| clean | 95 | cadence | 161.7/161.2 | 241.8/161.1 | 241.9/161.1 | 854 | 20 | 12 | 3 | 0 |
| weak | 30 | join | 241.8/241.9 | 241.7/242.2 | 241.7/242.2 | 844 | 30 | 13 | 1 | 830 |
| weak | 30 | cadence | 241.7/242.3 | 241.9/161.5 | 241.6/161.5 | 849 | 25 | 14 | 1 | 891 |
| weak | 62.5 | cadence | 180.2/161.2 | 241.4/161.0 | 241.4/161.0 | 855 | 19 | 12 | 4 | 859 |
| weak | 62.5 | join | 241.7/241.8 | 242.5/241.4 | 242.5/241.3 | 844 | 30 | 12 | 3 | 804 |
| weak | 95 | join | 241.5/241.7 | 241.9/241.9 | 242.2/241.9 | 836 | 38 | 14 | 4 | 877 |
| weak | 95 | cadence | 160.9/161.2 | 241.7/161.1 | 241.9/160.9 | 853 | 21 | 13 | 2 | 819 |

## Pairwise effect

Positive percentages mean lower P95 with Cadence. Repeated
excludes window zero. Last columns are changes in aggregate
goodput and in total exit accepts at equal routed request count.

| Access | Start | Bulk % | Peer % | Peer repeated % | Upload peer % | Down % | Up % | Extra accepts |
|---|---|---|---|---|---|---|---|---|
| clean | 30.0 | -0.50 | +3.71 | +9.30 | +7.60 | -0.30 | -2.02 | 0 |
| clean | 62.5 | +1.67 | +4.84 | +9.05 | +7.23 | +0.97 | -0.94 | 0 |
| clean | 95.0 | +4.79 | +13.04 | +25.03 | +20.96 | +0.20 | -2.12 | 0 |
| weak | 30.0 | +0.16 | +4.44 | +9.33 | +9.81 | +0.14 | -0.20 | 1 |
| weak | 62.5 | +8.09 | +11.27 | +9.47 | +12.07 | -0.26 | -0.72 | 0 |
| weak | 95.0 | +10.77 | +28.05 | +25.14 | +24.92 | -0.62 | +1.84 | -1 |

## Persistent sockets and long tails

Echo P95 and maximum pool timed heartbeats across both users
and directions. Slow counts cover fresh opens above 500 ms in
all three scheduled streams. FD counts sum three processes at
the final sample. Upload P95 uses the four whole transfer times.

| Access | Start | Policy | Echo P95 / max ms | Slow | FDs | Upload P95 ms |
|---|---|---|---|---|---|---|
| clean | 30 | join | 100.6 / 161.8 | 0 | 24 | 6118.0 |
| clean | 30 | cadence | 96.6 / 162.9 | 0 | 24 | 6124.8 |
| clean | 62.5 | cadence | 96.2 / 163.0 | 0 | 24 | 6123.1 |
| clean | 62.5 | join | 101.3 / 163.1 | 0 | 24 | 6149.8 |
| clean | 95 | join | 105.0 / 163.9 | 0 | 24 | 6123.1 |
| clean | 95 | cadence | 100.2 / 162.1 | 0 | 24 | 6126.4 |
| weak | 30 | join | 88.3 / 161.6 | 0 | 24 | 5976.2 |
| weak | 30 | cadence | 89.5 / 189.1 | 0 | 24 | 6012.5 |
| weak | 62.5 | cadence | 88.6 / 161.8 | 0 | 24 | 6127.2 |
| weak | 62.5 | join | 91.3 / 179.8 | 0 | 24 | 6148.2 |
| weak | 95 | join | 87.9 / 180.7 | 0 | 24 | 6127.8 |
| weak | 95 | cadence | 89.5 / 163.8 | 0 | 24 | 6008.1 |

## Tail sensitivity

Each cell uses all 288 fresh download-phase opens from one user.
Counts strictly above 210 ms are diagnostic, using the cutoff in
the preceding long run. With nearest-rank P95, the 15th largest
value sets P95. Neighboring ranks show how much the result would
shift by one rank, with no observations removed.

| Access | Start | Policy | Bulk slow | Peer slow | Peer 16th / 15th / 14th largest ms |
|---|---|---|---|---|---|
| clean | 30 | join | 11 | 10 | 181.37 / 181.39 / 196.94 |
| clean | 30 | cadence | 11 | 7 | 172.63 / 174.66 / 175.79 |
| clean | 62.5 | cadence | 6 | 7 | 172.98 / 173.27 / 180.30 |
| clean | 62.5 | join | 10 | 10 | 180.55 / 182.07 / 197.17 |
| clean | 95 | join | 10 | 13 | 198.63 / 198.89 / 199.14 |
| clean | 95 | cadence | 6 | 7 | 172.81 / 172.95 / 180.35 |
| weak | 30 | join | 11 | 10 | 180.56 / 180.74 / 196.97 |
| weak | 30 | cadence | 12 | 7 | 171.30 / 172.72 / 173.06 |
| weak | 62.5 | cadence | 7 | 7 | 172.75 / 173.34 / 179.69 |
| weak | 62.5 | join | 11 | 11 | 180.84 / 195.35 / 198.06 |
| weak | 95 | join | 10 | 17 | 230.54 / 241.21 / 241.33 |
| weak | 95 | cadence | 6 | 7 | 173.40 / 173.54 / 180.53 |

Cadence lowered peer P95 in all six pairs. The strongest result
was 28.05% at 95 ms with loss. That control had 17 observations
over 210 ms versus seven with Cadence. Its 16th largest value
was 230.54 ms versus 241.21 ms at rank 15. Only two more
observations than the P95 rank exceeded the threshold. These
small counts and one observation per condition limit inference.
Upload goodput fell in five pairs by 0.20–2.12%. Unused dials
changed by at most one per pair. No pair met 30% peer P95 reduction.

The bulk transfer starts at zero and can prime its own exit.
After idle, the first fresh bulk-user open with Cadence took about
242, 180 and 161 ms as the offset increased. At 30 ms, even the
second fresh bulk-user request remained around 242 ms. The
interactive user had no preceding bulk transfer and its second
request benefited at all three offsets.

## Cadence versus Follow

[Procedure](benchmark_edge.md#early-follow-up-comparison)
at 733f7ab. A clean rebuild from the local main checkout matched
Linux amd64 SHA-256
`ed4999a7a9a1249ab2900d035f5f0ee9a0067a16aaaa78d7a763871c359130bc`.
Both Go race suites and 156 Python tests passed. Both arms use
this build. Each profile runs three independent pairs at 30 ms
in AB BA AB order.

An arrival 30 ms after the burst head typically precedes the
wait range for an 80 ms setup. Cadence discards the pending gap
then. Follow retains it for exactly one additional observation.
That observation must arrive within the original one-second
horizon and late enough to use a preparation. No additional
wait or timer dial is introduced. The hint can still be consumed
only once. Closed spares and recovery cooldown clear the history.

| Access | Start | Policy | Bulk opens | Peer opens | Peer during upload | Down | Up | CPU s | Peak MiB |
|---|---|---|---|---|---|---|---|---|---|
| clean | 30 | cadence | 162.4/199.3/243.0 | 161.7/173.4/241.7 | 173.5/188.1/253.3 | 48.96 | 89.20 | 19.74 | 122.77 |
| clean | 30 | follow | 162.4/181.6/242.5 | 161.8/175.4/242.0 | 176.7/196.4/253.5 | 49.04 | 91.09 | 20.03 | 124.73 |
| clean | 30 | follow | 162.3/180.5/241.9 | 161.7/174.8/242.0 | 178.0/196.6/253.2 | 48.76 | 89.30 | 19.72 | 123.6 |
| clean | 30 | cadence | 162.4/198.6/242.1 | 161.7/175.3/242.1 | 171.4/192.8/253.4 | 48.87 | 90.17 | 19.45 | 122.48 |
| clean | 30 | cadence | 162.3/198.9/242.6 | 161.8/173.1/242.2 | 171.7/185.5/253.5 | 48.98 | 89.29 | 20.59 | 123.8 |
| clean | 30 | follow | 162.1/181.8/242.2 | 161.7/172.7/242.4 | 172.4/188.7/253.5 | 49.01 | 90.17 | 20.28 | 122.38 |
| weak | 30 | cadence | 162.4/198.7/241.9 | 161.8/181.6/247.9 | 166.5/181.3/253.4 | 48.76 | 91.77 | 19.61 | 122.85 |
| weak | 30 | follow | 162.4/199.4/243.3 | 161.8/198.9/249.5 | 165.4/178.1/253.5 | 48.65 | 89.25 | 19.53 | 121.95 |
| weak | 30 | follow | 162.2/198.0/242.6 | 161.6/181.2/250.0 | 165.9/199.4/255.3 | 49.00 | 90.14 | 19.49 | 122.26 |
| weak | 30 | cadence | 162.4/198.8/241.8 | 161.7/181.3/249.5 | 165.5/175.0/253.7 | 49.07 | 90.07 | 19.55 | 123.37 |
| weak | 30 | cadence | 162.3/198.7/241.9 | 161.7/180.4/249.4 | 163.6/182.3/253.7 | 48.62 | 90.80 | 20.07 | 122.15 |
| weak | 30 | follow | 162.4/180.3/242.0 | 161.7/180.0/246.1 | 165.3/176.7/253.5 | 48.62 | 91.10 | 20.01 | 122.21 |

## Same-position observations

The first two positions show median first-byte ms over windows
1–3 after the initial socket setup in window zero. Last shows
the final window's first two interactive opens. Hits, misses,
unused preparations, gaps and queue drops include window zero.
Gaps count windows with an interval over 100 ms between successive
completions among the first 64 upload chunks.

| Access | Start | Policy | Bulk 1 / 2 | Peer 1 / 2 | Last 1 / 2 | Hits | Misses | Unused | Gaps | Drops |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 30 | cadence | 241.5/241.8 | 241.4/161.2 | 241.4/161.2 | 850 | 24 | 13 | 4 | 0 |
| clean | 30 | follow | 241.4/161.2 | 241.5/161.3 | 241.5/161.3 | 852 | 22 | 13 | 2 | 0 |
| clean | 30 | follow | 241.5/161.5 | 241.8/161.4 | 241.4/161.4 | 852 | 22 | 13 | 4 | 0 |
| clean | 30 | cadence | 241.7/242.0 | 241.7/161.5 | 241.7/161.5 | 850 | 24 | 13 | 3 | 0 |
| clean | 30 | cadence | 242.0/242.3 | 242.0/161.7 | 241.8/161.7 | 850 | 24 | 13 | 4 | 0 |
| clean | 30 | follow | 241.8/162.0 | 241.8/161.5 | 242.4/161.8 | 852 | 22 | 13 | 3 | 0 |
| weak | 30 | cadence | 241.5/241.6 | 241.3/161.1 | 241.8/161.5 | 849 | 25 | 14 | 1 | 861 |
| weak | 30 | follow | 241.3/161.2 | 241.4/161.4 | 241.4/161.6 | 850 | 24 | 15 | 4 | 849 |
| weak | 30 | follow | 241.8/161.2 | 242.1/161.6 | 242.3/161.6 | 850 | 24 | 15 | 3 | 905 |
| weak | 30 | cadence | 241.3/241.7 | 241.6/161.1 | 241.6/161.1 | 849 | 25 | 14 | 3 | 832 |
| weak | 30 | cadence | 241.5/241.8 | 241.6/161.1 | 241.5/161.0 | 848 | 26 | 15 | 2 | 896 |
| weak | 30 | follow | 241.3/161.5 | 241.7/161.3 | 241.7/161.0 | 851 | 23 | 14 | 2 | 849 |

## Pairwise effect

Positive percentages mean lower P95 with Follow. Repeated
excludes window zero. Last columns are changes in aggregate
goodput and in total exit accepts at equal routed request count.

| Access | Start | Bulk % | Peer % | Peer repeated % | Upload peer % | Down % | Up % | Extra accepts |
|---|---|---|---|---|---|---|---|---|
| clean | 30.0 | +8.88 | -1.15 | -0.09 | -4.42 | +0.17 | +2.12 | 0 |
| clean | 30.0 | +9.14 | +0.30 | +0.32 | -2.01 | -0.23 | -0.96 | 0 |
| clean | 30.0 | +8.63 | +0.22 | -0.06 | -1.69 | +0.05 | +0.99 | 0 |
| weak | 30.0 | -0.36 | -9.49 | -5.36 | +1.76 | -0.25 | -2.75 | 1 |
| weak | 30.0 | +0.41 | +0.06 | -0.07 | -13.89 | -0.14 | +0.08 | 1 |
| weak | 30.0 | +9.23 | +0.20 | -0.81 | +3.07 | +0.01 | +0.33 | -1 |

## Persistent sockets and long tails

Echo P95 and maximum pool timed heartbeats across both users
and directions. Slow counts cover fresh opens above 500 ms in
all three scheduled streams. FD counts sum three processes at
the final sample. Upload P95 uses the four whole transfer times.

| Access | Start | Policy | Echo P95 / max ms | Slow | FDs | Upload P95 ms |
|---|---|---|---|---|---|---|
| clean | 30 | cadence | 98.5 / 162.0 | 0 | 24 | 6146.5 |
| clean | 30 | follow | 102.1 / 163.3 | 0 | 24 | 6125.6 |
| clean | 30 | follow | 104.1 / 163.5 | 0 | 24 | 6118.4 |
| clean | 30 | cadence | 95.0 / 162.7 | 0 | 24 | 6125.5 |
| clean | 30 | cadence | 96.7 / 162.3 | 0 | 24 | 6121.7 |
| clean | 30 | follow | 96.2 / 162.2 | 0 | 24 | 6127.1 |
| weak | 30 | cadence | 90.5 / 185.5 | 0 | 24 | 5975.9 |
| weak | 30 | follow | 89.4 / 162.0 | 0 | 24 | 6133.9 |
| weak | 30 | follow | 90.0 / 193.0 | 0 | 24 | 6122.7 |
| weak | 30 | cadence | 87.8 / 228.3 | 0 | 24 | 6151.1 |
| weak | 30 | cadence | 87.2 / 162.8 | 0 | 24 | 6145.8 |
| weak | 30 | follow | 87.9 / 192.2 | 0 | 24 | 6120.6 |

## Tail sensitivity

Each cell uses all 288 fresh download-phase opens from one user.
Counts strictly above 210 ms are diagnostic, using the cutoff in
the preceding long run. With nearest-rank P95, the 15th largest
value sets P95. Neighboring ranks show how much the result would
shift by one rank, with no observations removed.

| Access | Start | Policy | Bulk slow | Peer slow | Peer 16th / 15th / 14th largest ms |
|---|---|---|---|---|---|
| clean | 30 | cadence | 11 | 7 | 173.31 / 173.45 / 173.67 |
| clean | 30 | follow | 9 | 7 | 173.08 / 175.45 / 176.25 |
| clean | 30 | follow | 9 | 7 | 173.57 / 174.75 / 176.39 |
| clean | 30 | cadence | 11 | 7 | 173.57 / 175.27 / 176.18 |
| clean | 30 | cadence | 11 | 7 | 172.75 / 173.05 / 175.43 |
| clean | 30 | follow | 9 | 7 | 172.58 / 172.68 / 180.26 |
| weak | 30 | cadence | 11 | 10 | 179.87 / 181.62 / 198.12 |
| weak | 30 | follow | 10 | 11 | 198.66 / 198.86 / 198.95 |
| weak | 30 | follow | 9 | 10 | 180.16 / 181.21 / 197.26 |
| weak | 30 | cadence | 11 | 10 | 180.12 / 181.32 / 198.15 |
| weak | 30 | cadence | 12 | 9 | 176.59 / 180.35 / 181.73 |
| weak | 30 | follow | 9 | 9 | 175.51 / 180.00 / 180.99 |

## Decision

The second fresh bulk-user request after idle improved in all
six pairs at 30 ms. Its median over the three repeated windows
moved from 241.6–242.3 ms to 161.2–162.0 ms. The first still
took around 242 ms. In clean runs Follow gained two hits per
874 routed opens without additional dials. Bulk-user P95 fell
8.88%, 9.14% and 8.63%. Interactive P95 during active upload
rose 4.42%, 2.01% and 1.69% in the same pairs. That subset
depends on upload duration, so a same-position experiment is
needed to isolate a causal effect.

Weak bulk-user P95 changed inconsistently, with reductions of
-0.36%, 0.41% and 9.23%. One pair showed a 9.49% peer P95
regression and another a 13.89% regression for opens during
active upload. Independent losses, small tails and shared host
scheduling limit attribution. Keep Follow opt-in for the lab.
No change to the default sender or exit preparation policy.

Across both studies all four runners exited successfully. All
24 sessions, 96 windows, 20,976 routed opens, 20,736 fresh
requests, 30,720 timed heartbeats and 192 bulk transfers passed.
No observed cuts, preparation failures, reconnects or fresh
requests over 500 ms. The longest fresh request took 366.783 ms.
Injected packet drops remain visible. No new policy has passed
the 30 minute endurance gate here. Neither comparison establishes
a repeatable 30% reduction in full P95 or 50% goodput gain.
The earlier [physical bounds](forwarding-dualsoak-20261213.md)
still apply. These reductions cannot be combined into a public
network speedup. Focus next on the first open and the 25 Mbps
transition, both still slow across policies.

## Verification and rollback

In the offline archive run `shasum -a 256 -c SHA256SUMS` then
`sh verify.sh`. Each raw series is checked against its own core
digest, process order, launch offsets, route counts, socket
continuity and queue changes. The script regenerates all four
JSON summaries and both sets of tables. For new experiments
use the matching revision and build instructions above.

Select the Cadence arm to disable Follow. To remove both lab
changes revert 733f7ab then e1a41e8 after checking for dependent
commits. No server deployment, restart or production rollback
is involved.
