# XCLI forwarding measurements, 2026-12-12

## Decision

Keep the Xray client tool optional for short connections. Do not roll out
multiplexing for general bulk traffic. The separate interactive
port met the isolated first-stage target while the original port carried
bulk transfers. Whole-profile reuse still increases memory. The optional
Mihomo early-data field remains off by default.

The reference checkout was main at `7504db7`. The running host used the
`rust-user-connections-7faiuhqa` release and Xray 26.10.21. Read-only checks
found Reality with direct egress, 13 WebSocket listeners and a Hysteria2
listener with force-brutal at 60 Mbps. Fixed routes used 11 authenticated
SOCKS outbounds and one HTTP outbound. The updated runner covers both synthetic exit types. No production requests, accounts or upstream providers participated.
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

### Why the single-port profile remains experimental

After 96 MiB in one minute, both core processes had six file descriptors
by 30 seconds of idle time. With reuse, RSS at 30/135/270/330 seconds was
49.65/49.70/49.73/37.13 MiB. Without reuse it was
34.06/34.00/33.38/31.95 MiB. The next verified request took 265.18 ms
with reuse and 264.62 ms without. There was no remaining warm carrier.

A separate diagnostic run used the synthetic server's private profiling
endpoint. After two successive forced collections its reported heap
allocation fell from 18.08 to 1.84 MiB. The first sample included Xray
buffer allocations via sync.Pool. This supports temporary retention and
does not exclude slower growth. No profiler is enabled by the test runner.
A 16 MiB Go soft limit reduced the one-minute peak to 41.18 MiB but core
CPU time rose to 0.82 s versus about 0.30 s. We rejected this trade-off.

## Explicit interactive port

Client commit `03c6b17` preserves the original port and adds a separate
loopback port with concurrency 1, only for unrouted Xray profiles.
Applications choose the port. No payload inspection, automatic switching,
new server listener or client subscription change is involved. A large
transfer on the interactive port can still reproduce the previous issue.

Use the [mixed workload commands](benchmark_edge.md) to reproduce.
Both profiles have two ports. Eight concurrent operations use the same
fixed exit, four short requests and four transfers in each direction in
turn. Both legs have the 40/20 ms delays. Each one-minute trial validates
96 short requests and 96 MiB of bulk data after warm-up. Each pair uses
fresh processes. The trial order is control/candidate, candidate/control,
control/candidate. Normal backlog is 128. CPU throttles were zero.
These are synthetic endpoints on a shared host. Timing variations below
one percent should be treated as noise.

| Exit and access conditions | Pair 1 P95 ms | Pair 2 P95 ms | Pair 3 P95 ms | P95 reduction |
| --- | ---: | ---: | ---: | ---: |
| SOCKS | 265.99 / 142.43 | 265.18 / 142.70 | 266.20 / 142.76 | 46.19–46.45% |
| SOCKS, 0.25% loss each way | 266.02 / 143.49 | 265.85 / 142.95 | 266.11 / 142.61 | 46.06–46.41% |
| HTTP CONNECT | 225.80 / 102.50 | 225.27 / 102.35 | 225.80 / 102.52 | 54.57–54.60% |

The following values are medians across the three trials per configuration.
Rates are medians of each trial's twelve batch rates in Mbps. CPU seconds
and peak RSS in MiB are in core, Nginx and client order.

| Exit | Interactive reuse | P50 / P95 / P99 ms | Down / up | CPU s | Peak RSS MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| SOCKS | Off | 264.70 / 265.99 / 266.49 | 66.65 / 79.26 | 0.37 / 0.40 / 0.50 | 35.84 / 16.58 / 43.21 |
| SOCKS | On | 141.92 / 142.70 / 143.15 | 66.70 / 79.36 | 0.35 / 0.35 / 0.41 | 35.32 / 12.94 / 38.45 |
| SOCKS, loss | Off | 264.47 / 266.02 / 548.01 | 62.66 / 72.46 | 0.38 / 0.42 / 0.51 | 35.44 / 16.45 / 43.61 |
| SOCKS, loss | On | 142.01 / 142.95 / 411.01 | 61.55 / 71.72 | 0.36 / 0.36 / 0.42 | 35.43 / 13.14 / 38.43 |
| HTTP CONNECT | Off | 224.57 / 225.80 / 225.99 | 72.76 / 79.30 | 0.37 / 0.40 / 0.48 | 36.55 / 17.38 / 44.45 |
| HTTP CONNECT | On | 101.86 / 102.50 / 102.78 | 72.83 / 79.38 | 0.38 / 0.36 / 0.42 | 36.21 / 12.95 / 38.58 |

