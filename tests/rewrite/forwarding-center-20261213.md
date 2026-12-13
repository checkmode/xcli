# Centering one lease under shifting demand, 2026-12-13

## Decision

Keep Center as a candidate for repeated bursts. [Forecast](forwarding-forecast-20261213.md)
predicts from the latest idle gap when it agrees with the one before
it. During the sustained timing shift, both profiles prepared only
five of fifteen upload heads. Adding 300 or 480 ms exceeded the
agreement tolerance once the regular boundary work was included.

The new policy retains up to four qualified intervals. It places the
midpoint of their minimum and maximum halfway through a one-second
lease. This minimizes the largest timing error over those observations.
An observed spread above 800 ms suppresses the timer. At least eight
successful checkouts and two intervals are required. The timer and
single socket budgets, per-outbound ownership and on-demand
authentication remain unchanged.

In six independent pairs Center prepared 18/18 shifted upload heads
versus 6/18. It saved about 80 ms at the two larger shifts. At 100 ms
both policies prepared all heads. Median head improvement over the
three later uploads per session was 31.5–31.9%. This comparison
deliberately uses the timing range that exposed the earlier failure.
It cannot establish out-of-sample effectiveness. Cold heads remained
above 240 ms. All-position P95 increased in three of six pairs.
Early upload pauses were 8 versus 9 clean and 9 versus 9 weak.
This evidence supports further testing only.

## Experiment

Project baseline main 7504db7, [historical dmit-la release inventory](forwarding-results-20261212.md)
rust-user-connections-7faiuhqa with Xray 26.10.21 at 1b1647c.
Both synthetic profiles ran in private loopback units with low CPU
weight on that host, sharing scheduling with the sustained trials.
No public path, production service, customer data or actual exit
provider was used. No production changes.

Use the [Forecast workload](forwarding-forecast-20261213.md) with
the original Hysteria2 clients, distinct authenticated synthetic
exits, 40 ms RTT per leg and stepped 100/35/100/25/100 Mbps
download. Upload capacity is 100 Mbps. Weak adds 0.25% loss per
access direction. AB BA AB compares three new process pairs per
profile. Extra quiet time before windows 2–4 rotates through
100/300/480, 300/480/100 and 480/100/300 ms. No change to the
active traffic schedule. The first request of each phase is due
at 30 ms. The initial upload has no injected shift.

All 10,368 fresh requests, 15,360 timed heartbeat replies and 96
bulk transfers completed. The checker reconciled listener counts,
preparation counters, stage times, measured delays and post-drain
snapshots. Total accepted sockets changed by zero clean and one
weak. All sessions settled at 24 descriptors across three processes.

## First peer request per upload

Four successive first-byte times in ms. Gain uses the median
of windows 2–4 in each arm. The initial upload precedes any change in spacing.
Prefix shows the distribution across all 160 requests in positions
1–40 per session. Prepared counts the first upload-phase requests
whose SOCKS method reached the exit before application dispatch.

