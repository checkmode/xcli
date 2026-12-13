# HY2 recovery from ordinary acknowledgements

Project reference 7504db7. Compare each laboratory variant with its own
adjacent scoped Bounded control at 7e92496. [Procedure and trace fields](benchmark_edge.md#hy2-recovery-from-acknowledged-traffic).
No public route, real account or supplier. No production change.

The single-sample variant records acknowledged rate during high delay
when it reaches both 10% of nominal and 70% of current base rate. For
16 controller intervals after such an observation, it can accelerate
up to three times if the ordinary low-delay growth rule passes, delivery
exceeds the saved value by more than 6.25%, delivery reaches 85% of
current rate and current rate is below half nominal. Total growth per
decision is limited to one third of the current rate, with at most
16 KiB of additional flight beyond normal growth at that minimum RTT.
The dual variant takes the higher of two successive congestion samples
when they are separated by at most ten intervals. Neither sends a
dedicated probe. Both log actual extra growth using a monotonic clock.

Original Xray clients on two synthetic accounts and two Bounded listeners
share a 40 Mbps FIFO with 40 ms base RTT and 105 ms maximum queued
service. Capacity drops to 16 Mbps after one second except in steady.
Early and late restore at 2.5 and 4 seconds. Hold stays constrained.
Local offline Linux arm64 containers shared one host. No exit delay
or random loss was added. One 12 MiB download and 40 echoes per user
per run. Values show individual payload goodput changes, median Mbps,
pooled peer P95 in ms, extra increases before recovery / total and
summed downstream shaper discards. The hold link never recovers.

Variant | Link | Paired changes % | Mbps | Peer P95 | Before / total | FIFO drops
---|---|---|---|---|---|---
relief | early | +3.22 / +1.81 / +1.80 | 25.95 → 26.43 | 84.86 → 81.91 | 0 / 6 | 19 → 0
relief | late | +1.79 / +1.42 / +2.61 | 20.96 → 21.34 | 83.45 → 83.59 | 1 / 10 | 0 → 0
relief | hold | -0.13 / +0.75 / +3.06 | 18.73 → 19.04 | 83.75 → 85.34 | 0 / 0 | 0 → 0
relief | steady | -0.59 / -0.28 / +0.12 | 37.24 → 37.13 | 63.53 → 63.15 | 0 / 0 | 0 → 0
dual | early | -0.94 / +4.67 / +0.79 | 26.06 → 26.31 | 81.18 → 82.27 | 0 / 9 | 17 → 18
dual | late | +1.97 / -0.32 / +1.71 | 20.96 → 21.14 | 85.11 → 82.14 | 0 / 9 | 0 → 0
dual | hold | -1.87 / -1.14 / +0.99 | 18.99 → 18.77 | 85.08 → 82.12 | 1 / 1 | 0 → 19
dual | steady | -0.00 / +0.62 / +0.36 | 36.93 → 37.16 | 62.30 → 62.09 | 0 / 0 | 0 → 0

## Timing sensitivity

The pre-existing simulator timing filter required complete pair retries.
Single-sample pairs 1, 5 and 9 all ran early recovery during the
same host disturbance. Original shaper P99 reached 124.709 ms.
Original paired changes were −35.96%, +46.72% and −43.32%. Retrying
all three in order yielded the accepted early rows above. Dual pair
6 had stock shaper P99 of 8.521 and then 5.189 ms. Original and first
retry changes were +5.48% and +3.38%, reversing to −0.32% in the
accepted pair. All original and retry logs are included. The 48
accepted transfers and 3,840 echoes completed without errors.

## Decision

Single-sample produced six positive recovery comparisons but one early
run never triggered. One late decision occurred at 3.583 s, before
capacity returned. No extra increases fired in hold or steady, so
differences there illustrate the size of run-to-run variability.
Dual removed pre-restoration decisions on these six recovery runs,
but it also fired once on hold. Neither establishes a repeatable net
gain beyond variability or closes the full-download deficit to stock.
Keep both as laboratory builds. The next comparison should isolate
triggered vs untriggered behavior using longer transfers with multiple
capacity transitions and sustained low bandwidth, retaining full
decision timing. Upload, long-term stability and mixed bulk fairness
have not been validated for these builds. Use the ordinary scoped
binary without either overlay to roll back.

Run shasum -a 256 -c SHA256SUMS and sh verify.sh inside the archive
for the full paired summaries including hashes, CPU, memory and tails.