The HTTP fixture models one CONNECT exchange. The authenticated SOCKS
fixture performs separate method, user and connect exchanges. Their
two-exchange difference at 20 ms RTT accounts for about 40 ms. The tool
never changes an exit provider or selects a different upstream protocol.

With the constrained listen backlog of five, one control P95 reached
506.50 ms. The other two were 265.85 and 265.68 ms. These results are
excluded from the normal-queue comparisons. A queue smaller than the
simultaneous open count can overstate the apparent benefit.

In two carrier failure trials, cutting either one interactive or one
ordinary carrier interrupted only the intended stream. Three of four
survived each time. Ten new operations on the affected port succeeded
in both trials. The first took about 266 ms, including a fresh handshake.
No interrupted write was replayed. The four-worker reference rerun with
reuse off measured P95 of 125.85 ms for Reality, 164.83 ms for WebSocket
and 42.52 ms for Hysteria2 at 40 ms simulated access RTT.

### Weak-network tail

The small weak trials saw median bulk rates 0.3–2.3% lower per pair.
One P99 rose from 266.76 to 411.15 ms. With 96 observations this is the
maximum. Loss is randomized independently, so the runs do not replay
identical drop sequences.

A separate five-minute trial per side collected 480 requests per profile.
The control P50/P95/P99 was 264.83/266.21/1265.65 ms and the candidate
141.79/142.41/143.02 ms. Sixteen control probes and zero candidate probes
exceeded 300 ms. Down/up medians were 61.41/72.32 versus 61.61/73.05 Mbps.
The short-run throughput loss did not repeat. This single longer pair
does not establish a reliable P99 improvement under arbitrary loss.

### Thirty-minute mixed stability

Both low-priority private units ran concurrently with the constrained
backlog of five. Each completed 1800.061 seconds, 361 numbered echoes
on one persistent connection and 2880 short exchanges alongside 360
batches per direction (1440 MiB each way). Both exited zero with no
observed disconnects, mismatches, missed slots or CPU throttles.

| Metric | Original | Two ports with interactive reuse |
| --- | ---: | ---: |
| Mixed P50 / P95 / P99 ms | 264.49 / 265.89 / 513.25 | 141.81 / 142.53 / 143.43 |
| Persistent echo P95 ms | 61.44 | 61.23 |
| Median down / up Mbps | 66.57 / 79.30 | 66.74 / 79.37 |
| CPU seconds, core / Nginx / client | 11.01 / 12.31 / 15.02 | 10.23 / 10.62 / 12.17 |
| Peak MiB, core / Nginx / client | 35.45 / 17.01 / 42.96 | 36.59 / 13.71 / 40.21 |
| Sampled open FDs, core / Nginx / client | 8 / 11 / 9–11 | 12–17 / 27–47 / 13–18 |

The 46.40% P95 reduction held under the mixed load. The additional
1.14 MiB peak in the core was small at this scale and each other process
peaked lower. Reuse held more open descriptors, especially on the Nginx
front and backend sockets. Samples were taken between bursts. They do
not bound peak FDs or establish capacity at higher client counts. Cold
carrier latency stayed near 268 ms. Even the candidate's first 100
unloaded requests had a P95 of 264.22 ms in this run. The measured benefit
requires enough short requests to keep the carriers warm.

### Stage decision

The isolated mixed workload met the initial latency and stability criteria
for the opt-in Xray profile. The full-port Mux option remains unsuitable
for bulk transfers. Keep subscription defaults unchanged. Roll back by
moving applications back to the original port and loading the original
client file. The baseline, fault, mixed and diagnostic commands are
documented in [the runner guide](benchmark_edge.md) at `c3b0b2f`.
The collected data labels backlog and loss reconstructed from the runner
when earlier JSON did not record those fields.

