# Grouped Hysteria2 arrivals at a fixed exit, 2026-12-13

## Scope

XCLI reference 7504db7, round start 532a6d5, fixture 58214ad.
[Reproduction](benchmark_edge.md#overlap-and-arrival-groups) and
[prior stock and one-slot trials](forwarding-hy2-20261213.md).
The last read-only inventory identified dmit-la release
rust-user-connections-7faiuhqa and Xray 26.10.21 1b1647c (Go 1.27.3).
These tests used an unmodified Xray client and temporary server
binaries on isolated loopback in private network namespaces on that
host. The synthetic exit and destination never reached a provider.
There was no production traffic measurement, restart or rollout.

All trials used 40 ms access RTT, 40 ms exit RTT, 60 Mbps force-brutal
and no imposed loss except where specified. A request can take one
idle TCP socket after SOCKS method selection. Authentication and
CONNECT run for every request. No authenticated connection, payload
or target decision is handed to another request. Each outbound owns
its reserve. The experiment is guarded by a synthetic destination,
loopback SOCKS port and explicit test mode. Idle expiry is one second.

## Policy

The adaptive variant counts a group once within 100 ms of its first
arrival. Start with one slot. A new group within one second raises
the cap to four. One gap of at least a second reduces it to one, two
such gaps in a row suspend preparation. These thresholds are test
parameters. Existing spares expire normally. A request consumes the
oldest healthy spare and permits at most one new background fill,
including on a miss. An expired or closed candidate is discarded and
the next is checked before falling back to the foreground dial.
There is no retry of application data. The race detector passed the
SOCKS tests including exclusive checkout, stale fallback and cooldown.
A socket may still close after checkout.

## Sparse and bursty arrivals

Three schedules (17, 43, 77), rotated policy order, 494 verified short
exchanges per policy. No bulk or heartbeat priming. Latencies in ms
are pooled nearest ranks, including cold starts. Each policy had
exactly 12 samples above 300 ms, all in the first four requests of
each fresh process. A reserve built on demand cannot help that group.

| Policy | Hits | Unused preparations | Total exit dials | Mean | P50 | P95 | P99 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Single | 226 | 62 | 556 | 206.997 | 241.301 | 242.070 | 330.548 |
| Eager up to four | 297 | 197 | 691 | 195.448 | 161.495 | 242.042 | 329.336 |
| Adaptive | 275 | 51 | 545 | 199.037 | 161.617 | 242.068 | 329.889 |

Adaptive discarded 74.1% fewer preparations than eager and made
21.1% fewer total dials, at a 3.59 ms mean latency cost. Against
single it saved 11 dials and 7.96 ms on average. In the widely spaced
quadruplets it wasted 6 preparations versus 24 single and 96 eager.
In the variable phase it served only 10 hits versus 16 single and 21
eager. A recent quiet period can therefore hurt the next irregular
burst. Overall P95 did not improve on this workload.

## Mixed short comparisons

Each row below is a fresh 30-second run with 120 independent short
requests, six alternating 1 MiB transfers and 30 heartbeats on one
connection opened first. Together counts short first bytes above
200 ms among the six starts scheduled with a transfer. Other counts
the same among 114 remaining starts. First byte is timed from the
local socket open and the complete echo is validated. Down and up
are payload Mbps over active transfer time including setup. All
short comparisons use mapped counters on the same binary in AB BA AB
order. Loss is unseeded 0.25% on the access leg in both directions.
Cut shuts down every tenth preparation independently in each slot.

| Case | Policy | P50 | P95 | P99 | Together | Other | Down | Up | CPU-s | RSS-MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Clean | single | 161.148 | 161.668 | 241.345 | 3 | 0 | 18.231 | 18.196 | 0.49 | 76.45 |
| Clean | adaptive | 161.254 | 161.623 | 161.792 | 0 | 0 | 18.172 | 20.597 | 0.5 | 75.55 |
| Clean | adaptive | 161.152 | 161.514 | 161.583 | 1 | 0 | 19.35 | 20.582 | 0.48 | 75.79 |
| Clean | single | 161.124 | 161.6 | 241.519 | 2 | 0 | 18.221 | 17.183 | 0.53 | 76.39 |
| Clean | single | 161.245 | 161.761 | 241.36 | 2 | 0 | 17.221 | 18.193 | 0.52 | 76.48 |
| Clean | adaptive | 161.207 | 161.582 | 161.791 | 1 | 0 | 19.351 | 20.576 | 0.49 | 75.84 |
| Loss | single | 161.036 | 161.415 | 228.285 | 1 | 1 | 17.228 | 17.19 | 0.46 | 75.89 |
| Loss | adaptive | 161.14 | 161.607 | 161.864 | 0 | 0 | 18.224 | 20.563 | 0.48 | 75.98 |
| Loss | adaptive | 161.149 | 161.458 | 161.616 | 0 | 0 | 18.179 | 20.595 | 0.48 | 76.18 |
| Loss | single | 161.134 | 161.843 | 241.595 | 4 | 1 | 19.36 | 18.195 | 0.49 | 75.61 |
| Loss | single | 161.018 | 161.526 | 161.8 | 1 | 0 | 15.999 | 18.193 | 0.45 | 76.15 |
| Loss | adaptive | 161.044 | 161.531 | 161.644 | 0 | 0 | 17.821 | 20.606 | 0.43 | 76.08 |
| Cut | single | 161.109 | 241.524 | 241.678 | 2 | 12 | 18.232 | 17.195 | 0.47 | 76.21 |
| Cut | adaptive | 161.141 | 241.32 | 242.089 | 2 | 6 | 16.322 | 19.311 | 0.46 | 75.58 |
| Cut | adaptive | 161.063 | 161.746 | 241.685 | 0 | 6 | 16.331 | 17.196 | 0.43 | 76.74 |
| Cut | single | 161.099 | 241.415 | 241.874 | 4 | 12 | 18.231 | 19.329 | 0.47 | 76.06 |
| Cut | single | 161.069 | 241.533 | 241.698 | 4 | 12 | 18.227 | 19.321 | 0.48 | 75.85 |
| Cut | adaptive | 161.083 | 241.495 | 241.728 | 4 | 6 | 17.225 | 20.582 | 0.5 | 76.23 |

On clean runs the upper tail improved in all three comparisons,
with little change at P95. Under loss, two single runs showed slow
P99 and one was already fast. With cuts, all 72 injected closures
across both policies were accounted for as stale and all 720 short
exchanges, 36 transfers and 180 heartbeats completed. Adaptive P95
still rose to about 241 ms in two of three fault runs. This tests
closed spares before checkout only.

## Thirty-minute mixed comparisons

Each run has 7,200 short requests, 360 transfers (180 MiB each way)
and 1,800 heartbeats. The network namespaces were separate but runs
overlapped each other and some short trials on the same host. There
is one long observation per arm. Compare within each meter only.
Append uses two builds. Mapped holds the binary and implementation
constant, changing only admission. CPU seconds and sampled peak
summed RSS cover client plus core, excluding the Python fixture.
RSS may double count shared pages and miss peaks. Together and
Other denominators are 360 and 6,840 respectively.

| Meter | Policy | P50 | P95 | P99 | Together | Other | Down | Up | CPU-s | RSS-MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| append | one | 161.243 | 161.76 | 241.705 | 162 | 0 | 17.606 | 18.511 | 28.5 | 84.13 |
| append | four | 161.201 | 161.67 | 161.925 | 0 | 0 | 19.327 | 20.577 | 28.29 | 83.95 |
| mapped | single | 161.111 | 161.743 | 241.61 | 175 | 0 | 17.827 | 18.515 | 27.69 | 84.05 |
| mapped | adaptive | 161.138 | 161.602 | 161.869 | 0 | 0 | 19.329 | 20.581 | 27.05 | 83.88 |

| Meter | Policy | Misses | Stale | Scheduled-P99 | Peak-heartbeat-ms | Core-CPU-s | Peak-core-FDs | Final-core-FDs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| append | one | 361 | 0 | 241.933 | 83.565 | 16.22 | 16 | 16 |
| append | four | 2 | 0 | 162.138 | 82.73 | 16.23 | 17 | 17 |
| mapped | single | 361 | 0 | 241.817 | 82.386 | 15.29 | 16 | 16 |
| mapped | adaptive | 2 | 0 | 162.062 | 82.386 | 15.03 | 17 | 17 |

Slow simultaneous starts per consecutive five-minute interval (60 opportunities each), with sampled median summed RSS in MiB over the same windows.

- append one — [24, 28, 25, 33, 32, 20], RSS [81.19, 81.5, 82.89, 82.95, 83.49, 84.01]
- append four — [0, 0, 0, 0, 0, 0], RSS [82.15, 82.81, 83.05, 82.7, 83.32, 82.9]
- mapped single — [27, 32, 34, 27, 24, 31], RSS [81.54, 82.37, 82.88, 83.11, 83.62, 83.61]
- mapped adaptive — [0, 0, 0, 0, 0, 0], RSS [81.33, 82.2, 83.13, 83.33, 83.45, 82.61]

## Decision and rollback

All four long runs completed without failed checks, dropped
heartbeats, failed preparations or observed throttling. In the
same-binary comparison, overall P99 fell 33.0%, P95 fell 0.09%,
active download rose 8.4% and upload rose 11.2%. The core used
one more sampled descriptor. Scheduled latency includes dispatch lag
and shows the same P99 change. The effect persisted across six
windows of one run. Those windows are not independent repetitions.
No claim of long-term memory stability follows from half an hour.

Retain the grouped policy as a lab candidate for overlapping traffic.
The single-slot improvement over stock was measured separately in
the prior round. Do not compound these percentages. The incremental
gain here is at P99. The observed 1.49x P99 speedup remains far from
100x. A 2.42 ms target is below even one simulated 40 ms access RTT.
The next independent question is whether cold first bursts can be
improved without speculative connections to an idle provider.
Actual provider idle limits, quotas and public network performance
remain unverified. Use an ordinary mode without a trial server to
roll back the fixture. No live configuration, account, routing, DNS
or subscription changes were made.

## Linux amd64 SHA-256

Go 1.27.5. The grouped binary matched on repeat compilation.

- Append one `90189e70e67056fffea3b83593fc743b5f6f6f0cb0cfafdd96026c926db149e1`
- Append four `ea8f679d12582b3b0e543e91f2bfe2ba6573fa95c65e5a53cddb9987731ca224`
- Mapped grouped `0556d9be3e2293a0e581b7a63560aa29184ce46dff87c2b53920c673e51a656c`
