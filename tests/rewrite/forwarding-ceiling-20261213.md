# Capped recovery against the standalone sender, 2026-12-13

## Decision

Keep [Bounded](forwarding-boundedcore-20261213.md) as the opt-in
candidate. Do not ship Ceiling. Across all six pairs with changing
bandwidth, its download goodput fell 4.68–6.46% and first-byte P95
increased 4.70–9.23%. Limiting the pacer target is useful for evaluating
rate policies, but this variant also accelerates the clean recovery
step. The comparison cannot attribute the regression to either change
alone. A single-factor control should remove only the pacing premium.

## Reproduction and scope

Reference main 7504db7, [lab procedure](benchmark_edge.md#capped-recovery-on-standalone-hysteria2)
at ea21923. Go 1.27.5 race tests, 161 Python tests and a byte-identical
rebuild from main passed. Linux amd64 trial SHA-256
`daf1d29e6129aba25dfc0f7f8c647de3b8e44cf1b2ea69bf452bb211fe7688f7`.
The initial attempt stopped at the first Ceiling window because
flow_step.py did not recognize the mode. Three unpaired baseline
rows were discarded. After adding the mode and testing the isolation
guard, all three complete series exited zero. Recompute the tables
from the evidence archive with sh verify.sh after verifying SHA256SUMS.

On dmit-la the three series overlapped in private loopback networks
with shared scheduling. Each used three independent pairs in AB BA AB
order, original client, separate synthetic authenticated SOCKS connections,
40 ms access and 40 ms exit RTT. The 100 Mbps downstream cap changes
to 35/100/25/100 at 2/4/6/8 seconds. Weak adds 0.25% loss on each access
direction. Steady stays at 100 Mbps without added loss. No public
traffic, production service changes or real providers were involved.

## Results

Each arm pools 216 first-byte samples over warm QUIC in ms. Across
18 runs the validator checked 1,296 fresh replies, 2,880 persistent
echoes and 36 transfers of 64 MiB. Down and up are median whole
transfer Mbps. Middle down covers the middle 32 MiB. CPU is median
combined client and core seconds, RSS is peak sampled sum and drops
are downstream queue drops. Peak 8 MiB is median fastest application
delivery in Mbps across contiguous 32-chunk intervals. Chunks after
recovery counts completed 256 KiB chunks in the first second after
each restoration. The final table groups requests by scheduled phase.

Profile | Mode | P50 | P95 | P99 | Over 500 ms | Down | Middle down | Up | CPU s | RSS MiB | Drops | Peak 8 MiB | Chunks after recovery
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | bounded | 242.245 | 264.999 | 311.687 | 0 | 48.827 | 43.723 | 87.7 | 4.97 | 79.45 | 0 | 76.992 | 26/22
step | ceiling | 242.252 | 284.564 | 294.623 | 0 | 46.221 | 41.947 | 87.776 | 4.71 | 78.85 | 0 | 61.842 | 25/24
weak | bounded | 242.369 | 269.513 | 312.699 | 0 | 49.005 | 43.868 | 90.838 | 4.87 | 79.79 | 313 | 79.266 | 25/23
weak | ceiling | 242.304 | 284.896 | 307.862 | 0 | 46.305 | 42.451 | 87.735 | 4.88 | 80.01 | 319 | 63.872 | 26/23
steady | bounded | 241.808 | 242.952 | 244.152 | 0 | 59.141 | 61.713 | 91.286 | 4.96 | 79.88 | 0 | 61.835 | -
steady | ceiling | 241.754 | 242.837 | 243.139 | 0 | 59.148 | 61.734 | 91.252 | 4.69 | 80.89 | 0 | 61.843 | -

Profile | P95 reduction % | Down change % | Up change %
---|---|---|---
step | -7.37, -6.64, -8.52 | -6.46, -5.34, -5.05 | -0.01, -0.02, 0.19
weak | -4.7, -5.33, -9.23 | -5.51, -4.68, -6.23 | -3.83, 0.42, 0.06
steady | 0.16, -0.04, -0.09 | 0.04, 0.01, 0.0 | -0.05, 0.01, -0.11

P95 ms | Mode | Initial | Drop 1 | Restore 1 | Drop 2 | Restore 2
---|---|---:|---:|---:|---:|---:
step | bounded | 270.79 | 263.515 | 311.687 | 263.43 | 242.153
step | ceiling | 269.665 | 263.899 | 294.623 | 286.087 | 242.811
weak | bounded | 269.513 | 263.98 | 312.699 | 263.56 | 242.755
weak | ceiling | 270.752 | 266.257 | 307.862 | 287.81 | 242.991

The second 25 Mbps interval accounts for the clearest tail regression,
even though the first recovery P95 improved. Both steady arms delivered
roughly 59.14 Mbps over the full transfer. The [sender meter](benchmark_edge.md#independent-pacing-ceiling-and-recovery-step)
confirmed that Xray parses `60 mbps` as 62.91456 decimal Mbps.
The weak capped arm delivered its fastest 8 MiB at a median
63.872 Mbps. These client timestamps
do not measure wire pacing. A hard limit requires a defined averaging
interval and server-side byte counters. No rollout or rollback is needed.
Use the unchanged standalone binary to omit this trial.
