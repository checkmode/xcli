# First peer open after an idle exit, 2026-12-13

## Finding and decision

The [sustained refill trial](forwarding-glidesoak-20261213.md)
left the first peer request of each upload above 240 ms. Moving
the exit TCP dial and SOCKS method negotiation ahead of demand
removed roughly two 40 ms exit round trips. The timing evidence
localizes the change before authentication. Subsequent CONNECT,
payload and reply intervals remained close to 40 ms each.

All 18 later upload heads completed 79.569–81.770 ms earlier
than their matched controls. Their median reduction per pair
was 31.6–32.1%. This applies to the first open of a regular
recurring burst after learning. All six initial upload heads
changed by less than 0.3 ms. Including those cold heads leaves
the pooled head P95 above 241 ms. A 30% reduction in the
overall first-byte P95 has not been demonstrated here.

Pooled prefix P95 fell 5.7% on clean and 8.9% under loss.
The weak all-position P95 increased in two pairs. Weak early
pauses rose from eight to eleven uploads out of twelve and
upload goodput fell in two pairs. With so few transfers we
cannot attribute this to the predictor. Keep the policy opt-in
pending timing jitter, cancelled bursts, stale socket faults
and a dedicated 30-minute run. The regular schedule favors
prediction. The 100x challenge remains open.

## Controls

