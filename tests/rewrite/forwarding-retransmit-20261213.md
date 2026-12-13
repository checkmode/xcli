# Hysteria2 stream gap attribution, 2026-12-13

## Decision

Keep the [standalone Bounded candidate](forwarding-boundedcore-20261213.md)
unchanged. Across the two weak profiles, 946 of 952 interior holes had
a unique reconstruction. The last fragment spent a median 5 microseconds
between the loss callback and retry selection. This interval accounts
for 0.752% of summed matched gap durations. Even removing all of it
with all other timings fixed would save at most that share on those
closures. The maximum was 50.959 ms, so this does not rule out rare
stalls. No application speedup follows from that fraction.

Next test the standalone candidate with an unmodified Mihomo client.
The probes' first-byte P95 increased on early weak access and the
101% probe also increased it on late weak access. Avoid adding sender
complexity before testing client compatibility.

## Method

Project baseline 7504db7, previous [timeline](forwarding-timeline-20261213.md)
at e8d1142, [reproduction](benchmark_edge.md#quic-loss-and-retry-timing)
at 06d1051. The dmit-la read-only check found Xray 26.10.21 at 1b1647c
with one force-brutal Hysteria listener configured at 60 mbps. The
three synthetic jobs ran in separate temporary loopback namespaces
on that host at CPUWeight 5, sharing scheduling. No production clients,
provider endpoints, public path or service changes were involved.

Both endpoints used the same instrumented build with unchanged client
control. Each profile rotated Bounded, the 102% probe and the 101%
probe in three blocks. Access and synthetic authenticated SOCKS exit
each add 40 ms RTT. Downstream capacity changes from 100 Mbps to
35/100/25/100 at 2/4/6/8 s. Weak adds 0.25% loss per access direction
and moves the two restorations 250 ms earlier or later. Timing and
loss both vary across profiles. All 27 independent 40 s trials passed
validation for 1,944 new requests over warm QUIC, 4,320 persistent
echoes and 54 transfers of 64 MiB. These short runs do not establish
long-term stability.

The first table pools 216 first-byte samples per row in ms. Rates are
median payload Mbps. CPU sums client and core seconds per run, then
takes the median. RSS is the peak sampled sum. Drops count downstream
queue drops. Loss and retry counts cover the recorded stream. Matches
use only complete holes within 1 to 60 MiB, omitting six ambiguous
or incomplete holes. Multi-frame counts holes spanning multiple lost
frames. Linked counts 64 KiB markers waiting at least 10 ms whose
readiness followed exactly one eligible lower hole closure within
1 ms. Multiple markers can wait on one hole. Association is temporal.

For the last fragment to arrive, first is the original frame selection,
gap the receiver's first observed hole, loss the sender callback,
retry the selection for retransmission and fill the receiver arrival.
The first interval overlaps the others. Shares use summed durations,
not percentiles. Retry to fill includes packetization, queues and
transport. These observations cannot identify individual wire packets.


Profile | Mode | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | rttbase | 242.124 | 264.27 | 310.467 | 0 | 48.517 | 43.396 | 87.668 | 4.76 | 81.01 | 0
step | rttprobe | 242.365 | 257.836 | 307.536 | 0 | 49.177 | 43.701 | 87.707 | 4.63 | 81.31 | 0
step | rttloose | 242.26 | 256.396 | 309.043 | 0 | 49.467 | 44.146 | 87.721 | 4.47 | 81.31 | 0
early-weak | rttbase | 242.146 | 264.542 | 311.501 | 0 | 50.605 | 46.38 | 91.18 | 4.31 | 81.91 | 306
early-weak | rttprobe | 242.178 | 270.092 | 309.383 | 0 | 50.582 | 46.115 | 87.466 | 4.42 | 81.82 | 309
early-weak | rttloose | 242.168 | 269.441 | 311.15 | 0 | 50.907 | 46.746 | 87.768 | 4.32 | 81.46 | 316
late-weak | rttbase | 242.537 | 263.955 | 310.935 | 0 | 47.631 | 41.68 | 87.761 | 4.44 | 81.23 | 295
late-weak | rttprobe | 242.649 | 257.925 | 309.071 | 0 | 47.768 | 41.473 | 87.666 | 4.57 | 81.39 | 294
late-weak | rttloose | 242.789 | 268.462 | 313.567 | 0 | 47.974 | 42.088 | 87.593 | 4.44 | 81.93 | 331

Profile | Loss frames | Retries | Interior gaps | Matched | Multi-frame | Linked | Slow markers
---|---|---:|---:|---:|---:|---:|---:
step | 0 | 0 | 0 | 0 | 0 | 0 | 0
early-weak | 1057 | 1096 | 479 | 476 | 318 | 1561 | 1593
late-weak | 1074 | 1109 | 473 | 470 | 327 | 1437 | 1462
weak pooled | 2131 | 2205 | 952 | 946 | 645 | 2998 | 3055

Profile | Interval | P50 ms | P95 ms | P99 ms | Max ms | Share %
---|---|---:|---:|---:|---:|---:
early-weak | first to loss | 41.146 | 48.768 | 85.069 | 129.828 | –
early-weak | gap to loss | 20.308 | 21.488 | 22.154 | 22.61 | 47.26
early-weak | loss to retry | 0.005 | 0.594 | 1.38 | 50.959 | 0.814
early-weak | retry to fill | 20.522 | 29.393 | 67.664 | 110.036 | 51.926
early-weak | gap to fill | 40.949 | 50.574 | 100.229 | 131.041 | 100.0
late-weak | first to loss | 41.246 | 50.598 | 94.652 | 131.612 | –
late-weak | gap to loss | 20.337 | 21.62 | 22.011 | 22.45 | 47.528
late-weak | loss to retry | 0.005 | 0.609 | 9.114 | 40.003 | 0.689
late-weak | retry to fill | 20.506 | 30.062 | 51.824 | 110.137 | 51.783
late-weak | gap to fill | 40.922 | 51.637 | 90.623 | 132.594 | 100.0
weak pooled | first to loss | 41.203 | 49.382 | 85.069 | 131.612 | –
weak pooled | gap to loss | 20.322 | 21.546 | 22.039 | 22.61 | 47.392
weak pooled | loss to retry | 0.005 | 0.606 | 2.282 | 50.959 | 0.752
weak pooled | retry to fill | 20.516 | 29.759 | 62.675 | 110.137 | 51.855
weak pooled | gap to fill | 40.945 | 50.574 | 99.674 | 132.594 | 100.0

- early-weak with at least 1 ms retry wait 9 and max queue depth 5
- late-weak with at least 1 ms retry wait 13 and max queue depth 5
- weak pooled with at least 1 ms retry wait 22 and max queue depth 5

## Verification and rollback

Go 1.27.5 linux/amd64, Xray 1b1647c and apernet/quic-go 184d081eef3e.
Rebuilding from main reproduced the measured executable byte for byte,
SHA-256 ade35f5a2e5ff7e40223a87e3109557a38cae4945f04cdc58994266ceb30a80f.
Omitting --retry reproduced the previous timeline build. Targeted Go
race checks for the recorder and sender and 169 Python tests passed.
Run shasum -a 256 -c SHA256SUMS and sh verify.sh in the offline bundle.
Discard the temporary binaries for rollback. Nothing was deployed.
