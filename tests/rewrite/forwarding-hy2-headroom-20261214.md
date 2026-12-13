# Bounded recovery using spare flight capacity

## Design

[Build and comparison](benchmark_edge.md#probing-with-spare-hy2-flight-capacity).
Reference 7504db7, scoped control 7e92496, first two lab variants
0aa87d5. Three overlay builds use the existing 1.25 minimum RTT flight
window. After two low-delay observations delivering at least 85% of the
base rate, a sender below half its nominal limit temporarily paces 25%
faster. A send-time check limits this probe to one observation interval.
The probe itself does not increase the flight cap. A subsequent low-delay
update can add up to 8 KiB of flight beyond ordinary growth if delivery
reaches 110% of the current base rate. The rate limit still applies.

Headroom uses the full interval. Tail excludes the first minimum RTT
through the first ACK batch at or after that boundary if at least half
an RTT and 16 KiB remain, otherwise using the whole interval. Backoff
adds an exponential retry delay after unsuccessful probes. Only the
simulator knows the restoration schedule. Control runs never probe.

## Matched experiments

Three independent groups per variant on one shared local host, using
offline Linux arm64 containers. A pair swaps server builds, retaining
the two unmodified Xray clients, roles, local SOCKS fixture, indexed
12 MiB payload and shared FIFO. Each process starts fresh. The two users
each issue 40 scheduled echoes during each run. Each variant has its
own adjacent Bounded controls. Do not compare absolute rates across
series. Access RTT 40 ms, maximum queued service 105 ms, no random loss.
Capacity 40 Mbps falls to 16 Mbps at second 1 except in steady. It
returns at 2.5 s (early), 4 s (late) or stays low (hold).

Values show three paired goodput changes, median payload Mbps, pooled
interactive peer P95 ms, and candidate confirmations / launches.

Variant | Link | Paired changes % | Mbps | Peer P95 | Confirmed / sent | FIFO drops
---|---|---|---|---|---|---
headroom | early | +1.99 / -1.47 / +18.61 | 25.80 → 26.32 | 82.47 → 82.13 | 0 / 13 | 0 → 0
headroom | late | +0.50 / -1.69 / -0.86 | 21.19 → 21.01 | 84.63 → 84.62 | 0 / 22 | 0 → 0
headroom | hold | -0.35 / +2.81 / -4.24 | 18.94 → 18.87 | 85.66 → 81.84 | 0 / 22 | 0 → 20
headroom | steady | -0.35 / +0.12 / +1.07 | 37.19 → 37.23 | 64.22 → 61.72 | 0 / 0 | 0 → 0
tail | early | +0.80 / +1.33 / +1.53 | 26.04 → 26.25 | 84.11 → 83.70 | 3 / 12 | 19 → 37
tail | late | +1.72 / +4.87 / +2.67 | 20.53 → 21.32 | 80.84 → 82.83 | 4 / 17 | 18 → 0
tail | hold | -1.45 / -0.43 / -5.38 | 18.91 → 18.65 | 84.13 → 84.00 | 0 / 23 | 16 → 17
tail | steady | +0.42 / -0.54 / +0.82 | 37.06 → 37.21 | 60.27 → 63.37 | 0 / 0 | 0 → 0
backoff | early | -0.24 / +2.31 / -0.92 | 26.04 → 25.96 | 83.36 → 82.91 | 3 / 9 | 0 → 0
backoff | late | -0.40 / +0.01 / -5.25 | 21.21 → 21.10 | 81.74 → 87.09 | 2 / 11 | 0 → 0
backoff | hold | +0.16 / -0.46 / -1.21 | 18.89 → 18.80 | 82.09 → 81.57 | 0 / 9 | 0 → 0
backoff | steady | +0.26 / +0.64 / -0.90 | 36.91 → 37.01 | 63.41 → 60.59 | 0 / 0 | 0 → 0

## Interpretation and limits

Headroom never confirmed a probe in 57 attempts. The early 18.61%
gain came from one slow baseline and cannot be attributed to additional
window growth. Tail confirmed seven times during the recovery profiles,
with positive paired goodput changes in all six recovery comparisons.
It sent 23 probes on sustained low capacity, confirmed none and lost
throughput in all three hold pairs. These counts cover the whole run.
They do not show whether the successful probes occurred before or
after restoration. The timing of acknowledgements can also reflect
batching. Tail should remain a laboratory option.

Backoff reduced unsuccessful hold probes to nine, but did not preserve
the consistent late gains. Do not change the deployed or default strategy.
Further experiments should measure the ACK-rate change relative to the
probe start and the queue delay at the same instant before extending
a cooldown. Control variability and three pairs per condition prevent
a reliable production estimate.

All 72 accepted downloads and 5,760 echo requests passed. Backoff pairs
5 and 9 exceeded the pre-existing 5 ms shaper P99 limit (worst 10.258
and 9.861 ms). Both were retried in full and originals retained. No WAN,
provider, production traffic, upload, mixed-policy bulk fairness or
30-minute soak was exercised in this experiment. Removing the overlay
restores the scoped baseline. No production change requires rollback.

The evidence archive includes the SHA-256 binary identities in each
JSONL row. Verify with shasum -a 256 -c SHA256SUMS and sh verify.sh.
The replay checks timing replacements and all three summaries including
both P50/P95/P99 series, resource usage and queue drops.
