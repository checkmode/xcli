# Ledger with compensation enabled, continuous comparison, 2026-12-13

Reference main 7504db7. [Short study and controller](forwarding-ledger-20261213.md).
The runner at 0925b31 uses the same Go 1.27.5 Linux amd64 binary,
SHA-256
`d941f8bb167cc095bee0a04d96686f3eabe0c3b18de406c951df9e256ceae690`.

The earlier read-only dmit-la inventory recorded rust-user-connections-7faiuhqa
with Xray 26.10.21 at 1b1647c. This comparison uses three overlapping
temporary loopback-only namespaces on the same host, synthetic endpoints,
the original client and a prepared SOCKS exit throughout. No production
traffic, configuration or service was involved. The stock arm refers to
the sender only. All three keep compensation enabled. Trace output is off.

[Procedure](benchmark_edge.md#ledger-sender-and-compensated-stability).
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
stock | 1803.704 | 309.541 | 1588.31 | 2102.555 | 1031 | 49.554 | 89.88 | 146269 | 205.5 | 111.64 | 100.16 | 103.08 | 8–8 | 7–7
rapid | 1803.695 | 161.919 | 213.552 | 241.752 | 0 | 46.117 | 89.877 | 0 | 209.5 | 86.32 | 84.65 | 85.51 | 8–8 | 7–7
ledger | 1803.693 | 161.968 | 213.678 | 266.437 | 0 | 48.755 | 89.875 | 0 | 206.49 | 86.38 | 84.91 | 86.12 | 8–8 | 7–7

## Transition diagnostics

The verifier identifies the last fresh open before each actual tc
change starts and checks when its reply arrives. The 48th probe is
scheduled for 5.9375 s, immediately before the second reduction.
Other here excludes all four last-before-change probes per window.
The 245 ms threshold was selected after inspecting interim results.
All probes remain in the overall percentiles.

Sender | Probe 48 P50 | P95 | P99 | Replies after change | Over 245 ms at 48 | Over 245 ms elsewhere | Other P99
---|---:|---:|---:|---:|---:|---:|---:
stock | 312.942 | 320.22 | 322.975 | 45 | 45 | 1677 | 2132.189
rapid | 238.39 | 251.727 | 252.698 | 45 | 9 | 0 | 241.675
ledger | 268.094 | 274.027 | 284.333 | 45 | 45 | 0 | 241.545

## Ledger changes

Positive P95 reduction is better. Other columns show signed changes.
Windows share history. Use the rotated short comparisons for
independent replication.

Baseline | P95 reduction | P99 change ms | Down | Up | CPU | Peak RSS
---|---:|---:|---:|---:|---:|---:
stock | 86.55% | -1836.118 | -1.61% | -0.01% | +0.48% | -22.63%
rapid | -0.06% | 24.685 | +5.72% | -0.00% | -1.44% | +0.07%

## Interpretation and scope

Each arm finished with zero failed application opens, no sentinel
reconnects, 7,200 verified sentinel replies, 3,240 fresh replies and
2,880 MiB in each direction. Each recorded 3,331 authenticated opens
on 3,377 accepts, 3,152 hits, 179 misses, 46 expired slots, zero cuts
and zero preparation failures. Sampled descriptor counts were stable.
The short narrow and fixed upload observations remain open. This
long workload used only the compensated step profile.

The completed runs confirm the earlier observation. All 45 Ledger
opens above 245 ms occurred at the second capacity drop. The previous
window's higher pacing target may leave additional unacknowledged
bytes as the bottleneck contracts. This run cannot distinguish that
effect from other causes. Test the same pacing policy with a smaller
flight limit. Both candidates keep the P95 gain. Rapid still has
lower P99, while Ledger recovers most of the goodput difference.
The stock-to-Ledger P95 ratio of 7.43x applies to this loaded
synthetic path. It cannot be extrapolated to an Internet connection.

The first SSH-bound collection ended early with 40 stock, 41 Rapid
and 39 Ledger windows. Those files are preserved separately as
interrupted samples. No windows were spliced. The first detached
launcher missed its runtime directory before any trial started.
The successful retry ran all three fresh arms in a transient unit
independent of SSH with staggered starts. Each benchmark still had
its own private network and resource limits. Shared CPU scheduling
can affect results. All three returned exit status zero. Verification
uses check_ledger.py from 0e31631. Drop the laboratory overlay
to revert. There was no deployment.
