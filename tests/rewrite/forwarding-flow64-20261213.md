# Hysteria2 transfer size, pacing and queue delay, 2026-12-13

Reference 7504db7. This round starts at 79b7b46.
[Reproduction and accounting](benchmark_edge.md#longer-hysteria2-transfers-and-access-queues).
The prior read-only dmit-la inventory recorded rust-user-connections-7faiuhqa,
Xray 26.10.21 1b1647c and server force-brutal at 60 Mbps. This round
used stock Xray in temporary private loopback namespaces on that host.
It made no changes to services. All transfers terminated at the
synthetic authenticated SOCKS fixture. No public network, residential
provider or real user traffic was involved.

## Measurements

Each row covers three trials with fresh processes, interleaved AB BA AB
within each series. Series can overlap on the host. Every A is one
stream with server force-brutal at 60 Mbps. Client BBR, access RTT
40 ms, exit RTT 40 ms. A persistent echo warms the transport before
the first transfer. The download starts at zero and the upload at
20 seconds. Both send 64 MiB. Each trial lasts 40 seconds.

- long B uses four independent 16 MiB streams with unchanged congestion
  control. cc B switches only the single-stream server to BBR. Neither
  series has an explicit access rate limit.
- cap B uses server BBR. paced B keeps force-brutal and changes the
  sending rate to 85 Mbps. In both series A and B have separate
  100 Mbps netem queues per access direction. The weak versions add
  random 0.25% access loss per direction with independent random draws.

Down and up are median application Mbps including setup and upload
acknowledgment. Mid columns use the middle 32 MiB of verified chunks.
Echo columns are pooled active heartbeat P95 in ms by direction.
CPU is median summed client and server CPU seconds. Peak is the
largest sampled sum of their RSS in MiB. Neither includes the Python
driver. Drops counts the server-to-client access queue over the
three full trials, including ACKs, control traffic and selected
random losses. A dash means unmeasured.

| Series | Arm | Down | Up | Mid D | Mid U | Echo D | Echo U | CPU | Peak | Drops |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| long | A | 59.187 | 396.218 | 61.769 | 633.648 | 81.297 | 80.707 | 2.08 | 99.93 | - |
| long | B | 59.691 | 628.557 | 61.674 | 1813.499 | 81.736 | 107.268 | 2.25 | 142.76 | - |
| cc | A | 59.193 | 391.635 | 61.762 | 627.08 | 81.385 | 80.852 | 1.98 | 99.06 | - |
| cc | B | 368.238 | 386.399 | 567.001 | 632.755 | 81.066 | 80.431 | 1.08 | 103.47 | - |
| cap | A | 59.181 | 91.34 | 61.764 | 95.034 | 81.525 | 102.155 | 3.95 | 76.8 | 0 |
| cap | B | 88.735 | 91.344 | 95.302 | 95.032 | 106.708 | 110.857 | 4.1 | 77.67 | 0 |
| cap-weak | A | 59.2 | 91.272 | 61.807 | 94.936 | 81.565 | 120.221 | 3.79 | 77.91 | 333 |
| cap-weak | B | 88.458 | 91.309 | 94.206 | 95.028 | 119.815 | 98.033 | 3.89 | 78.91 | 310 |
| paced | A | 59.183 | 91.326 | 61.768 | 95.032 | 81.228 | 120.957 | 4.1 | 76.79 | 0 |
| paced | B | 82.16 | 91.438 | 87.49 | 95.036 | 81.542 | 107.107 | 4.17 | 79.21 | 0 |
| paced-weak | A | 59.196 | 91.31 | 61.746 | 95.033 | 81.869 | 102.318 | 4.09 | 77.86 | 323 |
| paced-weak | B | 82.109 | 91.281 | 87.511 | 95.881 | 81.433 | 100.475 | 3.96 | 77.98 | 312 |

## What changes the result

With the existing 60 Mbps setting, four independent streams improved
64 MiB downloads by only 0.86%, 0.85% and 0.85%. The middle rate
stayed close to 61.7 Mbps. Compare the earlier [4 MiB results](forwarding-throughput-20261213.md)
at about 9% total gain. These experiments differ in chunking and
timing as well as size. They are consistent with the earlier gain
being concentrated in the initial ramp.

Four concurrent uploads gained 57.92%, 61.87% and 73.68%, with sampled
peak RSS increasing from 99.93 to 142.76 MiB. There were only 18
active upload echoes in A and 12 in B. P95 in each is the maximum.
Parallel independent requests require an application that already
supports them. Do not split an arbitrary TCP connection. These gains
do not establish a transparent proxy improvement.

Switching to server BBR without a configured access speed improved
total download Mbps by factors of 6.21, 6.22 and 6.23. This also
removes the server's fixed pacing setting. There is no evidence for
a sixfold gain at an equal send budget. Uncapped upload gains ranged
from -1.34% to +1.38%.

At a simulated 100 Mbps per direction, changing to server BBR
improved download Mbps by 49.96%, 49.91% and 49.93%. None reached
50%. Active download echo P95 rose from 81.525 to 106.708 ms even
with zero reported downlink drops. The middle rate alone would miss
this tradeoff. Upload gains stayed within 0.04% in magnitude.

Under requested 0.25% loss the same BBR change gained 49.39%, 49.14%
and 49.89% down, with active download echo P95 rising from 81.565
to 119.815 ms. Each arm had its own random losses. The queue counts
are observations across the entire trial. They cannot identify a
specific cause for any single delayed echo.

Keeping force-brutal with an 85 Mbps setting gained 38.82%, 38.83%
and 38.81% on clean downloads. Active download echo P95 increased
by 0.314 ms. With requested loss, gains were 38.71%, 38.65% and
38.76% and P95 moved from 81.869 to 81.433 ms. The small latency
differences are descriptive. A had 111 active download echoes in
each shaped series, B had 75 with BBR or 81 with fixed pacing.
Upload echo P95 varied across baseline arms with identical settings.
There is no evidence for a consistent upload latency improvement.

Across all arms median first-byte times ranged from 242.195 to
243.458 ms down and 201.421 to 201.978 ms up. A faster bulk phase
did little to shorten setup.

## Limits and decision

The 36 fresh process pairs verified a combined 2,304 MiB in each
direction and 5,760 persistent replies. There were no observed
disconnects, byte mismatches, failed runs or cgroup CPU throttles.
Each run covered 40 seconds, with idle intervals. There is no
continuous 30-minute stability result for these alternatives.
Three transfers per arm do not support a reliable first-byte P95
or P99. Echo quantiles describe interaction during bulk work only.

A 100x gain over 59.181 Mbps would require 5,918.1 Mbps of delivered
application data. Even an ideal 100 Mbps path would provide only
about 1.69x before setup and protocol overhead. This ceiling applies
to the shaped scenario alone. Reaching a larger factor requires a
different bottleneck, such as avoidable serial waits on small
dependent transactions.

Keep the production send policy and client behavior unchanged.
85 Mbps is a test point for one simulated link. The next useful
control is to vary access capacity during an active download and
measure queue recovery, active echo latency and delivered bytes at
a fixed maximum send budget. Any adaptive policy must honor that
budget. To omit these experiments use a standard runner mode.
No production rollback is needed.
