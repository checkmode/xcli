# Repeated recovery and slow origins, 2026-12-13

## Decision and scope

Keep idle-only WebSocket reuse and the new late-reply allowance opt-in.
A slow application can trigger the same silence detector as a lost QUIC
peer. When exactly one primary operation was pending at a silence trip,
allow its verified success within the next second to clear the cooldown.
Never use a stale result after explicit failure, multiple pending calls
or a new probe. No write is replayed. This exception does not prevent
all false diversions or prove the next request will succeed.

Original code reference `7504db7`, round start `5d706a5`. Earlier inventory
reported `rust-user-connections-7faiuhqa` on dmit-la. No deployment, live
service restart or production traffic test. These are loopback trials
in private network namespaces on the same host, sometimes overlapping.
Use the [previous fixture](forwarding-recovery-20261213.md) with 40 ms
access RTT, 20 ms authenticated synthetic SOCKS exit RTT, Xray, Nginx,
Hysteria2 primary and WebSocket fallback. No external provider was used.
Latency measures full eight-byte echoes. It does not measure public TTFB,
bulk throughput or application response time on a real mobile client.

## One slow origin versus actual loss

[Run instructions](benchmark_edge.md#slow-application-or-lost-transport)
and code at `256aa51`. Three fresh pairs per scenario, AB, BA, AB.
Both arms have idle WebSocket reuse. B adds the one-second allowance.
In the slow case the first numbered response is held for 600 ms at the
target, with no peer loss. Its measured duration was 741–743 ms.
An initial strict run raised EOF on the silent stream at the final
check. The rerun records continuity separately, without a reconnect.

| Metric | A strict | B late reply |
|---|---:|---:|
| Slow origin, fallback requests per run | 130 | 2 |
| Slow origin, scheduled return to primary | 32.75 s | 0.75 s |
| Slow origin, failures per 160 new operations | 0 | 0 |
| Slow origin, original streams surviving 40 s | 0/3 | 3/3 |
| Actual replacement, failures per 160 new operations | 1 | 1 |
| Actual replacement, first successful reply in ms | 516.7 / 516.7 / 516.5 | 516.2 / 516.2 / 516.6 |

The strict diversion lasts beyond the roughly 30 s idle interval seen
in [earlier tests](forwarding-idle-20261213.md). This is consistent
with idle expiry. The test does not identify the internal close reason.
The actual replacement trials ran before the optional sentinel field
was added. The original stream is necessarily lost on peer destruction.

## First soak with strict cooldown

[Run instructions](benchmark_edge.md#repeated-recovery-soak) at `6816ab2`.
One pair, each with the same client and selector throughout 45 windows.
At 4/s this gives 7,200 scheduled requests per arm over 1,813.7 seconds
including setup between windows. Every third window begins with an
intentional server replacement. Both arms lost one new request each
time. All 4,800 healthy requests per arm succeeded on the primary.

**The matched fallback count gate failed.** At the 32 s cooldown
boundary, request 131 took different paths in blocks 5, 7 and 9.
In block 5 the dispatch lag at the trip and at request 131 was 0.139
and 0.119 ms for plain, 0.125 and 0.159 ms for reuse. That places the
scheduled operation very close to cooldown expiry. Actual fallback
counts were 1,939 and 1,938. Descriptive P95 was 264.515 and 142.131 ms.
Do not count this pair as passing. Keep the original verifier and data.

## Mixed soak with late replies and a shifted boundary

[Reproduction](benchmark_edge.md#repeated-mixed-recovery) at `2db6ef4`.
A separate pair enabled the late window in both arms and moved cooldown
expiry halfway between scheduled operations (31.875 s). This is a test
parameter only. Each arm ran for 1,813.7 seconds with 7,200 requests.
One block contains a peer replacement, one delayed-origin window and a
healthy window. We compare plain versus reuse within this workload only.
This is one sustained pair, not 15 independent process-level trials.

| Metric | Plain | Reuse |
|---|---:|---:|
| Replacement fallback successes | 1,935 | 1,935 |
| Fallback P50 / P95 / P99 ms | 263.774 / 264.439 / 264.742 | 141.701 / 142.222 / 264.073 |
| Healthy P50 / P95 / P99 ms | 141.606 / 142.093 / 142.382 | 141.654 / 142.193 / 142.482 |
| First successful echo after replacement, range ms | 513.8–515.7 | 513.8–516.4 |
| Failed new requests during 15 replacements | 15 | 15 |
| Failed requests in slow and healthy windows | 0 | 0 |
| Surviving sentinels in slow and healthy windows | 30/30 | 30/30 |
| CPU seconds client / Nginx / server | 10.31 / 2.58 / 9.74 | 7.81 / 0.62 / 9.51 |
| Peak sampled simultaneous RSS sum MiB | 91.35 | 89.93 |
| Peak sampled FDs client / Nginx / server | 20 / 27 / 17 | 16 / 15 / 18 |
| Resting client FDs after every block | 13 | 13 |

The mixed gate passed. All 15 faults per arm had exactly 129 fallback
operations, no fallback errors and a successful last second on primary.
Each delayed origin triggered two diversions with return at 750 ms.
No diversion occurred on healthy windows. Idle reuse reduced fallback
P95 by 46.2% and summed CPU by 20.7% (22.63 to 17.94 seconds).
Cold connections still dominate P99. Sampled RSS medians for the first
and last blocks were 88.45 and 90.21 MiB versus 85.66 and 87.64 MiB.
These results do not rule out slower growth. CPU excludes the Python
driver and synthetic target. RSS can double-count shared pages.

## Limits and rollback

Keep the original application route available. Set late_window to zero
for strict feedback, disable idle reuse by reloading the original client
configuration or stop selecting a secondary for new work. Drain existing
requests. No server or subscription changes are required. The policy
requires explicit verified feedback, equivalent authorized routes per
identity and fixed exit, and accurate deadlines. Existing Clash and
Shadowrocket clients do not run it. No 100-fold speedup is established.
