# Hysteria2 recovery from previously delivered rates

## Method

Project reference main 7504db7, scoped core 7e92496,
[build, runner and checks](benchmark_edge.md#recovery-with-a-remembered-delivery-rate)
at 46a0b4e. This follows the [interactive test](forwarding-hy2-interactive-20261213.md).
The [earlier stream scheduler experiment](forwarding-mihomo-turn-20261213.md)
reduced internal waits without a reliable application benefit. Here
the QUIC stream scheduler is unchanged. Only the Bounded server's
rate recovery changes. Returning to the scoped build removes the experiment.

Recall keeps the highest of the lesser of measured delivery and current
pacing rate over successive ACK windows. The estimate expires eight
seconds after the last high observation and resets after an idle gap.
Two consecutive low-delay observations each delivering at least 90% of
current rate permit a larger step if the remembered rate exceeds 150%
of current rate. The new target is at most 175% of current and at most
90% of the remembered rate for this step. At least one second and six
observation intervals separate attempts during continuous operation.
Confirm additionally requires measured delivery above 106.25% of the
latest high-delay window. Both retain normal Bounded backoff, nominal
limits, boost behavior and flight formula. The trigger never sees
the simulator clock or link schedule.

Native Linux arm64 in local offline containers. Two independent stock
Xray clients with temporary accounts, two force-brutal listeners,
one local SOCKS fixture. No production load, public path or provider.
Each trial delivers one indexed 12 MiB download while both users issue
40 scheduled 16-byte echoes over warm QUIC. The downloader swaps ports
between rounds. Access FIFO has 40 ms propagation RTT, 105 ms maximum
queued service, no added random loss and no additional exit delay.
Capacity is 40 Mbps and falls to 16 Mbps after one second except in
steady. Early restores 40 Mbps at 2.5 s, late at 4 s, hold stays low.
Pacing estimates operate independently per QUIC connection.

The two studies run separately. Compare each experiment only with its
own adjacent control. Controls use Bounded throughout. Three pairs
per profile alternate AB/BA/AB or the reverse. Percentiles include
dispatch delay and use all 120 measurements per user in each arm,
including probes after completion. Throughput uses all bytes through
the last chunk. CPU seconds and sampled peak RSS cover both clients
and the server. Steps are logged only on the experimental path and
count both listeners. No per-packet logging is added.

## Observations

Each cell with an arrow shows median or pooled control → trial.
The P95 columns are for short requests in ms on the downloading
and interactive connections, respectively. Percentage changes
are full-payload goodput in chronological pair order.

Study | Profile | Mbps | Download P95 | Interactive P95 | CPU s | MiB | Steps | Paired changes %
---|---|---:|---:|---:|---:|---:|---|---
recall | early | 25.41 → 26.61 | 85.42 → 83.72 | 83.50 → 82.67 | 1.72 → 1.65 | 95.69 → 95.36 | 2/2/2 | +4.39 / +2.59 / +5.65
recall | late | 21.24 → 21.41 | 85.05 → 86.68 | 84.54 → 85.53 | 1.99 → 1.94 | 95.26 → 95.53 | 2/3/3 | +0.81 / +1.21 / +2.57
recall | hold | 18.84 → 18.71 | 85.16 → 90.94 | 83.64 → 89.12 | 2.13 → 2.15 | 95.99 → 95.41 | 3/3/3 | -1.95 / -0.37 / +0.36
recall | steady | 37.13 → 37.01 | 63.35 → 61.50 | 62.73 → 60.79 | 1.33 → 1.34 | 95.25 → 94.83 | 0/0/0 | -0.33 / +0.29 / -0.72
confirm | early | 25.88 → 26.36 | 84.58 → 85.08 | 83.91 → 84.36 | 1.68 → 1.69 | 95.39 → 95.29 | 1/1/1 | +1.87 / +4.13 / -1.75
confirm | late | 21.18 → 21.01 | 84.78 → 84.77 | 82.58 → 83.73 | 2.01 → 1.96 | 95.32 → 94.68 | 1/1/1 | -1.76 / -0.21 / -0.81
confirm | hold | 18.77 → 18.80 | 85.29 → 84.71 | 85.26 → 83.49 | 2.14 → 2.13 | 95.64 → 95.05 | 0/0/0 | +1.79 / +0.15 / -1.34
confirm | steady | 37.13 → 37.16 | 61.08 → 59.45 | 60.10 → 59.15 | 1.29 → 1.28 | 95.12 → 95.01 | 0/0/0 | +0.31 / +0.08 / +0.27

## Decision

Retain the scoped Bounded build. Recall improved all six restoration
pairs. Early median completion fell from 3.961 to 3.783 s. At restoration,
the candidate was between 0 and 128 KiB behind, but 500 ms later it
was 320 to 576 KiB ahead. Late completion fell from 4.739 to 4.701 s.
The trial was 64 KiB behind in all three at restoration and 192 to
256 KiB ahead 500 ms later. These are differences in cumulative
payload at fixed times, independent of the final completion metric.

The drawback is visible when capacity stays low. Recall made nine
additional attempts over the three hold runs. Pooled P95 increased
by 5.78 ms on the download connection and 5.48 ms on the other one.
Confirm made zero attempts there but lost goodput in all three late
pairs. In that profile it was 64 to 192 KiB behind at 500 ms after
restoration. Both experiments had a late trial with 17 downstream
datagrams discarded by the simulated queue. Neither has consistently
recovered the earlier whole-file deficit without a tradeoff. Do not
merge either policy into the shipping candidate.

Each series has only three pairs per profile. Small differences in
the zero-trigger controls illustrate timing variability. The digest
and trace counts do not establish precisely when each step fired.
The next useful measurement is the interval from the first drop in
queue delay to the first successful increase in acknowledged rate.
It should distinguish a premature rate increase from one that came
after most of the available payload was already sent.

## Verification

All 48 accepted transfers and 3,840 measured echoes passed payload
checks. Recall pair 7 and Confirm pair 6 exceeded the 5 ms forwarder
P99 timing limit at 10.927 and 7.214 ms respectively. Both arms were
replaced in original order. The largest accepted value was 4.498 ms.
The maximum dispatch delay was 24.576 ms. No upload, 30-minute soak,
production service or public provider was tested here.

| Binary | SHA-256 |
|---|---|
| Stock client | 0263bd5bac2329ba421e59a04f989fedaf2937a66531626c7b7d7ada7120890c |
| Bounded control | c5cbcff050d5fab9b638f76b8d6fb0d06ef9da3181c930ebacd51c03ba261322 |
| Recall | c0626417594997b0f8d58758024668e7d1d02fac2faf43ba084f0590e6ddf020 |
| Confirm | bd5df20660a9f3c8dd215fc61877adae60b5831b53825964089b20b0a4879cde |

The offline archive includes the original and retry rows for both
experiments. Run shasum -a 256 -c SHA256SUMS and sh verify.sh to
replay both summaries, including P50/P95/P99 and individual changes.
