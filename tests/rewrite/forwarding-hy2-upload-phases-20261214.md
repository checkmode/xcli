# HY2 upload stalls and client BBR transitions

## Decision

Keep the scoped server experimental. Three slow uploads coincided with
the stock client's PROBE_RTT phase. The final fixture response took
20.27–20.55 ms across all twelve independent uploads. Accelerating that
response cannot recover a quarter second. Do not suppress client RTT
measurement. Test changes to the preceding downstream queue and idle
interval independently before attributing the difference to server code.

## Evidence

[Reproduction](benchmark_edge.md#locating-hy2-upload-gaps) at 43d5604.
Same synthetic path and binary hashes as the
[continuous run](forwarding-hy2-scoped-soak-20261214.md), local offline
Linux arm64 containers on a shared host. No external providers, production
traffic or service changes. The first diagnostic added 64 KiB block marks,
then the independent runs added optional phase observation and finally
an adjustable upload offset. The committed runner includes all three
changes. The checker accepts absent offset as the original 10 seconds.

Two eight-window runs with no phase logging found one upload above the
previous exploratory 2.8 s threshold, in Bounded window zero. It took
3.020 s with a 218.4 ms gap at block 51. Stock took 2.766 s in window
zero. Other uploads took 2.667–2.683 s. No probe failed. Some shaper
P99 values exceeded 5 ms and stock dispatch reached 66.299 ms.
Concurrent diagnostic containers shared CPU. All windows are retained.
These short traces cannot replace a full soak.

## Independent fresh connections

Two parallel containers alternated roles, restarting both processes for
each 30 s window. The second series reversed initial roles and advanced
the upload and its probes by one second. Use paired comparisons within
each series. All 12 windows passed timing checks. Zero upstream shaper
drops, failed probes or incorrect payloads. Times in milliseconds.

Offset s | Pair | Stock total | Bounded total | Bounded largest exit gap | Overlap with observed PROBE_RTT
---|---|---:|---:|---:|---:
10 | 1 | 2758.493 | 2758.243 | 54.076 | 0
10 | 2 | 2760.855 | 3049.480 | 263.959 | 244.078
10 | 3 | 2766.787 | 3016.061 | 260.001 | 239.243
9 | 1 | 2770.350 | 2765.575 | 55.798 | 0
9 | 2 | 2762.662 | 3035.643 | 178.668 | 178.668
9 | 3 | 2762.183 | 2760.318 | 57.359 | 0

The other nine uploads had maximum gaps of 54–59 ms at block one and
no observed PROBE_RTT entry during upload. Slow gaps occurred at blocks
21, 19 and 122. The pinned Xray client uses BBR. Its bbr_sender.go
expires the minimum RTT after ten seconds without renewal. When eligible,
it drains in-flight data then schedules at least 200 ms and requires a
round to pass before exiting. Client phase observations are polled at
5 ms intervals and include scheduling error. Block intervals measure
application delivery, not packet silence. The small sample shows an
association only. It cannot establish why only the Bounded arm entered
this phase during these uploads, explain all ten earlier outliers without
phase traces, or predict other clients. No runtime change to roll back.
