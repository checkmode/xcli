# Hysteria2 ingress and fixed exit preparation, 2026-12-13

Reference 7504db7. Round start 2c81dad. Fixture 4b7bf92.
[Reproduction](benchmark_edge.md#joint-ingress-and-exit-preparation).
All measurements below are on private loopback in temporary dmit-la
network namespaces. A stock Xray client talks to a temporary server
using synthetic accounts, a local preparation listener and a fixed
SOCKS5 fixture. Both RTTs are 40 ms, no injected loss, 60 Mbps
force-brutal. The fixture echoes payloads at the exit. The last
read-only production inventory identified rust-user-connections-7faiuhqa
and Xray 26.10.21 1b1647c. No live configuration or service was changed.
These results do not measure public destinations or provider behavior.

## Factorial comparison

In every arm the first burst is ready 120 ms after a simulated demand
signal. The ingress option starts one asynchronous four-byte local echo
at the signal. It cannot reach the synthetic fixed exit. All fixed exit
connections follow actual application socket opens in the first group.
The exit option prepares a TCP socket up through SOCKS method selection
after real demand. It always performs fresh authentication and CONNECT.
Stock mode disables the reserve on the same binary. The four treatments
rotate in three blocks, with 20 verified exchanges per fresh process.

For pairs every 500 ms, enabling both changed initial signal-to-first-byte
P95 from 452.6/452.2/452.2 ms to 362.9/362.2/362.3 ms. Ingress alone
gave 362.9/362.9/362.1 ms. Exit alone gave 450.4/450.6/449.8 ms.
On later pairs the number over 200 ms went from 54/54 with neither or
ingress alone to 3/54 with exit alone or both. The exit option cost
66 TCP accepts per 60 requests versus 60 without it. Each run still
had one slow repeat, keeping nearest-rank P95 near 242 ms for 18
repeats. Do not add the improvements from the two mechanisms.

For four arrivals every second the original combined treatment served
30 of 48 repeats from the reserve. A separate AB BA AB test on the
same schedule found only 14 hits across 48 repeats with adaptive
admission versus all 48 with eager admission. A one-second inter-group
threshold coincides with the workload period. The one-second expiry
starts later, after TCP and method selection. A tiny arrival shift can
therefore suppress replenishment even when a previous spare is usable.

## Admission based on successful checkout

The observed policy permits one fill per request up to four slots on
the first group, and restores this budget when a healthy spare is
actually checked out. Misses retain the original short-gap recovery
and quiet cooldown. Expiry remains one second. This changes initial
capacity as well as feedback. The experiment does not isolate their
individual effects. The Go race detector passed, including budget,
stale socket and exclusive checkout tests. Rebuilding produced a
byte-identical Linux amd64 binary with Go 1.27.5.

Each row combines three rotated trials with the same ingress signal,
binary and shared counters. Hits exclude the first burst. Dials include
unused preparations after a 1.3 second drain. Times are repeat P95 in
ms by process. These P95s are maxima for 16 or 18 repeats.

| Workload | Policy | Hits | Dials/60 requests | Repeat P95 |
|---|---|---:|---:|---|
| Four each second | Adaptive | 18/48 | 65 | 242.62 / 242.69 / 242.63 |
| Four each second | Eager | 48/48 | 72 | 162.28 / 162.32 / 162.29 |
| Four each second | Observed | 48/48 | 72 | 162.51 / 162.33 / 162.91 |
| Four every 1.6 s | Adaptive | 0/48 | 66 | 242.87 / 242.34 / 242.15 |
| Four every 1.6 s | Eager | 0/48 | 120 | 242.36 / 242.21 / 242.60 |
| Four every 1.6 s | Observed | 0/48 | 75 | 242.65 / 242.25 / 242.50 |
| Two every 500 ms | Adaptive | 51/54 | 66 | 242.19 / 242.08 / 242.10 |
| Two every 500 ms | Eager | 54/54 | 66 | 162.06 / 162.12 / 162.20 |
| Two every 500 ms | Observed | 54/54 | 66 | 161.76 / 161.80 / 162.20 |

For one-second quadruplets the paired repeat P95 reductions against
adaptive were 33.0%, 33.1% and 32.9%. Sparse traffic cost three extra
dials per process over adaptive and saved 15 versus eager. A deadline
longer than the usable spare lifetime has no latency benefit here.

## Failure isolation

Six 48-request runs alternated clean and cut in AB BA AB order with
observed admission. Each slot shuts down every tenth preparation in
the cut treatment. All 288 exchanges passed. There were 12 injected
closures, 114/132 repeat hits with cuts and 132/132 without. Clean
repeat P95 was 162.16–162.23 ms, rising to 241.87–242.27 ms under
faults. All four requests in group 11 missed in each fault trial.
In two runs three requests in group 12 also missed. This exposes
a remaining cooldown cost after correlated closures. It only tests
spares closed before checkout, not an active transport failure.

## Sustained periodic bursts

One simultaneous pair of 30-minute trials on the same host, separate
namespaces. Both used the new binary and the same ingress lead. Each
issued four exchanges a second in a single burst. The first socket
remained open for one heartbeat after each group. In each arm all
7,200 first bytes and payloads and all 1,800 heartbeats were verified,
without observed throttling, failed preparations or interruptions.
The client and core CPU times are summed, excluding the Python fixture.
Summed RSS is sampled about every five seconds plus after draining.
It may miss peaks and double count shared pages.

| Metric | Adaptive | Observed |
|---|---:|---:|
| Overall first byte P50 / P95 / P99 ms | 162.01 / 242.56 / 242.90 | 161.76 / 162.30 / 162.58 |
| Scheduled P95 including dispatch ms | 242.89 | 162.62 |
| First burst from demand signal P95 ms | 362.28 | 362.07 |
| Mean first byte ms | 196.03 | 161.83 |
| Repeat first bytes above 200 ms / 7196 | 3069 | 0 |
| Verified reserve hits | 4127 | 7196 |
| Total fixed exit TCP accepts | 7200 | 7204 |
| Heartbeat P99 / max ms | 80.91 / 83.08 | 80.76 / 81.67 |
| Client plus core CPU seconds | 10.37 | 9.48 |
| Sampled peak RSS MiB | 77.46 | 77.32 |
| Core descriptors peak / after drain | 15 / 6 | 15 / 6 |

Consecutive five-minute first-byte P95 in ms, including the initial
group in window one. Each window has 1,200 samples. These windows
are parts of the same trial.

- Adaptive 242.56, 242.59, 242.56, 242.63, 242.55, 242.48
- Observed 162.30, 162.29, 162.25, 162.34, 162.35, 162.27

## Decision and limit

The 33.1% overall P95 reduction (1.49x) on periodic bursts supports
keeping observed admission as an experimental candidate. Its extra
four accepts all expired unused. The first burst remains cold at the
exit. The effect is specific to this arrival pattern. The original
adaptive arm already avoids many slow starts on steady traffic.
A 100x target here would require about 2.43 ms, below even a single
40 ms simulated RTT. This experiment measured no bulk throughput and
did not retest Reality, WebSocket or a real provider. It does not
justify changing defaults. Remove the trial server and use ordinary
modes for rollback. Remaining problems include sparse overpreparation
and the extra misses after simultaneous slot failures.

Linux amd64 server SHA-256 identities

- Factorial and boundary `0556d9be3e2293a0e581b7a63560aa29184ce46dff87c2b53920c673e51a656c`
- Policy, fault and long trials `43a1177e3d90bd5f52055ecf84ce7cb72f27ea0455bfd9a69dc43dbbbd020de6`
