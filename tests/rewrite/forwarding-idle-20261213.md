# Fixed-exit latency after idle periods, 2026-12-13

## Decision

Keep QUIC idle behavior unchanged. The two keepalive policies accelerated
healthy resumes but both lost new operations after the fixture peer was
replaced. Retain them only as negative controls in the benchmark.
Prefer the existing optional [per-exit Fast Open helper](../../rewrite/deploy/fast_open.py)
for further evaluation on capable SOCKS endpoints. Its compatibility
with live providers remains unknown. Keep the original profile for rollback.

Local main started this round at `c25a66d`. The original reference is
`7504db7`. A read-only recheck found the current release symlink still
pointing to `rust-user-connections-7faiuhqa` and the Xray binary reporting
26.10.21, revision 1b1647c. No live service was changed or load tested.
The [test fixture](benchmark_edge.md#existing-transports-after-idle-gaps)
uses a temporary account, TLS certificate and authenticated SOCKS target.
All measurements use private loopback with 40 ms simulated client RTT and
20 ms fixed exit RTT. Independent namespaces sometimes ran concurrently
on the same host. Public network results and mobile battery costs are unknown.

## Transport selection

Hold WebSocket bulk traffic constant. On the second loopback port compare
idle WebSocket reuse with Hysteria2, using the same user and fixed exit.
Each trial starts fresh client and server processes. The values below are
the maximum of four simultaneous numbered echoes per wave, in ms. Each
pair shows WebSocket / Hysteria2, ordered A/B, B/A, A/B in execution.

| Wave | Pair 1 | Pair 2 | Pair 3 |
| --- | ---: | ---: | ---: |
| Cold | 268.0 / 231.1 | 268.0 / 230.7 | 268.7 / 231.4 |
| Resume after 2 s | 142.3 / 141.8 | 142.1 / 142.3 | 142.2 / 141.8 |
| Resume after 18 s | 142.1 / 142.3 | 142.2 / 141.8 | 142.1 / 142.0 |
| Resume after 35 s | 265.2 / 224.7 | 265.0 / 224.4 | 265.3 / 225.1 |

In separate 4+4 mixed trials, each arm received 96 short requests and
twelve 4 MiB bursts per direction per trial. Medians across three trials
follow. CPU and peak RSS sums include the client, server and Nginx. Process
high-water marks need not coincide. Weak mode applies independent random
0.25% loss each way on access. P99 here is each trial's maximum. The
weak P99 difference needs larger samples before it can guide routing.

| Interactive path | P50 / P95 / P99 ms | Bulk down / up Mbps | CPU s | Peak sum MiB |
| --- | ---: | ---: | ---: | ---: |
| WebSocket | 142.0 / 142.5 / 142.7 | 66.6 / 79.4 | 1.05 | 90.2 |
| Hysteria2 | 142.0 / 142.6 / 142.8 | 66.7 / 79.4 | 1.13 | 93.0 |
| WebSocket weak | 142.0 / 142.7 / 405.3 | 61.7 / 72.1 | 1.05 | 90.0 |
| Hysteria2 weak | 141.9 / 143.1 / 187.7 | 61.6 / 71.9 | 1.15 | 93.4 |

No repeatable warm P95 improvement was observed. These Xray tests
do not demonstrate traffic selection by Clash or Shadowrocket.

## Idle policy and fault recovery

The [Xray Hysteria2 dialer](https://github.com/XTLS/Xray-core/blob/v26.10.21/transport/internet/hysteria/dialer.go)
sets a 30 s default QUIC idle timeout. Requesting 45 s at both ends
still yielded 223.9–224.8 ms maxima after 35 s in the three candidate
runs. The standalone client-only control was 226.2 ms. The client
descriptor count dropped before the 35 s wave. The timer configuration
alone cannot establish the effective connection lifetime.

Requesting 12 s keepalive on the client reduced 35 s maxima from
224.5 / 223.7 / 224.9 to 142.2 / 142.2 / 141.9 ms. At 50 s the
candidate maxima were 142.5 / 141.9 / 142.1 ms. Each 35 s gap added
10 UDP datagrams after the eight-second snapshot. Each 50 s gap added
six. Counts include both directions. The two gaps have different initial
traffic histories and are not estimates of an hourly packet rate.

A client requesting three-second keepalive with an eight-second idle
timeout also reached 142.0–142.4 ms after 35 s and 142.0–142.7 ms
after 50 s. The corresponding additional UDP counts were 21 and 28.

A single fault trial per policy replaced the temporary server child after
25 seconds without application traffic. Starting at 35 seconds, the
client sent 16 distinct operations spaced three seconds apart. The two
keepalive candidates each failed the first eight. Their ninth operation
succeeded 24 seconds after the first attempt started. The matched default
controls both passed 16/16. Independent WebSocket checks succeeded.
The requested shorter timeout did not prevent these failures. The test
does not establish the exact reason inside the QUIC stack. Neither
candidate is exposed in a client or deployment tool.

## Reconnection with exit Fast Open

Leave QUIC idle cleanup unchanged. Enable TCP Fast Open only for the
fixture SOCKS outbound, with listener support in both arms. After a
priming wave and a 35-second gap, the four-request maximum fell from
225.0 to 204.9 ms, 225.0 to 204.6 ms and 224.0 to 204.1 ms. This
saves approximately one exit RTT. Each enabled post-gap wave recorded
four active and four passive kernel successes, without failures or
listen overflows. No further UDP datagrams were observed between the
eight-second snapshot and the end of the gap in either arm.

In the same replacement scenario both Fast Open arms passed 16/16.
The first replacement response took 225.9 / 204.0 ms. Kernel counts
matched all 17 eligible dials including the WebSocket control. The
standalone fast-hy2 regression also recorded 100 successful active opens
per enabled trial. Its warm P95 changed from 142.4 to 122.5, 142.2 to
122.3 and 142.1 to 122.4 ms. This is conditional on exit support.
A cold connection without a cookie cannot be assumed to save an RTT.

Reproduce with benchmark commit `6c16ed3`. The short timer trials used
a temporary configuration helper before its settings were inlined in
the isolated fixture. The failed configurations are intentionally
retained only for regression testing. The active path still needs a
remote reply and is far from a 100-fold reduction. No new runtime default
is warranted by this set of trials.
