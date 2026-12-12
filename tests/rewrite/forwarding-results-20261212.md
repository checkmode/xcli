# XCLI forwarding measurements, 2026-12-12

## Decision

Keep the Xray client tool optional for short connections. Do not roll out
multiplexing for general bulk traffic. The latency target passed in isolated
trials. **The sustained-transfer memory requirement remains open.** The
optional Mihomo early-data field remains off by default.

The reference checkout was main at `7504db7`. The running host used the
`rust-user-connections-7faiuhqa` release and Xray 26.10.21. Read-only checks
found Reality with direct egress, 13 WebSocket listeners and a Hysteria2
listener with force-brutal at 60 Mbps. Fixed routes used 11 authenticated
SOCKS outbounds and one HTTP outbound. The experiments covered the SOCKS
case. No production requests, accounts or upstream providers participated.
The live service was not upgraded or restarted.

## Reproduction

Use [the isolated runner](benchmark_edge.md) at `2acfc66` or later on Linux.
The host used BBR, MTU 1500, four workers unless stated otherwise, and
40 ms simulated client RTT. Each trial starts new processes. Each pair
compares the original Xray client to the same configuration with Mux
concurrency 1, keeping four simultaneous streams on separate carriers.
Traffic ends at a synthetic fixture. The fixed-exit route matches TCP,
inbound and user. A default reject route prevents unintended fallback.
Some earlier control runs used only the single fixture route, as noted below.

### Reference latencies with reuse disabled

| Profile | P95 new, one worker | P95 new, four workers |
| --- | ---: | ---: |
| Reality direct | 123.98 ms | 126.05 ms |
| WebSocket and authenticated SOCKS | 164.50 ms | 165.55 ms |
| Hysteria2 and authenticated SOCKS | 41.76 ms | 42.49 ms |

Hysteria2 already shares a QUIC transport. The first exchange is measured
separately. The initial hard CPU quota and default loopback MTU experiments
are excluded. The reference rerun with CPUWeight=5 reported zero throttles.

### New application connections

Each cell shows baseline / reuse P95 in milliseconds for 100 requests.
The cold carrier is measured separately. Batch Mbps includes connection
setup and a 4 MiB aggregate payload per direction. The throughput range
uses the ratio of the two medians of four batches for each pair.

| Runner mode | Pair 1 | Pair 2 | Pair 3 | P95 decrease | Download ratio | Upload ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| reuse | 165.20 / 42.73 | 165.60 / 45.96 | 165.43 / 46.12 | 72–74% | 3.57–5.90 | 3.68–5.96 |
| reuse-weak | 169.10 / 42.52 | 165.24 / 44.36 | 164.77 / 80.88 | 51–75% | 3.09–4.48 | 3.25–3.41 |
| chain | 264.92 / 142.02 | 265.64 / 141.98 | 266.58 / 141.93 | 46–47% | 1.62–1.90 | 1.53–1.60 |

The weak mode applies 0.25% loss per direction. Chain adds a separate
20 ms RTT to the SOCKS endpoint. The verified chain echo is about 60 ms.
Discard runs where exit_edge was false. Initial WebSocket setup still
cost about 166 ms or 266 ms with the extra leg. A fresh carrier can also
appear at P99. For example, pair 2 of reuse reached 171.82 ms versus
168.59 ms without reuse. A single 100-request P99 is sensitive to outliers.

Mihomo v1.19.33 on Linux, four workers, showed a separate 24.4–24.8%
P95 reduction across three pairs with WebSocket early data, and 24.2–24.6%
in the weak mode. One weak pair worsened P99 from 216 to 409 ms. Check
header forwarding and logging before any opt-in. The macOS Clash Verge
core accepted a synthetic YAML proxy rendered by Rust. No mobile client
or WAN throughput is inferred from these trials.

### Thirty-minute low-rate stability

Each profile completed 1,801 consecutive validated echoes on a single
connection and 1,083 new short exchanges in 30 minutes. All three units
exited successfully, with zero observed disconnects, failed exchanges or
payload mismatches. No failed operation was retried. The original and
four-way runs used the earlier single SOCKS route. The idle-only run
required explicit tag, user and TCP matches. The alternating latency
comparisons above used identical route checks within each pair.

| Mode | New P50 ms | New P95 ms | New P99 ms | Echo P95 ms | Final core RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Disabled | 164.316 | 165.022 | 165.412 | 41.027 | 33.87 |
| Idle reuse | 41.370 | 41.881 | 42.390 | 41.004 | 33.67 |
| Four-way | 41.360 | 41.951 | 163.732 | 40.956 | 33.33 |

### Interruption and resource costs

Closing exactly one fixture WebSocket with four active streams interrupted
one stream without Mux, one at concurrency 1, two at 2 and all four at 4.
Each mode verified ten subsequent requests. No interrupted write was replayed.

The sustained mode sends 480 MiB per profile over five minutes at matched
five-second intervals. The extra four-way trial uses the same mode with
the limit list changed to 4. CPU seconds are the totals during this window.
RSS is the peak for the individual process, in MiB.

| Mode | Core RSS | Nginx RSS | Client RSS | Core CPU | Nginx CPU | Client CPU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Disabled | 34.45 | 14.57 | 39.57 | 1.50 | 1.66 | 2.01 |
| Idle reuse | 59.99 | 12.44 | 39.08 | 1.40 | 0.94 | 1.35 |
| Four-way | 61.53 | 11.72 | 37.11 | 1.47 | 0.88 | 1.27 |

The idle-reuse core reached about 49.8, 55.7, 57.8, 59.4 and 60.0 MiB
at the five minute marks. Growth slowed, but these samples cannot prove a
steady state or a leak. Lowering the client or server buffer to 64 KiB did
not remove the increase. A separate exploratory server GOGC=50 run peaked
at 56.0 MiB. Neither setting was adopted.

### Bounds and rollback

A new request requiring a remote response still needs at least one RTT.
At 40 ms that limits improvement of a 165 ms P95 to roughly 4.1 times.
With both legs the corresponding bound is about 265/60, or 4.4 times.
A 100-fold latency reduction would require changing the work or shortening
the network path. A configured 60 Mbps sending rate is also a constraint
on bulk throughput. None of these results establishes 100-fold public
proxy acceleration.

Use the original Xray client JSON to disable reuse. Remove or disable
`clash_fixed_ws_early_data` and refresh subscriptions for the optional
Mihomo change. No server tuning is needed to reproduce the original
default. See [client notes](../../rewrite/client/README.md).
