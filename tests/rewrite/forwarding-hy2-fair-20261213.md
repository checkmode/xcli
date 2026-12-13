# Shared-link HY2 rollout decision, 2026-12-13

Keep port selection for experiments. Do not treat listener isolation as bandwidth
isolation or enable mixed-mode canaries behind a known common queue. The
[previous dual-listener checks](../../rewrite/core/README.md) established that
each listener selected the intended policy. They did not exercise contention.

## Scope and provenance

Project reference 7504db7. [Runner and procedure](benchmark_edge.md#dual-hy2-listener-competition-on-one-simulated-access-link)
at bc2644e, scoped controller at 7e92496. The [earlier read-only inventory](forwarding-boundedcore-20261213.md)
identified a single 60 Mbps force-brutal listener on dmit-la. Here two such
listeners on one server deliberately share a downstream queue. Two stock
client processes use distinct synthetic accounts. Both hit a loopback SOCKS
fixture with no exit delay. Each trial has two simultaneous 12 MiB downloads
and 40 fresh echoes per user over warm QUIC. The shared 40 Mbps downstream drops
to 16 Mbps from seconds 1 to 4. Access RTT starts at 40 ms, the queue admits
105 ms of service, and there is no random loss. A userspace forwarder charges
service time at packet arrival. It services ready sockets in a fixed order.
The two directions have independent queues. Port roles are reversed to expose
scheduling bias. The forwarder counts its own drops only.

An offline Linux arm64 container ran native arm64 binaries built with Go
1.27.5 from the same pinned Xray revision 1b1647c. These builds include
symbols and are different artifacts from the stripped amd64 archive. No
production workload, provider traffic, external routing, real credentials,
DNS or subscription change was involved.

| Artifact | SHA-256 |
|---|---|
| Stock client | 0263bd5bac2329ba421e59a04f989fedaf2937a66531626c7b7d7ada7120890c |
| Scoped candidate | c5cbcff050d5fab9b638f76b8d6fb0d06ef9da3181c930ebacd51c03ba261322 |
| Flight floor experiment | 29853dc0ebe8c07c421baa5e607580fcdb3360110f51d3c1b2e06a09e846db62 |

## Hypothesis and measurement

At the 10% pacing floor, the original in-flight cap is that rate times
1.25 minimum RTTs. A 40 ms minimum and 145 ms smoothed RTT permit about
34% of the floor rate before losses. The lab variant raises the minimum
window to one smoothed RTT at the floor rate, capped at four minimum RTTs.
It leaves pacing unchanged. Race tests exercise the two windows at 40,
145 and 400 ms and confirm the other listener retains its stock window.
Both builds reproduced byte for byte.

Earlier exploratory measurements treated a short first socket read as
a premature close. Five such reads occurred in each exit-close order
across 960 probes per order. All replies were written by the fixture.
A Linux TCP control returned 1 byte followed by 15 despite MSG_WAITALL on
a timeout socket. The final series measures time to the first byte, then
reads and checks the full token. No pilot measurements enter the comparison.

## End-to-end results

Off runs the stock sender on both listeners within each binary. Both
enables the tested policy on both listeners. Mixed pools two orientations,
with exactly one listener opted in. The two binaries alternate within
each mode. Percentiles use nearest ranks on scheduled-to-first-byte times
including dispatch delay. Each off/both row covers three trials and 240
echoes, each mixed row six trials and 480 echoes. Slow counts exceed
500 ms. Other columns are trial medians. Goodput covers both downloads
through the later completion. Jain uses delivered 64 KiB chunks until
the earlier completion or five seconds. Gap includes initial startup.
CPU and sampled peak RSS cover the three Xray processes together.

Build / mode | P50 ms | P95 ms | P99 ms | Slow | Mbps | Jain | Max gap s | CPU s | MiB | Drops
---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
Scoped off | 442.68 | 2052.72 | 2648.32 | 111 | 28.244 | 1.000 | 2.980 | 3.260 | 120.488 | 69305
Scoped both | 49.83 | 91.74 | 147.06 | 0 | 26.205 | 0.998 | 0.105 | 2.930 | 98.371 | 81
Scoped mixed | 212.93 | 736.28 | 1418.44 | 72 | 25.702 | 0.580 | 1.486 | 3.320 | 109.344 | 19731
Floor off | 440.54 | 1907.58 | 3231.80 | 105 | 28.274 | 0.998 | 3.864 | 3.230 | 121.633 | 68322
Floor both | 50.12 | 101.78 | 146.88 | 0 | 26.360 | 0.998 | 0.106 | 3.020 | 98.336 | 80
Floor mixed | 163.12 | 737.60 | 1173.73 | 60 | 25.462 | 0.690 | 1.543 | 3.265 | 110.236 | 21411.5

All 1,920 measured echoes and 48 downloads passed content checks.
Six echoes needed additional reads. Maximum trial P99 forwarder lag
was 2.426 ms, maximum dispatch delay 15.303 ms. Each arm completed
three independent runs per listener selection. These short trials
do not establish sustained stability.

With the scoped build the separate off/both P95 pairs were
2056.05/91.74, 2052.72/73.76 and 1768.44/77.50 ms. Pooled P95 fell
95.53% (22.38x), at a 7.22% median goodput cost. A 100x target would
require 20.53 ms, below the simulated 40 ms RTT. The large ratio reflects
severe overload of this queue and cannot be applied to healthy access.

## Mixed mode and decision

Each row pairs adjacent runs. Share is the percent of delivered chunks
received by the opted-in user during contention. The other user stays
on the original controller. Latencies are per-user P95 ms.

Selected user | Scoped share | Floor share | Selected scoped | Selected floor | Other scoped | Other floor
---|---:|---:|---:|---:|---:|---:
0 | 8.13 | 18.78 | 517.2 | 310.2 | 879.6 | 876.7
1 | 7.25 | 14.67 | 704.1 | 641.1 | 856.1 | 731.6
1 | 7.25 | 13.90 | 482.4 | 603.9 | 733.0 | 886.6
0 | 8.57 | 18.88 | 479.2 | 455.3 | 736.3 | 882.7
0 | 7.69 | 17.26 | 652.5 | 595.6 | 732.9 | 881.7
1 | 6.80 | 15.79 | 1167.8 | 596.3 | 733.1 | 593.4

The minimum flight variant raised the selected user's share in all
six comparisons. Its pooled P95 fell from 716.42 to 596.33 ms, but
the other user's pooled P95 rose from 736.70 to 882.66 ms, with
three regressions in six pairs. Neither policy came close to an
equal split. Do not ship the floor. It is confined to the test builder.
Returning to the stock server or omitting XCLI_HY2_PACING in the
scoped test process restores stock behavior after restart. Reversing
a port selection simply moves the disadvantage between users.

Next separate responsiveness to queue delay from competition with an
unresponsive flow. Check whether fair queueing by connection changes
the result, holding capacity and total queue budget fixed. Include an
unequal RTT comparison and an interactive-only second user before
revisiting rollout. No link shaping or policy change was made on dmit-la.

The sanitized fair.jsonl SHA-256 is
`e5a70c4c4b9afe042232b8a63133787a9cd49a615cfa252fe7a5cfa97cd7a5ad`.
Use the checker with --compare as documented above. In the evidence
archive, run shasum -a 256 -c SHA256SUMS and sh verify.sh.
