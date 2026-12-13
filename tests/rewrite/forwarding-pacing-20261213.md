# Hysteria2 pacing during a downstream capacity change, 2026-12-13

Reference 7504db7. Round start ede2c51. Experiment ce30183.
[Reproduction](benchmark_edge.md#dynamic-downstream-capacity-with-a-fixed-server-setting).
Previous read-only production inventory recorded dmit-la release
rust-user-connections-7faiuhqa, Xray 26.10.21 1b1647c and a 60 Mbps
force-brutal server. The lab uses an isolated build from that core
revision with SHA-256
`00e927dc3586c9fffebac4a24be506a99cc78905510e182275fabdff2d9ce1a1`.
Rebuilding the overlay produced a byte-identical executable.

## Design

Each adaptive sender uses its own acknowledged byte count and time
window of at least 80 ms or twice minimum RTT, whichever is longer.
A gap over three windows resets the sample. Windows under 16 KiB
do not adjust the rate. When smoothed RTT exceeds minimum RTT by
more than the larger of 8 ms and 20% of the minimum, the controller
targets 94% of observed delivery, bounded to 55–92% of the previous
rate and floored at 10% of the configured rate. At low delay with
delivery above 70% of the current rate it probes upward by 6.25%
per window. The upper bound is the configured rate. The flight
limit uses 1.25 times minimum RTT times the adaptive rate. This
avoids expanding that limit simply because a queue inflates RTT.
These constants are experimental and have not been calibrated for
other RTTs, link speeds or multiple competing users.

The same trial executable implements both arms. Stock selects the
original control logic. Adaptive replaces the pacer rate and flight
limit together, including the stock compensation multiplier. The
experiment measures the combined change. It cannot separate the
contributions of the pacer and flight limit.

## Conditions

Temporary loopback-only network namespaces on dmit-la, stock BBR
client, one synthetic authenticated SOCKS exit, 40 ms access RTT and
40 ms exit RTT. Each profile runs AB BA AB with fresh processes,
64 MiB down at zero and 64 MiB up at 20 seconds. A persistent echo
warms the transport and sends 160 heartbeats per 40-second run.
Profiles could overlap on the host. The first SSH invocation of
steady timed out before yielding data. No matching unit was running
when checked. The table uses the complete retry only.

Each access direction begins at 100 Mbps with netem limit 320.
Steady keeps those rates. Other profiles change downlink to 35 Mbps
at 2 seconds and restore 100 Mbps at 6 seconds. Step keeps the
default compensation setting. Fixed disables it in both arms.
All use a configured 60 Mbps server. Under the default setting
stock can exceed that rate when it detects losses. Weak adds
independent, unseeded 0.25% access loss in both directions.
No changes to the host network, production software or users.

## Measurements

Down and up are median total application Mbps. Echo is P95 ms from
actual dispatch for all echoes sent during download. Due is P95 ms
from scheduled dispatch for the 45 ticks due in [2.25, 6) seconds
across three trials. Starts counts actual sends in that window.
Serial replies delay later sends, so Due includes the resulting
backlog. Rebound and Late are median verified Mbps in [6.25, 7.25)
and [7.25, 9) seconds. Windows count completed 256 KiB chunks.
Buffered data can cause apparent short-term rates above link speed.
Drops is the sum of downlink qdisc drops over all three entire runs,
including ACKs and artificial losses. CPU is median combined Xray
CPU seconds. RSS is maximum sampled sum in MiB, excluding the driver.

| Profile | Arm | Down | Up | Echo | Due | Starts | Rebound | Late | Drops | CPU | RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| steady | stock | 59.184 | 91.398 | 81.336 | 81.599 | 45 | 62.915 | 61.117 | 0 | 4.5 | 78.44 |
| steady | adaptive | 59.184 | 91.334 | 81.142 | 81.49 | 45 | 62.915 | 61.117 | 0 | 4.45 | 79.25 |
| step | stock | 52.494 | 87.755 | 427.164 | 2334.713 | 25 | 77.595 | 76.696 | 6902 | 4.59 | 102.78 |
| step | adaptive | 47.99 | 87.735 | 93.023 | 93.595 | 45 | 54.526 | 62.315 | 0 | 4.5 | 78.47 |
| step-weak | stock | 52.376 | 87.516 | 425.98 | 1989.793 | 28 | 79.692 | 75.497 | 6529 | 4.48 | 97.55 |
| step-weak | adaptive | 48.015 | 87.851 | 94.127 | 94.196 | 45 | 54.526 | 62.315 | 340 | 4.35 | 79.85 |
| fixed | stock | 49.312 | 87.76 | 418.809 | 2070.423 | 27 | 69.206 | 62.315 | 6401 | 4.28 | 95.45 |
| fixed | adaptive | 48.133 | 87.735 | 90.896 | 93.342 | 45 | 56.623 | 61.117 | 0 | 4.65 | 78.45 |
| fixed-weak | stock | 49.256 | 87.407 | 421.066 | 1835.941 | 28 | 65.012 | 61.117 | 7016 | 4.45 | 96.64 |
| fixed-weak | adaptive | 47.989 | 87.377 | 93.885 | 94.032 | 45 | 54.526 | 62.315 | 334 | 4.68 | 79.8 |

## Interpretation

Under default compensation, adaptive reduced actual active download
echo P95 in all six capacity-drop pairs. In the clean series stock
ranged from 405 to 436 ms, adaptive from 91 to 94 ms. Extra random
loss gave 411–756 ms and 90–94 ms respectively. The corresponding
scheduled P95s in the constrained window fell from 2335 to 94 ms
and from 1990 to 94 ms when pooled across each arm. These are
heartbeat times on a connection sharing the transport. They do not
establish a first-byte improvement for new user requests.

Clean downlink drops fell from 6902 to zero. With extra random loss
they fell from 6529 to 340. The counters cannot distinguish random
loss from overflow. The change costs throughput. Clean paired
downloads changed by -8.58%, -8.63%, -8.40%. With extra loss they
changed by -8.33%, -9.40%, -7.70%. Reverse uploads in the weak
series included one -4.19% change. Do not assume zero interference.

On restoration the stock sender can use the compensation multiplier
and release previously buffered data. Adaptive has a hard ceiling
and probes gradually. Its clean rebound window reached 54.5 Mbps,
then 62.3 Mbps in the late window. Do not interpret the difference
between arms as the cost of probing alone.

Disabling compensation in both arms narrowed the clean paired
download gap to -3.16%, -2.39%, -2.15%. With extra loss the
changes were -0.87%, -2.57%, -2.84%. Clean active echo P95 fell
from 419 to 91 ms but median total CPU increased from 4.28 to
4.65 seconds. The steady control had 59.184 Mbps median downloads
in both arms. This supports a recovery cost concentrated in the
changing-capacity scenario.

## Decision

The 30 completed trials checked 1,920 MiB in each direction and
4,800 heartbeat replies with no observed disconnections or CPU
throttles. The trial server passed its native Go race tests. Echo
samples within a trial are correlated. These short runs do not
prove 30-minute stability, new connection latency or WAN behavior.

Keep the controller experimental. The next comparison should test
faster recovery after low delay and sustained delivery near the
current pacing rate, while preserving an upper bound. Include a
second capacity drop to detect premature probing. Compare both
flight limiting alone and the full controller to isolate the cause.
No client or production change was made. Use the standard runner
to omit the experiment. The candidate has not met the throughput
or first-byte acceptance criteria.
