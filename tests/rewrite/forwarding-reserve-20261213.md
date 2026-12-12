# Single-use SOCKS exit reserve, 2026-12-13

Reference 7504db7, round start e548952. The earlier
[exit measurements](forwarding-results-20261212.md#matched-exit-fast-open-soak)
showed repeated setup delays. This trial moves TCP connection setup
and method selection off the request path. Neither step addresses
a destination. The stock Xray core still authenticates each request
independently and submits CONNECT on a fresh socket.

## Scope

[Run instructions](benchmark_edge.md#one-single-use-exit-connection).
All traffic stayed on private loopback in temporary namespaces on
dmit-la with synthetic endpoints, stock Xray and Nginx. The two RTT
series overlapped on the host. CPU and RSS are descriptive. No production
settings, provider connections or client binaries changed.

Only the experimental arm inserts a Python bridge before the simulated
fixed SOCKS exit. One background worker prepares at most one socket
per observed demand, expires it after one second and never refills
during inactivity. A mismatch, readable spare or expiry causes a
fresh dial. The worker accepts only the fixture authentication method.
A socket is removed before handoff and never returned. After handoff
the bridge relays bytes without retries. A close after the readiness
check can still interrupt that request. No identity, target or
application data is prepared or shared.

Times in ms cover complete checked 8-byte echoes from dispatch. All
120 requests including the first enter nearest-rank percentiles.
Heartbeat setup precedes the scheduled phase, so the first interactive
request can already benefit. Rates in Mbps include transfer setup and
exclude pauses. CPU seconds show the Xray pair and Nginx separately
from the Python driver, target and optional bridge combined. RSS in
MiB is the sampled sum for the three processes and separately the
Python process high-water mark. The two memory peaks need not coincide.

| Exit RTT | Arm | Hits / 127 | P50 | P95 | P99 | Down | Up | Heartbeat P95 | CPU | Python CPU | RSS | Python RSS |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | stock | - | 141.55 | 142.053 | 142.262 | 16.718 | 19.876 | 60.774 | 0.3 | 0.1406 | 78.88 | 31.22 |
| 20 | warm | 125 | 101.664 | 102.212 | 102.708 | 17.655 | 19.871 | 60.757 | 0.28 | 0.2572 | 78.99 | 34.77 |
| 20 | warm | 125 | 101.879 | 102.49 | 103.1 | 17.618 | 19.874 | 60.859 | 0.32 | 0.2826 | 79.15 | 35.95 |
| 20 | stock | - | 141.614 | 142.099 | 144.106 | 16.711 | 19.881 | 60.638 | 0.3 | 0.1464 | 78.79 | 31.96 |
| 20 | stock | - | 141.674 | 142.209 | 142.339 | 16.709 | 19.871 | 60.703 | 0.3 | 0.15 | 79.16 | 31.95 |
| 20 | warm | 125 | 101.893 | 102.431 | 102.964 | 17.622 | 19.872 | 60.795 | 0.32 | 0.2901 | 79.05 | 34.41 |
| 40 | stock | - | 241.382 | 241.841 | 323.188 | 13.765 | 13.815 | 80.508 | 0.27 | 0.1306 | 79.12 | 32.21 |
| 40 | warm | 125 | 161.907 | 162.536 | 162.752 | 15.066 | 15.864 | 80.933 | 0.33 | 0.2793 | 78.87 | 34.9 |
| 40 | warm | 125 | 161.941 | 162.58 | 163.95 | 15.067 | 15.889 | 80.744 | 0.32 | 0.2877 | 78.97 | 31.98 |
| 40 | stock | - | 241.609 | 242.035 | 323.312 | 13.762 | 13.806 | 80.795 | 0.29 | 0.1517 | 79.3 | 30.98 |
| 40 | stock | - | 241.718 | 242.393 | 323.524 | 13.75 | 13.81 | 80.697 | 0.32 | 0.1577 | 79.31 | 31.18 |
| 40 | warm | 125 | 162.263 | 162.816 | 163.479 | 15.059 | 15.825 | 81.44 | 0.37 | 0.3279 | 79.11 | 35.47 |
| 20 | cut | 113 | 101.662 | 142.222 | 142.561 | 17.647 | 19.879 | 60.688 | 0.28 | 0.2615 | 78.57 | 35.09 |

## Interpretation

All 1,560 echoes, 390 heartbeats and 78 MiB verified, with zero reported
throttles. Each clean candidate had 125 hits and two misses. At 20 ms
exit RTT, P95 fell by 28.05%, 27.87% and 27.97%. At 40 ms the reductions
were 32.79%, 32.83% and 32.83%. Savings track two exit round trips.
The access RTT plus three remaining exit exchanges (authentication,
CONNECT and echo) account for about 100 and 160 ms respectively.
Given those serial dependencies, the corresponding stock medians
allow roughly 1.42x and 1.51x at best by removing setup alone.

In the separate fault run all 12 deliberately closed spares were
discarded. There were 14 misses including ordinary cold misses. P95
returned to 142.22 ms. This tests a visible close before checkout,
not silent loss or a failure after handoff.

The mean combined CPU cost per trial including the Python process rose
from 0.446 to 0.583 s at 20 ms and 0.440 to 0.638 s at 40 ms. The
driver includes the synthetic target and traffic generator. These
numbers cannot be extrapolated to production. The extra relay copies
payloads and adds a thread per active stream. Idle preparation also
costs one unused connection at the end of each clean candidate.

Keep the implementation in the lab. The 40 ms case meets the numeric
threshold for this full-echo metric only. It does not establish a
production first-byte gain, resource parity or 30-minute stability.
The next design should transfer exclusive ownership inside the outbound
dialer to eliminate the second data path, with a separate bound per
fixed route and no authenticated socket reuse. Repeat under burst and
idle traffic before considering a soak. Roll back by selecting stock
or leaving the reserve mode unset. No live changes require reversal.
