# Earlier congestion feedback on shared access, 2026-12-13

## Design

Baseline main 7504db7. The [inventory](forwarding-results-20261212.md)
recorded dmit-la rust-user-connections-7faiuhqa and Xray 26.10.21
at 1b1647c. The lab uses temporary private network namespaces on
that host, two separate stock client processes, synthetic users
and authenticated SOCKS exits. Neither exit uses preparation.
There is no access to a production provider or user traffic.
[Procedure](benchmark_edge.md#rising-queue-delay-with-two-users)
at 6bbb80c. Linux amd64 Go 1.27.5 core SHA-256
`99c81316ea1b5f51395dd0558f1a72fe23403a279033a8363df20f55408e0b26`.

Slope changes the [Bounded](forwarding-stage-20261213.md) sender
on a per-connection basis. With an observed 40 ms minimum RTT,
a normal sample lasts 80 ms. After 40 ms, at least 16 KiB of ACKs,
more than 8 ms excess smoothed RTT and at least 4 ms growth since
sample start permit an early reduction. The standard rate formula,
premium accounting and flight limit remain in place. Each flow
uses only its own ACK history. The implementation has no access to
the scripted change times or the second user's measurements.

Each 40 s trial shares a 100 Mbps access bottleneck with 40 ms
RTT. Each exit adds another 40 ms RTT. Both users have 60 Mbps
force-brutal configured. Steady keeps the access rate fixed.
Weak adds 0.25% loss in both access directions at constant capacity.
Step changes downstream capacity to 35/100/25/100 Mbps at 2/4/6/8 s.
Each series uses three fresh Bounded/Slope, Slope/Bounded,
Bounded/Slope pairs. Series overlapped on one host. CPU and
scheduling can vary and random loss is independent.

## Two bulk users

Each user downloads 64 MiB, uploads 64 MiB and opens 72 fresh
requests during download on an existing QUIC transport. Times are
ms from local open to first reply, pooled across 432 requests per
row. Per-peer P95 covers 216. Down and up are median aggregate
Mbps. Jain is the minimum one-second downstream fairness index
during concurrent progress. Wait sums both download durations
in seconds and takes the median of three sums. CPU is median
combined process seconds and RSS is peak sampled MiB.

Case | Arm | P50 | P95 | P99 | Peer P95 | Down | Up | Jain | Wait | CPU | RSS
---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:
slope | bounded | 245.369 | 256.519 | 258.915 | 256.153 / 256.562 | 85.698 | 90.585 | 0.9081 | 22.554 | 8.97 | 124.03
slope | slope | 244.437 | 256.815 | 261.18 | 257.388 / 256.598 | 86.222 | 89.711 | 0.9386 | 23.25 | 8.88 | 126.18
slope-step | bounded | 244.519 | 297.459 | 333.732 | 297.459 / 298.474 | 68.415 | 90.536 | 0.9308 | 29.882 | 9.07 | 127.48
slope-step | slope | 243.933 | 262.283 | 354.372 | 262.975 / 262.283 | 65.357 | 90.952 | 0.9 | 30.54 | 9.38 | 122.66
slope-weak | bounded | 245.395 | 256.291 | 262.888 | 256.983 / 256.006 | 86.535 | 91.944 | 0.9163 | 22.633 | 8.57 | 132.8
slope-weak | slope | 244.556 | 256.395 | 258.951 | 256.443 / 256.387 | 87.252 | 91.039 | 0.9436 | 23.484 | 8.78 | 127.58

## One bulk and one interactive user

The interactive user makes 72 fresh requests during the download
phase and 72 more during the upload phase. Only the other user
transfers bulk payload. The download percentiles cover all 216
interactive starts per row. Up active and idle give the interactive
P95 split at completion of the last verified upload chunk. Heartbeat
P95 measures the persistent interactive echo in each phase. Rates
are median bulk Mbps. These rates have one bulk sender.

Case | Arm | P50 | P95 | P99 | Up active | Up idle | Heartbeat D/U | Down | Up | CPU | RSS
---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:
light | bounded | 241.808 | 242.43 | 243.727 | 269.676 | 241.892 | 80.969 / 101.756 | 59.145 | 91.221 | 4.79 | 116.18
light | slope | 241.65 | 242.233 | 242.56 | 279.435 | 242.0 | 81.009 / 108.168 | 59.145 | 91.254 | 4.83 | 116.5
light-step | bounded | 242.248 | 262.796 | 310.743 | 281.4 | 241.838 | 92.364 / 113.971 | 49.048 | 91.205 | 5.19 | 116.09
light-step | slope | 242.092 | 261.068 | 309.187 | 276.749 | 241.95 | 96.681 / 109.084 | 49.095 | 87.644 | 4.9 | 115.98
light-weak | bounded | 241.804 | 242.545 | 243.502 | 264.223 | 241.692 | 80.996 / 91.625 | 58.972 | 91.208 | 4.63 | 117.0
light-weak | slope | 241.81 | 242.412 | 243.464 | 264.841 | 241.919 | 81.067 / 93.438 | 58.997 | 91.228 | 4.77 | 117.68

## Individual pairs

Positive values mean lower first-byte P95 or faster download in
percent. The light rows use the interactive user's download-phase
requests. Slope rows pool the two bulk users.

Case | P95 reduction | Download rate change
---|---|---
slope | -0.65 / 0.15 / -0.23 | 1.45 / -1.4 / 0.98
slope-step | 6.73 / 13.93 / 12.23 | -1.47 / -4.05 / -5.79
slope-weak | 0.31 / -0.31 / -0.37 | 0.83 / 0.26 / -1.58
light | 0.07 / 0.09 / 0.05 | -0.01 / 0.01 / 0.0
light-step | 1.34 / 0.61 / 1.21 | 0.1 / -1.9 / 1.34
light-weak | -0.1 / -0.02 / 0.15 | 0.02 / 0.04 / 0.33

## Transition timing

Median first-byte ms of the two requests immediately before each
measured cut. For two bulk peers this combines six observations
per cell. For the interactive peer it combines three. Every sample
also remains in the overall percentiles.

Case | Arm | 15 | 16 | 47 | 48
---|---|---:|---:|---:|---:
slope-step | bounded | 305.264 | 299.73 | 332.644 | 328.959
slope-step | slope | 299.089 | 259.865 | 364.542 | 336.307
light-step | bounded | 270.155 | 257.103 | 312.798 | 302.673
light-step | slope | 270.143 | 244.426 | 315.743 | 248.087

## Upload gaps and interactive traffic

An upload gap is more than 100 ms between two verified bulk chunks.
The last columns include only interactive requests that started
inside those gaps. The [prior ProbeRTT study](forwarding-upload-20261213.md)
used client events in a separate experiment. This test observes
chunk gaps and cannot attribute them to a particular client state.

Case | Arm | Gaps | Starts | P50 | P95
---|---|---:|---:|---:|---:
light | bounded | 0 | 0 | – | –
light | slope | 0 | 0 | – | –
light-step | bounded | 1 | 2 | 241.813 | 256.092
light-step | slope | 3 | 6 | 241.655 | 242.067
light-weak | bounded | 0 | 0 | – | –
light-weak | slope | 0 | 0 | – | –

## Decision

Keep Bounded as the lab reference. Leave Slope off by default.
The six commands completed 36 trials with 6,480 fresh echoes,
11,520 persistent replies and 3,456 MiB in each direction.
No request or transfer failed verification. A separate build from
the local commit matched the recorded digest, and the Go race
suites for the sender and SOCKS overlay passed.

With two active downloads and falling capacity, Slope reduced
pooled P95 by 11.83% and raised P99 by 6.18%. The median aggregate
rate fell by 4.47%. Both users' combined wait increased by 1.570,
0.647 and 0.364 seconds across the three pairs. Request 16 improved
at the first cut but request 47 cost an extra 31.9 ms at the
second. The cost outweighs the P95 gain for a general default.
No substantial steady or weak P95 gain appeared.

For an interactive user alongside one bulk download, step P95
improved by just 1.73 ms. With Bounded the interactive P95 during
a competing upload exceeded the post-upload P95 by 22.5–39.6 ms
across profiles. Only eight requests began during a long chunk
gap. That sample cannot establish whether an individual probe
affects a peer. The upload-phase comparison is observational and
the controller is on the server's sending side.

The fixed SOCKS setup remains in all fresh requests. A next
comparison should hold Bounded constant and test per-outbound
preparation with distinct credentials under the same asymmetric
load. Verify identity routing, extra dials, drops and the tail
as well as medians. The short tests do not establish endurance
or Internet performance. Roll back by omitting the temporary
binary or choosing Bounded. No production configuration, client,
user rights, subscription or DNS changes were made.
