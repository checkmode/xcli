# Sustained Hysteria2 stream refill, 2026-12-13

## Decision

Keep Glide experimental. During clean uploads the other user's
first-byte P95 over the fixed five-second prefix fell by 15.973 ms
(8.3%). Mean latency fell 10.564 ms and persistent echo P95 fell
16.8 ms. All three blocks agree in direction. The longer test
does not support a throughput gain. Under injected loss the first
block moved the opposite way from the last two, mean latency
increased 0.042 ms and all-position P95 barely changed.

Each arm's first peer open in every upload took over 240 ms.
That one position represents 2.5% of the prefix. The clean link
P99 stayed near 253 ms even though the remaining 39 positions
improved substantially. Instrument preparation expiry, the next
authenticated exit dial and actual client dispatch on the first
open before changing the transport again. Aggregate misses alone
cannot identify which stage blocked that request.

## Evidence boundary

Project baseline main 7504db7. The [read-only inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa and Xray
26.10.21 at 1b1647c. This experiment used the isolated runner
at 17846e2 and the [Glide overlay](forwarding-earlyrx-20261213.md)
from 59b0678. Both arms use the same Lease sender and Cadence
exit preparation, so their difference isolates refill policy
within that stack. Base here is an experimental control.
No live service traffic, provider traffic or public-path speedup
was measured. No production configuration or service changes.

Four low-priority temporary units with separate private loopback
networks shared host scheduling. The weak Base SSH transfer timed
out before any window and was retried as a fresh session. Its
windows start later. Two other isolated rotation jobs overlapped
the latter part. Positions are matched by window and sequence.
Loss draws and host scheduling are independent of position
matching. One continuous run per cell cannot establish independent
replication. See the earlier rotations for short-session controls.

Two original clients use separate synthetic authenticated SOCKS
exits with 40 ms RTT each, sharing a 40 ms RTT access link.
Downstream steps through 100/35/100/25/100 Mbps at 2/4/6/8 s,
alternating a 31 ms delay for the final two changes. Upload is
capped at 100 Mbps. Weak adds 0.25% loss per access direction.
Both modes advertise 8 MiB initially. Glide ordinarily refills
704 KiB and restores 8 MiB on the next eligible update after a
deep late frame. Clean updates grew from 1,395 to 14,172 while
weak updates dropped from 1,386 to 1,261. These are local limit
updates and need not correspond one to one to packets.

Each cell completed 45 windows, 9,720 fresh opens and 90 verified
64 MiB transfers across two persistent user sessions. All 9,812
routed opens per cell were accounted for. No failed preparations,
cuts, observed request failures or lost persistent connections.
An early payload pause persists on both arms. Sampled peak RSS
remained within 1 MiB between arms and total CPU changed by less
than 2% in either profile. The directional cap permits at most
about 1.10x the measured upload goodput even with zero overhead.
This experiment does not establish 100x or qualify a rollout.

## End-to-end results

Latency triples give P50/P95/P99 in ms. Prefix covers the
first 40 peer opens per upload. Echo covers the first 20
persistent peer replies per upload. Bulk and Peer cover all
fresh opens during download. Goodput in decimal Mbps includes
completion and uses total bytes divided by total transfer time.

| Link | Arm | Prefix | Echo | Bulk | Peer | Down | Up |
|---|---|---|---|---|---|---|---|
| clean | base | 174.7/191.7/253.5 | 93.0/107.9/114.1 | 162.4/199.1/242.2 | 161.7/180.1/241.9 | 48.77 | 90.99 |
| clean | glide | 162.4/175.8/253.3 | 81.8/91.1/94.7 | 162.4/199.0/241.8 | 161.7/176.0/241.6 | 48.72 | 90.90 |
| weak | base | 166.3/185.3/253.7 | 85.3/95.2/107.6 | 162.5/200.6/242.2 | 161.8/180.9/241.9 | 48.62 | 91.15 |
| weak | glide | 166.5/181.4/253.5 | 85.5/96.4/106.1 | 162.4/199.1/242.0 | 161.7/181.1/242.4 | 48.81 | 91.27 |

## Matched changes

Glide minus Base in ms. Common includes opens started before
both last payload chunks. All includes all 72 upload positions.
Blocks are successive ten-minute prefix P95 differences.
Rates are relative changes in percent.

| Link | Prefix P95 | Prefix mean | Common P95 | All P95 | Blocks | Down % | Up % |
|---|---|---|---|---|---|---|---|
| clean | -15.973 | -10.564 | -18.723 | -19.263 | -13.226/-21.496/-14.826 | -0.11 | -0.10 |
| weak | -3.977 | 0.042 | -3.388 | -0.01 | 5.854/-9.703/-3.814 | +0.39 | +0.13 |

## Continuity and resources

Gaps count uploads with a pause above 100 ms between consecutive
256 KiB chunks through 16 MiB. Worst gap and median time to
16 MiB are in ms. Slow counts fresh opens above 500 ms across
both phases. CPU seconds, sampled peak RSS in MiB and final open
descriptors sum both clients and the core.

| Link | Arm | Seconds | Gaps | Worst | To 16 MiB | Promotions | Slow | CPU | Peak | FDs |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | base | 1810.951 | 30 | 286.397 | 1693.888 | 0 | 0 | 215.95 | 125.13 | 24 |
| clean | glide | 1810.937 | 31 | 287.102 | 1694.127 | 2 | 0 | 217.88 | 125.09 | 24 |
| weak | base | 1811.024 | 26 | 302.364 | 1693.989 | 0 | 0 | 219.13 | 125.12 | 24 |
| weak | glide | 1811.029 | 23 | 287.173 | 1693.622 | 45 | 0 | 215.56 | 124.48 | 24 |

## First request and remaining prefix

For each upload, split the peer's first open from positions
2 through 40. Triples give P50/P95/P99 in ms. Counts above
240 ms show how much of the tail falls on the first open.

| Link | Arm | First | Later | First >240 | Later >240 |
|---|---|---|---|---|---|
| clean | base | 253.4/254.0/254.1 | 174.4/188.9/196.1 | 45 | 1 |
| clean | glide | 253.3/254.1/254.8 | 162.3/171.7/178.4 | 45 | 1 |
| weak | base | 253.6/254.5/254.9 | 166.2/178.1/242.1 | 45 | 18 |
| weak | glide | 253.3/254.3/254.6 | 166.4/178.8/213.7 | 45 | 14 |

## Reproduction and rollback

Use main 17846e2 and the [runner instructions](benchmark_edge.md)
for sustained stream refill. Build with Go 1.27.5 for Linux amd64,
Xray 1b1647c and apernet/quic-go 184d081eef3e. Use build_reserve.py
with --pacing --meter --cohort --split-exit --credit.
Rebuilt SHA-256 matched the measured binary byte for byte.

    5af16cbecc84850044d8171777ebf88256ac447bcb92b0264cb53674dadc7b9e

158 Python tests passed. Race checks covered SOCKS, the sender and
the added QUIC tests. The full upstream QUIC suite was excluded.
Run shasum -a 256 -c SHA256SUMS and sh verify.sh in the extracted
archive. To restore the control choose the base suffix on the
same build. Discard the transient units and temporary build after
use. There is no deployed setting to revert.
