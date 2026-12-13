# Interactive delay during a competing Hysteria2 upload, 2026-12-13

## Scope and method

Reference main 7504db7. The [historical inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa and Xray 26.10.21
at 1b1647c. All new traffic stayed on synthetic loopback routes
in transient private network namespaces with CPUWeight 5 on
that host. The profiles overlapped and shared host scheduling.
No public path or production service was measured or modified.

First, the [previous archive](forwarding-arrivalpair-20261213.md)
passed checksum and offline reconstruction checks. Reanalyze
its 96 windows below. Cadence compares against Join. Follow
compares against Cadence. Reversing trial order never changes
which arm is subtracted.

Then compare receive credit with new pairs at 6426b8e and
7d02e62 using the [procedure](benchmark_edge.md#matched-upload-requests-and-stream-credit).
Both use the same Linux amd64 trial core as the Follow study,
SHA-256 `ed4999a7a9a1249ab2900d035f5f0ee9a0067a16aaaa78d7a763871c359130bc`.
All 157 local Python tests passed. The two original clients and
their BBR settings are unchanged. Both exits use Cadence, the
server uses Lease. Only server initial and maximum QUIC stream
receive windows differ within each pair. Xray 1b1647c maps
both fields to quic.Config in transport/internet/hysteria/hub.go.
The experiment records requested configuration. It does not
capture the peer's instantaneous flow-control state.

A 100 Mbps link at 40 ms RTT carries 500,000 bytes per RTT
before overhead. In the pinned apernet/quic-go 184d081eef3e,
flow_controller_base.go and internal/protocol/params.go set
the update threshold at 25% consumption. Three quarters of
704 KiB leaves 540,672 bytes, close to one RTT of credit.
1152 KiB gives 884,736 bytes at the same update threshold.
These are sizing estimates. Actual credit depends on timing,
loss recovery and reader progress. The second comparison was
added after inspecting the first 704 KiB pair.

Two distinct fixed synthetic SOCKS exits add 40 ms RTT each
on their respective paths. The shared access RTT is 40 ms.
One client transfers 64 MiB per direction per window. Both
send 72 fresh requests during download. Only the interactive
peer sends 72 additional requests during upload. The first
is due at 30 ms, then at 187.5 ms and every 125 ms thereafter.
Downstream steps through 100/35/100/25/100 Mbps. Upload
capacity stays at 100 Mbps. Weak adds 0.25% loss per access
direction with independent draws. Each profile has six fresh
process groups, four 40 s windows per group, two persistent
sockets per group. The primary upload-interaction metric is
the fixed five-second prefix P95. Keep the entire workload
and both directions in the decision.

## Reanalysis of the previous sessions

All latency changes in the tables are candidate minus reference
in milliseconds. Active includes requests started before the
last upload payload chunk in each arm. Common requires the same
window and sequence number to qualify on both arms. Prefix
uses positions 1–40 regardless of actual transfer duration and
verifies that all of them started during upload. All uses 72.
The four changes are differences of pooled P95 values.

Fresh and echo are changes in mean latency on matching sends.
These use one-based fresh positions 3, 5, …, 39 and the preceding
scheduled persistent echo on the interactive client. Each mean
has 76 observations from four windows. Their difference is
diagnostic. The two operations have distinct dispatch times.

| Candidate | Link | Start ms | Pair | Common n | Active | Common | Prefix | All | Fresh | Echo | Difference |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cadence | clean | 30.0 | 1 | 188 | -15.26 | -15.26 | -16.39 | -7.38 | -3.50 | -3.13 | -0.37 |
| cadence | clean | 62.5 | 2 | 189 | -14.54 | -14.54 | -18.03 | -7.89 | -2.66 | -2.56 | -0.10 |
| cadence | clean | 95.0 | 3 | 187 | -51.11 | -51.11 | -55.75 | -8.84 | -6.67 | -3.47 | -3.20 |
| cadence | weak | 30.0 | 1 | 185 | -19.66 | -20.07 | -39.31 | +4.09 | +0.15 | +0.13 | +0.02 |
| cadence | weak | 62.5 | 2 | 189 | -24.20 | -24.20 | -23.84 | -3.87 | -1.85 | -2.15 | +0.31 |
| cadence | weak | 95.0 | 3 | 188 | -60.96 | -60.96 | -43.27 | -24.55 | -2.38 | +0.98 | -3.37 |
| follow | clean | 30.0 | 1 | 188 | +8.31 | +8.31 | +10.56 | +8.72 | +3.57 | +3.18 | +0.39 |
| follow | clean | 30.0 | 2 | 189 | +3.87 | +3.87 | +3.96 | +4.78 | +3.94 | +3.54 | +0.40 |
| follow | clean | 30.0 | 3 | 189 | +3.13 | +3.13 | +4.27 | +3.30 | +1.41 | +1.04 | +0.36 |
| follow | weak | 30.0 | 1 | 186 | -3.19 | -3.19 | -3.40 | +0.60 | -0.73 | -1.89 | +1.16 |
| follow | weak | 30.0 | 2 | 190 | +24.31 | +24.31 | +25.03 | +1.15 | +2.95 | +2.23 | +0.72 |
| follow | weak | 30.0 | 3 | 187 | -5.59 | -5.59 | -23.73 | +3.09 | +0.52 | +1.41 | -0.89 |

## Stream credit trials

Each candidate has its own control. Summaries follow AB BA AB
order. Latency triples are P50/P95/P99 ms. Prefix covers 160
interactive first-byte observations per session. Echo covers
the first 20 persistent peer replies per upload window. Bulk
and peer P95 refer to fresh opens during download. Mbps divides
total payload bits by summed whole transfer time, including the
completion acknowledgement. CPU seconds and sampled peak MiB
count the two clients and the core once.

| Candidate KiB | Link | Run | KiB | Prefix | Echo | Bulk P95 | Peer P95 | Down | Up | CPU | Peak |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 704 | clean | 1 | 8192 | 171.9/187.8/253.6 | 90.4/105.8/120.4 | 199.0 | 174.5 | 48.95 | 91.11 | 20.57 | 122.81 |
| 704 | clean | 2 | 704 | 162.2/171.7/253.5 | 81.8/89.0/98.1 | 199.3 | 174.7 | 49.00 | 87.29 | 20.57 | 116.75 |
| 704 | clean | 3 | 704 | 162.2/170.9/253.9 | 81.5/90.5/92.0 | 199.3 | 175.8 | 48.56 | 86.42 | 20.5 | 116.98 |
| 704 | clean | 4 | 8192 | 170.4/183.6/253.3 | 89.0/98.0/120.9 | 198.6 | 175.2 | 48.88 | 90.18 | 20.4 | 122.77 |
| 704 | clean | 5 | 8192 | 171.6/185.6/253.8 | 90.4/100.9/120.8 | 199.1 | 173.4 | 48.93 | 92.03 | 20.84 | 122.96 |
| 704 | clean | 6 | 704 | 162.2/172.6/253.9 | 81.5/91.5/95.5 | 198.3 | 173.0 | 48.95 | 87.26 | 19.98 | 117.52 |
| 704 | weak | 1 | 8192 | 165.3/201.0/253.1 | 84.3/94.3/120.6 | 199.0 | 173.2 | 48.78 | 90.99 | 20.15 | 122.72 |
| 704 | weak | 2 | 704 | 164.4/174.8/254.1 | 83.6/89.5/108.7 | 200.3 | 180.4 | 48.63 | 72.75 | 19.65 | 117.52 |
| 704 | weak | 3 | 704 | 164.5/172.6/253.9 | 83.9/89.8/93.9 | 199.7 | 176.6 | 49.02 | 75.81 | 19.42 | 117.87 |
| 704 | weak | 4 | 8192 | 167.0/201.1/254.3 | 85.9/104.1/120.7 | 198.8 | 175.3 | 49.00 | 92.01 | 19.58 | 122.8 |
| 704 | weak | 5 | 8192 | 166.2/176.9/253.1 | 85.7/93.9/156.8 | 198.6 | 176.4 | 49.02 | 91.01 | 19.99 | 122.13 |
| 704 | weak | 6 | 704 | 164.4/174.4/253.4 | 83.6/91.1/92.7 | 203.9 | 175.9 | 48.72 | 75.95 | 19.13 | 119.07 |
| 1152 | clean | 1 | 8192 | 173.4/189.6/253.4 | 91.9/103.4/120.6 | 198.3 | 173.3 | 49.02 | 90.08 | 20.56 | 122.39 |
| 1152 | clean | 2 | 1152 | 173.8/190.9/253.6 | 92.2/102.6/120.4 | 198.8 | 173.2 | 48.94 | 88.53 | 20.49 | 116.93 |
| 1152 | clean | 3 | 1152 | 174.4/192.4/253.6 | 92.7/106.8/120.3 | 199.3 | 176.2 | 48.70 | 88.59 | 20.61 | 117.78 |
| 1152 | clean | 4 | 8192 | 170.9/184.6/253.0 | 89.6/98.0/120.8 | 198.2 | 175.2 | 49.25 | 90.18 | 19.69 | 121.93 |
| 1152 | clean | 5 | 8192 | 171.3/185.6/253.7 | 89.8/99.8/121.0 | 198.5 | 176.0 | 49.04 | 90.18 | 20.16 | 121.94 |
| 1152 | clean | 6 | 1152 | 171.0/183.7/253.3 | 89.5/99.0/120.9 | 198.7 | 176.5 | 48.89 | 87.67 | 19.96 | 118.86 |
| 1152 | weak | 1 | 8192 | 165.4/199.9/253.4 | 84.8/93.4/120.6 | 198.3 | 198.1 | 48.73 | 90.20 | 20.44 | 123.05 |
| 1152 | weak | 2 | 1152 | 164.8/175.4/253.5 | 84.3/90.5/121.2 | 198.9 | 175.8 | 49.16 | 85.51 | 19.54 | 119.18 |
| 1152 | weak | 3 | 1152 | 164.8/174.6/253.4 | 84.2/90.8/120.8 | 198.4 | 173.3 | 49.21 | 85.36 | 19.48 | 118.39 |
| 1152 | weak | 4 | 8192 | 164.6/175.1/253.4 | 83.8/92.2/120.4 | 199.6 | 180.8 | 48.92 | 89.27 | 20.03 | 123.25 |
| 1152 | weak | 5 | 8192 | 166.4/200.2/254.2 | 85.6/93.0/146.3 | 202.5 | 174.0 | 48.71 | 90.04 | 20.4 | 122.38 |
| 1152 | weak | 6 | 1152 | 164.9/175.2/254.1 | 84.2/93.0/150.8 | 199.1 | 176.2 | 48.95 | 84.37 | 19.72 | 118.72 |

## Paired changes and upload timing

First and rest compare median times to the first 16 MiB and
from there through the last payload chunk. Gaps count windows
with at least one interval over 100 ms among the first 64 chunks
in control / candidate order. Echo P95 uses the fixed prefix.

| KiB | Link | Pair | Prefix P95 | Common P95 | All P95 | Echo P95 | Down % | Up % | First | Rest | Gaps |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 704 | clean | 1 | -16.14 | -16.91 | -17.40 | -16.85 | +0.11 | -4.19 | +352.69 | +0.54 | 2 / 3 |
| 704 | clean | 2 | -12.70 | -13.76 | -13.26 | -7.45 | -0.64 | -4.17 | +235.79 | +0.55 | 3 / 4 |
| 704 | clean | 3 | -13.04 | -14.29 | -13.58 | -9.39 | +0.03 | -5.19 | +397.13 | +0.50 | 1 / 3 |
| 704 | weak | 1 | -26.23 | -27.00 | -3.07 | -4.77 | -0.32 | -20.05 | +643.68 | +854.16 | 2 / 4 |
| 704 | weak | 2 | -28.59 | -28.59 | -28.05 | -14.34 | +0.04 | -17.60 | +439.78 | +772.94 | 1 / 1 |
| 704 | weak | 3 | -2.42 | -2.65 | -4.71 | -2.86 | -0.63 | -16.55 | +461.13 | +776.71 | 2 / 2 |
| 1152 | clean | 1 | +1.26 | +1.26 | +1.23 | -0.81 | -0.16 | -1.73 | +81.58 | +0.21 | 3 / 2 |
| 1152 | clean | 2 | +7.82 | +7.83 | +7.25 | +8.84 | -1.12 | -1.77 | +82.54 | +0.06 | 3 / 2 |
| 1152 | clean | 3 | -1.93 | -1.80 | +0.08 | -0.78 | -0.31 | -2.78 | +200.23 | -0.00 | 3 / 3 |
| 1152 | weak | 1 | -24.51 | +8.18 | -1.96 | -2.87 | +0.87 | -5.20 | +218.59 | +88.21 | 3 / 4 |
| 1152 | weak | 2 | -0.55 | -8.81 | -1.24 | -1.38 | +0.59 | -4.38 | +201.54 | +129.46 | 4 / 3 |
| 1152 | weak | 3 | -24.95 | -6.94 | -2.33 | -0.05 | +0.51 | -6.30 | +253.26 | +132.56 | 3 / 4 |

## Distribution checks

Common n is per arm. Active n reports control / candidate.
Changes in means use paired positions. Late fresh and echo
use zero-based positions 16,18,…,38 from the first five
seconds, excluding the first two seconds. Positive changes
indicate added latency. Slow counts cover all 216 fresh
requests in each window above 500 ms. Drops count the two
access queues, including injected losses.

| KiB | Link | Pair | Active n | Common n | Common mean | Prefix mean | Late fresh | Late echo | Slow | Drops |
|---|---|---|---|---|---|---|---|---|---|---|
| 704 | clean | 1 | 188 / 194 | 188 | -9.73 | -8.84 | -12.08 | -12.14 | 0 | 0 / 0 |
| 704 | clean | 2 | 188 / 196 | 188 | -8.77 | -7.61 | -10.02 | -9.24 | 0 | 0 / 0 |
| 704 | clean | 3 | 186 / 194 | 186 | -9.00 | -8.02 | -10.91 | -10.21 | 0 | 0 / 0 |
| 704 | weak | 1 | 189 / 235 | 189 | -2.30 | -2.11 | -2.34 | -1.95 | 0 | 860 / 799 |
| 704 | weak | 2 | 187 / 225 | 187 | -6.37 | -5.50 | -5.34 | -5.25 | 0 | 826 / 770 |
| 704 | weak | 3 | 189 / 225 | 189 | -2.81 | -2.86 | -2.74 | -2.56 | 0 | 883 / 753 |
| 1152 | clean | 1 | 189 / 192 | 189 | +0.71 | +0.29 | +0.17 | +0.35 | 0 | 0 / 0 |
| 1152 | clean | 2 | 189 / 192 | 189 | +3.57 | +2.82 | +4.21 | +4.42 | 0 | 0 / 0 |
| 1152 | clean | 3 | 189 / 194 | 189 | -0.37 | -0.59 | -0.19 | +0.12 | 0 | 0 / 0 |
| 1152 | weak | 1 | 189 / 200 | 189 | -0.54 | -1.27 | -0.31 | -0.81 | 0 | 802 / 830 |
| 1152 | weak | 2 | 191 / 199 | 191 | -0.73 | +0.04 | +0.32 | +0.07 | 0 | 837 / 806 |
| 1152 | weak | 3 | 190 / 202 | 190 | -1.81 | -2.43 | -0.97 | -1.90 | 0 | 850 / 848 |

## Decision

Keep the existing 8 MiB stream default. Neither fixed cap
earned a longer endurance run or rollout.

* Earlier Follow versus Cadence. Matching the same positions
  left the three clean P95 regressions unchanged at 8.31, 3.87
  and 3.13 ms. In the heartbeat subset, fresh requests and
  persistent echoes moved together. Their mean changes differed
  by 0.36–0.40 ms. This points to shared path effects and rules
  out unequal sample counts as the sole explanation. It cannot
  attribute the delay to the exit policy alone.
* 704 KiB. Clean fixed-prefix P95 fell 12.70–16.14 ms. The
  corresponding mean improvement was 7.61–8.84 ms. Upload
  goodput fell 4.17–5.19% in clean pairs and 16.55–20.05% with
  loss. Clean post-16 MiB durations stayed within 1 ms of the
  paired reference. With loss the remaining payload also slowed.
* 1152 KiB. Clean prefix P95 rose in two of three pairs.
  Weak upload goodput fell 4.38–6.30%. In weak pair one,
  prefix P95 fell 24.51 ms while common P95 rose 8.18 ms.
  The common mean fell just 0.54 ms. A percentile reversal
  between subsets is a poor basis for a fixed tuning change.

The four new runners exited successfully. The 24 sessions covered
96 windows, 20,736 fresh requests, 30,720 timed persistent echoes
and 6,144 MiB each way. All route, continuity and counter checks
passed. No observed disconnect, failed preparation or fresh open
over 500 ms. Injected losses are included in the queue counts.
All twelve pairs lost upload goodput. No repeatable 30% prefix
P95 or 50% goodput gain was established. The previous endurance
evidence applies to its original settings only.

A more promising follow-up is to measure outstanding credit and
out-of-order delivery at the receiver, then compare earlier
credit updates during sustained loss against the unchanged
sender. Keep separate measurements of time to 16 MiB and later
delivery. Do not infer credit starvation solely from these times.

## Offline verification and rollback

Run `shasum -a 256 -c SHA256SUMS` and `sh verify.sh` in the
archive. The scripts reconstruct eight reports from the raw
series and regenerate all tables. The previous four inputs are
included to make the same-position analysis reproducible.

Omit the credit modes to restore the original trial behavior.
To remove the harness changes revert 7d02e62 then 6426b8e
after checking dependencies. No production rollback is required.