| Link | Pair | Arm | First opens | Prepared | Prefix P50/P95/P99 | Dials | Unused |
|---|---|---|---|---|---|---|---|
| clean | 1 | forecast | 241.7/173.1/253.0/253.0 | 1 | 174.9/201.9/253.0 | 888 | 14 |
| clean | 1 | center | 241.4/173.3/173.1/172.9 | 3 | 176.2/197.4/241.4 | 888 | 14 |
| clean | 2 | center | 241.4/172.8/172.4/173.7 | 3 | 174.2/188.9/241.4 | 888 | 14 |
| clean | 2 | forecast | 241.7/253.2/254.7/173.2 | 1 | 173.7/186.0/253.2 | 888 | 14 |
| clean | 3 | forecast | 241.4/253.8/173.3/253.6 | 1 | 172.8/188.1/253.6 | 888 | 14 |
| clean | 3 | center | 241.5/173.2/172.4/173.6 | 3 | 172.6/186.9/241.5 | 888 | 14 |
| weak | 1 | forecast | 241.7/173.0/254.3/252.5 | 1 | 165.5/174.3/252.5 | 888 | 14 |
| weak | 1 | center | 241.5/173.2/172.6/171.8 | 3 | 164.8/175.1/244.5 | 890 | 16 |
| weak | 2 | center | 241.5/173.5/172.1/172.8 | 3 | 165.7/175.2/241.5 | 889 | 15 |
| weak | 2 | forecast | 242.0/254.7/253.4/172.7 | 1 | 169.4/193.5/254.7 | 891 | 17 |
| weak | 3 | forecast | 241.7/252.9/173.0/253.5 | 1 | 167.7/182.0/252.9 | 888 | 14 |
| weak | 3 | center | 242.6/172.7/173.2/173.4 | 3 | 166.4/179.3/247.1 | 889 | 15 |

## Pairwise effects

Center minus Forecast for the fixed prefix and all 288 upload
phase positions, in ms. Gain refers only to the three later heads.
All includes requests that arrive after payload completion.

| Link | Pair | Gain % | Prefix P95 | Prefix mean | All P95 | Extra dials |
|---|---|---|---|---|---|---|
| clean | 1 | 31.557 | -4.469 | 0.021 | -0.049 | 0 |
| clean | 2 | 31.744 | 2.855 | 0.687 | 5.674 | 0 |
| clean | 3 | 31.694 | -1.188 | -0.901 | 1.483 | 0 |
| weak | 1 | 31.632 | 0.743 | -0.581 | 1.193 | 2 |
| weak | 2 | 31.805 | -18.338 | -6.745 | -16.416 | -2 |
| weak | 3 | 31.51 | -2.732 | -0.985 | -2.266 | 1 |

## Stage decomposition

Medians in ms for the nine later upload heads per profile and arm.
Accept, method and auth are offsets from dispatch. CONNECT, payload
and reply are intervals from the previous milestone. Total includes
dispatch through first reply. Medians do not necessarily add up.

| Link | Arm | Accept | Method | Auth | CONNECT | Payload | Reply | Total |
|---|---|---|---|---|---|---|---|---|
| clean | forecast | 92.56 | 92.59 | 132.69 | 40.05 | 40.11 | 40.15 | 253.02 |
| clean | center | -133.80 | -133.79 | 52.74 | 40.06 | 40.14 | 40.15 | 173.14 |
| weak | forecast | 92.44 | 92.45 | 132.56 | 40.06 | 40.13 | 40.15 | 252.89 |
| weak | center | -134.17 | -134.14 | 52.38 | 40.10 | 40.13 | 40.17 | 172.79 |

## Transfer and process controls

Download and upload goodput in Mbps use four 64 MiB transfers per
direction divided by their summed durations. Bulk and peer P95
cover fresh download-phase opens in ms. CPU seconds and peak RSS
in MiB sum the core and two clients. Final FD count precedes drain.

| Link | Pair | Arm | Down | Up | Bulk P95 | Peer P95 | CPU | Peak | FDs |
|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | forecast | 49.05 | 90.18 | 198.306 | 173.596 | 19.4 | 122.87 | 24 |
| clean | 1 | center | 49.08 | 91.10 | 199.126 | 172.982 | 19.56 | 122.82 | 24 |
| clean | 2 | center | 49.28 | 90.18 | 199.267 | 172.82 | 20.29 | 122.61 | 24 |
| clean | 2 | forecast | 48.76 | 90.23 | 198.788 | 176.276 | 19.58 | 121.78 | 25 |
| clean | 3 | forecast | 48.96 | 91.10 | 199.243 | 174.199 | 19.2 | 122.82 | 24 |
| clean | 3 | center | 48.79 | 89.29 | 198.95 | 166.253 | 19.21 | 122.23 | 25 |
| weak | 1 | forecast | 48.85 | 91.90 | 199.408 | 175.767 | 19.82 | 122.73 | 24 |
| weak | 1 | center | 48.76 | 88.92 | 199.282 | 176.647 | 20.06 | 122.54 | 24 |
| weak | 2 | center | 48.59 | 89.95 | 199.957 | 172.711 | 20.09 | 122.69 | 24 |
| weak | 2 | forecast | 48.74 | 90.18 | 199.761 | 198.1 | 19.24 | 122.48 | 25 |
| weak | 3 | forecast | 49.05 | 89.14 | 210.328 | 175.628 | 19.74 | 122.86 | 24 |
| weak | 3 | center | 48.57 | 91.08 | 197.473 | 175.671 | 19.56 | 122.8 | 25 |

