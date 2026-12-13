# Repeated HY2 recovery during a continuous 72 MiB download

## Method

Project baseline 7504db7. The [short trials](forwarding-hy2-relief-20261214.md)
rarely showed extra growth during sustained congestion. Here one bulk
stream spans four reductions to 16 Mbps from a 40 Mbps downstream.
Each arm gets a new process pair of clients and one server. The bulk
client stays connected across all transitions. A second client shares
the queue. Each starts 160 independent short requests during the common
first 20 seconds. Application delivery is timed at checked 64 KiB blocks.
A separate hold link remains at 16 Mbps after the first second. No
production paths, public endpoints or provider traffic were involved.

[Runner and procedure](benchmark_edge.md#repeated-hy2-bandwidth-recovery-on-one-stream)
at 1803493 with the subsequent CLI checker fix. Three matched repetitions
per profile in concurrent offline Linux arm64 containers on one machine.
Roles and order alternate. Each study has its own Bounded control.
No injected random loss. FIFO shaper with 105 ms maximum queued service
and 40 ms propagation RTT. The downstream and upstream have independent
queues. No additional exit RTT. The original client was unchanged.

The relief variant uses the last eligible congested delivery sample.
The guarded variant raises that reference toward the prior pacing rate,
capped at 125% of observed delivery. This second variant was designed
after seeing the first study. It still requires low excess RTT and
delivery over 106.25% of the reference. All growth times are logged
across both server listeners. The sender cannot see the simulator clock.
The term constrained here means that a decision occurred during a
16 Mbps interval. An increase at that time can reflect recovery from
a too-low rate even without an increase in physical link capacity.

## Results

**Repeated transitions**. The first second after each restoration had
more checked blocks in 11 of 12 windows for relief and 9 of 12 windows
for guarded. Each set of 12 windows comes from only three independent
paired runs. Complete-file differences are much smaller than the
short-window changes.

Metric | Relief control → relief | Guarded control → guarded
---|---:|---:
First second after restoration, total blocks | 615 → 668 | 637 → 673
Constrained intervals, total blocks | 864 → 841 | 861 → 862
Full payload Mbps | 26.0765 → 26.2405 | 26.1386 → 26.2585
Peer P95 ms | 74.93 → 73.99 | 74.19 → 75.65
Peer P99 ms | 99.15 → 96.51 | 98.39 → 110.22
Downloader P99 ms | 100.19 → 98.72 | 99.32 → 105.85
Longest block gap ms | 74.93 → 107.47 | 66.58 → 108.16
Total downstream FIFO discards | 18 → 55 | 17 → 73
Combined CPU seconds | 28.30 → 27.75 | 28.06 → 28.19
Peak combined RSS MiB | 98.75 → 99.40 | 99.27 → 99.20

Relief increased during 16 Mbps service in 9 of 43 decisions.
Guarded made all 28 decisions within one second after a restoration.
Their timestamps alone cannot establish when the shaper dropped
packets. The increase in discards coincided with longer block gaps.
Log the queue depth and discard times around capacity reductions
before attributing these changes to the growth rule.

**Sustained low capacity**. Relief recorded 26 additional increases
across three hold transfers, all during constrained service. Aggregate
throughput changed from 15.3267 to 15.3507 Mbps. Peer P99 rose from
84.36 to 90.20 ms. Guarded recorded five such increases, but all three
paired changes were negative (−0.40%, −1.27%, −1.48%). Aggregate
throughput fell from 15.4214 to 15.2596 Mbps. Peer P99 fell from
91.83 to 89.16 ms. Neither variant demonstrates a consistent net
advantage. Only comparisons with each variant's adjacent control
are paired.

## Decision and checks

Keep scoped Bounded unchanged. In the cycling profile the paired
full-file changes were −0.245%, +1.557%, +0.576% for relief and
approximately +0.46%, +0.81%, +0.11% for guarded. Gains during short
recovery intervals do not translate to similar whole-file gains.
Neither candidate was tested on public links or in a 30-minute soak.
Removing the experimental build flag returns the normal scoped server.

All 24 downloads (1,728 MiB) and 7,680 short requests passed with
no timing retries. Worst simulator P99 scheduling lag was 4.056 ms.
Maximum dispatch delay was 17.415 ms. The synthetic setup does not
test public packet loss, client mobility or concurrent bulk fairness.
The ZIP contains unedited synthetic JSONL with binary SHA-256 identities
and the two summaries. Run shasum -a 256 -c SHA256SUMS and sh verify.sh
in the extracted directory to reproduce them.