The measured SOCKS P95 speedup is about 1.86 times. A further 53.6-fold
reduction would be needed to reach 100 times overall. Remaining work
includes descriptor capacity under many idle clients, cold-start costs
and validation with real client traffic on a separate authorized network.
The split profile does not automatically change Clash or Shadowrocket.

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

## 2026-12-13 follow-up on burst capacity

**Keep the split profile unchanged.** In three alternating comparisons
a fixed four-connection admission limit lowered idle descriptor use at
the cost of substantially slower repeated 32-way bursts. The candidate
remains a test fixture. It requires another client-side Nginx process
and does not change the production Nginx configuration.

Read-only checks on dmit-la found 4096 configured connections per worker,
an open-file soft limit of 65535 and between 25 and 79 open descriptors
per worker at one instant. This snapshot cannot establish peak utilization.
The following results use the [isolated burst-pairs mode](benchmark_edge.md)
with one server worker, one client, a synthetic SOCKS exit and simulated
40/20 ms RTTs. Each pair starts fresh processes. All six trials completed,
with 648 distinct validated echoes and zero CPU throttles.

| Pair | Second 32-way P95, ordinary / capped ms | Nginx open FDs after 8 s | Core open FDs after 8 s |
| --- | ---: | ---: | ---: |
| 1 | 143.41 / 268.29 | 135 / 23 | 38 / 10 |
| 2 | 143.21 / 269.07 | 135 / 23 | 38 / 10 |
| 3 | 145.11 / 269.00 | 135 / 23 | 38 / 10 |

Each trial started with seven server Nginx descriptors. The cap removed
112 of 128 extra descriptors at eight seconds, but both variants still
had 135 at one second after the final burst. The additional local process
started with about 8 MiB RSS. Ordinary reuse served repeated spikes faster
because all 32 connections could remain available. In a separate no-Mux
control the second spike took 270.05 ms and the server Nginx had seven
descriptors after eight seconds.

In all six trials the four-request probe after 18 seconds completed within
144 ms. In the final gap the server Nginx still held extra descriptors at
24 seconds and returned to seven by 31 seconds. The next four probes at
35 seconds had maximum latencies between 264.97 and 266.10 ms. This bounds
observed retention in this sequence only. It does not establish a fixed
expiry, a descriptor leak or a multi-user capacity limit.

## 2026-12-13 cold WebSocket follow-up

The optional client helper at `649b232` supports Xray WebSocket early
data on a dedicated outbound without Mux or only on the interactive
port of the split configuration. It is off by default. Read the
[header handling requirements](../../rewrite/client/README.md) first.
No deployed configuration, routing policy or subscription changed.

Use [cold-ws, cold-weak, cold-split and cold-fault](benchmark_edge.md).
These trials used Xray 26.10.21 with 40 ms simulated access RTT and
20 ms authenticated SOCKS fixture RTT. The paired rows show off/on
milliseconds. The first two rows report P95 over 100 new connections
per trial with four workers. The third is the first synchronized
32-connection burst. The last is the maximum of four simultaneous
requests after the final idle gap.

| Measurement | Pair 1 | Pair 2 | Pair 3 |
| --- | ---: | ---: | ---: |
| Ordinary WebSocket P95 | 265.71 / 225.43 | 265.75 / 225.11 | 265.55 / 224.82 |
| Ordinary P95, 0.25% loss each way | 265.57 / 227.55 | 265.69 / 224.63 | 265.21 / 225.30 |
| Split cold spike P95 | 276.88 / 240.90 | 281.70 / 236.98 | 277.46 / 242.47 |
| Split after 35 s | 264.46 / 224.93 | 265.88 / 224.65 | 265.13 / 225.11 |

The very first ordinary exchange had median latency 267.64 / 225.99 ms.
The reduction is consistent with avoiding one access round trip. The
ordinary short download batches improved 8.7–8.8% including setup and
uploads changed by 0–0.1%. The weak upload ratios ranged from 0.985
to 1.072. No sustained bandwidth improvement is inferred. Median
ordinary Nginx and core peak RSS changed by +428 and +96 KiB respectively.
Median CPU times were 0.11 / 0.11 s for Nginx and 0.11 / 0.10 s for
the core. No trial reported CPU throttling.

