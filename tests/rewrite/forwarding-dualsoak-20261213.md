# Two persistent users on separate fixed exits, 2026-12-13

## Scope and reproduction

Project reference main 7504db7. The [historical inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa with Xray 26.10.21
at 1b1647c. These are isolated synthetic Hysteria2 runs on that
host. All five transient private network namespaces used loopback
and CPUWeight 5. They shared host scheduling. The final two
sessions started around four minutes later to investigate repeated
cold opens. No live service, provider traffic or public path was
tested or changed.

[Runner and audit](benchmark_edge.md#sustained-two-user-comparison)
at f85d622 and 291ffba. The Go 1.27.5 Linux amd64 trial build from
f85d622 reproduced SHA-256
`ac218ca1664840798c204d4337aca908c211dc94518b90a98b4eca777e776c78`.
Both race suites and 156 Python tests passed. The offline bundle
includes five JSONL inputs. Run `shasum -a 256 -c SHA256SUMS`
then `sh verify.sh` to reconstruct the audits and tables.

## Design

Two original clients share a 40 ms RTT access link. Each user
has a distinct synthetic 40 ms RTT authenticated SOCKS exit.
The downstream rate steps through 100/35/100/25/100 Mbps every
two seconds. No loss is injected. The sender setting is 60 mbps.
One arm is one continuous session with 45 windows. Each window
has 20 s for download followed by 20 s for upload, with 64 MiB
per direction. The clients retain their echo sockets throughout.
Both send 72 fresh requests during the download phase. The second
user sends another 72 during the upload phase.

Base uses Bounded, the reference from the [earlier stage](forwarding-stage-20261213.md).
Elastic restricts excess flight to the smaller of 2 ms or 25% of
minimum RTT outside earned pacing premiums. Lease adds immediate
premium revocation on smoothed RTT inflation. All three use Recovery
on each exit. Join retains Lease and allows a short wait for an
almost-ready socket. [Cadence](forwarding-cadence-20261213.md)
adds one demand-triggered preparation on a learned recurring
interval. Authentication and CONNECT remain per request.

## End-to-end results

Each latency triple is pooled P50/P95/P99 in ms from local open
to first byte. Bulk and peer refer to fresh requests from the
transferring and interactive users during download, respectively.
The upload column restricts interactive opens to starts before
the last payload chunk. Rates are medians over whole application
transfers. CPU seconds and peak sampled RSS sum the three proxy
processes once. They exclude the load generator and synthetic exits.

| Arm | Seconds | Bulk opens | Peer opens | Peer during upload | Down / up Mbps | CPU s | Peak MiB |
|---|---|---|---|---|---|---|---|
| base | 1810.95 | 162.2/214.1/242.1 | 161.7/213.1/242.1 | 175.0/194.0/250.7 | 48.73 / 93.58 | 224.95 | 126.07 |
| elastic | 1810.971 | 162.4/199.1/242.1 | 161.8/198.5/241.9 | 175.3/194.3/250.9 | 48.74 / 89.84 | 218.53 | 124.82 |
| lease | 1810.959 | 162.5/199.1/242.1 | 161.8/198.3/242.1 | 174.3/194.5/250.7 | 48.66 / 89.84 | 219.61 | 124.94 |
| join | 1811.004 | 162.4/199.0/242.1 | 161.8/198.5/242.1 | 175.1/194.2/250.7 | 48.88 / 89.85 | 222.54 | 125.21 |
| cadence | 1810.949 | 162.3/179.4/229.6 | 161.7/179.8/241.8 | 173.2/189.7/250.9 | 48.65 / 89.84 | 220.64 | 125.12 |

## Transition timing and repeated windows

The two offsets use 23 normal and 22 delayed windows. Last open
is the interactive request starting immediately before the measured
second rate reduction. In the block rows, each block spans 15
successive windows. Per-user first-byte times are in ms.

| Arm | Subset | Bulk P95 | Peer P95 | Peer P99 | Last open P50 | Last open P95 | Down / up Mbps |
|---|---|---|---|---|---|---|---|
| base | normal | 214.0 | 213.1 | 241.8 | 239.4 | 250.4 | 48.89 / 89.85 |
| base | far | 214.2 | 213.1 | 249.6 | 250.2 | 250.8 | 48.61 / 93.59 |
| base | 1 | 214.0 | 212.8 | 242.1 | 248.5 | 251.0 | 48.73 / 93.58 |
| base | 2 | 213.9 | 213.1 | 241.9 | 248.0 | 250.7 | 48.65 / 89.85 |
| base | 3 | 214.1 | 213.4 | 242.3 | 249.6 | 250.7 | 48.74 / 93.59 |
| elastic | normal | 199.0 | 198.6 | 241.7 | 233.8 | 240.1 | 48.9 / 89.84 |
| elastic | far | 199.1 | 198.4 | 249.8 | 250.4 | 250.8 | 48.61 / 89.84 |
| elastic | 1 | 198.9 | 198.1 | 242.1 | 249.5 | 251.3 | 48.75 / 89.84 |
| elastic | 2 | 198.9 | 198.4 | 242.1 | 248.3 | 251.0 | 48.64 / 89.84 |
| elastic | 3 | 199.3 | 198.6 | 241.8 | 239.0 | 250.7 | 48.74 / 89.84 |
| lease | normal | 199.0 | 198.3 | 241.8 | 225.1 | 229.8 | 48.62 / 89.84 |
| lease | far | 199.3 | 198.3 | 249.9 | 250.3 | 250.7 | 48.75 / 89.84 |
| lease | 1 | 199.3 | 198.2 | 242.2 | 229.4 | 251.2 | 48.78 / 89.84 |
| lease | 2 | 199.2 | 198.3 | 242.1 | 248.2 | 250.6 | 48.89 / 89.84 |
| lease | 3 | 198.9 | 198.4 | 242.1 | 229.8 | 250.4 | 48.49 / 89.85 |
| join | normal | 198.7 | 197.9 | 241.8 | 223.4 | 229.5 | 48.87 / 93.58 |
| join | far | 199.1 | 198.6 | 249.8 | 250.3 | 250.9 | 48.89 / 89.84 |
| join | 1 | 198.4 | 197.8 | 241.9 | 230.4 | 250.7 | 48.88 / 93.58 |
| join | 2 | 199.3 | 198.6 | 242.1 | 229.5 | 251.4 | 48.88 / 89.85 |
| join | 3 | 199.0 | 198.5 | 242.2 | 228.0 | 250.5 | 48.9 / 89.84 |
| cadence | normal | 177.1 | 176.2 | 241.6 | 227.0 | 229.8 | 48.65 / 89.84 |
| cadence | far | 180.0 | 180.5 | 249.7 | 249.8 | 251.0 | 48.65 / 89.85 |
| cadence | 1 | 179.2 | 176.4 | 241.8 | 230.3 | 251.2 | 48.8 / 89.84 |
| cadence | 2 | 179.7 | 180.0 | 241.8 | 248.6 | 250.7 | 48.65 / 89.85 |
| cadence | 3 | 179.6 | 179.7 | 241.8 | 229.8 | 250.4 | 48.52 / 89.85 |

Window pairs use equal indices and the same drop timing. Lower
counts windows with strictly lower interactive P95 than Base.
These are correlated observations within the same long session.

| Arm | Lower | Median P95 delta ms | Worst P95 delta ms | Median down change % | Median up change % |
|---|---|---|---|---|---|
| elastic | 45 / 45 | -14.66 | -12.68 | -0.16 | -3.99 |
| lease | 45 / 45 | -14.85 | -11.6 | -0.07 | -0.01 |
| join | 45 / 45 | -14.83 | -12.81 | 0.17 | -0.00 |
| cadence | 45 / 45 | -32.91 | -12.96 | -0.09 | -0.01 |

## Connections and resources

Probe latency covers persistent echoes from both users and both
directions. CPU and sampled RSS use one observer of the same
three processes. RSS below compares median sums for the first
and last five windows. FDs are combined counts at the last sample
of each window. Gaps are intervals longer than 100 ms between
consecutive upload completions among the first 64 chunks.

| Arm | Echo P95 / max ms | Hits / misses | Unused | Gaps | RSS first / last MiB | FD min / max | Netem drops |
|---|---|---|---|---|---|---|---|
| base | 100.3 / 172.1 | 9454 / 358 | 136 | 20 | 116.84 / 119.56 | 24 / 24 | 0 |
| elastic | 99.3 / 171.3 | 9454 / 358 | 136 | 39 | 116.49 / 121.02 | 24 / 24 | 0 |
| lease | 98.8 / 166.8 | 9454 / 358 | 136 | 30 | 116.93 / 119.54 | 24 / 24 | 0 |
| join | 99.0 / 164.6 | 9455 / 357 | 135 | 25 | 117.2 / 119.29 | 24 / 24 | 0 |
| cadence | 97.5 / 167.9 | 9629 / 183 | 135 | 29 | 116.73 / 123.8 | 24 / 24 | 0 |

## First requests after the quiet period

Windows 1–44 omit the initial sentinel creation. For each user,
the columns show median latency of the first three fresh requests
and pooled P95 for positions 4–72. All figures are milliseconds.
The primary metrics above retain all requests.

| Arm | User | First | Second | Third | Later P95 |
|---|---|---|---|---|---|
| base | peer0 | 241.5 | 241.7 | 161.5 | 183.3 |
| base | peer1 | 241.6 | 241.7 | 161.2 | 182.2 |
| elastic | peer0 | 241.4 | 241.7 | 161.8 | 173.6 |
| elastic | peer1 | 241.6 | 241.7 | 161.1 | 172.9 |
| lease | peer0 | 241.5 | 241.8 | 161.9 | 173.7 |
| lease | peer1 | 241.7 | 241.9 | 161.1 | 172.7 |
| join | peer0 | 241.5 | 241.8 | 161.9 | 173.2 |
| join | peer1 | 241.8 | 241.6 | 161.2 | 172.6 |
| cadence | peer0 | 180.1 | 161.1 | 161.9 | 173.4 |
| cadence | peer1 | 241.6 | 161.2 | 161.1 | 172.6 |

## Holding the sender constant

Each delta is the candidate minus the reference. Latencies are
pooled across all windows. Attempts count preparation starts
observed as prepared or failed plus direct misses. In-flight
work at the final boundary may be absent.

| Reference | Candidate | Bulk P95 ms | Peer P95 ms | Peer P99 ms | Misses | Prepared | Attempts |
|---|---|---|---|---|---|---|---|
| lease | join | -0.18 | +0.17 | -0.07 | -1 | 0 | -1 |
| lease | cadence | -19.71 | -18.52 | -0.34 | -175 | 174 | -1 |
| join | cadence | -19.53 | -18.69 | -0.27 | -174 | 174 | 0 |

## Upload trade-off

First 16 MiB and remainder use per-window medians in ms. The
near-start gap column is P95 of each window's maximum interval
among the first 64 chunk completions. Whole upload time uses the
final application completion. These intervals can include sender
backpressure, receiver scheduling and network delay.

| Arm | First 16 MiB | Remainder | Gap P95 | Whole P50 | Whole P95 | Whole max |
|---|---|---|---|---|---|---|
| base | 1454.8 | 4241.5 | 261.8 | 5736.8 | 5976.0 | 6124.0 |
| elastic | 1694.0 | 4241.5 | 262.7 | 5975.7 | 6000.6 | 6122.9 |
| lease | 1694.0 | 4241.6 | 286.2 | 5975.6 | 6000.6 | 6146.5 |
| join | 1693.7 | 4241.5 | 262.5 | 5975.4 | 5977.5 | 6124.6 |
| cadence | 1693.9 | 4241.5 | 263.4 | 5975.6 | 6001.1 | 6124.7 |

Aggregate Mbps divides all payload bits by summed transfer
durations, including application completion. Gap and clear
compare median full upload times (ms) grouped by whether the
early interval threshold was exceeded. Groups can be small.

| Arm | Aggregate down | Aggregate up | Gap count | Gap ms | Clear ms | Slow fresh opens over 500 ms |
|---|---|---|---|---|---|---|
| base | 48.742 | 91.835 | 20 | 5975.6 | 5736.4 | 0 |
| elastic | 48.723 | 90.257 | 39 | 5975.8 | 5736.3 | 0 |
| lease | 48.677 | 90.978 | 30 | 5976.0 | 5736.5 | 0 |
| join | 48.885 | 91.408 | 25 | 5975.8 | 5736.4 | 0 |
| cadence | 48.690 | 91.070 | 29 | 5975.9 | 5736.2 | 0 |

## Where interactive tail events occur

Counts above 210 ms use one-based request positions during
download. Position 48 is scheduled at 5.9375 s. The cutoff and
positions were selected after examining the live prefixes. The
last column describes remaining positions only and cannot predict
the effect of an intervention.

| Arm | First | Second | Position 48 | Other | All | Other P99 ms |
|---|---|---|---|---|---|---|
| base | 44 | 44 | 45 | 45 | 178 | 213.06 |
| elastic | 44 | 44 | 45 | 0 | 133 | 198.45 |
| lease | 44 | 44 | 45 | 0 | 133 | 198.25 |
| join | 44 | 44 | 45 | 0 | 133 | 198.37 |
| cadence | 44 | 0 | 45 | 0 | 89 | 198.29 |

## Interpretation and decision

All five runners exited successfully after 45 windows each.
Each arm completed 9,812 routed opens including 9,720 fresh
requests, 90 bulk transfers and two persistent sockets. Across
all arms, 48,600 fresh requests and 72,000 timed heartbeats
completed, plus 900 boundary checks. No observed reconnect,
preparation failure, cut, missing reply or queue drop. The
aggregate payload was 14,400 MiB in each direction. Sampled
end-of-window descriptors stayed at 24. Cadence median sampled
RSS rose about 7 MiB from the first to last five windows. The
observed peak stayed below Base. Longer runs would be needed to
bound slow growth.

Cadence lowered pooled interactive P95 by 15.6% versus Bounded
and 9.3% versus Lease. All three ten-minute blocks show the same
direction. Holding the sender constant, Join alone had little
effect. Cadence converted 174 direct misses into prepared hits
relative to Join with equal total attempts. After idle, the bulk
transfer can trigger preparation ahead of the first fresh open.
The interactive user has no preceding bulk request. Its second
open saved about 80 ms while the first still took about 242 ms.
The later-position P95 barely moved relative to Lease. Much of
the overall percentile shift comes from fewer cold requests
occupying the upper tail.

Interactive P99 barely changed. All 89 Cadence opens over 210 ms
fell at the first or 48th positions. At the delayed transition
the last pre-drop P95 remained around 251 ms. Test randomized
arrival offsets and irregular idle intervals in independent
process pairs before drawing conclusions about other users.
Keep controls blind to offsets and avoid scheduled preparation.

Cadence aggregate download and upload changed by -0.11% and
-0.83% relative to Base. Median upload fell 4.0%. Early gaps
occurred in 29 versus 20 windows. Uploads with gaps took about
239 ms longer at the median. The final 48 MiB showed little
difference. [Earlier probe observations](forwarding-upload-20261213.md)
motivate a separate client-side diagnostic. These untraced runs
cannot establish causality.

Keep Cadence as a lab candidate. Each policy has one session,
so 45 matched windows do not satisfy three independent repeats.
The incremental 30% P95 or 50% throughput threshold was missed.
A 100-fold reduction from 213.1 ms would require 2.13 ms, below
even the 40 ms access RTT for a fresh interactive round trip.
A 100-fold download gain from 48.742 Mbps would require 4.87 Gbps
on a link peaking at 100 Mbps. The earlier stock comparison used
a different workload. Do not multiply gains across studies.

## Rollback

Select dualrun-base to remove both experimental changes from this
comparison. To remove the new harness, revert 291ffba followed by
f85d622 on a clean tree after checking for dependent changes.
No production binary, subscription, access rule, DNS setting or
fixed route changed. No service rollback is required.
