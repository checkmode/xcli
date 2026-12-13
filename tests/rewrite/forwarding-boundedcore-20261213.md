# Standalone Hysteria2 inbound sender, 2026-12-13

## Deployment scope

Project baseline 7504db7. The [initial inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa. A read-only
recheck found xray-gateway-core active with Xray 26.10.21 1b1647c,
Go 1.27.3 and a matching config path. On disk, one Hysteria inbound
has force-brutal at `60 mbps` and loss compensation enabled by default.
The [sender meter](benchmark_edge.md#independent-pacing-ceiling-and-recovery-step)
confirmed a decimal target of 62.91456 Mbps for that setting.
Thirteen WebSocket and one TCP inbound do not use this code path.
Counts of listeners say nothing about their traffic shares. No public
path, production account, provider connection or live performance
was tested. No live settings, binaries or services were changed.

[Build and rollback](../../rewrite/core/README.md) at ace16b8.
The opt-in candidate uses Go 1.27.5 and the same Xray source revision.
It excludes the experimental SOCKS preparation and receive-window
changes. Use an unchanged client. Each SOCKS request establishes its
own authenticated exit connection. The control and treatment run the
same candidate binary with XCLI_HY2_PACING unset and bounded respectively.
This isolates pacing but does not compare the actual production build.
SHA-256 `41ecca6fdd70db65109749027c8005cc7664a94cfd559e74dddced98b8620777`.
The executable and archive rebuilt byte identically from main.
The Go race and differential tests and 159 Python tests passed.

## Reproduction

Use [the isolated Linux runner](benchmark_edge.md) with a stock client
and a separate candidate on a dedicated test host. For example, after
exporting XRAY and BENCH_TRIAL_SERVER as absolute paths to the stock
and candidate executables, run from the repository root.

```sh
set -eu
digest=$(sha256sum "$BENCH_TRIAL_SERVER" | cut -d' ' -f1)
for mode in step weak steady stock bounded; do
    sh tests/rewrite/benchmark_edge.sh "dial-hy2-core-$mode" > "$mode.jsonl"
    python3 -B tests/rewrite/check_wave.py "core-$mode" "$mode.jsonl" "$digest"
done
```

The five series overlapped in separate private loopback namespaces
on dmit-la with low CPU weight. Host scheduling is shared. Each short
profile used six new processes in AB BA AB order. The two continuous
runs each used one session across 45 consecutive 40 s windows.
Each window includes 72 new application opens over warm QUIC during
download, 160 persistent echoes and one 64 MiB transfer per direction.
Both legs add 40 ms RTT each. Downstream capacity starts at 100 Mbps
and steps to 35/100/25/100 at 2/4/6/8 s. Weak adds 0.25% access loss
per direction. Steady stays at 100 Mbps without added loss. Both long
runs use the step profile without added loss.

## Measurements

Local open to first byte in ms, pooled over 216 or 3,240 samples per
row. Median whole-transfer payload Mbps and middle 32 MiB download
Mbps. CPU sums client and core seconds, median per short run or total
per long session. RSS is peak sampled sum. Drops are downstream queue
drops, distinct from application failures.

Profile | Mode | P50 | P95 | P99 | Over 500 ms | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | stock | 338.528 | 1686.262 | 2156.831 | 87 | 49.864 | 53.393 | 87.783 | 4.56 | 102.57 | 9775
step | bounded | 242.261 | 265.291 | 309.165 | 0 | 49.038 | 43.457 | 87.68 | 4.74 | 79.31 | 0
weak | stock | 374.72 | 1722.91 | 2054.869 | 89 | 49.544 | 52.56 | 91.209 | 4.65 | 105.9 | 10174
weak | bounded | 242.165 | 263.727 | 311.513 | 0 | 48.233 | 43.051 | 90.674 | 4.72 | 80.14 | 314
steady | stock | 241.831 | 242.971 | 243.261 | 0 | 59.146 | 61.722 | 91.246 | 4.77 | 79.62 | 0
steady | bounded | 241.771 | 242.899 | 244.724 | 0 | 59.146 | 61.722 | 91.265 | 4.63 | 80.05 | 0
30 min | stock | 375.784 | 1636.756 | 2202.83 | 1335 | 49.519 | 52.541 | 89.873 | 214.24 | 112.41 | 144963
30 min | bounded | 242.381 | 263.706 | 313.306 | 0 | 48.825 | 43.441 | 89.881 | 216.31 | 86.34 | 0

Profile | P95 reduction % | Down change % | Up change %
---|---|---|---
step | 84.85, 85.63, 83.05 | -0.01, -1.66, -2.73 | 0.04, -0.14, -0.14
weak | 84.92, 84.34, 85.21 | -2.77, -1.29, -2.65 | -3.88, -0.32, -0.27
steady | -0.18, -0.18, 0.17 | -0.03, 0.01, 0.0 | 0.05, 0.16, 0.02

## Decision

Eligible for a separate opt-in canary after checking the operator's
rate policy. The sender can briefly target 125% of the configured
rate after underuse. The switch is process-wide for eligible listeners.
Use a separate process to limit exposure. Retain the stock path for
rollback. Verify multi-user fairness, actual client compatibility,
rate accounting and the prevalence of congestion before wider rollout.

All five commands exited zero. The sessions lasted 1803.698 and
1803.707 s and both finished with 8 client and 7 core descriptors.
Across all 108 windows, 7,776 new exchanges, 17,280 persistent echoes
and 216 transfers passed validation without observed disconnects.
Run SHA256SUMS verification and sh verify.sh in the evidence bundle
to regenerate these tables.

Under repeated capacity drops P95 fell 83.89% (6.21x) and download
echo P95 fell from 613.411 to 103.343 ms. CPU rose 0.97%. Whole
download goodput fell 1.40%, middle download fell 17.32%. Upload
was essentially unchanged in the long runs, though one weak pair
lost 3.88%. Steady links showed negligible P95 benefit.
The earlier [prepared exit result](forwarding-stage-20261213.md)
has a different request path. Do not combine the ratios.
A 100x P95 target of 16.37 ms is below the 80 ms path RTT alone.
A 100x download target of 4.95 Gbps exceeds the 100 Mbps link cap.
No public speedup has been measured.
