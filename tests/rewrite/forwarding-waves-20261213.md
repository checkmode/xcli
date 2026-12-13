# Fresh application connections under repeated contention, 2026-12-13

Reference 7504db7, round start 97b4cc6, lab implementation a2f3378.
[Reproduction and profiles](benchmark_edge.md#fresh-connections-during-repeated-hysteria2-capacity-changes).
The prior dmit-la inventory recorded rust-user-connections-7faiuhqa,
Xray 26.10.21 1b1647c and a 60 Mbps force-brutal server. The
experiment used a stock BBR client and a temporary overlay built
from that core revision. Both arms used the same server SHA-256
`b7b7a58fc1cf661df9bec9683fc0e3c159c92e4ca1203e87336cca2433171703`.
Rebuilding from local main produced an identical executable.

## Scope

Each trial ran in a separate loopback-only network namespace on
dmit-la with a synthetic authenticated SOCKS exit. No public path
or production endpoint was tested. The access and exit RTTs were
40 ms each. A persistent echo warmed Hysteria2, then each 40-second
run downloaded 64 MiB at zero and uploaded 64 MiB at 20 seconds.
During download the driver opened 72 independent TCP connections
at 8/s. Each received a checked eight-byte reply. First-byte time
runs from immediately before the local TCP open to the first reply
byte. This includes the new proxy stream and new SOCKS exit on an
already connected transport. It excludes initial QUIC setup, real
provider behavior, DNS and destination TLS.

Capacity started at 100 Mbps. The downlink fell to 35 Mbps at 2 s,
returned to 100 at 4 s, fell to 25 at 6 s and returned to 100 at
8 s. The final change command in each transition finished within
6.4 ms of schedule across the short trials. Steady omitted all
changes. Weak added random 0.25% access loss in both directions.
Fixed disabled stock compensation in both arms. Otherwise stock
may boost its pacer above the configured 60 Mbps after losses.
Adaptive and rapid bound their pacing rate at the configured value.
Flight retains the original pacer and applies only the adaptive
flight limit. Rapid increases the recovery step after two consecutive
low-delay samples with sufficient acknowledged data.

## Short runs

Each series used three fresh pairs in AB BA AB order. Series could
overlap on one host. Compare within each series. P50, P95 and P99
are pooled ms over 216 fresh opens per row. Slow counts opens over
500 ms. Down and up are median application Mbps including setup.
Drops is the total number of reported downlink queue drops across
three full trials including synthetic losses. CPU is median summed
Xray CPU seconds and RSS is the maximum sampled sum in MiB. Neither
includes the Python driver.

| Series | Arm | P50 | P95 | P99 | Slow | Down | Up | Drops | CPU | RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adaptive | stock | 378.197 | 1577.021 | 2041.47 | 90 | 49.741 | 87.7 | 9942 | 4.74 | 106.64 |
| adaptive | adaptive | 242.249 | 257.661 | 293.746 | 0 | 44.828 | 87.786 | 0 | 4.74 | 78.59 |
| flight | stock | 377.327 | 1766.285 | 2351.613 | 92 | 49.645 | 87.753 | 10682 | 4.56 | 108.19 |
| flight | flight | 242.996 | 256.464 | 294.378 | 0 | 45.621 | 87.693 | 0 | 4.8 | 80.65 |
| rapid | stock | 377.111 | 1656.071 | 1918.936 | 89 | 49.755 | 87.772 | 10251 | 4.7 | 100.84 |
| rapid | rapid | 242.512 | 264.161 | 295.612 | 0 | 46.195 | 87.765 | 0 | 5.15 | 79.66 |
| rapid-weak | stock | 375.748 | 1361.905 | 1890.781 | 93 | 49.486 | 87.692 | 9954 | 4.53 | 107.25 |
| rapid-weak | rapid | 242.244 | 262.799 | 295.032 | 0 | 45.75 | 90.95 | 338 | 4.79 | 80.72 |
| rapid-steady | stock | 241.76 | 242.695 | 243.136 | 0 | 59.146 | 91.261 | 0 | 4.86 | 79.75 |
| rapid-steady | rapid | 241.752 | 242.761 | 242.965 | 0 | 59.147 | 91.27 | 0 | 4.61 | 79.88 |
| rapid-fixed | stock | 329.035 | 1616.077 | 2063.783 | 85 | 46.709 | 91.256 | 9304 | 4.46 | 102.54 |
| rapid-fixed | rapid | 242.191 | 264.303 | 293.73 | 0 | 45.988 | 87.678 | 0 | 4.74 | 79.79 |

All 36 runs completed. They verified 2,592 fresh replies, 5,760
heartbeats and 2,304 MiB of bulk data in each direction. No observed
disconnects, byte mismatches or CPU throttles. Scheduling lag is
checked per request and retained in the per-run summaries.

| Series | Three paired P95 reductions (%) | Three paired download changes (%) |
|---|---|---|
| adaptive | 85.72, 81.64, 81.88 | -9.75, -10.04, -10.16 |
| flight | 85.07, 88.14, 85.44 | -8.13, -7.84, -8.11 |
| rapid | 83.59, 84.24, 84.02 | -7.37, -7.33, -6.89 |
| rapid-weak | 79.23, 80.56, 84.48 | -9.13, -6.46, -7.55 |
| rapid-steady | -0.14, -0.01, 0.05 | -0.01, 0.01, 0.00 |
| rapid-fixed | 84.00, 86.99, 78.55 | -1.27, -1.65, -2.01 |

## Decision

Changing the flight limit alone reproduced most of the latency
benefit. Faster recovery was associated with the smallest download
penalty among the three default-compensation candidates. They were
each paired with stock in separate series, so a direct ranking of
small differences is uncertain. With compensation disabled the
download gap narrowed. Two of three paired uploads still changed
by about -4%. Rapid also consumed 5.15 versus 4.70 CPU seconds in
its clean default comparison. Keep these tradeoffs visible.

Rapid improved pooled P95 by about 6.27x on the changing link.
On a steady link the arms were effectively tied. A 100x gain
over 1,656 ms would require 16.56 ms, less than even one simulated
access round trip. The result cannot be extrapolated to the public
Internet, different clients or a cold connection.

Keep the overlay confined to isolated testing. This round has no
production changes to roll back. Use an ordinary runner mode and
stock executable to omit the experiment.
