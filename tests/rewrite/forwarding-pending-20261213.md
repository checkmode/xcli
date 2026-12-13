# Following a pending fixed-exit setup, 2026-12-13

Reference main 7504db7. [Earlier delay sweep](forwarding-bounded-soak-20261213.md)
found that the first fresh request after the download start set the
20 ms access P99. [Reproduction](benchmark_edge.md#wait-for-one-in-progress-socks-greeting).
The last recorded dmit-la inventory was rust-user-connections-7faiuhqa
with Xray 26.10.21 at 1b1647c. Tests use fresh private loopback
namespaces, a stock client, synthetic identities and a synthetic
SOCKS server. Workloads ran concurrently on one host. No live user,
provider, public path or production service was tested. All arms
used the same Linux amd64 Go 1.27.5 laboratory executable, SHA-256
`efaabb35692da2f4d58984d549ab567c0019fea228d8141953aba43f771bc000`.

## Mechanism

Recovery starts at most one preparation per checkout and never waits
for it. Join keeps that admission policy. It tracks one in-progress
TCP setup and method negotiation per outbound. If no spare is ready,
one caller may wait during the last third of the estimated setup
duration. The estimate is the preceding tracked successful fill
duration. The timer budget is one third of that estimate capped at
30 ms. A retry or cooldown disables waiting. No lock is held during
the wait. Request cancellation wakes the caller. On notification
or timeout the original single-use checkout checks liveness and expiry
and falls back to a normal dial on a miss. No application data or
credentials are sent speculatively. Each use still requires independent
authentication and CONNECT. Only the synthetic destination is eligible.

## Bounded sender and fresh application requests

Each RTT has three fresh paired trials in AB, BA, AB order. The
exit adds 40 ms RTT. TCP and method selection together take roughly
80 ms in the fixture. The first fresh open is due 62.5 ms after
download start on already established QUIC. It follows a sentinel
and a bulk open. The measured effect is specific to this overlap.
The client does not supply an early hint. Downstream capacity
changes from 100 Mbps to 35/100/25/100 at 2/4/6/8 seconds.

All times are ms from local open to first reply. Probe lists are
chronological. P50/P95/P99 pool 216 fresh opens per row. Down and
up are median full-transfer Mbps for 64 MiB in each direction.
Hits, stale slots and accepts sum three trials. CPU is median process
seconds per 40 s trial and RSS is sampled peak MiB.

Access RTT | Policy | First probe | P50 | P95 | P99 | Down | Up | Hits | Stale | Accepts | CPU | RSS
---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
20 | recovery | 221.615 / 221.249 / 221.314 | 142.076 | 148.821 | 221.249 | 50.099 | 93.144 | 216 | 6 | 231 | 4.84 | 83.05
20 | join | 159.453 / 159.151 / 159.41 | 141.742 | 148.666 | 185.858 | 50.079 | 89.732 | 219 | 3 | 228 | 4.83 | 82.61
40 | recovery | 241.495 / 241.684 / 241.448 | 161.884 | 181.615 | 250.984 | 48.925 | 87.721 | 216 | 6 | 231 | 4.71 | 79.63
40 | join | 178.971 / 179.214 / 179.201 | 161.963 | 179.214 | 251.097 | 48.618 | 87.698 | 219 | 3 | 228 | 4.71 | 79.72
60 | recovery | 261.375 / 261.348 / 261.35 | 181.965 | 255.971 | 315.671 | 48.983 | 85.484 | 216 | 6 | 231 | 4.64 | 84.06
60 | join | 198.953 / 199.131 / 199.236 | 181.956 | 252.509 | 315.007 | 48.703 | 85.484 | 219 | 3 | 228 | 4.73 | 80.47

## Spacing and failure controls

Three paired trials per schedule. Both policies use the original
sender and the same synthetic 120 ms ingress lead. Groups of four
arrive 1.6 s apart for quiet and 1 s apart for regular. Resume uses
0, 1.6, 3.2, 4.22 and 5.24 s. Peer closes prepared sockets on the
fixture side. Repeat P95 is the median of three per-run P95s after
the first group. Counts are totals.

Schedule | Policy | Hits | Dials | Peer closes | Repeat P95 ms
---|---|---:|---:|---:|---:
quiet | recovery | 0 | 72 | 0 | 242.233631
quiet | join | 0 | 72 | 0 | 242.27296
regular | recovery | 48 | 72 | 0 | 162.137909
regular | join | 48 | 72 | 0 | 162.440356
resume | recovery | 3 | 84 | 0 | 242.194253
resume | join | 3 | 84 | 0 | 242.084698
peer | recovery | 39 | 183 | 27 | 242.285671
peer | join | 39 | 183 | 27 | 242.208643

## Decision

Keep join as a laboratory candidate. At commit 64e3523, 140 Python
tests and both Go package race suites passed. A clean main rebuild
matched the tested executable. The virtual-clock tests exercise
cancellation, notification and timer expiry without holding the
group mutex. The exit can still fail after a waiter starts. In
that case the timer can add up to 30 ms plus scheduling delay before
normal fallback. A competing checkout can take the ready socket first.
The timer and last observed setup time do not guarantee a hit.

Each of nine matched first probes saved 61.904 to 62.524 ms. Every
trial recorded 75 authenticated connections, one more prepared hit
and one fewer stale slot for join versus its paired control. No
additional admission was needed. With 20 ms access RTT the pooled
P99 fell 16.0%. With 40 and 60 ms access the effect on P99 was
under 1 ms. Those profiles remain sensitive to the capacity change.
The 20 ms upload median was 3.66% lower. The three matched changes
were -0.04%, -0.09% and -3.66%. Keep this as a regression watch.

Across the 18 transfer runs there were 1,296 fresh replies, 2,880
verified persistent echoes and 1,152 MiB in each direction. Another
24 controls completed 648 exchanges. The sparse, regular, resume and
peer closure schedules matched their respective control dial counts.
The peer test confirmed 27 closures per policy. Only the laboratory
tests used this code. This is neither a cold transport measurement
nor a 30-minute test of join. The preceding long run validates the
bounded sender with recovery only. Vary the arrival offset and exit
setup time before generalizing the effect. Omit the trial binary to
roll back. No production clients, fixed routes, DNS, subscriptions
or permissions changed.
