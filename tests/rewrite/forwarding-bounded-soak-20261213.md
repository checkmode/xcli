# Bounded recovery with compensation enabled, continuous comparison, 2026-12-13

Reference main 7504db7. [Short study and controller](forwarding-bounded-20261213.md).
The runner at 6a36fa1 uses the 3d0d55d Go 1.27.5 Linux amd64 binary,
SHA-256
`c512555fa7b47e4c3be7f40590b0c6891bec2d259bfe680db3d65ea2c140a281`.

The earlier read-only dmit-la inventory recorded rust-user-connections-7faiuhqa
with Xray 26.10.21 at 1b1647c. This comparison uses three overlapping
temporary loopback-only namespaces on the same host, synthetic endpoints,
the original client and a prepared SOCKS exit throughout. No production
traffic, configuration or service was involved. The stock arm refers to
the sender only. All three keep compensation enabled. Trace output is off.

[Procedure](benchmark_edge.md#sustained-flight-bounds).
Each sender runs one continuous QUIC workload of 45 consecutive 40 s
windows with idle gaps and one persistent sentinel. Each window carries
64 MiB down from t=0 and 64 MiB up from t=20 s, 160 sentinel echoes
and 72 fresh opens during download. Access and exit each have 40 ms
simulated RTT. Downstream capacity starts at 100 Mbps and changes to
35, 100, 25 and 100 at 2, 4, 6 and 8 seconds. No injected random loss.

## Service and resources

Pooled first-byte times from local TCP open to first reply in ms.
Slow counts replies over 500 ms. Down/up are median full-transfer Mbps.
Drops are downstream queue drops, which can be recovered by QUIC.
CPU sums client and server process seconds. RSS is the sampled peak
sum in MiB. Early and late are medians of the first and last five
window peaks. FD ranges are last sampled counts per window.

Sender | Seconds | P50 | P95 | P99 | Slow | Down | Up | Drops | CPU | RSS | Early | Late | Client FD | Core FD
---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
stock | 1803.706 | 293.282 | 1568.244 | 2133.081 | 1037 | 49.582 | 89.878 | 141571 | 206.82 | 108.56 | 99.72 | 104.56 | 8–8 | 7–7
ledger | 1803.701 | 161.966 | 213.728 | 265.256 | 0 | 49.227 | 89.876 | 0 | 209.33 | 86.03 | 83.96 | 84.18 | 8–8 | 7–7
bounded | 1803.701 | 161.989 | 213.773 | 241.673 | 0 | 48.781 | 89.873 | 0 | 206.82 | 86.21 | 85.34 | 85.68 | 8–8 | 7–7

## Transition diagnostics

The verifier identifies the last fresh open before each actual tc
change starts and checks when its reply arrives. The 48th probe is
scheduled for 5.9375 s, immediately before the second reduction.
Other here excludes all four last-before-change probes per window.
The 245 ms threshold came from the prior Ledger study.
All probes remain in the overall percentiles.

Sender | Probe 48 P50 | P95 | P99 | Replies after change | Over 245 ms at 48 | Over 245 ms elsewhere | Other P99
---|---:|---:|---:|---:|---:|---:|---:
stock | 311.65 | 320.01 | 321.371 | 45 | 45 | 1650 | 2162.002
ledger | 267.716 | 276.933 | 283.709 | 45 | 45 | 0 | 241.733
bounded | 240.906 | 251.874 | 252.032 | 45 | 12 | 0 | 241.508

## Bounded changes

Positive P95 reduction is better. Other columns show signed changes.
Windows share history. Use the rotated short comparisons for
independent replication.

Baseline | P95 reduction | P99 change ms | Down | Up | CPU | Peak RSS
---|---:|---:|---:|---:|---:|---:
stock | 86.37% | -1891.408 | -1.62% | -0.01% | +0.00% | -20.59%
ledger | -0.02% | -23.583 | -0.91% | -0.00% | -1.20% | +0.21%

## Continuity and cost

Each arm returned exit code zero, completed 2,880 MiB in each
direction and verified 7,200 persistent echoes and 3,240 fresh
responses. All three recorded 3,331 authenticated opens, 3,152
prepared hits, 179 misses and 46 stale slots on 3,377 accepts.
There were no preparation failures or cuts. The local copies matched
all three remote SHA-256 digests. Sampled FD counts stayed flat.
Each arm started seven seconds after the previous one. They shared
host scheduling throughout, so small CPU differences are uncertain.

During active downloads, P99 of persistent echo latency fell from
1,609.058 ms with stock to 202.959 ms with Ledger and 170.316 ms
with bounded. This measures actual send to reply. The separate
fresh request measure includes local connection setup. All 45
last opens before the second reduction crossed the change in each
arm. Bounded reduced the count above 245 ms from 45 to 12 against
Ledger. These are repeated observations on one connection.

## Sensitivity to access RTT

[Procedure](benchmark_edge.md#access-delay-sensitivity). The short
runs use the same executable with sender tracing on. Compare three
rotated triplets per RTT. Access is symmetric, with a further 40 ms
exit RTT in every case. The two new profiles ran concurrently after
the soak. The 40 ms data are the earlier 3d0d55d short trials, included
for context. Host scheduling and background load can differ across
campaigns. Compare within a row group. These short trials do not
establish endurance at the other delays.

Pooled local-open to first reply percentiles over 216 requests per
row, in ms. Idle is the median of the six per-phase idle echo
medians. Down and up are median effective Mbps. Drops sum the three
downstream queue counts. CPU is median process seconds and RSS is
peak sampled MiB. The final column gives all three latencies in ms
for the open due at 5.9375 s.

Access RTT | Sender | Idle | P50 | P95 | P99 | Down | Up | Drops | CPU | RSS | Probe 48
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---
20 | rapid | 60.528 | 142.239 | 149.115 | 221.371 | 46.782 | 89.739 | 0 | 4.73 | 82.61 | 186.95 / 187.75 / 186.2
20 | ledger | 60.55 | 142.224 | 148.619 | 221.311 | 49.703 | 93.147 | 0 | 4.8 | 82.39 | 203.04 / 198.69 / 202.55
20 | bounded | 60.523 | 142.284 | 148.496 | 221.646 | 49.622 | 89.745 | 0 | 4.79 | 82.81 | 184.97 / 185.91 / 184.96
40 | rapid | 80.472 | 161.896 | 184.058 | 251.043 | 45.88 | 87.789 | 0 | 4.98 | 78.82 | 251.84 / 251.04 / 251.16
40 | ledger | 80.473 | 161.997 | 192.547 | 284.196 | 49.297 | 87.782 | 0 | 4.75 | 81.02 | 285.26 / 284.6 / 284.2
40 | bounded | 80.468 | 161.932 | 184.418 | 251.003 | 48.853 | 87.769 | 0 | 4.87 | 79.23 | 251.79 / 251.0 / 251.11
60 | rapid | 100.523 | 182.026 | 255.306 | 314.92 | 46.15 | 85.45 | 0 | 4.73 | 83.2 | 317.27 / 314.92 / 316.29
60 | ledger | 100.523 | 181.938 | 255.776 | 364.694 | 48.383 | 85.443 | 0 | 4.76 | 82.43 | 365.38 / 364.69 / 365.44
60 | bounded | 100.535 | 181.802 | 256.344 | 315.89 | 48.762 | 85.47 | 0 | 4.68 | 80.43 | 316.57 / 315.89 / 315.98

Paired percent changes in chronological order for bounded.
Positive means better performance.

Access RTT | Baseline | P95 reduction | Download change | Upload change
---|---|---|---|---
20 | rapid | 1.11 / 0.1 / 0.27 | 5.05 / 7.06 / 6.07 | -0.02 / -0.05 / 0.01
20 | ledger | 0.15 / -0.15 / 0.33 | -0.25 / 0.62 / -0.98 | -0.02 / -0.04 / -3.66
40 | rapid | 1.77 / -0.27 / -0.89 | 6.55 / 5.09 / 6.8 | -0.14 / -0.02 / 4.17
40 | ledger | 5.69 / 3.22 / 3.86 | -0.84 / -2.2 / -0.83 | -0.13 / 0.04 / 4.08
60 | rapid | 0.43 / -1.03 / -0.41 | 5.66 / 6.46 / 6.09 | 0.64 / 0.02 / -0.52
60 | ledger | -0.09 / -1.22 / 0.41 | 0.95 / 1.69 / 0.49 | -4.43 / 0.03 / 0.03

## Interpretation and limits

Runner 674c25a validated all 18 new short trials and the previously
recorded 40 ms controls. Each of the nine matched bounded downloads
across the three RTTs beat Rapid by 5.05% to 7.06%. Against Ledger,
all nine second-drop probes finished sooner, but this was not always
the request setting P99. At 20 ms the first fresh request was the
slowest in all three bounded runs (221.65 to 221.70 ms). The second
drop probe improved by 12.78 to 18.07 ms, yet pooled P99 was 0.335 ms
higher than Ledger. At 60 ms the second drop still dominated and
pooled P99 fell by 48.804 ms. P95 changed little at 20 and 60 ms.
The 20 ms upload median fell from 93.147 to 89.745 Mbps relative to
Ledger. Only one matched pair lost more than 0.05%, so repeat that
control before attributing a systematic effect to the sender.

Prefer bounded in this laboratory for workloads sensitive to delay
during capacity reductions. At 40 ms the sustained first-byte P95
ratio versus stock was 7.34x. Median download was 1.62% lower and
upload nearly unchanged. The latency gain has a small download cost.
A 100x P95 target of 15.68 ms would fall below one simulated access
RTT. The first-request delay at lower RTTs and independent users
sharing a bottleneck remain separate open questions.

Only the 40 ms workload ran for 30 minutes per sender. There was
no injected random loss here. The fixed exit used synthetic SOCKS
authentication and a stock client in isolated namespaces. No
production traffic or public provider was tested. The observations
do not establish a deployment benefit or cross-user fairness.
Omit the trial executable and choose the original mode to roll back.
No production service, routing, credentials, subscription or DNS
configuration changed.