Across six split trials all 648 exchanges passed. Four-probe maxima
after 2 and 18 seconds remained within 142.0–143.2 ms. All six server
Nginx processes returned to seven descriptors by the last idle sample.
Cutting one carrier per port in separate trials interrupted one stream
and left three healthy both times. Ten new exchanges passed on each
affected port. First recovery took 224.30 ms on the interactive port
and 265.08 ms on the original port.

### Matched early-data soak

A fresh 30-minute pair used backlog 128, no injected loss and idle reuse
on both interactive ports. Only WebSocket early data varied. Each isolated
unit completed 1800.061 seconds, 361 numbered heartbeats, 2880 mixed
requests and 1440 MiB per direction. Both exited zero with no observed
disconnects, missed slots, payload errors or CPU throttles.

| Metric | Off | On |
| --- | ---: | ---: |
| First exchange ms | 266.98 | 226.93 |
| Warm mixed P50 / P95 / P99 ms | 141.89 / 142.81 / 144.23 | 142.04 / 143.02 / 146.16 |
| Persistent echo P95 ms | 61.94 | 61.59 |
| Median down / up Mbps | 66.77 / 79.35 | 66.67 / 79.36 |
| CPU s, core / Nginx / client | 10.31 / 10.75 / 12.24 | 10.52 / 10.72 / 12.50 |
| Peak RSS KiB, core / Nginx / client | 37588 / 14036 / 41048 | 37756 / 13944 / 40928 |

Warm mixed P95 rose 0.15% and P99 rose 1.93 ms in this pair. There is
no measured warm-path benefit. The gain applies to new carriers only.
These measurements do not cover a header-stripping intermediary, a
public network or a mobile client. Keep early data off by default.
Use the original client file to roll back.

## 2026-12-13 TCP Fast Open on the fixed SOCKS leg

The experimental [per-tag helper](../../rewrite/deploy/fast_open.py) opts
one fixed SOCKS dial into Fast Open in a separate candidate file. Default
installations and running services are unchanged. This requires a compatible
upstream and path. No real provider or public route was tested. The access
listener experiment is confined to the benchmark.

Use the [Fast Open modes](benchmark_edge.md) on Linux. Xray 26.10.21 ran on
Linux 7.0.0-43-generic with 40 ms simulated access RTT and 20 ms exit RTT.
A new private namespace per trial isolates TCP state. Distinct loopback
addresses separate the access and exit destinations. We discarded an
earlier combined experiment that used one IP, where 201 of 202 connections
negotiated Fast Open. The distinct-IP rerun produced 200, with two cold
connections. No production sysctl was changed.

Each pair reports off/on new-request P95 in ms after one initial exchange,
100 requests with four workers. The order was off/on, on/off, off/on.
Only the dialer option varied inside a pair. The first two rows use the
fixed exit helper. The last four establish controls for the mechanism.

| Mode | Pair 1 | Pair 2 | Pair 3 | Successful active opens per enabled run |
| --- | ---: | ---: | ---: | ---: |
| WebSocket idle reuse, SOCKS leg | 141.62 / 122.36 | 142.10 / 121.96 | 141.77 / 122.13 | 100 |
| Hysteria2, SOCKS leg | 142.53 / 122.08 | 142.53 / 122.10 | 141.92 / 122.63 | 100 |
| Ordinary WebSocket, access only | 264.75 / 264.76 | 265.34 / 265.22 | 265.80 / 265.54 | 100 |
| Ordinary WebSocket, both legs | 265.60 / 245.35 | 265.57 / 245.54 | 264.96 / 244.98 | 200 |
| WebSocket early data, both legs | 227.18 / 204.63 | 224.97 / 205.39 | 224.74 / 205.16 | 200 |
| Idle reuse, unsupported SOCKS listener | 142.21 / 141.78 | 142.07 / 141.71 | 143.92 / 141.93 | 0 |

The exit improvement was 13.60–14.17% with idle reuse and 13.59–14.35%
with Hysteria2. Access-only negotiation saved at most 0.1% in these
trials. Both kernel counters matched in each of 36 trials with no active
or passive failures, listen overflows or CPU throttles. The no-support
control verified that requests completed without successful Fast Open.
It does not cover middleboxes that silently drop packets.

