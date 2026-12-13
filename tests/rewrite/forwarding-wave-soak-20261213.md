# Hysteria2 short-request latency and 30-minute stability

2026-12-13. Reference 7504db7. Runner and controller a2f3378.
[Short runs and binary identity](forwarding-waves-20261213.md).
[Reproduction](benchmark_edge.md#fresh-connections-during-repeated-hysteria2-capacity-changes).

## Decision

The rapid controller met the isolated new-request P95 and duration
thresholds in the fixed-budget comparison. This supports retaining
the experimental code. Do not enable it by default. Throughput under
the original compensation setting remains a material concern and
the other main paths have not been retested with this overlay.

## Protocol and evidence

Two independent private network namespaces on dmit-la ran concurrently
with a staggered start. Each used the same temporary core binary and
a stock client. There was no production traffic, real provider or
WAN access. Both arms explicitly disabled loss compensation. Stock
here means original control logic with that option disabled. The
deployed host's default setting is not being claimed as the control.
No services or client configurations changed.

The downstream capacity repeated 100, 35, 100, 25, 100 Mbps at
0, 2, 4, 6 and 8 seconds in each window with no injected loss.
Each arm used a single client and server pair for 45 consecutive
40-second windows. The live connection opened once, carried a
window marker plus 160 echoes each window and was never reconnected.
The first window accepted 75 exit connections. Each remaining
window accepted 74 for 72 fresh requests and two bulk operations.
A successful run verified every returned token and every payload
chunk. Download was scheduled at zero and upload at 20 seconds.
This tests recurring bursts with idle gaps, not 30 minutes of
continuous saturation.

Two preliminary attempts failed on the second marker. The driver
repeated the echo command on an already initialized stream, leaving
one extra byte in the reply. A socket-pair regression test now checks
45 markers. Both corrected runs started over with fresh processes.
The preliminary attempts do not contribute to the numbers below.

## Results per arm

| Metric | Stock | Rapid |
|---|---:|---:|
| Elapsed seconds | 1803.693 | 1803.702 |
| Verified fresh requests | 3240 | 3240 |
| First byte P50 ms | 362.576 | 242.213 |
| First byte P95 ms | 1540.361 | 264.029 |
| First byte P99 ms | 2062.923 | 294.564 |
| Requests over 500 ms | 1265 | 0 |
| Largest dispatch lag ms | 2.472 | 0.813 |
| Window P95 range ms | 1139.470–1752.691 | 258.524–265.400 |
| Live replies | 7200 | 7200 |
| Live P95 during download ms | 564.695 | 102.644 |
| Median download Mbps | 46.755 | 46.019 |
| Median upload Mbps | 89.878 | 89.880 |
| Aggregate download Mbps | 46.733 | 46.020 |
| Aggregate upload Mbps | 91.283 | 90.707 |
| Downlink qdisc drops | 143059 | 0 |
| Client + core CPU seconds | 201.94 | 204.00 |
| Sampled peak combined RSS MiB | 106.92 | 86.23 |
| Final client / core descriptors in every window | 8 / 7 | 8 / 7 |

First-byte percentiles pool fresh TCP requests over a warm Hysteria2
transport. They measure elapsed time from local open to the first
echo byte, including synthetic exit negotiation. Median rates use
the 45 complete transfers per direction. Aggregate rates divide the
2,880 MiB per direction by the sum of the corresponding completion
times, excluding idle intervals. The active live percentiles use
actual dispatch during download. Queue drops include protocol
traffic. They are not application errors. CPU and RSS exclude the
driver. Sampled RSS can miss peaks and double-count shared pages.
Median window peaks in the first and last five windows were 100.24
and 105.36 MiB for stock, 84.90 and 85.38 for rapid. Neither run
showed a disconnect, failed reply, payload mismatch or CPU throttle.

## Interpretation and remaining work

Pooled first-byte P95 fell by 82.86% (5.83x). The 45 windows share
state and are not 45 independent A/B pairs. The separate rapid-fixed
short comparison showed reductions of 84.00%, 86.99% and 78.55%.
During the soak the median download penalty was 1.57%, total CPU
increased by 1.02% and sampled peak RSS fell by 19.35%. The middle
32 MiB download rate fell from 49.741 to 41.522 Mbps. The timing
of those chunk boundaries relative to the capacity steps matters.
The full transfer results do not establish equal delivery in every
phase.

Default-compensation short trials still lost 6.89–7.37% in download
throughput. The controller needs more work on recovery after a drop.
A 100x reduction relative to stock here would require 15.4 ms, below
one 40 ms simulated access round trip. The steady-link control showed
essentially unchanged latency. These results do not establish a WAN
speedup or a general 100x gain. Recheck default compensation, competing
users, Reality and WebSocket traffic before any rollout. To omit the
experiment run a normal stock profile. No production rollback is needed.
