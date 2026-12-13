# Scoped HY2 with stratified upload offsets

The [fixed-time regression](forwarding-hy2-scoped-soak-20261214.md)
did not generalize to aggregate upload throughput in this small sample.
Every download still completed later with Bounded. Keep it experimental.

## Paired trials

[Procedure and analyzers](benchmark_edge.md#randomized-upload-pairs-and-server-recovery)
at 3fcb515. Baseline main 7504db7 with scoped sender 7e92496. Same
original Xray client and server hashes as the continuous run. Three
concurrent local offline Linux arm64 containers, each alternating modes
sequentially. No BBR logging or client instrumentation. The rate field
was added separately for a fourth diagnostic container after these
pairs started. One fresh 30-second run per mode and offset. Each includes
a 12 MiB indexed download at zero and a 12 MiB indexed upload at the
chosen second. Only the upload and its probes move. Simulated downstream
40 to 16 to 40 Mbps at seconds 1 and 4, 40 ms propagation RTT, FIFO,
no random loss or exit delay. No production or public endpoint.

Metric | Stock | Bounded
---|---:|---:
Download-slot probe P50 / P95 / P99 ms | 148.804 / 876.588 / 1319.062 | 48.413 / 83.569 / 97.206
Download-slot probes over 500 ms | 63 / 360 | 0 / 360
Aggregate download Mbps | 22.4130 | 20.2426
Aggregate upload Mbps | 35.2952 | 35.3543
Upload completion median / maximum ms | 2786.801 / 3007.176 | 2768.227 / 3018.650
Offsets above 2800 ms | 12, 13, 14 | 10, 13, 14
Server / client CPU seconds | 16.73 / 14.07 | 15.35 / 14.88
Server / client peak RSS MiB | 26.79 / 30.30 | 23.46 / 21.87

All 1080 scheduled short requests succeeded. All persistent heartbeats,
payload and final policy checks completed. Upload differences summed to
−42.927 ms in nine pairs. Of 512 possible paired sign patterns, 332
had at least that absolute sum. The +0.17% upload rate difference is
inconclusive. At offset 10 the candidate still took 249 ms longer,
at 12 stock took 248 ms longer. This is consistent with the earlier
[minimum timing study](forwarding-hy2-minimum-20261214.md). No individual
stall was attributed to BBR here. Timing sensitivity removes only the
offset 8 pair because stock shaper P99 was 7.006 ms. Remaining aggregate
upload rates were 35.1997 and 35.2281 Mbps. Download rates were 22.4143
and 20.1147 Mbps. Retain the full sample for the main comparison.

## Recovery

At second 4 the median completed block count was 91 vs 154 of 192.
At 4.5 seconds it was 192 vs 171. Application reads can arrive in bursts
after a transport stall. Block counts cannot estimate instantaneous
wire rate. The two slowest Bounded downloads also lost ground before
recovery, delivering only 15 and 13 blocks from seconds 3 to 4 versus
a typical 28–29. Both finished before upload. Their offset labels do
not explain those losses.

Three separate continuous diagnostic windows using the same stock client
and a rate-logging Bounded build (SHA-256
f1e5d95df368fe7aec4aafab209705129500f9241c3ae41a80675ae3adc443da)
all passed timing checks. Times below are milliseconds after capacity
returned, from ACK observation windows. A dash means no qualifying
observation before download completion.

Window | Target 20 Mbps | Target 30 | ACK rate 30 | ACK rate 36 | Finish
---|---:|---:|---:|---:|---:
0 | 242 | 488 | 570 | 731 | 760
1 | 227 | 552 | 634 | — | 810
2 | 423 | 586 | 667 | 828 | 839

The sender reached 30 Mbps late enough that little payload remained.
These three windows did not reproduce the two largest pre-recovery
slowdowns. Next compare faster rate growth after sustained low delay
with a cap on incremental in-flight bytes, keeping prolonged congestion
and shared-link fairness controls. Never use the simulated schedule
in a sender. No installed service changed. Stop the containers to roll
back and use the original scoped build to remove diagnostics.
