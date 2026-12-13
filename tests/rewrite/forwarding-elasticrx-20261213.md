# Receive credit after late QUIC frames, 2026-12-13

## Question

Can a small stream window keep the interactive delay advantage
seen in the [credit comparison](forwarding-creditpair-20261213.md)
and recover the lost upload throughput when access packets drop?
Compare relative to both the 8 MiB baseline and the fixed small
window. The 8 MiB comparison determines the default decision.

## Environment

Project baseline main 7504db7. The earlier [read-only inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa and Xray
26.10.21 at 1b1647c. This study used private loopback namespaces
and synthetic identities and destinations on the same host.
The profiles and later verification overlapped with CPUWeight 5
and shared scheduling. No public traffic measurement, production
load, account change, service restart or deployment was performed.

[Reproduction](benchmark_edge.md#late-frame-receive-credit)
at 9b59a56 with separate build verification at 68ad27d.
Two unchanged Hysteria2 clients share a 40 ms RTT access link.
Each reaches its own 40 ms RTT synthetic authenticated SOCKS
exit. Both use Cadence and the same Lease sender. The downstream
cap steps through 100/35/100/25/100 Mbps at two-second intervals.
The second reduction and restoration alternate between the
original schedule and 31 ms later. Upload stays at 100 Mbps.
Weak adds independent 0.25% loss in each access direction.

Each profile rotates ABC BCA CAB. Every arm starts fresh processes
for four consecutive 40 s windows with two persistent sockets.
Each window carries 64 MiB each way, 320 timed heartbeats and
216 fresh opens. Both users open 72 streams during download.
The peer opens another 72 during upload at 30 ms, then 187.5 ms
and every 125 ms thereafter. The primary interactive comparison
uses the first 40 upload-phase opens per window, matched by
index, all confirmed to start during the transfer on both arms.
Each rotation counts as one independent comparison.

## Algorithm

* A (base) fixes receive credit at 8192 KiB per stream.
* B (fixed) uses 704 KiB, near one access bandwidth-delay product
  after the quic-go 25% update threshold.
* C (adaptive) starts at 704 KiB with a 2048 KiB ceiling. Hold
  ordinary auto-growth for this window combination. Once a
  non-final frame ends at least 128 KiB behind the greatest end
  offset observed on this stream, expand at the next eligible
  window update. Preserve monotonic offsets, connection credit
  checks and client congestion control. The stream never shrinks.

The late offset signal can include duplicate data or reordering.
It cannot count packet loss directly. Headroom measures the
local receive limit minus the latest advancing end offset, not
credit visible to the sender. Zero headroom does not establish
a sender stall duration. Record one aggregate sample per upload
at the first non-final advance reaching 64 MiB. No payload,
identity or per-frame file I/O is involved in measurement.

## Build identity

Go 1.27.5 Linux amd64 with apernet/quic-go 184d081eef3e.
Primary series SHA-256
`83aa4672676e41bf4dc8c726867c71ef1e863858f54b3b92e0bab965a2fcd8e4`.
Its builder used an absolute temporary module replacement.
A second build differed in the embedded temporary paths and
build IDs. The ELF .text sections matched byte for byte. The
committed builder instead uses a relative module path and
resolves the copied source tree before applying overlays. An
intermediate build missing pacing and reserve markers was
discarded without running. The builder now rejects missing
markers. Three corrected builds including one from local main
matched byte for byte. Their hash differs from the primary
series. See the separate verification below.

158 Python regression tests passed. Race-enabled tests passed
for the SOCKS and sender packages and the added quic-go trigger
test. The dependency's upstream suite was excluded. No race
detector was enabled during throughput measurements.

## Per-session results

Prefix and echo show P50/P95/P99 in ms for 160 fresh peer
opens and 80 persistent peer replies in the first five seconds
of upload. Bulk and peer P95 cover fresh opens during download.
Down and up are decimal Mbps over summed transfer durations,
including completion. CPU seconds and sampled peak RSS in MiB
sum two clients and one core, excluding synthetic endpoints.

| Link | Round | Arm | Prefix | Echo | Bulk P95 | Peer P95 | Down | Up | CPU | Peak |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 170.6/185.5/253.3 | 89.0/99.8/121.0 | 199.0 | 175.6 | 48.84 | 90.18 | 20.72 | 123.05 |
| clean | 1 | fixed | 162.3/171.5/253.1 | 81.8/88.6/91.8 | 198.2 | 174.7 | 48.80 | 88.17 | 20.27 | 116.65 |
| clean | 1 | adaptive | 162.2/171.2/253.6 | 81.8/91.5/97.9 | 199.3 | 174.1 | 48.84 | 87.28 | 20.2 | 117.0 |
| clean | 2 | fixed | 162.2/171.8/253.7 | 81.5/90.0/96.2 | 198.7 | 175.4 | 48.65 | 89.83 | 19.93 | 116.65 |
| clean | 2 | adaptive | 162.1/172.1/254.2 | 81.7/88.9/91.6 | 199.0 | 176.0 | 48.99 | 87.31 | 19.16 | 117.44 |
| clean | 2 | base | 173.7/186.4/253.2 | 92.8/101.4/120.7 | 198.7 | 173.4 | 48.69 | 92.06 | 19.44 | 122.87 |
| clean | 3 | adaptive | 162.1/172.3/253.7 | 81.5/89.5/97.4 | 198.8 | 173.3 | 49.10 | 88.21 | 19.2 | 116.72 |
| clean | 3 | base | 169.9/184.4/253.3 | 88.6/98.9/120.5 | 198.9 | 173.5 | 48.67 | 89.28 | 20.63 | 123.0 |
| clean | 3 | fixed | 162.0/171.4/252.7 | 81.5/89.1/93.3 | 198.6 | 173.4 | 49.11 | 88.19 | 20.03 | 116.79 |
| weak | 1 | base | 165.4/201.2/253.2 | 84.2/94.5/120.7 | 199.8 | 173.9 | 49.00 | 90.18 | 20.59 | 122.4 |
| weak | 1 | fixed | 164.5/177.8/253.5 | 84.2/90.5/146.4 | 198.8 | 180.0 | 49.06 | 75.17 | 19.17 | 117.98 |
| weak | 1 | adaptive | 165.6/199.4/253.4 | 84.5/108.2/121.0 | 198.9 | 181.1 | 49.06 | 87.95 | 20.13 | 118.8 |
| weak | 2 | fixed | 164.4/241.6/253.4 | 83.3/87.3/184.2 | 199.7 | 181.1 | 48.87 | 74.22 | 18.9 | 118.93 |
| weak | 2 | adaptive | 164.5/174.4/253.1 | 84.1/91.5/188.7 | 199.3 | 206.9 | 48.77 | 86.89 | 19.2 | 118.62 |
| weak | 2 | base | 165.3/200.3/253.7 | 84.5/92.1/120.1 | 197.8 | 170.8 | 48.86 | 89.84 | 19.01 | 122.39 |
| weak | 3 | adaptive | 167.6/181.0/253.8 | 86.3/95.4/198.8 | 201.9 | 175.7 | 49.16 | 87.75 | 20.02 | 119.2 |
| weak | 3 | base | 164.1/178.0/253.3 | 83.1/91.5/119.7 | 197.4 | 176.3 | 48.99 | 90.11 | 19.73 | 122.12 |
| weak | 3 | fixed | 164.2/174.0/253.5 | 83.4/90.7/100.6 | 198.7 | 169.1 | 48.80 | 74.56 | 18.94 | 117.91 |

## Matched changes

Adaptive minus the named reference within a round. Negative
latency deltas and positive throughput changes favor Adaptive.
Common pairs only positions started before the last upload
payload chunk on both arms. All includes 72 positions per
window. First and rest are differences in median time to
16 MiB and median duration from there to the last chunk.
All time differences are milliseconds.

| Link | Round | Ref | Prefix P95 | Prefix mean | Common P95 | All P95 | Down % | Up % | First | Rest |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -14.36 | -7.60 | -14.40 | -13.38 | -0.01 | -3.22 | +228.87 | +2.22 |
| clean | 1 | fixed | -0.32 | -0.00 | -1.04 | -1.10 | +0.09 | -1.01 | +115.21 | +1.67 |
| clean | 2 | base | -14.30 | -9.94 | -17.72 | -16.47 | +0.61 | -5.16 | +471.30 | +0.61 |
| clean | 2 | fixed | +0.28 | +0.01 | -0.02 | +0.07 | +0.69 | -2.81 | +232.80 | -0.40 |
| clean | 3 | base | -12.14 | -7.12 | -12.14 | -12.16 | +0.88 | -1.20 | +109.75 | +0.72 |
| clean | 3 | fixed | +0.81 | +0.19 | +0.81 | +1.86 | -0.02 | +0.02 | -2.21 | -0.29 |
| weak | 1 | base | -1.72 | +2.24 | +9.95 | +12.93 | +0.13 | -2.48 | +117.73 | -16.09 |
| weak | 1 | fixed | +21.64 | +4.37 | +20.30 | +16.84 | +0.00 | +17.00 | -178.41 | -870.65 |
| weak | 2 | base | -25.87 | -2.38 | -7.06 | -2.32 | -0.17 | -3.28 | +253.07 | -22.46 |
| weak | 2 | fixed | -67.14 | -1.49 | -38.57 | -0.02 | -0.20 | +17.06 | -128.70 | -896.52 |
| weak | 3 | base | +3.02 | +3.13 | +3.57 | +4.50 | +0.34 | -2.63 | +153.81 | -3.45 |
| weak | 3 | fixed | +7.02 | +4.28 | +7.05 | +5.44 | +0.74 | +17.68 | -233.24 | -876.26 |

## Receive observations

Low counts advancing non-final frame offsets leaving less than
64 KiB until the current local stream limit. Zero counts streams
whose minimum headroom hit zero. Late and deep count offsets
behind the running maximum and the subset behind by at least
128 KiB. Growth reports streams promoted out of four. At and
delay are the median promotion offset and median additional
high-water advance between trigger and promotion, both in KiB.
Gaps count uploads with a completion interval over 100 ms among
the first 64 chunks. Drops include injected access loss.

| Link | Round | Arm | Advances | Low | Zero | Late | Deep | Growth | At | Delay | Gaps | Drops |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 196858 | 0 | 0 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 1 | fixed | 196698 | 269 | 3 | 0 | 0 | 0 | – | – | 2 | 0 |
| clean | 1 | adaptive | 196813 | 234 | 3 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | fixed | 196857 | 254 | 3 | 0 | 0 | 0 | – | – | 0 | 0 |
| clean | 2 | adaptive | 196849 | 222 | 3 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 2 | base | 196791 | 0 | 0 | 0 | 0 | 0 | – | – | 1 | 0 |
| clean | 3 | adaptive | 196917 | 244 | 3 | 0 | 0 | 0 | – | – | 2 | 0 |
| clean | 3 | base | 196849 | 0 | 0 | 0 | 0 | 0 | – | – | 4 | 0 |
| clean | 3 | fixed | 196896 | 251 | 3 | 0 | 0 | 0 | – | – | 2 | 0 |
| weak | 1 | base | 196297 | 0 | 0 | 503 | 502 | 0 | – | – | 3 | 876 |
| weak | 1 | fixed | 196533 | 1424 | 4 | 523 | 498 | 0 | – | – | 1 | 766 |
| weak | 1 | adaptive | 196187 | 226 | 3 | 559 | 559 | 4 | 3475.0 | 1.4 | 2 | 878 |
| weak | 2 | fixed | 196482 | 1240 | 4 | 540 | 518 | 0 | – | – | 2 | 822 |
| weak | 2 | adaptive | 196338 | 238 | 3 | 541 | 530 | 4 | 4225.4 | 0.6 | 4 | 839 |
| weak | 2 | base | 196270 | 0 | 0 | 534 | 530 | 0 | – | – | 3 | 887 |
| weak | 3 | adaptive | 196398 | 242 | 4 | 516 | 510 | 4 | 2531.9 | 0.0 | 2 | 891 |
| weak | 3 | base | 196255 | 0 | 0 | 573 | 572 | 0 | – | – | 3 | 923 |
| weak | 3 | fixed | 196300 | 1025 | 4 | 530 | 513 | 0 | – | – | 3 | 744 |

## Totals by policy

Timed echo and fresh counts include both users and all scheduled
positions. Max fresh and echo report milliseconds. Final FDs
sum three process samples per session. Low rate uses the total
number of advancing frame offsets as denominator.

| Link | Arm | Fresh | Max fresh | Echo | Max echo | Low % | Zero | Growth | Final FDs |
|---|---|---|---|---|---|---|---|---|---|
| clean | base | 2592 | 253.7 | 3840 | 162.39 | 0.0 | 0 | 0 | 24/24/24 |
| clean | fixed | 2592 | 253.91 | 3840 | 164.15 | 0.1311 | 9 | 0 | 24/24/24 |
| clean | adaptive | 2592 | 254.16 | 3840 | 163.52 | 0.1185 | 9 | 0 | 24/24/24 |
| weak | base | 2592 | 254.22 | 3840 | 183.44 | 0.0 | 0 | 0 | 24/24/24 |
| weak | fixed | 2592 | 254.28 | 3840 | 188.37 | 0.626 | 12 | 0 | 24/24/24 |
| weak | adaptive | 2592 | 264.63 | 3840 | 198.81 | 0.1199 | 10 | 12 | 24/24/24 |

## Primary interpretation

Adaptive never grew on the twelve clean uploads. It grew on
all twelve weak uploads. Weak low-headroom frequency fell from
0.6260% for fixed 704 KiB to 0.1199% for adaptive. Ten adaptive
uploads still reached zero at least once. The 8 MiB reference
never went below 64 KiB. A count of low observations is weighted
by offset advances and does not indicate duration.

Against fixed 704 KiB, weak upload goodput rose 17.00%, 17.06%
and 17.68%. The final 48 MiB took 871–897 ms less at the median.
Against 8 MiB it still lost 2.48%, 3.28% and 2.63%. Median time
to 16 MiB increased by 118–253 ms while the rest was 3–22 ms
faster. Further growth after the first 16 MiB appears unlikely
to recover the remaining difference in this workload.

Clean prefix P95 fell 12.14–14.36 ms versus 8 MiB. The fixed
small window achieved comparable latency. Clean upload goodput
fell 1.20–5.16%. Weak prefix P95 changed by -1.72, -25.87 and
+3.02 ms versus 8 MiB. In round one, common and all-position
P95 went up even though prefix P95 went down. Inspecting the
mean and matching subset is important for these small tails.

# Separate validation of the committed builder

SHA-256 `65da10f0a2a493a89c0b8d142a6ff1022df7b096f6041e6c37b5881838cc8f61`.
One independent ABC rotation on each link. These results are
excluded from the primary series. The checker records
build_verified=true and complete=false for each. Adaptive
grew in all four weak uploads and none of the clean ones.
Weak upload goodput recovered 15.93% relative to the small
window and remained 1.76% below the large window. Weak prefix
P95 rose 21.93 ms against the large window while the prefix
mean rose 1.51 ms. This reinforces the tail-risk finding.

## Per-session results

Prefix and echo show P50/P95/P99 in ms for 160 fresh peer
opens and 80 persistent peer replies in the first five seconds
of upload. Bulk and peer P95 cover fresh opens during download.
Down and up are decimal Mbps over summed transfer durations,
including completion. CPU seconds and sampled peak RSS in MiB
sum two clients and one core, excluding synthetic endpoints.

| Link | Round | Arm | Prefix | Echo | Bulk P95 | Peer P95 | Down | Up | CPU | Peak |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 174.7/189.1/254.2 | 93.0/103.9/120.4 | 198.6 | 175.9 | 48.65 | 90.20 | 19.38 | 121.63 |
| clean | 1 | fixed | 162.2/171.4/253.0 | 81.8/91.0/93.2 | 198.2 | 175.4 | 48.98 | 87.30 | 19.03 | 117.34 |
| clean | 1 | adaptive | 162.2/172.4/253.4 | 81.8/89.1/95.1 | 198.3 | 176.2 | 48.90 | 86.42 | 18.59 | 116.85 |
| weak | 1 | base | 165.4/177.9/253.0 | 84.7/93.9/142.9 | 198.0 | 173.6 | 48.44 | 89.11 | 19.47 | 122.18 |
| weak | 1 | fixed | 164.3/172.0/253.3 | 83.7/90.4/94.5 | 199.0 | 175.2 | 48.50 | 75.51 | 18.39 | 118.96 |
| weak | 1 | adaptive | 165.0/199.8/253.6 | 84.4/92.6/120.4 | 199.6 | 174.9 | 48.70 | 87.54 | 19.13 | 118.83 |

## Matched changes

Adaptive minus the named reference within a round. Negative
latency deltas and positive throughput changes favor Adaptive.
Common pairs only positions started before the last upload
payload chunk on both arms. All includes 72 positions per
window. First and rest are differences in median time to
16 MiB and median duration from there to the last chunk.
All time differences are milliseconds.

| Link | Round | Ref | Prefix P95 | Prefix mean | Common P95 | All P95 | Down % | Up % | First | Rest |
|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -16.70 | -10.60 | -17.80 | -17.54 | +0.51 | -4.20 | +232.66 | +0.36 |
| clean | 1 | fixed | +0.94 | +0.12 | +0.26 | +0.38 | -0.15 | -1.01 | +2.62 | -0.13 |
| weak | 1 | base | +21.93 | +1.51 | +6.67 | -1.10 | +0.52 | -1.76 | +121.66 | +0.58 |
| weak | 1 | fixed | +27.78 | +3.42 | +12.93 | +3.85 | +0.40 | +15.93 | -262.25 | -768.23 |

## Receive observations

Low counts advancing non-final frame offsets leaving less than
64 KiB until the current local stream limit. Zero counts streams
whose minimum headroom hit zero. Late and deep count offsets
behind the running maximum and the subset behind by at least
128 KiB. Growth reports streams promoted out of four. At and
delay are the median promotion offset and median additional
high-water advance between trigger and promotion, both in KiB.
Gaps count uploads with a completion interval over 100 ms among
the first 64 chunks. Drops include injected access loss.

| Link | Round | Arm | Advances | Low | Zero | Late | Deep | Growth | At | Delay | Gaps | Drops |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 196844 | 0 | 0 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 1 | fixed | 196869 | 288 | 3 | 0 | 0 | 0 | – | – | 3 | 0 |
| clean | 1 | adaptive | 196820 | 242 | 3 | 0 | 0 | 0 | – | – | 4 | 0 |
| weak | 1 | base | 196191 | 0 | 0 | 501 | 501 | 0 | – | – | 4 | 890 |
| weak | 1 | fixed | 196495 | 1160 | 4 | 461 | 448 | 0 | – | – | 2 | 783 |
| weak | 1 | adaptive | 196410 | 292 | 3 | 525 | 525 | 4 | 2265.9 | 0.0 | 2 | 874 |

## Totals by policy

Timed echo and fresh counts include both users and all scheduled
positions. Max fresh and echo report milliseconds. Final FDs
sum three process samples per session. Low rate uses the total
number of advancing frame offsets as denominator.

| Link | Arm | Fresh | Max fresh | Echo | Max echo | Low % | Zero | Growth | Final FDs |
|---|---|---|---|---|---|---|---|---|---|
| clean | base | 864 | 254.22 | 1280 | 162.76 | 0.0 | 0 | 0 | 24 |
| clean | fixed | 864 | 253.48 | 1280 | 162.47 | 0.1463 | 3 | 0 | 24 |
| clean | adaptive | 864 | 253.6 | 1280 | 161.63 | 0.123 | 3 | 0 | 24 |
| weak | base | 864 | 263.45 | 1280 | 161.44 | 0.0 | 0 | 0 | 24 |
| weak | fixed | 864 | 253.75 | 1280 | 161.15 | 0.5903 | 4 | 0 | 24 |
| weak | adaptive | 864 | 371.43 | 1280 | 163.01 | 0.1487 | 3 | 4 | 24 |

## Decision, verification and rollback

Keep 8 MiB as the default. Retain the experimental growth rule
only in the lab. No consistent 30% reduction in peer P95 or
50% goodput improvement was observed. A single reordering event
may be unrelated to sustained loss. Test transient reordering
and the early upload phase before considering any broader use.
These measurements cannot establish a 100-fold gain.

All four runners exited successfully. Across both builds the
audits accepted 24 process groups with 96 windows, 20,736 fresh
requests, 30,720 timed persistent replies and 6,144 MiB per
direction. No observed missing reply, reconnect, preparation
failure or fresh request exceeding 500 ms. Each process group
lasted about 161 seconds. No new 30 minute endurance result is
claimed for this policy.

The offline package includes four raw inputs and both digests.
Run `shasum -a 256 -c SHA256SUMS` then `sh verify.sh` to
recompute the four JSON audits and both sets of tables. The
verify directory contains only the corrected builder series.

Omit --credit and the rx modes to leave this experiment out.
For source rollback revert 68ad27d followed by 9b59a56 after
reviewing dependent changes. Production settings, user access,
fixed routes, client configuration, DNS and subscriptions did
not change. No production rollback is required.
