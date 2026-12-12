# Native single-use SOCKS exit preparation, 2026-12-13

## Scope and decision

Original reference 7504db7. Round start a586006, native trial d0f19fd.
The [baseline inventory](forwarding-results-20261212.md) and last
read-only check identified dmit-la release rust-user-connections-7faiuhqa
and Xray 26.10.21 1b1647c. No new production traffic, binaries, sysctls,
provider sessions, user profiles or routing changes. Isolated namespaces
ran synthetic traffic on one host. Some trials overlapped. All RTTs
below are injected, not measured Internet RTTs.

Retain the native one-slot experiment in the laboratory. It tests the
[previous bridge hypothesis](forwarding-reserve-20261213.md) without
a second data path. The handler dials only a synthetic loopback exit,
completes method selection and passes one previously unused socket to
one caller. Xray still performs per-request authentication and CONNECT.
No requests are replayed. A readable or expired spare is closed before
handoff. After handoff an interrupted connection can still fail.
No trial supports generic provider compatibility or unattended deployment.

## Measurement

[Reproduction and rollback](benchmark_edge.md#native-exit-reserve).
The same overlay binary is used on both sides of each comparison,
with preparation disabled in A and enabled in B. The client is unchanged.
The one-slot, one-second build is used unless indicated. This isolates
the switch on the pinned revision, not all differences from a deployed
binary. Local Go 1.27.5 builds for Linux amd64 with CGO disabled.
Two builds matched byte-for-byte for the default and four-slot,
three-second profiles. Host Go race tests covered exclusive handoff,
expiry and bounded background fills. The Linux binary was exercised
through the forwarding fixture. Event counting adds small file writes
in the test process. Only anonymous counters leave the namespace.

For each profile run fresh AB, BA, AB pairs. Each run has 120 scheduled
echo requests, 30 heartbeats and three 1 MiB transfers each way. The
first-byte timer starts before the application connection, stops on the
first verified response byte, and all remaining bytes must match.
The persistent heartbeat starts first and can prime the exit. Rates
include setup but exclude idle gaps. All access RTTs are 40 ms. Exit
RTT is 40 ms except for split-20 and direct Reality. Split means
WebSocket early data with single-stream idle reuse on a separate port.
Weak adds bidirectional 0.25% random loss on the access network.
Plain WebSocket and Hysteria2 use the original single local port without
client Mux or early data. Hysteria2 uses force-brutal at 60 Mbps.
Reality uses a direct synthetic endpoint and never enters SOCKS.

Each value below is the median of three run-level observations.
Percentiles are nearest ranks in ms. CPU is the sum of client, core
and, where present, Nginx CPU seconds. Memory is peak sampled summed
RSS in MiB. Peaks can be missed and shared pages counted twice.
The short-run Python driver high-water mark includes binary hashing
for the first pairs and fault run. Later trials streamed the hash.
The Python driver is excluded from this table.

| Profile | Arm | P50 | P95 | P99 | Down Mbps | Up Mbps | CPU s | RSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Split-20 | stock | 141.65 | 142.031 | 143.039 | 16.712 | 19.876 | 0.32 | 82.12 |
| Split-20 | warm | 101.216 | 101.779 | 103.117 | 17.654 | 19.871 | 0.32 | 82.36 |
| Split-40 | stock | 241.619 | 242.19 | 323.566 | 13.75 | 13.804 | 0.34 | 82.48 |
| Split-40 | warm | 161.306 | 161.881 | 161.93 | 15.085 | 15.937 | 0.33 | 81.91 |
| Weak | stock | 241.503 | 242.074 | 323.9 | 13.757 | 13.809 | 0.3 | 82.3 |
| Weak | warm | 161.135 | 161.753 | 243.447 | 14.755 | 15.922 | 0.29 | 82.39 |
| hysteria | stock | 241.367 | 241.807 | 242.005 | 16.328 | 17.201 | 0.44 | 76.23 |
| hysteria | warm | 161.206 | 161.702 | 241.334 | 17.227 | 18.2 | 0.51 | 76.15 |
| reality | stock | 122.903 | 123.681 | 123.93 | 22.381 | 22.419 | 0.52 | 84.1 |
| reality | warm | 122.981 | 123.498 | 123.99 | 22.346 | 22.419 | 0.53 | 84.09 |
| websocket | stock | 363.67 | 364.366 | 364.559 | 13.757 | 13.801 | 0.6 | 86.67 |
| websocket | warm | 283.302 | 283.916 | 363.943 | 15.073 | 13.812 | 0.61 | 86.25 |

Positive numbers below mean lower first-byte P95.

| Profile | Pair 1 % | Pair 2 % | Pair 3 % |
|---|---:|---:|---:|
| Split-20 | 28.36 | 28.5 | 28.32 |
| Split-40 | 33.23 | 33.11 | 33.27 |
| Weak | 32.84 | 33.24 | 33.18 |
| hysteria | 33.11 | 33.17 | 33.12 |
| reality | 0.27 | 0.15 | -0.15 |
| websocket | 22.01 | 22.13 | 22.11 |

The observed time saved tracks two exit RTTs. On split-40 the
remaining 40 ms access RTT and three serial exit exchanges account
for about 160 ms. Optimizing only TCP setup and method selection
therefore allows about 242/160 = 1.51x in this fixture. A 100x
reduction would require 2.42 ms, below even the access RTT.

## Fault and burst comparisons

In the 20 ms exit fault trial, 12 out of 126 prepared sockets were
deliberately closed. All 12 were discarded, with 113 hits and 14
ordinary dials over 127 requests. First-byte P95 was 141.912 ms.
This tests a visible close, not a silent blackhole.

Ten cycles each start with four concurrent requests, followed by two
single requests 0.5 and 1 second later. Cycle spacing is 2.5 seconds.
The table uses medians of three runs per arm. Repeat excludes only
the first group of four. The full distribution retains cold startup.

| Slots | TTL s | Arm | Hits / 60 | Expired | First burst P95 | Repeat burst P95 | Follow-up P95 | All P95 |
|---:|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | 1 | stock | 0 | 0 | 327.108 | 242.465 | 242.006 | 325.583 |
| 1 | 1 | warm | 20 | 10 | 326.671 | 242.592 | 161.6 | 325.182 |
| 4 | 1 | stock | 0 | 0 | 326.331 | 241.987 | 241.968 | 324.844 |
| 4 | 1 | warm | 20 | 40 | 326.908 | 242.543 | 161.63 | 325.011 |
| 1 | 3 | stock | 0 | 0 | 326.436 | 242.393 | 241.888 | 324.945 |
| 1 | 3 | warm | 29 | 0 | 326.41 | 242.03 | 161.45 | 325.319 |
| 4 | 3 | stock | 0 | 0 | 328.016 | 242.526 | 242.074 | 326.124 |
| 4 | 3 | warm | 56 | 0 | 326.555 | 161.769 | 161.732 | 325.175 |

Four slots with one second expiry increased waste without increasing
hits. Extending expiry alone allowed just one ready socket per burst.
Combining both changes helped repeat bursts but left overall P95
dominated by the first four cold connections. No long soak was run
for the larger pool. Avoid scaling this across users without a global
budget and per-route isolation.

## Matched 30-minute stability runs

Split-40, one slot, one second, no injected loss. Each arm had 7,200
verified short requests, 1,800 checks on one non-reconnecting heartbeat
stream and 180 MiB in each direction. Resource snapshots every five
seconds. The checker requires all payloads, zero CPU throttles and
the expected event balance.

| Arm | P50 | P95 | P99 | Scheduled P95 | Down Mbps | Up Mbps | Heartbeat P95 | Total CPU s | Core CPU s | RSS MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stock | 241.551 | 242.047 | 242.938 | 242.212 | 13.766 | 13.812 | 80.706 | 18.71 | 7.98 | 88.39 |
| warm | 161.212 | 161.718 | 162.562 | 161.907 | 15.694 | 15.931 | 80.931 | 19.47 | 8.54 | 87.83 |

Both arms completed (1800.001 and 1800.002 seconds) with no detected
disconnects, missed operations, CPU throttles or payload errors. Maximum
dispatch lag was 3.219 and 3.643 ms respectively. The candidate used
7,548 prepared sockets across 7,561 requests (99.83%). Thirteen took
the ordinary dial path. One spare was unused at the end. No failures
or expirations were recorded during this sustained load.

P95 fell 33.19%. Active transfer rates rose 14.0% down and 15.3% up.
Aggregate forwarding CPU increased 4.1%, including a 7.0% increase
for the core itself. Python fixture CPU was 8.72 vs 8.94 seconds.
The [Python bridge](forwarding-reserve-20261213.md) had nearly doubled
fixture CPU on short tests. In the native split-40 short tests, mean
fixture CPU was 0.158 vs 0.154 seconds. Total CPU and fixture CPU
are separate. The two implementations were tested in different runs.

Median sampled RSS sums over successive five-minute periods were
86.79, 87.16, 87.47, 87.60, 87.96, 88.02 MiB for stock and
86.06, 86.81, 86.79, 87.06, 87.49, 87.61 MiB for warm. Sampled peak
file descriptors for client, core and Nginx were 16/17/27 vs 14/15/19.
The modest upward memory trend warrants longer observation.

## Stage assessment

The three-pair P95 criterion and matched 30-minute stability check
were met for split-40 in isolation. Plain WebSocket improved by about
22%, below the 30% criterion. Direct Reality stayed within 0.3% at
P95 with no reserve use. Hysteria2 showed about 33% lower P95 but the
mean CPU total rose from 0.447 to 0.497 seconds per short run. The
Hysteria2 resource cost and lack of a long Hysteria2 comparison leave
the broader regression gate open. The old baseline inventory and
these same-binary controls answer different questions.

No public path performance or 100x improvement is established. Before
any expansion, measure actual idle rejection and connection budgets
on an owned test exit, remove per-event file writes, compare CPU again,
and evaluate a demand threshold to avoid speculative dials for sparse
traffic. Existing clients, DNS, subscriptions, deployment and server
policies were unchanged. For rollback omit the trial server and use
the unmodified runner profiles.

## Binary identity

SHA-256 for each pinned overlay. The source trees used for the builds
were temporary. Rebuild using the linked commands above.

- 1 slot, 1 s `90189e70e67056fffea3b83593fc743b5f6f6f0cb0cfafdd96026c926db149e1`
- 1 slot, 3 s `0bcfead41dd4abb6996bf9d59d8cded4ed28af49661f2b2b05d49a1c084fc7f4`
- 4 slots, 1 s `ea8f679d12582b3b0e543e91f2bfe2ba6573fa95c65e5a53cddb9987731ca224`
- 4 slots, 3 s `2a0ac9236fd2f548af1a1b70367099a633022159347d26c1b24ef84c43e16090`
