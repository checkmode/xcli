# Can ingress setup overlap application work? 2026-12-13

Reference 7504db7. Round start a812b6a. [Run the trials](benchmark_edge.md#overlap-ingress-setup-with-a-known-readiness-interval).
The [first-wave sweep](forwarding-first-wave-20261213.md) attributed
roughly two extra access RTTs to the initial burst. This experiment
tests whether an earlier signal can hide that cost using stock Xray.

## Architecture and assumptions

Each trial on dmit-la used a fresh private network namespace, a
fixture user, one Hysteria2 outbound, 60 Mbps force-brutal and 40 ms
RTT on each leg without injected loss. A second application port can
send a four-byte echo through the shared outbound to a separate
loopback-only listener on the server. Actual requests use the original
fixed authenticated exit. A reject route remains the default.

A synthetic signal occurs 120 ms before the payload is available in
every arm. The test simulates that interval by sleeping. Preparation
runs asynchronously once, with no requirement that its reply arrive
before data can flow. There is no advance request to a real provider.
No real client integration, production traffic or public endpoint was
tested. No live service, user, exit, DNS or subscription changed.

## Matched results

Each protocol ran three blocks of four fresh processes in the orders
none/0/40/120, 120/40/0/none and 40/none/120/0. Each process sent
five groups of four echoes a second apart. All 480 data echoes passed.
Every run recorded exactly four fixed exit accepts per group after
application sockets started opening. The 18 local checks succeeded.
The timing effect is consistent with transport reuse. Connection IDs
were not traced.

Times are ms. Signal includes the full readiness interval, dispatch
and transfer to the first returned byte. App starts at local socket
open. Repeat covers the next four groups. Per cell there are 12 initial
and 48 later samples. Initial P95 and P99 both equal the maximum.
CPU is the median sum of client and core CPU seconds across the three
runs. RSS is the maximum sampled summed RSS in MiB. Sampling can miss
peaks and count shared pages twice. Short runs have coarse CPU data.

| Exit | Lead ms | Signal P50 | Signal P95/P99 | App P95 | Repeat P95 | CPU s | RSS MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| SOCKS | none | 451.57 | 451.79 | 331.34 | 242.83 | 0.03 | 69.73 |
| SOCKS | 0 | 451.32 | 451.71 | 330.74 | 242.76 | 0.04 | 69.07 |
| SOCKS | 40 | 410.46 | 412.01 | 291.55 | 242.70 | 0.04 | 69.59 |
| SOCKS | 120 | 362.42 | 362.59 | 242.09 | 242.66 | 0.03 | 69.45 |
| HTTP | none | 372.21 | 373.11 | 252.30 | 162.43 | 0.04 | 70.13 |
| HTTP | 0 | 372.33 | 373.49 | 252.42 | 162.57 | 0.03 | 69.83 |
| HTTP | 40 | 332.62 | 335.69 | 214.66 | 162.45 | 0.03 | 69.89 |
| HTTP | 120 | 283.21 | 283.51 | 162.96 | 162.47 | 0.03 | 69.75 |

With 120 ms lead, paired signal P95 reductions were 19.73%, 19.61%
and 19.76% on SOCKS, and 23.92%, 24.09% and 23.83% on HTTP.
The full-interval gains remain below 30%. Controls with no head
start stayed within 0.35% either way. Adding an artificial wait to
an already available payload would lose time. A useful integration
requires an independent readiness signal and a client that can use
the same outbound. App-only numbers cannot justify adding a delay.

## Failure isolation

An exploratory no-reply trial ended without a result when the
application waited two seconds for EOF. The revised fixture measures
the server-side close and the client deadline separately. Six fresh
runs used 120 ms lead in SOCKS/HTTP/HTTP/SOCKS/SOCKS/HTTP order.
The local listener withheld its reply for 600 ms and closed. All
six probes reached the additional 250 ms client timeout. Their
completion times were 958.85–960.47 ms from the signal. In each
run the first group received all four first bytes before the listener
closed (last first byte 282.78–363.13 ms, close 708.72–710.15 ms).
All 120 data echoes passed. This tests a stalled application stream
after ingress setup. A transport outage could affect both streams.

Keep the test opt-in. A real scheduler would need cancellation,
a deadline independent of FIN propagation and a limit on speculative
work. The experiment neither establishes a 100x gain nor substitutes
for a long mixed-load trial. Standard modes omit the extra route and
listener. There is no production rollback.