Reference main 7504db7. The [read-only inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa and
Xray 26.10.21 at 1b1647c. Measurements used synthetic identities,
loopback-only private networks and low-priority disposable units
on that host. Clean and weak shared host scheduling. No production
service or public provider was exercised or modified.

Both arms used unmodified Hysteria2 clients, the same Lease sender
and two distinct authenticated synthetic SOCKS exits. No QUIC
receive overlay. Access and exit RTTs were 40 ms each. Downstream
capacity stepped through 100/35/100/25/100 Mbps at two-second
intervals with alternating 31 ms shifts on the last two changes.
Upstream was 100 Mbps. Weak added 0.25% access loss per direction.
Three fresh AB BA AB pairs per profile ran four continuous
40 s windows per arm. Upload starts at 20 s. The peer schedules
its first open at 30 ms in each phase. Each policy is evaluated
on 72 positions per phase and the same first 40 positions during
both uploads in a pair.

The [Forecast policy](benchmark_edge.md#forecasting-the-first-peer-open)
learns recurring idle intervals per synthetic outbound. It allows
one timer and one method-only dial if all slots are empty. No
authentication, CONNECT or user payload is sent by the timer.
A real arrival cancels the pending timer. An in-progress fill
remains subject to ordinary single-use ownership and expiration.
The one extra descriptor at the final sample corresponds to a
forecast at the session boundary. Every final drain reconciled
all accepted sockets and preparation counts with zero carry.
Clean cost three extra accepts over 2,661. Weak had equal total
accepts across arms despite variation by pair.

All 10,368 fresh requests, 15,360 measured persistent echo replies
and 96 bulk transfers completed. No connection replacement or
failed preparation was observed. A payload pause is distinct
from a disconnect. No generalization to arbitrary traffic or
public-path latency is justified.

## First peer request per upload

Four successive first-byte times in ms. Positive gain uses the median
of windows 2–4 in each arm. The first window has no prior upload.
Prefix shows the distribution across all 160 requests in positions
1–40 per session. Prepared counts the first upload-phase requests
whose SOCKS method reached the exit before application dispatch.

| Link | Pair | Arm | First opens | Prepared | Prefix P50/P95/P99 | Dials | Unused |
|---|---|---|---|---|---|---|---|
| clean | 1 | cadence | 241.8/253.9/253.1/252.9 | 0 | 170.9/184.6/253.1 | 887 | 13 |
| clean | 1 | forecast | 241.6/172.5/172.6/172.6 | 3 | 170.4/183.3/241.6 | 888 | 14 |
| clean | 2 | forecast | 241.7/173.1/173.2/172.7 | 3 | 173.2/184.3/241.7 | 888 | 14 |
| clean | 2 | cadence | 241.6/254.1/253.9/253.5 | 0 | 172.4/197.8/253.9 | 887 | 13 |
| clean | 3 | cadence | 241.4/253.8/253.1/253.4 | 0 | 174.5/187.1/253.4 | 887 | 13 |
| clean | 3 | forecast | 241.6/173.2/172.7/173.3 | 3 | 170.3/179.5/241.5 | 888 | 14 |
| weak | 1 | cadence | 241.7/254.3/252.9/253.5 | 0 | 165.4/200.7/253.7 | 890 | 16 |
| weak | 1 | forecast | 241.9/172.8/173.0/173.3 | 3 | 165.8/175.4/241.9 | 888 | 14 |
| weak | 2 | forecast | 241.7/172.2/172.5/172.9 | 3 | 165.3/175.2/241.7 | 890 | 16 |
| weak | 2 | cadence | 241.5/253.1/254.2/254.1 | 0 | 164.1/175.3/254.1 | 887 | 13 |
| weak | 3 | cadence | 241.5/253.9/253.8/253.1 | 0 | 165.3/241.4/255.0 | 890 | 16 |
| weak | 3 | forecast | 241.5/172.6/173.1/173.6 | 3 | 164.5/184.9/241.5 | 889 | 15 |

## Pairwise effects

Forecast minus Cadence for the fixed prefix and all 288 upload
phase positions, in ms. Gain refers only to the three later heads.
All includes requests that arrive after payload completion.

| Link | Pair | Gain % | Prefix P95 | Prefix mean | All P95 | Extra dials |
|---|---|---|---|---|---|---|
| clean | 1 | 31.802 | -1.257 | -1.693 | -1.972 | 1 |
| clean | 2 | 31.808 | -13.495 | -2.145 | -10.563 | 1 |
| clean | 3 | 31.642 | -7.583 | -4.779 | -7.028 | 1 |
| weak | 1 | 31.744 | -25.276 | -1.908 | -4.865 | -2 |
| weak | 2 | 32.143 | -0.045 | 0.426 | 1.01 | 3 |
| weak | 3 | 31.798 | -56.438 | -2.034 | 8.46 | -1 |

## Stage decomposition

Medians in ms for the nine later upload heads per profile and arm.
Accept, method and auth are offsets from dispatch. CONNECT, payload
and reply are intervals from the previous milestone. Total includes
dispatch through first reply. Medians do not necessarily add up.

| Link | Arm | Accept | Method | Auth | CONNECT | Payload | Reply | Total |
|---|---|---|---|---|---|---|---|---|
| clean | cadence | 93.10 | 93.11 | 133.17 | 40.07 | 40.13 | 40.16 | 253.53 |
| clean | forecast | -249.53 | -249.51 | 52.41 | 40.06 | 40.11 | 40.16 | 172.75 |
| weak | cadence | 93.33 | 93.41 | 133.47 | 40.06 | 40.11 | 40.16 | 253.84 |
| weak | forecast | -248.38 | -248.35 | 52.49 | 40.10 | 40.16 | 40.17 | 172.86 |

## Transfer and process controls

Download and upload goodput in Mbps use four 64 MiB transfers per
direction divided by their summed durations. Bulk and peer P95
cover fresh download-phase opens in ms. CPU seconds and peak RSS
in MiB sum the core and two clients. Final FD count precedes drain.

| Link | Pair | Arm | Down | Up | Bulk P95 | Peer P95 | CPU | Peak | FDs |
|---|---|---|---|---|---|---|---|---|---|
| clean | 1 | cadence | 48.91 | 90.18 | 198.289 | 174.825 | 20.59 | 123.91 | 24 |
| clean | 1 | forecast | 48.75 | 90.20 | 198.871 | 173.161 | 20.52 | 122.79 | 25 |
| clean | 2 | forecast | 49.00 | 92.05 | 198.775 | 173.171 | 20.95 | 122.72 | 25 |
| clean | 2 | cadence | 48.76 | 91.01 | 199.656 | 176.071 | 20.4 | 122.62 | 24 |
| clean | 3 | cadence | 48.99 | 91.11 | 198.979 | 173.042 | 20.39 | 122.86 | 24 |
| clean | 3 | forecast | 48.80 | 91.10 | 198.608 | 172.365 | 20.03 | 123.24 | 25 |
| weak | 1 | cadence | 48.71 | 91.04 | 198.845 | 180.432 | 20.16 | 122.85 | 24 |
| weak | 1 | forecast | 48.95 | 89.02 | 196.454 | 173.492 | 20.44 | 122.77 | 25 |
| weak | 2 | forecast | 49.00 | 89.00 | 200.047 | 173.05 | 20.74 | 122.73 | 25 |
| weak | 2 | cadence | 48.78 | 90.17 | 199.946 | 174.408 | 20.76 | 122.08 | 24 |
| weak | 3 | cadence | 48.68 | 89.95 | 197.638 | 197.308 | 20.55 | 122.36 | 24 |
| weak | 3 | forecast | 48.62 | 90.05 | 199.147 | 173.549 | 20.12 | 122.1 | 25 |

## Pooled checks

Each cell covers 480 prefix positions including the 12 upload
heads. Report P50/P95/P99 in ms, plus the number of uploads with
a pause over 100 ms between consecutive 256 KiB chunks through
16 MiB. Pooled percentiles do not establish independent repeats.

| Link | Arm | Prefix | Heads | Pauses | Dials |
|---|---|---|---|---|---|
| clean | cadence | 172.5/194.0/253.5 | 253.1/254.1/254.1 | 7 | 2661 |
| clean | forecast | 171.3/182.9/241.6 | 173.1/241.7/241.7 | 6 | 2664 |
| weak | cadence | 164.9/200.7/254.1 | 253.1/254.3/254.3 | 8 | 2667 |
| weak | forecast | 165.3/182.9/241.7 | 173.0/241.9/241.9 | 11 | 2667 |

## Verification and rollback

Build main 9b131bf with Go 1.27.5 linux/amd64 and Xray 1b1647c
using build_reserve.py --pacing --meter --cohort --split-exit.
The rebuild matched the measured binary byte for byte.

    aeb7f52f0f0c9336d77d36e964744566f5d399bc8cb0f6e8e65c3b5330c0434f

See the linked runner instructions. In the extracted data bundle
run shasum -a 256 -c SHA256SUMS and sh verify.sh. The 158 Python
tests passed and older paired and sustained experiments replayed.
Go race tests covered SOCKS and the sender, including cancellation,
unstable gaps, busy slots, cooldown and a failed one-shot dial.
These unit faults do not establish live provider behavior.
Select Cadence to remove prediction in the lab. Discard the
temporary build and units. No production rollback is needed.
