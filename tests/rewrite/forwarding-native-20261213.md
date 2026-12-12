# Native Xray WebSocket carrier lifetime, 2026-12-13

## Evidence and scope

Original reference `7504db7`, local round start `55d2dff`, benchmark and
experimental client builder `89ebd11`. A read-only check of dmit-la
found release `rust-user-connections-7faiuhqa` and Xray 26.10.21
revision 1b1647c, Go 1.27.3 on Linux amd64. No installed binary, service,
subscription, permission, DNS or live configuration changed.

The previous [socket observations](forwarding-backup-20261213.md)
match this revision's [outbound setup](https://github.com/XTLS/Xray-core/blob/1b1647cd9ddf0abc34b981d4611fc03bcac1ca74/app/proxyman/outbound/handler.go),
[worker selection](https://github.com/XTLS/Xray-core/blob/1b1647cd9ddf0abc34b981d4611fc03bcac1ca74/common/mux/client.go)
and [session accounting](https://github.com/XTLS/Xray-core/blob/1b1647cd9ddf0abc34b981d4611fc03bcac1ca74/common/mux/session.go).
Admission checks cumulative session count separately from active
concurrency. A worker with 128 sessions admitted stops accepting new
ones even when idle. A one-stream carrier can therefore require another
handshake at request 129. The [Go overlay](../../rewrite/client/build_mux_trial.py)
sets 1024 only on explicit opt-in for the dedicated TLS WebSocket route.
It leaves the per-carrier concurrency limit at one. It does not pre-open
connections, change idle timers or retry any operation.

Both arms used the same cross-compiled client from that exact upstream
revision with Go 1.27.5, CGO disabled. Two local builds produced identical
SHA-256 `f0e0d2b42999306a32a81ee46c840f289d01199f6ed837de93cbd9e529c031ba`.
The stock server was a disposable child. See [build and rollback](../../rewrite/client/README.md#native-xray-session-lifetime-experiment)
and [commands and gates](benchmark_edge.md#native-xray-session-budget).
The isolated runner used temporary certificates, users and SOCKS target,
early data, a 40 ms access RTT and 20 ms exit RTT on private loopback.
Some jobs shared host CPU. No public traffic or provider was tested.
Two SSH uploads disconnected before starting their test units. After
checking active jobs, only those missing runs were resubmitted.

## Short tests

Three independent fresh-process pairs in AB, BA, AB order per workload.
Each trial offered 390 numbered eight-byte echoes at 4/s. Durations cover
the verified reply. Values are medians of the three per-arm statistics.
Mixed trials included 98 persistent heartbeats and ten 1 MiB transfers
per direction on the unchanged original port. Rates include setup and
exclude scheduled gaps. Weak applies random 0.25% packet loss in both
access directions. The latency gate checks P95, not P99.

| Workload | Sessions | P50 / P95 / P99 ms | Replies above 200 ms per run | Down / up Mbps |
|---|---:|---:|---|---|
| Serial | 128 | 141.50 / 141.97 / 223.41 | 4, 4, 4 | — |
| Serial | 1024 | 141.64 / 142.15 / 142.64 | 1, 1, 1 | — |
| Mixed | 128 | 141.51 / 142.08 / 223.40 | 4, 4, 4 | 16.71 / 19.88 |
| Mixed | 1024 | 141.55 / 142.01 / 142.56 | 1, 1, 1 | 16.71 / 19.89 |
| Mixed weak | 128 | 141.55 / 142.10 / 223.51 | 4, 6, 5 | 16.02 / 18.89 |
| Mixed weak | 1024 | 141.55 / 141.99 / 223.55 | 4, 3, 5 | 16.15 / 19.46 |

All serial controls opened carriers at 1, 129, 257 and 385. Candidates
opened one at request 1. In a 390-sample nearest-rank calculation P99
is the fourth slowest sample. Four cold connections cross that threshold,
one does not. The apparent 36% P99 reduction depends on sample length.
Neither typical latency nor the initial cold response improved materially.
The maximum weak probe was 409.76 versus 408.71 ms. Loss can produce
long delays independent of worker lifetime. Weak P99 did not improve.
All 1,176 mixed heartbeats completed across the two network conditions.

## Failure and idle tests

Before and after 180 verified exchanges, cutting the first of four
active carriers interrupted one stream in both arms. The other three
survived. Each trial then verified ten fresh operations. After warmup,
the first successful new reply arrived 285.08 / 285.05 ms after the cut.
In the separate idle test without the fault relay, the count at 0, 8,
18 and 35 seconds was 2, 1, 1, 0 versus 1, 1, 1, 0. Both clients ended
with seven descriptors. Ten new requests succeeded per arm. The first
paid 224.54 / 223.51 ms to resume.

## Thirty-minute paired run

One 1,800.001 s run per arm, 7,200 scheduled operations each, zero
payload failures or CPU throttles. Maximum dispatch lag was 2.558 /
1.638 ms. Both arms had the same last turnover at request 7,169.
Every reply over 200 ms corresponded to the first observed use of a
new TCP connection, and vice versa.

| Metric | 128 | 1024 |
|---|---:|---:|
| Carriers opened, including initial | 57 | 8 |
| Replies over 200 ms | 57 (0.792%) | 8 (0.111%) |
| P50 / P95 ms | 141.700 / 142.215 | 141.711 / 142.215 |
| P99 / P99.9 ms | 143.135 / 224.431 | 142.499 / 223.439 |
| Maximum ms | 226.467 | 225.537 |
| Client / server / Nginx CPU seconds | 5.26 / 6.36 / 2.33 | 5.15 / 6.48 / 2.27 |
| Sum CPU seconds | 13.95 | 13.90 |
| Peak sampled RSS sum MiB | 85.12 | 86.65 |
| Peak sampled FDs client / server / Nginx | 9 / 13 / 15 | 9 / 13 / 15 |

The candidate removed 49 of 57 slow replies (86.0%). The improved
event rate is more informative here than a single percentile. Even
eight cold replies out of 7,200 reach the nearest-rank P99.9. The
observed 1.53 MiB increase in sampled peak RSS passed the resource gate.
Successive five-minute median sampled RSS sums in MiB were 83.28,
84.34, 84.61, 84.88, 84.70, 84.80 versus 82.50, 85.91, 84.46, 84.95,
84.95, 86.09. Sampling can miss brief peaks and count shared pages
more than once. The final increase merits observation over longer
sessions. The server and client could still fail together if their
host fails. This test does not establish indefinite stability.

## Decision

Retain the scoped opt-in build for frequent short TCP operations over
a dedicated authorized WebSocket path. Normal users and stock clients
receive no behavior change. Roll back by using the original binary.
A longer lifetime reduces repeated handshakes but cannot eliminate
cold startup or loss-related delays. It did not materially improve
bulk throughput or P95. The 100-fold forwarding challenge remains open.
