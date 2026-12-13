# Separating flight limits and fast revocation, 2026-12-13

The [Lease comparison](forwarding-leasepeer-20261213.md) changed
two controls together. This follow-up gives each its own switch
inside the same disposable Xray build. The treatment names are
local fixture settings.

| Arm | Conditional window W | Fast revocation R |
|---|---|---|
| Base | off | off |
| Elastic | on | off |
| Revoke | off | on |
| Lease | on | on |

Base retains Bounded pacing and permits 25% extra flight over
the product of estimated rate and minimum RTT. W limits that
extra flight to at most 2 ms of data outside credit-backed
premium sends. R cancels the premium and clears the clean sample
history upon a nonempty ACK batch with smoothed RTT exceeding
minimum RTT by at least max(3 ms, minimum RTT / 12). All four
arms retain the same original accounting for actual bytes sent.
No future schedule is supplied to the congestion controller.

## Method and provenance

Project baseline 7504db7. The [inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa and Xray 26.10.21
at 1b1647c. All traffic here is synthetic in transient private
network namespaces on that host. Profiles overlapped in wall time
and shared CPU resources. No public or production path was measured.

[Procedure](benchmark_edge.md#independent-window-and-revocation-controls)
at 5f91a31 with offline analysis at 2c2ece1 and 223f8ba. Linux amd64
Go 1.27.5 lab build SHA-256
`ac218ca1664840798c204d4337aca908c211dc94518b90a98b4eca777e776c78`.
Rebuilding from the commit gave identical bytes. Both Go race
suites and 155 local regression tests passed. The previous Margin
and Lease data also passed the updated checker.

Two original Hysteria2 clients have independent authenticated SOCKS
exits and warm Recovery preparation. Access and exit RTTs are 40 ms
each. One user transfers 64 MiB per direction. Both issue 72 fresh
opens during download and maintain persistent echoes. The other
user issues 72 more opens during upload. Step changes downstream
capacity through 100/35/100/25/100 Mbps in two-second intervals.
Far moves the last two changes 31 ms later. Weak adds 0.25% loss
to Step. Trace instruments Step separately. Each scenario contains
three blocks of four runs with a different order in each block.
Three replicates cannot balance all four order positions.

## Application results

The two latency columns are pooled fresh download first-byte
percentiles in ms. Peer denotes the interactive user. Rates and
combined CPU seconds are medians across three runs. RSS is the
largest sampled sum across the clients and core.

| Scenario | Arm | Bulk P50/P95/P99 | Peer P50/P95/P99 | Down / up Mbps | CPU s | MiB |
|---|---|---|---|---|---|---|
| step | base | 162.1/182.1/251.1 | 161.7/180.0/250.4 | 48.73 / 87.70 | 5.08 | 116.15 |
| step | elastic | 162.2/173.6/251.4 | 161.6/166.0/250.8 | 49.40 / 87.66 | 4.91 | 115.82 |
| step | lease | 162.2/167.3/241.4 | 161.7/166.3/229.8 | 49.13 / 87.67 | 5.05 | 115.67 |
| step | revoke | 162.0/182.0/251.4 | 161.6/178.7/250.6 | 48.76 / 87.66 | 4.81 | 115.77 |
| far | base | 162.0/211.7/251.6 | 161.6/182.7/250.7 | 49.10 / 87.36 | 5.13 | 116.4 |
| far | elastic | 162.5/196.4/251.6 | 161.7/166.1/250.8 | 49.51 / 87.67 | 5.14 | 116.09 |
| far | lease | 162.2/196.2/251.4 | 161.6/166.0/250.5 | 49.05 / 87.63 | 4.89 | 116.02 |
| far | revoke | 162.0/210.8/250.8 | 161.6/183.1/250.6 | 49.08 / 87.67 | 5.04 | 116.71 |
| weak | base | 162.0/185.8/250.8 | 161.7/179.1/250.8 | 49.05 / 87.65 | 5.05 | 117.12 |
| weak | elastic | 162.3/173.9/251.0 | 161.7/167.5/250.4 | 49.07 / 87.42 | 4.87 | 116.68 |
| weak | lease | 162.4/197.6/241.7 | 161.7/168.5/229.4 | 49.10 / 91.19 | 4.9 | 117.12 |
| weak | revoke | 162.1/187.8/242.0 | 161.6/181.3/250.3 | 48.89 / 87.35 | 4.81 | 116.49 |
| trace | base | 162.0/183.0/251.4 | 161.6/178.4/250.6 | 49.15 / 87.65 | 4.93 | 115.92 |
| trace | elastic | 162.3/173.3/251.6 | 161.6/166.0/250.4 | 49.43 / 87.66 | 4.95 | 116.2 |
| trace | lease | 162.2/168.2/241.2 | 161.7/166.0/229.6 | 49.18 / 87.77 | 5.15 | 117.28 |
| trace | revoke | 162.2/184.1/251.6 | 161.6/181.2/250.5 | 49.02 / 87.66 | 5.08 | 116.3 |

## Effects within four-run blocks

Median difference across three blocks in ms or Mbps. Negative time
and positive rate changes favor enabling a switch. W is the
conditional window, R is immediate revocation. Each comparison
holds the other switch fixed. Interaction is computed within each block before taking medians, as the second column
of differences minus the first.

| Scenario | Metric | W alone | W with R | R alone | R with W | Both vs Base | Interaction |
|---|---|---|---|---|---|---|---|
| step | peer95 | -12.85 | -12.35 | -1.26 | -1.70 | -14.54 | 0.12 |
| step | before | 0.46 | -20.74 | 0.16 | -20.97 | -20.59 | -21.20 |
| step | download | 0.67 | 0.38 | -0.30 | 0.01 | 0.40 | 0.30 |
| step | upload | -0.34 | 0.04 | -0.38 | 0.05 | -0.03 | 0.38 |
| far | peer95 | -16.60 | -16.99 | 0.61 | -0.14 | -16.73 | -0.77 |
| far | before | 0.10 | -0.28 | -0.02 | -0.18 | -0.32 | -0.40 |
| far | download | 0.39 | -0.18 | -0.03 | -0.50 | -0.21 | -0.57 |
| far | upload | 0.30 | -0.03 | 0.31 | -0.02 | 0.28 | -0.33 |
| weak | peer95 | -13.77 | -9.86 | 5.78 | -2.45 | -11.77 | -26.28 |
| weak | before | -0.51 | -20.79 | -0.46 | -20.86 | -21.24 | -19.77 |
| weak | download | 0.22 | 0.21 | -0.15 | -0.06 | 0.14 | 0.19 |
| weak | upload | -0.23 | 3.84 | -0.30 | 0.56 | 3.54 | 1.09 |
| trace | peer95 | -11.15 | -14.94 | 5.69 | -2.80 | -11.05 | -6.25 |
| trace | before | -0.14 | -20.78 | -0.05 | -21.04 | -20.83 | -20.70 |
| trace | download | 0.19 | 0.16 | -0.22 | -0.25 | 0.01 | 0.07 |
| trace | upload | 0.04 | -0.28 | 0.05 | 0.08 | 0.12 | -0.27 |

## Sampling around the second reduction

Values are per run. Pre shows boosted samples over total in the
preceding 100 ms. End is the first sampled non-premium target in
the next 300 ms, relative to the change command start. Flight
is the prior 100 ms median. Queue is the maximum sampled netem
backlog, including packets held for simulated delay. Last open
times the interactive user's last fresh open before the change.

| Arm | Pre | End ms | Flight kB | Queue kB | Peak smoothed RTT ms | Last open ms |
|---|---|---|---|---|---|---|
| base | 19/19 | 113.49 | 395.0 | 346.9 | 130.69 | 250.832 |
| elastic | 20/20 | 104.99 | 394.7 | 345.5 | 130.308 | 250.6 |
| lease | 19/19 | 54.99 | 395.0 | 340.9 | 128.139 | 229.563 |
| revoke | 19/19 | 53.54 | 394.7 | 345.3 | 130.459 | 250.493 |
| revoke | 19/19 | 54.33 | 394.7 | 344.8 | 130.45 | 250.805 |
| lease | 20/20 | 53.48 | 395.0 | 340.9 | 128.264 | 230.224 |
| elastic | 20/20 | 102.58 | 395.0 | 345.5 | 130.104 | 250.424 |
| base | 19/19 | 101.8 | 395.0 | 345.2 | 130.282 | 250.559 |
| elastic | 19/19 | 103.87 | 395.0 | 346.9 | 130.296 | 250.784 |
| base | 19/19 | 108.99 | 394.7 | 346.8 | 130.457 | 250.576 |
| revoke | 19/19 | 51.82 | 395.0 | 345.6 | 130.256 | 250.524 |
| lease | 20/20 | 53.27 | 395.0 | 340.9 | 127.934 | 229.744 |

## Upload timing

Pool the nine uninstrumented trials per arm, keeping the two
peers separate. Count a gap when successive completions among the
first 64 upload chunks are more than 100 ms apart. Times in ms
are medians. The first interval includes connection setup.

| Arm | Runs with gap | First 16 MiB | Last 48 MiB |
|---|---|---|---|
| base | 7 / 9 | 1842.577 | 4241.699 |
| elastic | 8 / 9 | 1842.262 | 4241.59 |
| revoke | 7 / 9 | 1867.318 | 4241.38 |
| lease | 7 / 9 | 1843.202 | 4241.568 |

For the same uninstrumented runs, group probes by whether their
send time fell inside a gap. Include starts from 250 ms into
the upload phase to just before chunk 64 completes. Bulk and
peer are persistent echoes. Fresh opens belong to the second user.
Counts vary with the duration of each gap and upload.

| Probe | When | N | P50 ms | P95 ms | P99 ms |
|---|---|---|---|---|---|
| bulk | inside | 28 | 95.659 | 120.884 | 124.776 |
| bulk | outside | 218 | 87.988 | 121.284 | 121.624 |
| peer | inside | 28 | 80.331 | 86.683 | 125.464 |
| peer | outside | 218 | 86.898 | 120.891 | 121.182 |
| fresh | inside | 60 | 161.008 | 164.629 | 217.373 |
| fresh | outside | 396 | 166.24 | 201.381 | 201.595 |

Match fresh opens by workload, arm and request index within
the same upload phase. The difference is the mean latency for
starts inside gaps minus the mean for starts outside. Keep only
cells with both conditions. Cells may share the same trial.

| Scenario | Eligible cells | Matched cells | Negative deltas | Median delta ms |
|---|---|---|---|---|
| step | 52 | 11 | 11 | -4.118 |
| far | 52 | 7 | 7 | -1.347 |
| weak | 52 | 15 | 13 | -1.985 |

## Decision

The conditional window explains most of the interactive user's
P95 reduction. Across nine uninstrumented blocks W alone reduced
P95 in eight with a median change of -14.19 ms. R alone reduced
it in four with a median change of +0.56 ms. Together they reduced
it in all nine, by 4.08 to 17.08 ms with a median of 14.56 ms.
These are within-block changes. The first table pools the raw
requests per arm, so its percentiles need not give the same deltas.

The last interactive open before the second reduction tells a
different story. In Step neither switch alone improved its median
within-block change. Together they saved 20.59 ms. Trace shows R
ending premium sends roughly 50 ms earlier even without W, but
only the combined arm shortened this open by about 21 ms. All
arms were still boosted immediately before the reduction. Moving
the change by 31 ms reduced the combined benefit to 0.32 ms in
Far. Do not extrapolate this effect to other request offsets.

Lease minus Base download changes ranged from -0.23 to +0.91 Mbps,
with median +0.06. Upload varied from -3.76 to +3.90 Mbps, with
median -0.01. In Weak, pooled bulk-user P95 rose from 185.8 to
197.6 ms under Lease, while Elastic achieved 173.9 ms. Preserve
both as candidates. No default change is warranted. Investigate
the weak bulk tail and sample additional offsets before choosing
a policy for longer validation.

Early upload gaps affected 29 of 36 uninstrumented runs and
appeared in all arms. Only 33 matched cells out of 156 covered
both inside and outside a gap. In 31 of those cells the peer's
fresh mean was lower inside. The pooled inside P99 was higher
on just 60 samples. The experiment did not control gap timing
or measure client BBR state. These data do not establish that
a gap helps the peer or that either switch causes a gap.

All 48 independent 40 s windows completed 10,560 routed requests,
including 10,368 fresh echoes, plus 15,360 persistent echoes and
96 bulk transfers. No application errors, crossed exits or
disconnects were observed. This is short-run evidence. Roll back
by omitting the temporary binary. No production service, client,
permissions, subscriptions, fixed exits or DNS settings changed.