## Pooled checks

Each cell covers 480 prefix positions including the 12 upload
heads. Report P50/P95/P99 in ms, plus the number of uploads with
a pause over 100 ms between consecutive 256 KiB chunks through
16 MiB. Pooled percentiles do not establish independent repeats.

| Link | Arm | Prefix | Heads | Pauses | Dials |
|---|---|---|---|---|---|
| clean | forecast | 173.7/199.9/253.0 | 241.7/254.7/254.7 | 8 | 2664 |
| clean | center | 174.3/192.2/241.4 | 173.2/241.5/241.5 | 9 | 2664 |
| weak | forecast | 167.2/189.4/253.4 | 242.0/254.7/254.7 | 9 | 2667 |
| weak | center | 165.4/176.8/242.8 | 173.2/242.6/242.6 | 9 | 2668 |

## Spacing sensitivity

Count upload heads with method selection ahead of dispatch.
Three observations per spacing and policy. Report the median
first-byte time, range in ms and settled descriptor count
per session across all three processes.

| Link | Arm | Added ms | Prepared | Median | Range | Settled FDs |
|---|---|---|---|---|---|---|
| clean | forecast | 100 | 3 | 173.238 | 173.1–173.3 | 24/24/24 |
| clean | forecast | 300 | 0 | 253.222 | 253.0–253.6 | 24/24/24 |
| clean | forecast | 480 | 0 | 253.83 | 253.0–254.7 | 24/24/24 |
| clean | center | 100 | 3 | 173.281 | 172.4–173.7 | 24/24/24 |
| clean | center | 300 | 3 | 173.144 | 172.8–173.6 | 24/24/24 |
| clean | center | 480 | 3 | 172.86 | 172.4–173.2 | 24/24/24 |
| weak | forecast | 100 | 3 | 172.994 | 172.7–173.0 | 24/24/24 |
| weak | forecast | 300 | 0 | 254.276 | 253.5–254.7 | 24/24/24 |
| weak | forecast | 480 | 0 | 252.891 | 252.5–253.4 | 24/24/24 |
| weak | center | 100 | 3 | 173.171 | 172.8–173.2 | 24/24/24 |
| weak | center | 300 | 3 | 173.362 | 172.6–173.5 | 24/24/24 |
| weak | center | 480 | 3 | 172.076 | 171.8–172.7 | 24/24/24 |

## Reproduce and roll back

Follow [the centered lease procedure](benchmark_edge.md#centering-a-one-second-lease)
at 1d29438 with Xray 1b1647c and Go 1.27.5 linux/amd64. Build with
--pacing --meter --cohort --split-exit. SHA-256 matched on rebuild.

    735fa44b6741364b0e4aedb815052a3357f1a0f7fd76ef3b42f51c77c0d9722a

Run shasum -a 256 -c SHA256SUMS and sh verify.sh inside the extracted
bundle. The 158 Python tests and Go race checks for SOCKS and the
sender passed, including midpoint, sparse history, outlier rejection
and recovery tests. Use Forecast to restore the preceding policy or
discard the overlay. The running service does not use this build.
