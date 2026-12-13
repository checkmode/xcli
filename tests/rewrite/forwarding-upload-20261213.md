# Locating early Hysteria2 upload gaps, 2026-12-13

## Decision

Retain the 8 MiB default. Reducing the server stream receive window
to 2 MiB did not consistently improve upload throughput. All three
ordinary-client weak-network pairs had higher download-phase
first-byte P95 with the smaller window. Random loss was unpaired,
so the magnitude and mechanism of that change remain uncertain.

## Test design

Project baseline main 7504db7, [prior stage](forwarding-stage-20261213.md).
The earlier inventory recorded dmit-la rust-user-connections-7faiuhqa
and Xray 26.10.21 at 1b1647c. These experiments used private loopback
namespaces on that host, synthetic endpoints and an authenticated
SOCKS exit. There was no public route, production traffic, real
provider or deployment. [Reproduce](benchmark_edge.md#upload-progress-and-client-probertt)
with runner 5826bc4, Go 1.27.5 and Xray 1b1647c.

The upload group runs the original client and the traced server.
The probes group uses the traced executable for both endpoints,
adding client phase events. Each digest matched a separate rebuild.
The two client groups are separate experiments. File writes at
probe transitions can perturb the diagnostic timing. The server
flushes each counter series once at 64 MiB.

* Upload SHA-256 `3af658d44c8064b879b4ee03c0ad361f322b496a44471baafbb527866ca53e02`
* Probes SHA-256 `efc1605102f56f09d312840ccde32c5de382daf607aa5c5964eb3ab13795c2c1`

Each series has three independent 8/2, 2/8 and 8/2 MiB pairs.
The window setting applies to both initial and maximum stream credit.
Both arms retain Bounded, recovery admission and separate SOCKS
authentication per open. Each leg adds 40 ms RTT. Step changes the
access downlink from 100 to 35/100/25/100 Mbps at 2/4/6/8 s. Weak
adds 0.25% loss per access direction. Steady holds 100 Mbps. The
64 MiB upload starts at second 20 after the 64 MiB download.
Only downstream capacity changes. Multiple series overlapped.

## Results

Each row pools 216 fresh opens on warm QUIC **during download**.
P50/P95/P99 in ms measure local open to first reply. Down and up
are median whole-transfer Mbps. CPU is median client plus core
seconds, RSS is sampled peak MiB. Gap runs count uploads with at
least one interval over 100 ms between consecutive verified 256 KiB
chunk completions. Gaps count all such intervals, including adjacent
ones. Startup and acknowledgement time are excluded from gaps.

Series | MiB | P50 | P95 | P99 | Down | Up | CPU | RSS | Gap runs | Gaps
---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
upload-step | 8 | 162.028 | 182.353 | 250.253 | 49.176 | 87.69 | 4.93 | 79.75 | 3 | 3
upload-step | 2 | 161.857 | 183.253 | 251.38 | 49.217 | 87.732 | 4.87 | 79.7 | 2 | 2
upload-weak | 8 | 161.749 | 182.047 | 249.74 | 48.328 | 87.806 | 4.76 | 80.12 | 2 | 2
upload-weak | 2 | 161.855 | 203.863 | 251.373 | 48.885 | 87.615 | 4.96 | 80.23 | 3 | 3
upload-steady | 8 | 161.479 | 162.784 | 241.499 | 59.67 | 91.283 | 4.65 | 80.24 | 0 | 0
upload-steady | 2 | 161.453 | 162.759 | 241.257 | 59.673 | 91.268 | 4.84 | 81.91 | 0 | 0
probes-step | 8 | 162.012 | 182.489 | 251.081 | 48.84 | 87.717 | 4.79 | 81.29 | 2 | 2
probes-step | 2 | 161.832 | 180.542 | 251.388 | 48.622 | 87.715 | 4.49 | 81.33 | 3 | 4
probes-weak | 8 | 161.723 | 184.284 | 250.247 | 48.847 | 87.674 | 4.38 | 82.18 | 3 | 3
probes-weak | 2 | 161.862 | 202.142 | 249.932 | 48.773 | 91.083 | 4.44 | 81.61 | 2 | 2
probes-steady | 8 | 161.38 | 162.37 | 241.396 | 59.675 | 91.264 | 4.54 | 82.21 | 0 | 0
probes-steady | 2 | 161.324 | 162.34 | 241.26 | 59.676 | 91.249 | 4.36 | 81.25 | 0 | 0

## Alignment

At each exit gap midpoint count completed application writes,
server QUIC reads, SOCKS writes and exit chunks on the same time
axis. One application write only indicates local acceptance.
Header bytes and batched I/O can shift a boundary. A server read
finishing late can itself reflect backpressure. These markers
do not isolate kernel queues or measure packet arrival time.

The following table keeps every gap. Times are ms from upload
start. Counts are in units of 256 KiB in the order above. Inside
means that the gap midpoint falls between client ProbeRTT entry
and exit. Only the diagnostic client reports those events.

Series | Run | MiB | Midpoint | Exit gap | Counts | Inside
---|---:|---:|---:|---:|---|---
upload-step | 1 | 8 | 1115.072 | 262.021 | 48 / 36 / 36 / 36 | unknown
upload-step | 2 | 2 | 1044.178 | 221.837 | 41 / 32 / 32 / 32 | unknown
upload-step | 4 | 8 | 765.276 | 262.32 | 32 / 20 / 20 / 20 | unknown
upload-step | 5 | 8 | 933.006 | 261.683 | 40 / 28 / 28 / 28 | unknown
upload-step | 6 | 2 | 1089.987 | 261.532 | 45 / 35 / 35 / 35 | unknown
upload-weak | 1 | 8 | 1336.159 | 206.02 | 56 / 45 / 45 / 45 | unknown
upload-weak | 2 | 2 | 1091.632 | 261.473 | 46 / 35 / 35 / 35 | unknown
upload-weak | 3 | 2 | 1318.198 | 304.92 | 55 / 44 / 44 / 44 | unknown
upload-weak | 5 | 8 | 775.613 | 262.412 | 32 / 21 / 21 / 21 | unknown
upload-weak | 6 | 2 | 3801.579 | 108.451 | 177 / 161 / 161 / 161 | unknown
probes-step | 2 | 2 | 1143.726 | 141.582 | 53 / 40 / 40 / 40 | True
probes-step | 2 | 2 | 1285.593 | 142.152 | 53 / 41 / 41 / 41 | True
probes-step | 3 | 2 | 1041.778 | 261.946 | 45 / 33 / 33 / 33 | True
probes-step | 4 | 8 | 738.452 | 263.251 | 30 / 19 / 19 / 19 | True
probes-step | 5 | 8 | 1157.984 | 261.967 | 51 / 38 / 38 / 38 | True
probes-step | 6 | 2 | 1312.603 | 261.909 | 57 / 45 / 45 / 45 | True
probes-weak | 1 | 8 | 1164.667 | 257.461 | 51 / 38 / 38 / 38 | True
probes-weak | 2 | 2 | 719.667 | 261.672 | 31 / 18 / 18 / 18 | True
probes-weak | 3 | 2 | 2077.608 | 106.121 | 99 / 83 / 83 / 83 | False
probes-weak | 4 | 8 | 1184.434 | 213.635 | 49 / 38 / 38 / 38 | True
probes-weak | 5 | 8 | 1203.324 | 216.142 | 51 / 39 / 39 / 39 | True

The pinned BBR implementation in
`transport/internet/hysteria/congestion/bbr/bbr_sender.go` uses a
10 s minimum RTT expiry. On eligible entry it reduces the flight
window, waits for outstanding bytes to drain, then requires at
least 200 ms and a round before leaving. Events below are relative
to upload start. Each line is one complete transition sequence.
Several successive gaps can coincide with one probe.

Series | Run | Enter | Drained | Leave | Matched midpoints
---|---:|---:|---:|---:|---:
probes-step | 2 | 1052.352 | 1093.204 | 1295.003 | 2
probes-step | 3 | 871.251 | 911.679 | 1113.955 | 1
probes-step | 4 | 544.808 | 618.164 | 822.007 | 1
probes-step | 5 | 999.332 | 1041.189 | 1243.851 | 1
probes-step | 6 | 1149.409 | 1190.945 | 1393.424 | 1
probes-weak | 1 | 993.436 | 1033.767 | 1237.641 | 1
probes-weak | 2 | 528.017 | 603.409 | 806.062 | 1
probes-weak | 4 | 995.315 | 1035.372 | 1238.015 | 1
probes-weak | 5 | -9954.329 | -9954.275 | -9752.312 | 0
probes-weak | 5 | 1013.768 | 1053.508 | 1255.924 | 1

## Interpretation

All six commands completed. Across 36 independent trials the checker
verified 2,592 fresh opens, 5,760 persistent replies and 2,304 MiB
each way. Maximum observed clock offset drift was 11.606 microseconds.
All 21 exit gaps over 100 ms also had a server QUIC read interval
over 100 ms enclosing that midpoint. At those instants the ingress,
SOCKS and receiver counters agreed. The application had accepted
another 9–16 chunks. This directs further work upstream of the
SOCKS writer.

Of 11 gaps on the diagnostic client, 10 had midpoints inside nine
upload-phase ProbeRTT intervals. Every upload-phase probe matched
at least one gap. One additional probe occurred during download.
The weak-network gap after chunk 83 had no probe and lasted 106 ms.
No steady trial had an exit gap over 100 ms. The original client
had ten gaps, with no direct phase markers. This correlation cannot
prove the cause of individual gaps in the original client or in
other implementations such as Clash or Shadowrocket.

Keep client congestion control intact. Reducing the server window
from 8 to 2 MiB changed ordinary-client upload by +0.03%, +4.17%
and -0.05% in the step pairs. The weak pairs changed by -0.31%,
-4.00% and +3.88%. Neither profile justifies a default change.
Even recovering 240 ms on a 6.12 s upload would yield about 4%
additional throughput. Prioritize measuring multi-user contention
and the effect of one user's probe on another user's latency.
Revert by omitting the diagnostic flags and temporary executables.
No deployment, account, subscription, routing or DNS changes.