In the idle reuse exit trials the median of six run medians for method
selection to auth, auth to CONNECT, and CONNECT to first application data
was 20.06, 20.06 and 20.11 ms. These three intervals remained in the
path. About one exit RTT was saved before these exchanges once kernel
state was warm. The first connection still took about 267 ms. Short
WebSocket batch download ratios varied between 0.921 and 1.259, so a
consistent bandwidth gain is unproven.

Cutting either client port's carrier with the exit option on and off
interrupted exactly one stream per trial. All three other streams survived
and ten new requests per case succeeded. The first replacement took
264.78 / 244.78 ms for the interactive port and 264.29 / 244.40 ms for
the ordinary port. No interrupted writes were replayed.

### Matched exit Fast Open soak

Using the two-port Xray profile and backlog 128, both runs completed
1800.061 seconds, 2880 short requests, 361 heartbeats and 1440 MiB per
direction without observed errors, disconnects, CPU throttles or missed
slots. Only the outbound Fast Open dial option changed.

| Metric | Off | On |
| --- | ---: | ---: |
| First request ms | 267.47 | 267.21 |
| Mixed P50 / P95 / P99 ms | 142.03 / 142.70 / 143.49 | 121.93 / 122.61 / 123.60 |
| Heartbeat P95 ms | 61.49 | 61.20 |
| Median down / up Mbps | 66.67 / 79.36 | 69.47 / 79.37 |
| CPU seconds, core / Nginx / client | 10.53 / 10.57 / 12.61 | 10.72 / 10.54 / 12.52 |
| Peak RSS KiB, core / Nginx / client | 37564 / 14056 / 40736 | 37408 / 13924 / 40920 |

The enabled namespace recorded 5862 active and 5862 passive successes,
matching every eligible dial after the initial exchange. Both failure
counters and listen overflows were zero. Mixed P95 fell 14.08%. The
download difference in this pair should be read alongside the short
batch variability above. The sysctl read back as 1 on the host during
and after the experiments. No live provider capability was inferred.

Keep the option per tag and off by default. Revert by discarding the
candidate and retaining the original configuration. Client, subscription,
DNS and server deployment defaults remain unchanged.

## Direct cumulative A/B and HTTP/2 experiments, 2026-12-13

