# One-turn stream priority under shifted HY2 drops, 2026-12-13

## Decision

Retain the original QUIC scheduler with the standalone Bounded sender.
A newly active stream obtained priority in 1,544 recorded activations.
On step access pooled framer wait P99 fell from 10.508 to 1.698 ms
but pooled application P95 improved only 0.641 ms. The latter fell
in four of nine pairs. Pooled early-weak P95 rose 4.932 ms. Late-weak
download heartbeat P95 increased from 104.337 to 129.979 ms. These
short comparisons give no reliable end-to-end benefit.

The first request crossing the second drop slowed in all three
early-weak pairs and improved in all three late-weak pairs. Timing
sensitivity matters when interpreting the [flight study](forwarding-mihomo-flightcap-20261213.md).
Independent random loss, shared scheduling and three pairs per profile
limit attribution. Different activation events can belong to the same
stream. Subtracting two queue percentiles cannot predict a request's
end-to-end latency. Focus next on the fixed exit's sequential setup
costs and sustained contention before further scheduler complexity.

## Method

Reference main 7504db7. [Lab procedure](benchmark_edge.md#quic-activation-scheduling)
at 3cf8308. The read-only dmit-la inventory identified Xray 26.10.21
1b1647c with a force-brutal listener at 60 mbps. Three overlapping
loopback-only network namespaces used CPUWeight 5 on that host with
synthetic authentication and SOCKS endpoints. The original Linux
Mihomo v1.19.33 client uses warm QUIC. Both arms run the same temporary
Go 1.27.5 Xray build with apernet/quic-go 184d081eef3e and Bounded.

FIFO keeps original ordering with instrumentation. First lets one
activation ahead of an existing backlog, then reserves the next turn
for normal queue order. The priority applies to any reactivation,
including bulk. A canceled queue entry may consume a turn. Wait starts
under the framer lock after admission and ends after trying to pop
the first frame. Only data-bearing frames starting below 64 KiB count.
The trace flushes when the download reaches 64 MiB in frame selection.
No payload or stream identifier is retained. The experiment does
not test fairness under a sustained flood of new streams.

Step uses 40 ms RTT per leg and a 100 Mbps downstream cap changing to
35/100/25/100 Mbps at 2/4/6/8 s. Early and late shift the second drop
and restoration together by minus or plus 250 ms and inject 0.25% loss
per access direction. Each series starts fresh processes in AB BA AB
order. All three jobs exited zero. Across 18 windows of 40 s, 1,296
fresh requests, 2,880 persistent replies and 36 transfers of 64 MiB
passed validation. These are short synthetic runs without a new soak,
provider traffic, public measurements or production changes.

## Results

First-byte ms pool 216 opens per row. Payload Mbps are medians. CPU
sums client and core seconds per trial then takes the median. RSS is
peak sampled sum. Drops are downstream queue drops. Queued means at
least one entry ahead at activation before priority. Wait times are
ms. Cross 1 and 2 are median latencies for requests scheduled 187.5
and 62.5 ms before the second drop. Echo P95 pools active download
heartbeats. Paired changes compare First against FIFO. Negative time
changes mean faster responses.


Profile | Mode | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | fifo | 242.236 | 264.325 | 310.921 | 0 | 48.849 | 43.486 | 87.693 | 4.34 | 110.78 | 0
step | first | 242.008 | 263.684 | 310.317 | 0 | 48.424 | 43.323 | 87.777 | 4.43 | 109.94 | 0
early-weak | fifo | 242.438 | 264.609 | 311.495 | 0 | 48.369 | 42.521 | 87.71 | 4.42 | 111.27 | 296
early-weak | first | 242.202 | 269.541 | 315.06 | 0 | 48.788 | 42.878 | 87.386 | 4.37 | 110.57 | 279
late-weak | fifo | 242.434 | 265.327 | 317.014 | 0 | 48.599 | 44.161 | 87.643 | 4.43 | 111.35 | 267
late-weak | first | 242.089 | 264.61 | 309.579 | 0 | 48.237 | 43.452 | 91.007 | 4.26 | 110.62 | 263

Profile | Mode | Samples | Queued | Promoted | Wait P50 | Wait P95 | Wait P99 | Queued P95 | Cross 1 | Cross 2 | Echo P95
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | fifo | 642 | 511 | 0 | 0.208 | 1.477 | 10.508 | 1.586 | 313.994 | 303.814 | 103.746
step | first | 644 | 508 | 508 | 0.062 | 1.061 | 1.698 | 1.109 | 313.146 | 302.764 | 103.368
early-weak | fifo | 648 | 501 | 0 | 0.174 | 1.296 | 3.199 | 1.413 | 312.85 | 306.501 | 103.61
early-weak | first | 645 | 514 | 514 | 0.065 | 1.142 | 2.69 | 1.201 | 318.562 | 304.989 | 102.841
late-weak | fifo | 645 | 515 | 0 | 0.245 | 1.391 | 8.125 | 1.52 | 317.241 | 300.724 | 104.337
late-weak | first | 647 | 522 | 522 | 0.063 | 1.15 | 3.951 | 1.184 | 309.579 | 302.405 | 129.979

Profile | Pair | P95 ms change | Down % | Up % | Cross 1 ms change | Cross 2 ms change
---|---|---:|---:|---:|---:|---:
step | 1 | -1.754 | -0.705 | 0.096 | -4.147 | 0.292
step | 2 | -1.528 | 0.016 | -0.009 | -0.848 | -2.264
step | 3 | 0.601 | -1.067 | 0.032 | 7.757 | 0.358
early-weak | 1 | 12.043 | 2.242 | 4.084 | 4.193 | -1.346
early-weak | 2 | 5.162 | 0.956 | -4.164 | 6.633 | -2.076
early-weak | 3 | -2.344 | 0.866 | -0.369 | 3.565 | -0.34
late-weak | 1 | 6.53 | 0.681 | 4.191 | -5.877 | -2.212
late-weak | 2 | -5.316 | -2.235 | 3.838 | -8.931 | 1.681
late-weak | 3 | 0.062 | -0.477 | -0.116 | -7.662 | -4.973

## Replay and rollback

* Server SHA-256 533093bcba7b442d5c6769ed788a314484757daae673a1e13731d1b9698e9894
* Client SHA-256 09c2cb429cf45fb56884ceb91a0e5b17cc8b2c866c07811bcf75dfb59fef7662

176 Python tests and targeted race checks for the scheduler and
sender passed. Upstream QUIC tests were excluded. A main rebuild
matched the measured executable byte for byte. Run shasum -a 256 -c
SHA256SUMS and sh verify.sh in the offline bundle. Discard the
temporary build to remove all tracing and priority behavior.
