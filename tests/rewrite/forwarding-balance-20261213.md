# Coordinating two Hysteria2 senders, 2026-12-13

Baseline 7504db7, round start a90e4ee. The last read-only inventory
recorded dmit-la release rust-user-connections-7faiuhqa and Xray
26.10.21 at 1b1647c with server force-brutal 60 Mbps. These trials
ran in temporary loopback-only namespaces on that host. No production
client, provider or public route participated. Several profiles shared
host resources concurrently. Random losses were independently sampled.
The fixed profile was restarted after an SSH timeout before it produced
data. A process check found no surviving instance before retry.

## Hypothesis

In the [earlier shared runs](forwarding-shared-20261213.md), Rapid's
three steady downloads left 50, 29 and 27 late 256 KiB chunks after
one user finished. The slow tail was already near the per-user limit.
Independent rate recovery alone left little room to reclaim time.
The question here is whether improving delivery while both transfers
are active can reduce that tail without increasing aggregate waiting.

- [Balance](benchmark_edge.md#sharing-rate-proposals-between-two-senders)
  coordinates two Rapid rate proposals in a disposable process. There
  is one known bottleneck. Without a fresh peer offer it uses its
  own proposal. Version e23a704 compared Rapid to Balance.
- [Catchup](benchmark_edge.md#bounded-progress-correction) also shifts
  at most 12.5% of the midpoint toward the sender with fewer ACKed
  bytes. Version a907b6c compared Balance to Catchup.

Both experiments used a Go 1.27.5 linux/amd64 overlay, independent
stock BBR clients, unique fixture identities and checked authenticated
exit selection. No client changes. Each comparison used the same
binary for both arms. SHA-256 by experiment

- balance `3ad5f0661ec1fa22f5c19da7ec25501cc9cb14518dc937f25c3865c2bfd40633`
- catchup `938dc5f7d647676e640108e036689d6ef5201d00ce45fc515cdd5d3e49a55108`

## End-to-end results

Each row pools 432 fresh application requests over warm QUIC
connections for P50/P95/P99 in ms. Total payload rates are medians
in Mbps. Gap is the median absolute difference between download
completion times in ms. Tail counts median chunks completed after
the first payload finished. Jain is the worst full shared second
downstream. Higher is more even. CPU is median combined process
seconds per 40 s run. RSS is maximum sampled combined MiB.

Profile | Arm | P50/P95/P99 | Down/up | Gap | Tail | Jain | CPU | RSS
---|---|---:|---:|---:|---:|---:|---:|---:
balance | rapid | 245.932 / 264.015 / 265.026 | 89.257 / 89.837 | 749.259 | 21 | 0.9764 | 9.0 | 122.93
balance | balance | 247.365 / 260.839 / 263.662 | 91.251 / 89.718 | 8.77 | 1 | 0.9995 | 9.31 | 128.21
balance-weak | rapid | 245.987 / 259.374 / 263.814 | 88.937 / 90.149 | 681.105 | 18 | 0.9706 | 9.0 | 124.26
balance-weak | balance | 247.521 / 261.381 / 263.573 | 91.126 / 90.348 | 21.241 | 1 | 0.9979 | 9.04 | 121.92
balance-step | rapid | 244.266 / 299.073 / 338.364 | 69.475 / 90.779 | 424.319 | 13 | 0.9308 | 9.57 | 122.01
balance-step | balance | 246.384 / 291.747 / 349.711 | 69.795 / 90.004 | 129.44 | 4 | 0.9918 | 9.7 | 124.64
balance-fixed | rapid | 245.925 / 259.122 / 263.053 | 88.496 / 89.968 | 1069.77 | 32 | 0.9764 | 9.36 | 122.09
balance-fixed | balance | 247.689 / 261.288 / 263.355 | 91.153 / 89.134 | 25.186 | 1 | 0.9995 | 9.36 | 118.07
balance-late | rapid | 243.67 / 261.891 / 264.678 | 83.582 / 90.912 | 614.049 | 17 | 0.9764 | 9.37 | 120.43
balance-late | balance | 243.569 / 261.56 / 264.26 | 80.352 / 90.38 | 2061.342 | 59 | 0.9995 | 9.03 | 123.78
catchup | balance | 246.726 / 260.164 / 262.641 | 91.218 / 89.793 | 31.869 | 1 | 0.9995 | 9.16 | 123.22
catchup | catchup | 246.241 / 256.086 / 258.601 | 89.789 / 90.91 | 4.08 | 1 | 0.9995 | 9.53 | 116.99
catchup-weak | balance | 247.23 / 262.198 / 263.873 | 91.068 / 90.688 | 21.382 | 1 | 0.9979 | 9.39 | 119.82
catchup-weak | catchup | 246.051 / 257.004 / 259.698 | 89.334 / 89.859 | 17.124 | 1 | 0.9995 | 9.07 | 119.29
catchup-step | balance | 245.938 / 295.704 / 365.995 | 69.548 / 89.801 | 123.908 | 4 | 0.9941 | 9.83 | 122.64
catchup-step | catchup | 245.44 / 289.502 / 345.401 | 69.428 / 90.446 | 12.648 | 1 | 0.9918 | 9.69 | 121.48
catchup-late | balance | 243.851 / 262.681 / 264.759 | 80.536 / 91.574 | 2039.776 | 59 | 0.9995 | 9.32 | 119.54
catchup-late | catchup | 243.465 / 260.303 / 263.126 | 84.588 / 91.155 | 287.486 | 8 | 0.9817 | 9.56 | 123.86

## Who waited longer

Each cell lists three matched comparisons in run order, reversing
the middle pair. Positive percentages mean faster download or lower
P95. Positive time means the candidate took longer. Combined wait
sums each user's time from actual bulk open to completion, excluding
the intentional two-second offset. User 0 starts first in late runs.

Profile | Down change % | P95 reduction % | User 0 change ms | User 1 change ms | Combined change ms
---|---:|---:|---:|---:|---:
balance | 2.31 / 3.31 / 0.5 | 1.99 / -0.71 / 1.13 | -281 / -407 / -61 | 477 / 709 / 192 | 196 / 302 / 131
balance-weak | 4.47 / -0.3 / 2.46 | -1.04 / -0.92 / -0.84 | -548 / -6 / 379 | 1006 / 177 / -290 | 458 / 171 / 88
balance-step | -2.42 / 1.66 / 0.46 | 2.97 / -2.49 / 4.94 | 413 / -270 / 353 | 246 / 538 / -214 | 658 / 268 / 139
balance-fixed | 1.18 / 2.85 / 3.95 | -0.86 / -1.47 / -0.28 | -139 / -336 / -466 | 264 / 699 / 861 | 124 / 360 / 395
balance-late | -4.71 / -3.86 / 1.94 | 0.23 / 0.47 / -0.38 | -1098 / -931 / 386 | 631 / 516 / -258 | -467 / -414 / 127
catchup | -1.3 / -1.66 / -1.57 | 1.65 / 1.28 / 1.93 | 156 / 199 / 215 | 152 / 234 / 187 | 308 / 432 / 401
catchup-weak | -1.67 / -1.86 / -1.95 | 1.5 / 1.99 / 2.09 | 213 / 246 / 234 | 200 / 206 / 225 | 413 / 451 / 459
catchup-step | 0.52 / -0.86 / -0.22 | 1.34 / 3.88 / 1.32 | 77 / 144 / 158 | -81 / 121 / 3 | -5 / 265 / 161
catchup-late | 4.55 / 4.91 / 5.21 | 1.71 / 0.23 / 0.53 | 1144 / 1152 / 1090 | -580 / -623 / -660 | 564 / 528 / 430

## Delivery checks

Each arm had three independent runs of 64 MiB per direction per
user. Full shared seconds skip setup and end before the earlier
final payload. Drops include downstream artificial losses and ACKs
over the whole trial. Slow counts fresh requests over 500 ms.

Profile | Arm | Slow | Drops | Down/up seconds with a zero count | Worst upload Jain | Max gap down/up ms
---|---|---:|---:|---:|---:|---:
balance | rapid | 0 | 0 | 0 / 0 | 0.9284 | 167.255 / 310.589
balance | balance | 0 | 0 | 0 / 0 | 0.8805 | 167.296 / 387.33
balance-weak | rapid | 0 | 529 | 0 / 0 | 0.923 | 197.457 / 294.054
balance-weak | balance | 0 | 613 | 0 / 0 | 0.978 | 184.841 / 306.712
balance-step | rapid | 0 | 0 | 0 / 0 | 0.954 | 235.783 / 311.521
balance-step | balance | 0 | 0 | 0 / 0 | 0.8901 | 198.985 / 307.646
balance-fixed | rapid | 0 | 0 | 0 / 0 | 0.9174 | 167.467 / 284.659
balance-fixed | balance | 0 | 0 | 0 / 0 | 0.9764 | 167.531 / 306.122
balance-late | rapid | 0 | 0 | 0 / 0 | 0.8733 | 168.536 / 294.877
balance-late | balance | 0 | 0 | 0 / 0 | 0.9386 | 168.398 / 314.519
catchup | balance | 0 | 0 | 0 / 0 | 0.9494 | 167.308 / 324.112
catchup | catchup | 0 | 0 | 0 / 0 | 0.9931 | 167.848 / 278.08
catchup-weak | balance | 0 | 560 | 0 / 0 | 0.978 | 212.809 / 282.573
catchup-weak | catchup | 0 | 619 | 0 / 0 | 0.9897 | 207.975 / 309.123
catchup-step | balance | 0 | 0 | 0 / 0 | 0.9163 | 202.247 / 298.221
catchup-step | catchup | 0 | 0 | 0 / 0 | 0.9925 | 226.465 / 290.421
catchup-late | balance | 0 | 0 | 0 / 0 | 0.9308 | 168.171 / 312.003
catchup-late | catchup | 0 | 0 | 0 / 0 | 0.965 | 167.967 / 284.967

All 54 trials completed. The verifier checked 7776 new application
requests, 17280 persistent echoes and 6912 MiB per direction. No
observed disconnect, CPU throttle or failed application reply. Both
trial executables matched byte for byte when rebuilt from their
respective commits. The Go race tests and 125 regression tests passed.
These are short, warm-transport observations. Peak sampling can miss
memory spikes and overlap between profiles can perturb timing.

## What throughput alone misses

With steady, simultaneous demand, Balance shortened the median
completion gap from 749 to 9 ms and left one late chunk instead of
21. Goodput rose by 0.50% to 3.31% in all three pairs. Combined
download wait rose by 131 to 302 ms. The previously faster customer
finished 192 to 709 ms later. With random loss all three pairs also
increased combined waiting. The two-step throughput changes had mixed
signs. When the second download started two seconds later, nearly
equal rates preserved much of the initial lead. Median goodput fell
from 83.582 to 80.352 Mbps.

There is a physical tradeoff even with ideal fluid delivery. Let
V = 536.871 Mbit per user, C = 100 Mbps shared and R = 60 Mbps per
sender. Ignore all headers, feedback and setup. Starting together,
splitting capacity equally finishes both at 2V/C = 10.737 s and
costs 21.475 user-seconds. Giving one sender R and the other C−R
until the first finishes at V/R = 8.948 s, then giving the remaining
sender R, finishes the pair at 11.930 s but costs 20.878 user-seconds.
With a two-second offset, equal completion at 11.537 s would cost
21.075 user-seconds. Keeping the first at R ends the pair at 13.264 s
and costs 20.212 user-seconds. These examples isolate the effect of
scheduling. They are neither measured rates nor expectations for a WAN.
Even the ideal steady payload ceiling is only 1.12 times the 89.257
Mbps Rapid result. A hundredfold gain on that metric is impossible
without changing the capacity constraint.

## Candidate decision

The correction shortened late-user completion by 580 to 660 ms
across all three staggered pairs. The first user paid 1090 to
1152 ms, raising combined time by 430 to 564 ms. The median gap
fell from 2040 to 287 ms. Aggregate goodput rose 4.55% to 5.21%.
For simultaneous steady transfers both users waited longer in all
three comparisons. The P95 gain in that case was under 2% while
download rate fell 1.30% to 1.66%. A controller cannot infer equal
remaining demand from ACK counts. Equal-sized payloads already favor
this approach, and an unrelated long transfer should not have to
repay prior progress to every new arrival.

Keep Rapid as the independent reference. Retain both alternatives
only as reproducible negative controls for a general deployment.
The experiment has no way to infer shared bottlenecks in production.
Matching nominal rates is insufficient. No real routing, subscriptions,
DNS, access, client or service settings changed. For rollback omit the
test overlay and select the stock executable. No service restart is
needed.

A more useful next experiment is to bound queueing for short requests
without targeting equal bulk finish times. Compare independent senders
with a short feedback interval triggered by rising queue delay. Measure
the time spent below the available rate after each capacity restoration
and include uneven demand. Judge aggregate wait as well as tail delay.
The [earlier soak](forwarding-wave-soak-20261213.md) tested single-user
Rapid. Neither new controller has 30-minute or WAN evidence.
