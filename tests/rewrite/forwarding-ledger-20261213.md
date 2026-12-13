# Metering QUIC recovery on the fixed exit, 2026-12-13

The [previous comparison](forwarding-factor-20261213.md) left a
download deficit with default loss compensation. This experiment
holds exit preparation constant and changes just the sender.
Reference main 7504db7. The [runner](benchmark_edge.md#ledger-sender-and-compensated-stability)
and overlays are in 0925b31. A Go 1.27.5 Linux amd64 rebuild from
main matched the measured binary byte for byte. SHA-256
`d941f8bb167cc095bee0a04d96686f3eabe0c3b18de406c951df9e256ceae690`.

The previous read-only dmit-la inventory recorded rust-user-connections-7faiuhqa,
Xray 26.10.21 at 1b1647c and force-brutal configured at 60.
This study uses private loopback namespaces on that host with synthetic
users, destinations and data. The Xray client is unchanged. All senders
share a prepared SOCKS exit using the recovery policy. Every request
still authenticates and issues CONNECT. No WAN or live proxy was tested.

## Feedback

Ledger inherits Rapid's queue feedback. During rate cuts each send
adds the time since the previous send if at most 10 ms and subtracts
the nominal cost of the packet rounded up to ns. While repaying, the
same rule charges actual sends including retransmissions. Saved time
is clamped to 0 through 1 second and frozen at nominal pacing. Long
send gaps over 240 ms or backwards timestamps clear the balance.
Two consecutive clean delivery windows, recovery to nominal and at
least a quarter window of credit permit a temporary 25% increase.
Feedback rechecks the decision each window. Empty credit stops it
on the send path. Disabling compensation selects Rapid behavior.

The observed nominal input was 7,864,320 B/s (62.915 Mbps decimal),
with a peak of 9,830,400 B/s for both stock and Ledger on the
compensated variable paths. This is a pacing target, not a strict
traffic shaper. Small regular packets can still accrue time while
rate limited. Sparse traffic and shared-bottleneck fairness need
separate tests before considering wider use.

## Rotated independent comparisons

Per profile, three triplets start fresh processes in rotating order.
Each 40 s trial sends 64 MiB down then 64 MiB up at second 20, plus
160 persistent echoes. First byte measures local TCP open to first
reply on a warm QUIC transport. Each row pools 216 fresh probes
during download. Echo is P95 of persistent echoes during active
download. Times are ms. Full-transfer rates in decimal Mbps and
combined client/server CPU seconds are medians. RSS is the highest
sampled combined MiB. Drops sum downstream queue drops over three
runs including artificial loss. Sent and boosted are median MB from
the sampled QUIC counters. Boosted counts whole packets sent while
above nominal, including retransmissions. It does not measure extra
payload. The maximum observed endpoint clock offset change was 13.581 µs.

Each leg has 40 ms simulated RTT. Step changes access from 100 to
35/100/25/100 Mbps at seconds 2/4/6/8. Weak adds 0.25% random loss.
Narrow restores only 65. Fixed disables compensation. Steady holds
100. Separate profiles overlapped on one host. Scheduling noise and
random losses differ between trials.

Case | P50 | P95 | P99 | Down | Up | Echo | Drops | CPU | RSS | Sent | Boosted
---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step stock | 252.904 | 1547.107 | 2183.986 | 49.827 | 87.684 | 639.339 | 9712 | 4.54 | 108.85 | 82.24 | 63.48
step rapid | 161.825 | 184.14 | 246.225 | 46.063 | 91.221 | 103.287 | 0 | 4.84 | 79.45 | 68.42 | 0.0
step ledger | 161.88 | 189.202 | 283.164 | 49.342 | 87.705 | 103.07 | 0 | 4.63 | 81.72 | 68.42 | 32.67
weak stock | 241.259 | 1448.307 | 1877.727 | 49.416 | 87.694 | 631.126 | 9347 | 4.41 | 103.06 | 80.88 | 79.99
weak rapid | 162.01 | 182.922 | 250.269 | 46.026 | 87.071 | 130.454 | 336 | 4.61 | 80.31 | 68.61 | 0.0
weak ledger | 162.112 | 189.409 | 283.717 | 48.697 | 87.691 | 130.238 | 291 | 4.49 | 80.72 | 68.59 | 30.32
narrow stock | 388.908 | 1153.48 | 1521.362 | 46.834 | 91.262 | 566.339 | 13417 | 4.53 | 107.95 | 85.75 | 67.07
narrow rapid | 162.288 | 183.358 | 250.981 | 46.055 | 87.681 | 99.885 | 0 | 4.85 | 79.4 | 68.42 | 0.0
narrow ledger | 162.511 | 181.904 | 241.574 | 45.836 | 87.735 | 100.158 | 0 | 4.57 | 79.37 | 68.42 | 8.44
fixed stock | 241.319 | 1515.963 | 2077.439 | 46.325 | 91.265 | 710.299 | 9441 | 4.55 | 101.29 | 80.51 | 0.0
fixed rapid | 161.819 | 183.511 | 250.203 | 45.988 | 87.72 | 102.198 | 0 | 4.69 | 80.34 | 68.42 | 0.0
fixed ledger | 162.014 | 182.74 | 251.757 | 45.967 | 87.722 | 102.43 | 0 | 4.63 | 80.57 | 68.42 | 0.0
steady stock | 161.358 | 162.369 | 241.226 | 59.675 | 91.265 | 81.298 | 0 | 4.45 | 79.67 | 68.41 | 0.0
steady rapid | 161.443 | 162.608 | 241.269 | 59.678 | 91.268 | 81.324 | 0 | 4.64 | 80.12 | 68.41 | 0.0
steady ledger | 161.358 | 162.392 | 241.372 | 59.677 | 91.279 | 81.249 | 0 | 4.34 | 80.77 | 68.41 | 0.0

Ledger paired changes in percent, in chronological triplet order.
Positive values mean lower P95 or higher goodput.

Case | P95 reduction vs stock | Down vs stock | Down vs Rapid | Up vs stock
---|---|---|---|---
step | 84.74 / 87.5 / 90.44 | -0.71 / -1.72 / -1.87 | 7.4 / 6.33 / 6.62 | 4.08 / 0.0 / -3.87
weak | 85.39 / 87.88 / 86.6 | -2.05 / -1.68 / -0.57 | 5.8 / 6.48 / 5.85 | 4.14 / 0.57 / -3.85
narrow | 84.71 / 82.74 / 84.61 | -1.35 / -2.46 / -2.43 | 0.32 / 0.11 / -0.71 | -3.86 / -4.01 / 0.15
fixed | 83.92 / 88.59 / 87.05 | -0.77 / -0.55 / -0.58 | -0.05 / 0.69 / -1.0 | 0.01 / -3.88 / -0.11
steady | -0.38 / 0.0 / 0.09 | 0.01 / 0.0 / 0.02 | 0.0 / -0.0 / -0.01 | 0.09 / -0.01 / 0.01

## Decision

Keep Ledger as an isolated candidate. On step it recovers 3.279 Mbps
of Rapid's 3.764 Mbps median deficit at a 5.062 ms P95 cost versus
Rapid. Against stock the P95 ratio is 8.18x and goodput remains
0.97% lower. Weak shows a similar trade. Neither the narrow nor
the steady case warrants a throughput claim. Narrow and fixed also
show lower median upload rates than stock, around 4%. The client
controls upload and paired differences vary, so retain this as a
regression watch. All 45 trials completed with 3,240 fresh requests,
7,200 sentinel replies and 2,880 MiB each way. Each trial recorded
75 successful exit authentications, 72 prepared hits and 77 accepts.
The first steady SSH attempt timed out before data and was retried.

A 100x reduction of step P95 would require 15.47 ms, below even
one simulated access RTT. A 100x goodput increase would require
4.98 Gbps across a link capped at 100 Mbps. This measured gain
applies to queueing under load only. The prior fixed-budget soak
does not validate Ledger. Use the separate compensated endurance
procedure for that. Roll back by dropping the temporary overlay and
selecting the original binary. No production setting was changed.