See [matched reproduction steps](benchmark_edge.md#matched-combined-and-http2-experiments-2026-12-13).
This is an isolated, shaped loopback experiment on the same Linux host.
Separate cases sometimes ran concurrently in independent network namespaces,
so CPU and memory figures are indicative. No CPU throttles were recorded.
Each row below gives the median of three trial results. Each trial used
fresh processes, a 40 ms access RTT and a further 20 ms to authenticated
SOCKS. Throughput includes setup for 4 MiB bursts. Peak memory is the
sum of three process high-water marks, which can occur at different times.
With 96 probes per regular trial, nearest-rank P99 is the maximum.
Weak-link loss is random and individual P99s vary substantially.

### Original client versus split WebSocket plus exit Fast Open

| Workload | Mixed P50 / P95 / P99 ms | Down / up Mbps | CPU s | Peak sum MiB | Cold ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4+4 original | 264.7 / 265.9 / 266.3 | 66.6 / 79.3 | 1.26 | 95.5 | 266.3 |
| 4+4 combined | 122.0 / 122.9 / 123.2 | 69.4 / 79.4 | 1.08 | 87.1 | 267.4 |
| 16+16 original | 266.6 / 270.1 / 272.5 | 77.8 / 95.1 | 2.67 | 113.9 | 267.2 |
| 16+16 combined | 122.7 / 124.7 / 125.9 | 82.0 / 96.5 | 2.14 | 103.8 | 266.6 |
| Weak original | 264.4 / 266.2 / 594.6 | 62.5 / 72.4 | 1.25 | 95.1 | 266.6 |
| Weak combined | 121.8 / 122.8 / 123.8 | 64.5 / 72.7 | 1.14 | 87.4 | 266.9 |

Mixed P95 fell by 53.84%, 53.63%, 53.91% at 4+4, by 53.68%, 53.75%,
53.99% at 16+16, and by 54.24%, 53.97%, 53.65% with 0.25% access loss
each way. All nine comparisons passed the kernel negotiation count checks.
The weak candidate still had one 381 ms tail sample. The first exchange
did not improve. The two-port client requires explicit workload selection,
and the exit must accept Fast Open. Production support remains unverified.
At 60 ms of imposed RTT even a one-round-trip echo has a floor around
60 ms, so a 100-fold reduction from 266 ms to 2.66 ms is impossible for
this operation at fixed distance.

### XHTTP stream-one over TLS and HTTP/2

The unpaced preread experiment increased median upload Mbps from
45.52 to 107.48, 47.00 to 109.13 and 47.28 to 104.12 across pairs.
Only Nginx request preread changed from 64 to 256 KiB. More buffer
capacity per active request needs a separate concurrency budget.
Download varied in both directions. The following paced tests use 256 KiB
and compare against fresh one-port WebSocket controls without Fast Open.

| Policy | Mixed P50 / P95 / P99 ms | Down / up Mbps | CPU s | Peak sum MiB | Cold ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Shared control | 264.4 / 266.5 / 267.6 | 66.6 / 79.3 | 1.23 | 95.7 | 266.6 |
| Shared | 142.7 / 172.8 / 237.5 | 125.8 / 123.9 | 1.23 | 104.2 | 226.5 |
| Shared weak control | 264.4 / 265.7 / 316.5 | 62.1 / 72.1 | 1.27 | 94.6 | 266.5 |
| Shared weak | 142.7 / 223.1 / 454.4 | 112.9 / 92.6 | 1.25 | 103.5 | 226.5 |
| Single control | 264.3 / 265.5 / 266.2 | 66.7 / 79.3 | 1.19 | 95.5 | 266.8 |
| Single | 142.6 / 143.7 / 143.8 | 66.8 / 59.3 | 1.95 | 113.7 | 226.7 |
| Single weak control | 264.4 / 265.7 / 548.2 | 61.5 / 73.2 | 1.22 | 95.0 | 266.3 |
| Single weak | 142.6 / 143.3 / 144.2 | 66.9 / 61.7 | 1.76 | 111.8 | 226.2 |
| Split control | 264.6 / 265.6 / 266.5 | 66.6 / 79.3 | 1.20 | 96.0 | 267.1 |
| Split | 142.4 / 143.3 / 143.7 | 125.5 / 107.6 | 1.24 | 113.1 | 226.8 |
| Split weak control | 264.7 / 265.9 / 630.6 | 61.5 / 72.5 | 1.22 | 95.4 | 266.3 |
| Split weak | 142.5 / 143.6 / 432.0 | 115.8 / 101.9 | 1.23 | 114.0 | 226.2 |

Shared H2 achieved 1.85–1.89x normal download but weak P95 regressed
4.15% in one pair. Single-stream H2 reduced normal upload by about 25%
in all three comparisons and used more CPU. Splitting probes onto their
own single-stream pool while retaining a shared bulk pool reduced normal
P95 by 46.09%, 46.02%, 45.97% and weak P95 by 45.66%, 46.16%, 46.00%.
Download ratios were 1.883, 1.893, 1.879 and 1.921, 1.875, 1.837
respectively. Weak split P99 reached 434 ms, including one pair where
the control was faster at P99. The probe pool gets the 100 setup
connections before the mixed phase. Bulk starts with its own cold pool.

Cutting one TLS carrier interrupted one of four WebSocket streams, one
or two of four shared H2 streams in two trials, and one of four single
H2 streams. In separate split trials with two probes and four bulk streams,
cutting the first carrier of either pool interrupted one stream each time.
All streams in the other pool survived. All fault trials verified ten
new exchanges. Shared bulk connections can still lose multiple streams.

Keep split H2 in the lab. Peak sums rose by 17–19 MiB, the setup requires
explicit workload selection and the results cover short bursts only.
Before adoption, bound the pool and preread memory, then repeat long
paired soaks and verify real client support. Earlier WebSocket soaks do
not establish H2 stability. No production configuration changed. The
benchmark code is in local commit `452cd5c`. Return to the ordinary
WebSocket fixture by using the baseline runner mode.
