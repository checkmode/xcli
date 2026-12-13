# One HY2 download competing with another user's interactive traffic

## Decision

On this FIFO, enabling Bounded for the **downloader** cut the other
user's P95 by 72.9% (311.54 to 84.43 ms) with a 6.9% loss of whole-file
goodput. Enabling it for the interactive user alone left pooled P95
near 313 ms. When the downstream bottleneck itself could schedule flows,
the interactive P95 with both stock senders fell to 48.24 ms, while
the downloader's own P95 remained 885 ms. Different users can benefit
from separate queues. Short and long streams on one QUIC connection
still contend inside the same flow.

Keep mixed deployment deferred. In the [two-download trial](forwarding-hy2-fair-20261213.md)
the application playing the quiet role here could become another heavy
downloader and take most of the link. These roles are traffic patterns,
not fixed account properties. There is no evidence that dmit-la controls
the queue where the user's connection is congested. Do not infer that a
host qdisc will reproduce the downstream intervention.

## Method and limits

Project baseline 7504db7, scoped build 7e92496, [procedure at 7e4e994](benchmark_edge.md#hy2-interactive-user-competing-with-one-download).
Native Linux arm64 in a local offline container. Same pinned Xray,
Go 1.27.5, stock client and scoped server digests as the preceding
dual-download report. No production access, actual provider, user
traffic or external request. Synthetic SOCKS terminates locally.
This models a short response over an established transport, without
browser, AI service or model execution time.

Two force-brutal 60 Mbps listeners share a simulated 40 ms access RTT.
Downstream capacity changes from 40 to 16 Mbps at one second and
returns to 40 at four seconds. Both queues use the same 105 ms aggregate
service budget. Fair combines virtual-finish scheduling and tail eviction
from the most backlogged flow. This test does not separate those effects.
Packet arrivals are handled by a Python forwarder. It measures its own
drops. Host scheduling noise and the small number of runs limit precision.

Three matched pairs per role, reversing listener assignment and queue
order. The first 32 requests per user per run are scheduled before the
return to 40 Mbps and before the 12 MiB download completes. Each row
pools 96 latency samples per user including dispatch delay. Download P95
is the first-byte latency of the downloader's own concurrent short requests.
Rates are medians using full payload and time through the last chunk.
Drops count packets of the interactive user across three trials. CPU
seconds and peak RSS are medians of the three-process totals.

Bounded enabled | Queue | Interactive P50 | P95 | P99 | Download P95 | Mbps | Interactive drops | CPU s | MiB
---|---|---:|---:|---:|---:|---:|---:|---:|---:
Neither | FIFO | 147.98 | 311.54 | 542.06 | 876.65 | 22.453 | 19 | 1.91 | 106.184
Neither | Fair | 43.31 | 48.24 | 55.95 | 885.14 | 22.386 | 0 | 1.87 | 105.477
Interactive | FIFO | 148.47 | 312.71 | 1666.80 | 1172.19 | 22.460 | 29 | 1.92 | 105.527
Interactive | Fair | 43.78 | 47.57 | 56.50 | 883.55 | 22.315 | 0 | 1.91 | 106.301
Downloader | FIFO | 48.80 | 84.43 | 97.57 | 84.84 | 20.901 | 0 | 1.98 | 94.922
Downloader | Fair | 44.28 | 50.44 | 55.96 | 83.46 | 21.114 | 0 | 1.93 | 95.461
Both | FIFO | 49.57 | 98.49 | 120.10 | 98.50 | 21.068 | 0 | 2.00 | 95.297
Both | Fair | 44.14 | 48.46 | 59.52 | 84.46 | 20.888 | 0 | 1.97 | 95.742

Interactive P95 in milliseconds for the three separate FIFO trials
was 313.5 / 152.9 / 311.9 with neither enabled, 157.1 / 999.1 / 309.4
with interactive only, 95.8 / 83.7 / 82.3 with downloader only and
80.9 / 99.4 / 98.5 with both. With both enabled and a fair queue the
same metric was 47.3 / 50.8 / 48.6. A single 96-sample P99 is the
maximum and is particularly unstable.

## Integrity and rollback

All 24 accepted downloads and all 1,920 measured echoes passed content
checks, including the eight later probes per user excluded from latency
statistics. Initial pairs 7 and 8 exceeded the pre-existing 5 ms shaper
P99 lag gate (9.155 and 5.498 ms). The replacement for 7 failed again
at 12.425 ms. Both arms were repeated each time. Maximum accepted trial
P99 lag was 3.508 ms. Largest individual dispatch delay was 8.281 ms.
The archived checker takes the original file and both --retry inputs
in chronological order. It enforces pair eligibility before replacement.
Run sh verify.sh from the extracted evidence archive.

These short comparisons do not establish 30-minute stability, upload
behavior or public performance. Neither the deployed nor the candidate
core changed. All simulated queues disappear with the fixture.
