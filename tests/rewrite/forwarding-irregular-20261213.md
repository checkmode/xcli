# Cadence under irregular demand and an idle exit close

2026-12-13, local main baseline 7504db7. The [previous inventory and
continuous trial](forwarding-cadence-20261213.md) identify the host
and engine. These are private loopback measurements on dmit-la.
Each arm uses the same Linux amd64 test core built at ff852b2,
an unchanged client, Hysteria2 and a synthetic authenticated SOCKS
exit. Both legs add 40 ms RTT. No injected loss or background bulk
load. The sender uses the ordinary joint fixture setting. No real
provider, production traffic or public network latency was measured.

## Results

Three fresh pairs per profile in AB BA AB order. Separate profiles
overlapped on one host. Each trial schedules 20 connections after
an ingress signal at -120 ms. Each row pools 60 first-byte durations
in ms from local request start. Counts are per trial and identical
across the three replicates. The nearest-rank P99 here is the maximum.

Profile | Policy | Mean | P50 | P95 | P99 | Hits | Stale | Exit accepts
---|---|---:|---:|---:|---:|---:|---:|---:
Jitter | Join | 225.823 | 241.824 | 242.381 | 242.479 | 4 | 8 | 28
Jitter | Cadence | 218.689 | 241.853 | 242.551 | 242.987 | 6 | 8 | 28
Absent follow-up | Join | 234.068 | 242.123 | 242.486 | 242.767 | 2 | 6 | 26
Absent follow-up | Cadence | 233.958 | 241.979 | 242.608 | 242.820 | 2 | 7 | 27
Idle close | Join | 218.021 | 241.979 | 242.588 | 242.951 | 6 | 7 | 27
Idle close | Cadence | 210.746 | 241.997 | 242.574 | 242.994 | 8 | 8 | 28

All 360 echoes verified. No failed preparations or CPU throttling.
Combined client and core CPU ranged from 0.07 to 0.10 seconds per
trial, sampled peak RSS from 70.54 to 71.19 MiB. Core descriptors
returned to six in every trial. These short trials measure neither
sustained throughput nor leak rates.

* Jitter. After a 1650 ms gap followed by a burst, the next 1400 ms
  gap qualified. Requests 14 and 15 took 176.76–177.22 and
  161.24–161.64 ms compared with 241.62–242.01 ms across both
  control positions. A 1900 ms gap fell outside tolerance.
  Mean latency fell 3.16%. P95 remained near 242 ms.
* Absent follow-up. Eight isolated requests split across two sequences
  exposed one extra unused connection per trial (+3.85% accepts).
  The predictor spent its hint once. It gained no hits.
* Idle close. In an initial six-run pilot all four startup requests
  arrived before the first setup completed. No history was retained
  and no predicted socket closed. We excluded this pilot from the
  fault comparison and moved request four to 180 ms in both arms.
  The exit closed one idle prediction per Cadence run at 3521.86
  to 3522.10 ms. Request ten at 3580 ms used a fresh connection
  in 242.05–242.99 ms versus 241.85–242.57 ms for Join. Requests
  18 and 19 benefited after relearning. This tests a close visible
  before checkout. A reset during authentication remains untested.

The checker distinguishes a pending join from a new dial by timing
the exit handler relative to local open. At these fixed delays an
in-progress join enters around +16 ms, a fresh dial around +81 ms.
The checker rejects the ambiguous 30–70 ms band excluding 70,
then reconciles the result with core counters and exit accepts.
These thresholds are specific to this fixture.

## Reproduce

Use the [isolated host and build instructions](benchmark_edge.md)
with the cohort, meter and pacing options. Run from tests/rewrite at
fd9bba2 using an empty output directory and the same binary digest.

```sh
set -eu
digest=60ce93064d1a2864e32d1d0d389fe2c9e8747fe328c8d72ad4ff4741a2ff332e
for mode in rhythm silent broken; do
    python3 -B run_edge_remote.py "$LAB" "dial-hy2-joint-$mode" --trial-server "$TRIAL" > "$mode.jsonl"
    python3 -B check_joint.py "$mode" "$digest" "$mode.jsonl" > "$mode.json"
done
```

Keep prediction experimental. The remaining slow first request after
idle dominates the tail. Seeding history earlier could also raise
the cost of sparse traffic. Evaluate both effects together. Revert
by selecting Join or discarding the temporary binary. The runner
cleans up its transient unit and test files. No deployment, account,
subscription, fixed exit or DNS settings changed.
