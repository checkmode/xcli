# XCLI transport pools and large transfers, 2026-12-13

## Scope and decision

Keep the hybrid client experimental. The current WebSocket endpoint
remains the default. The candidate needs a second HTTP/2 route on the
same verified TLS endpoint and applications must select the interactive
port. A wrong workload choice can hurt throughput. No production route,
user, DNS setting or subscription changed.

The [earlier report](forwarding-results-20261212.md) identifies the main
baseline at 7504db7 and the separately observed live release. This round
uses the matched synthetic fixed SOCKS path. The 40 ms access and 20 ms
exit RTTs are imposed on isolated loopback. No provider or public endpoint
was measured. Each case uses new Xray and Nginx processes in a private
namespace. Several cases overlapped on the same host. Read CPU and memory
as workload-specific observations. See [reproduction](benchmark_edge.md#http2-pool-budget-and-persistent-streams)
and the [offline client](../../rewrite/client/README.md#hybrid-client-experiment).
Roll back by selecting the original client file and discarding the fixture.

## Pool policy

The [upstream XMUX allocator](https://github.com/XTLS/Xray-core/blob/v26.10.21/transport/internet/splithttp/mux.go)
can allocate a new client when all existing clients reach maxConcurrency.
That explains why a limit of one active request per connection can still
leave many descriptors open. Compare a separate interactive pool with
maxConcurrency 1 against maxConnections 4. Both use the same bulk pool.
The alternative hybrid uses idle WebSocket reuse on the interactive port
and XHTTP stream-one on the bulk port. The WSS and HTTP/2 locations share
the same TLS listener, user and exit. The default reject route remains.

Each short result is the median of three fresh trials in A/B, B/A, A/B
order. Each trial includes 96 probes and twelve 4 MiB bursts per direction.
CPU is the sum for Xray server, Nginx and client during mixed traffic.
Peak sum adds the three process high-water marks, which can be asynchronous.
FDs are sampled at the end. Weak means 0.25% random access loss each way.
P99 is the largest sample in each 96-probe trial.

| Profile | P50 / P95 / P99 ms | Down / up Mbps | CPU s | Peak sum MiB | Nginx / client FDs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Split H2 | 142.6 / 143.6 / 144.0 | 125.6 / 122.3 | 1.25 | 111.6 | 193 / 69 |
| Bounded H2 | 142.4 / 143.1 / 143.4 | 125.9 / 121.0 | 1.19 | 104.2 | 28 / 14 |
| Split H2 weak | 142.6 / 144.9 / 389.5 | 118.2 / 100.4 | 1.21 | 114.0 | 193 / 69 |
| Bounded H2 weak | 142.4 / 143.1 / 143.3 | 116.9 / 110.7 | 1.16 | 106.0 | 28 / 14 |
| WebSocket | 264.3 / 265.7 / 266.1 | 66.7 / 79.3 | 1.18 | 95.6 | 7 / 6 |
| Hybrid | 141.8 / 142.7 / 143.0 | 125.2 / 109.3 | 1.23 | 94.0 | 36 / 15 |
| WebSocket weak | 264.3 / 265.7 / 554.6 | 62.2 / 73.1 | 1.22 | 95.5 | 7 / 6 |
| Hybrid weak | 141.7 / 142.6 / 405.1 | 120.5 / 109.3 | 1.17 | 95.7 | 36 / 15 |

Normal hybrid P95 fell 46.33%, 46.23%, 46.31%. Weak P95 fell 47.61%,
45.90%, 46.43%. Cold interactive time remained about 267 ms. Hybrid
download ratios were 1.891, 1.878, 1.870 and 1.770, 1.973, 1.971.
These short-burst ratios include connection setup.

### Isolation under failure

With eight active probes and four bulk streams, cutting the first probe
carrier in five fresh trials interrupted 1, 3, 3, 1, 5 probes with the
four-connection policy. Hybrid used eight probe carriers and lost exactly
one probe each time. Cutting a bulk carrier interrupted one or two bulk
streams. The other pool survived each cut. All 20 injected faults were
followed by ten verified new exchanges each, without replaying failed
writes. This is a small fault sample, not an upper bound on lost requests.

## 32 MiB transfers

Four batches per trial, alternating arms in three pairs. Compare each
candidate only to its paired control. Four streams each carry 8 MiB.
Start four probes 350 ms after dispatch per direction. Each trial has
32 probes. The longer idle gaps now include reconnection costs in P95.

| Control → candidate | Streams | Median down Mbps | Median up Mbps | CPU s | Peak sum MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| WS → hybrid 256 KiB | 1 | 274.3 → 295.7 | 306.6 → 50.3 | 0.96 → 3.51 | 94.9 → 88.1 |
| WS → hybrid 256 KiB | 4 | 420.4 → 521.0 | 481.4 → 192.6 | 1.16 → 2.56 | 95.1 → 94.4 |
| Hybrid 256 → 2048 KiB | 1 | 295.8 → 300.0 | 49.8 → 273.4 | 3.48 → 2.18 | 87.8 → 89.1 |
| Hybrid 256 → 2048 KiB | 4 | 482.8 → 496.1 | 179.4 → 600.5 | 2.41 → 1.46 | 93.6 → 103.2 |
| WS → hybrid 4096 KiB | 1 | 276.3 → 291.1 | 306.6 → 350.0 | 1.01 → 1.31 | 95.3 → 91.4 |
| WS → hybrid 4096 KiB | 4 | 420.0 → 490.3 | 481.7 → 634.1 | 1.17 → 1.36 | 94.2 → 110.3 |

The 256 KiB single-stream rate is close to 256 KiB per 40 ms, or
52.4 Mbps. Changing only preread to 2048 KiB improved upload by
5.15x, 5.50x and 5.89x. This is relative to the slow H2 configuration.
The 4096 KiB candidate beat its own WebSocket upload control by 13–30%
on one transfer and 23–36% on four. CPU increased in both workloads.
With four concurrent transfers peak sum rose by about 16 MiB. Interactive
P95 on the larger candidate was 264.2 ms for one transfer and 265.5 ms
for four, close to its corresponding WebSocket controls. Samples include
a cluster of slower probes after idle periods. The timing data alone
cannot establish why those probes were slower.

Do not make a large per-request buffer a general server default. A
dedicated endpoint would need bounded concurrency and its own memory
budget. The multi-MiB configurations were tested only on the large
workload. No result here combines their upload performance with the
256 KiB short-request latency or extrapolates it to public links.

## Dual persistent connections

One 30-minute run per policy with two simultaneous, non-reconnecting
echo streams, 2880 independent short exchanges and 1440 MiB verified
in each direction. Heartbeat counts include the final check. Bulk
heartbeat times include waiting for the interactive response. The
three HTTP/2 cases use 256 KiB preread. Compare to the same WebSocket
control. The long runs add two ongoing streams to the shorter workload.

| Profile | P50 / P95 / P99 ms | Down / up Mbps | CPU s | Peak sum MiB | Heartbeat P95 interactive / bulk ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| WebSocket | 264.3 / 265.6 / 268.4 | 66.7 / 79.3 | 36.91 | 96.2 | 61.0 / 61.4 |
| Split H2 | 142.3 / 223.7 / 224.4 | 126.3 / 123.5 | 35.69 | 126.7 | 61.3 / 61.7 |
| Bounded H2 | 142.3 / 143.1 / 143.8 | 126.2 / 123.6 | 34.08 | 117.6 | 61.4 / 61.9 |
| Hybrid | 141.8 / 142.6 / 143.1 | 126.3 / 124.2 | 32.98 | 107.7 | 61.2 / 61.5 |

All four runs completed 1800.061 seconds with 361 verified heartbeats
on each stream, no detected disconnects, payload errors, missed batches
or CPU throttles. Split H2 had 263 probes above 200 ms, bounded H2 one,
and hybrid 20. Compared with WebSocket, hybrid P95 fell 46.3%, burst
download rose 89.6%, burst upload rose 56.6% and combined CPU fell
10.6%. Server Xray alone used 12.48 CPU seconds versus 10.52. The
other processes accounted for the combined saving. Peak sum increased
by 11.6 MiB. This resource cost needs further work.

Median simultaneous RSS sums by successive five-minute windows, in MiB,
using 60 samples per window and omitting the initial snapshot:

| Policy | 0–5 | 5–10 | 10–15 | 15–20 | 20–25 | 25–30 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| WebSocket | 90.7 | 91.7 | 91.8 | 92.2 | 92.3 | 92.4 |
| Split H2 | 118.9 | 121.2 | 123.5 | 124.9 | 125.6 | 125.3 |
| Bounded H2 | 106.2 | 107.6 | 108.7 | 109.0 | 109.6 | 109.9 |
| Hybrid | 100.5 | 103.2 | 104.9 | 104.6 | 105.1 | 106.3 |

Hybrid still grew during the last window. Thirty minutes cannot exclude
slow memory growth. Retain explicit opt-in, keep unknown uploads on the
original client and test longer idle cycles and adaptive buffering before
considering wider adoption. A 100x throughput gain would require roughly
6.7 Gbps from this 66.7 Mbps burst baseline. No measured result supports
such a claim. The 60 ms imposed round trip alone exceeds a 100x latency
target of 2.66 ms for an echo requiring a remote reply.

The pool and hybrid runs used the fixtures developed in 8d0e0a5 and
0318688. The first split soak predates the optional h2_bound result field
and explicitly records h2_single. The hybrid runs used the equivalent
inline client configuration before extraction to the helper. The extracted
helper was exercised in a further fault pair and all large transfers.
The large-transfer runner and backward-compatible checks are in 471ec57.
