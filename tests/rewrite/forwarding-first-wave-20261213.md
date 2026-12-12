# Hysteria2 cold bursts and fixed TCP exit setup, 2026-12-13

Project baseline 7504db7. Round start 631f849. [Reproduce](benchmark_edge.md#hysteria2-first-wave).
The [earlier reserve experiment](forwarding-overlap-20261213.md)
found that a demand-driven reserve cannot accelerate the first group.
This experiment uses ordinary Xray clients and servers on dmit-la in
isolated network namespaces, synthetic credentials and a local fixed
exit that echoes the payload itself. No production service, provider,
real destination or authenticated connection reuse participated.

## Results

Each RTT profile uses fresh process sets in AB BA AB order. A is
authenticated SOCKS5 and B is authenticated HTTP CONNECT. There were
480 verified exchanges, no failed checks and no observed CPU throttling.
The table pools 12 cold and 48 subsequent requests per protocol and
profile. Four requests share a burst. P95 and P99 of 12 are both the
maximum, so these are descriptive statistics with just three cold
starts per cell. Repeats open new application and exit sockets.

All numbers are ms. Percentiles cover local application socket open
through first echoed byte. Phase columns show separate medians, which
need not add up to the overall median. Local ends at local TCP open.
To handler includes ingress, routing, exit TCP setup and scheduling.
Negotiation ends after sending the CONNECT reply, payload ends at
the full echo request, and return ends at the first byte. The raw
records include dispatch lag separately.

| Access/exit RTT | Burst | Protocol | P50 | P95 | P99 | Local | To handler | Negotiation | Payload | Return |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 40/40 | cold | socks | 329.47 | 330.71 | 330.71 | 1.13 | 167.70 | 80.18 | 40.16 | 40.24 |
| 40/40 | cold | http | 250.11 | 252.77 | 252.77 | 1.07 | 168.21 | 0.66 | 40.09 | 40.34 |
| 40/40 | repeat | socks | 241.85 | 242.15 | 242.32 | 0.21 | 80.96 | 80.14 | 40.16 | 40.30 |
| 40/40 | repeat | http | 161.64 | 162.34 | 162.46 | 0.21 | 81.17 | 0.09 | 40.04 | 40.21 |
| 20/40 | cold | socks | 270.84 | 271.71 | 271.71 | 1.31 | 118.39 | 80.26 | 40.27 | 30.44 |
| 20/40 | cold | http | 191.64 | 192.46 | 192.46 | 1.26 | 118.63 | 0.79 | 40.09 | 30.35 |
| 20/40 | repeat | socks | 222.11 | 222.45 | 222.48 | 0.20 | 71.12 | 80.16 | 40.16 | 30.37 |
| 20/40 | repeat | http | 141.91 | 143.16 | 143.61 | 0.23 | 71.26 | 0.09 | 40.05 | 30.23 |
| 40/20 | cold | socks | 229.74 | 230.67 | 230.67 | 1.24 | 137.77 | 40.17 | 20.18 | 30.36 |
| 40/20 | cold | http | 190.42 | 191.90 | 191.90 | 1.14 | 138.55 | 0.43 | 20.08 | 30.21 |
| 40/20 | repeat | socks | 142.08 | 142.81 | 142.84 | 0.25 | 51.14 | 40.17 | 20.14 | 30.31 |
| 40/20 | repeat | http | 101.73 | 102.17 | 102.36 | 0.20 | 51.13 | 0.07 | 20.03 | 30.18 |
| 20/20 | cold | socks | 169.72 | 170.40 | 170.40 | 1.38 | 87.86 | 40.16 | 20.13 | 20.27 |
| 20/20 | cold | http | 130.00 | 130.94 | 130.94 | 0.98 | 87.98 | 0.50 | 20.07 | 20.17 |
| 20/20 | repeat | socks | 122.19 | 122.76 | 122.83 | 0.28 | 41.14 | 40.18 | 20.15 | 20.29 |
| 20/20 | repeat | http | 81.75 | 82.40 | 82.73 | 0.23 | 41.19 | 0.08 | 20.03 | 20.19 |

At 40/40, HTTP reduced cold P95 by 23.41%, 23.94% and 24.37%,
and subsequent P95 by 33.09%, 33.25% and 32.90%. This is a comparison
of protocol capabilities on identical synthetic links. It does not
establish that any real endpoint accepts both or preserves the same
exit identity. The benchmark includes neither provider processing
delay nor the destination's own TLS handshake. It does not replace a
mixed workload soak or establish an incremental gain over prepared SOCKS.

## Separating the two legs

For each protocol and phase, estimate sensitivity to each RTT by
reducing that RTT alone from 40 to 20 ms and dividing the median
change by 20 ms. Before the fourth run, predict the 20/20 median by
adding the two single-change medians and subtracting the 40/40 median.
Positive slopes indicate more latency when the corresponding RTT rises.

| Protocol | Burst | Access slope | Exit slope | Predicted ms | Observed ms | Error (observed minus predicted) |
|---|---|---:|---:|---:|---:|---:|
| SOCKS | cold | 2.932 | 4.986 | 171.106 | 169.725 | -1.381 |
| SOCKS | repeat | 0.987 | 4.989 | 122.333 | 122.188 | -0.145 |
| HTTP | cold | 2.923 | 2.984 | 131.956 | 129.997 | -1.959 |
| HTTP | repeat | 0.986 | 2.995 | 81.999 | 81.748 | -0.251 |

These are local sensitivities for 20–40 ms RTT with no added loss.
Changing the exit protocol removes approximately two exit RTTs.
The cold penalty is still close to two access RTTs plus processing.
At 40/40, the modeled recurring cost for HTTP alone is already about
160 ms. A hundredfold reduction from 329 ms would require less than
one tenth of a single 40 ms access RTT.

## Decision

Preserve the explicitly selected exit protocol and fixed endpoint.
The import path already handles both protocols. Automatic substitution
would assume provider support and equivalent egress. Keep the new
timing mode opt-in. Standard modes omit it and keep a 20 ms one-way
access delay. No production rollback is required. The next test should
isolate ingress setup without sending an early request to a provider.
Measure time from the original demand signal, including any preparation.
