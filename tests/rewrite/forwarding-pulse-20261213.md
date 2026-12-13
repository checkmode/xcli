# Single-connection recovery feedback, 2026-12-13

Project baseline 7504db7, round start 960a0e8, [procedure](benchmark_edge.md#shorter-recovery-feedback-with-independent-senders)
at a0a208d. The earlier read-only inventory of dmit-la recorded
rust-user-connections-7faiuhqa and Xray 26.10.21 at 1b1647c with
60 Mbps force-brutal. Temporary loopback namespaces on that host
ran synthetic authenticated SOCKS exits with stock Xray BBR clients.
No public endpoint, production service or provider took part.
Several profiles overlapped on the host and weak loss was random.
Three steady-profile SSH attempts timed out during the banner
exchange before running the fixture. They produced no observations.
The successful retries are included in full.

## Question

Can one sender recover delivery earlier without coordinating users
or raising the nominal ceiling? Rapid uses an observation interval
of at least two minimum RTTs and at least 80 ms. Pulse can act after
half that time while below the ceiling if a prior clean sample is
followed by low RTT inflation and substantial ACK delivery.
Other updates use the full interval. There is no application demand
signal or between-user state. Each pair used the same Go 1.27.5
linux/amd64 executable. Its SHA-256 matched a fresh build at a0a208d
and was `80ef7f239084fb22db5eba0e5adaa482462ea2a0d491b7899fbc5e92df227ffe`.

Each 40 s trial used 40 ms access RTT and 40 ms exit RTT, with
64 MiB in each direction per user, 160 live echoes and 72 fresh
requests per user. Non-steady modes stepped the downstream cap
from 100 to 35 Mbps at 2 s and to 25 Mbps at 6 s, restoring at 4
and 8 s. Weak added 0.25% loss. Pulse-steady and duet held 100 Mbps.

## End-to-end results

P50, P95 and P99 are milliseconds from a fresh local connection to
the first application response byte over a warm QUIC transport. Each
arm pools 216 observations for one user or 432 for two. Rates in Mbps
are medians including setup and upload acknowledgement. For two users
the denominator is the time to the later completion. CPU is median
combined process seconds over 40 s. RSS is peak sampled combined MiB.
Drops count the entire downstream queue including injected losses.

Profile | Arm | P50/P95/P99 | Down/up | CPU | RSS | Drops
---|---|---:|---:|---:|---:|---:
pulse | rapid | 242.406 / 264.242 / 294.283 | 46.013 / 87.788 | 4.86 | 78.96 | 0
pulse | pulse | 242.495 / 266.296 / 293.192 | 46.275 / 87.704 | 5.06 | 80.75 | 0
pulse-weak | rapid | 242.369 / 264.262 / 307.025 | 45.911 / 87.652 | 4.75 | 80.54 | 328
pulse-weak | pulse | 242.532 / 265.059 / 291.871 | 45.997 / 87.674 | 4.88 | 79.79 | 289
pulse-narrow | rapid | 242.928 / 264.251 / 306.928 | 45.989 / 87.688 | 4.82 | 78.84 | 0
pulse-narrow | pulse | 243.109 / 267.636 / 294.464 | 46.048 / 87.766 | 5.11 | 79.5 | 0
pulse-steady | rapid | 241.826 / 242.582 / 243.257 | 59.144 / 91.251 | 4.65 | 80.46 | 0
pulse-steady | pulse | 241.784 / 242.848 / 243.803 | 59.147 / 91.27 | 4.63 | 79.71 | 0
duet | rapid | 245.5 / 261.794 / 264.448 | 88.126 / 90.914 | 8.84 | 126.76 | 0
duet | pulse | 246.257 / 260.974 / 264.387 | 88.638 / 90.729 | 9.01 | 127.55 | 0
duet-step | rapid | 244.099 / 301.108 / 338.273 | 69.525 / 90.02 | 9.34 | 123.04 | 0
duet-step | pulse | 244.897 / 287.028 / 346.107 | 67.577 / 90.828 | 9.85 | 121.32 | 0

## Recovery cost

The 32nd completed 256 KiB chunk is timed after each actual rate
restoration. A smaller number is better. The two columns per event
show median counts within 500 and 1000 ms, then all three times
in ms in run order for that arm. The restored cap is 100 Mbps or
65 Mbps in narrow. Duet-step aggregates both clients. The first
chunk on each connection can include earlier bytes.

Profile | Arm | First counts | First times | Second counts | Second times
---|---|---:|---:|---:|---:
pulse | rapid | 9 / 24 | 1264.051 / 1248.49 / 1262.361 | 9 / 22 | 1390.36 / 1284.472 / 1313.379
pulse | pulse | 13 / 28 | 1130.813 / 1114.663 / 1129.329 | 7 / 21 | 1413.295 / 1329.626 / 1363.917
pulse-weak | rapid | 11 / 26 | 1197.587 / 1173.36 / 1232.759 | 8 / 21 | 1421.932 / 1315.064 / 1349.023
pulse-weak | pulse | 11 / 25 | 1207.738 / 1178.188 / 1260.788 | 10 / 22 | 1321.22 / 1420.22 / 1307.06
pulse-narrow | rapid | 10 / 25 | 1210.241 / 1243.805 / 1235.424 | 9 / 22 | 1288.14 / 1359.198 / 1326.381
pulse-narrow | pulse | 12 / 27 | 1146.789 / 1185.696 / 1152.789 | 8 / 21 | 1366.141 / 1381.46 / 1418.362
duet-step | rapid | 13 / 35 | 1017.109 / 911.125 / 924.88 | 10 / 29 | 1052.749 / 1044.294 / 1034.039
duet-step | pulse | 11 / 32 | 960.922 / 996.731 / 1005.892 | 8 / 26 | 1185.032 / 1019.183 / 1162.589

## Paired differences

Percentages in chronological pair order, with positive values denoting
improvement. The two recovery columns give milliseconds saved by Pulse
at the 32nd completion. Dashes mark steady profiles.

Profile | P95 reduction % | Down change % | Up change % | First saved ms | Second saved ms
---|---:|---:|---:|---:|---:
pulse | -1.25 / -0.32 / -0.83 | 0.89 / 0.87 / 0.48 | -0.45 / -0.1 / -3.83 | 133.2 / 133.8 / 133.0 | -22.9 / -45.2 / -50.5
pulse-weak | 0.04 / -0.4 / -0.65 | 0.6 / -1.15 / 0.33 | 0.16 / -0.01 / 0.16 | -10.2 / -4.8 / -28.0 | 100.7 / -105.2 / 42.0
pulse-narrow | -1.26 / -1.28 / -1.03 | 0.25 / 0.15 / 0.13 | 0.02 / 0.05 / 0.11 | 63.5 / 58.1 / 82.6 | -78.0 / -22.3 / -92.0
pulse-steady | -0.06 / -0.23 / 0.09 | 0.01 / -0.0 / 0.01 | 0.02 / 0.02 / 0.02 | - | -
duet | -0.45 / 0.42 / 0.93 | 1.86 / 3.25 / -3.2 | 0.33 / -0.97 / -0.5 | - | -
duet-step | -7.24 / 8.5 / 1.36 | -1.24 / -1.64 / -2.8 | 2.04 / -0.94 / 2.63 | 56.2 / -85.6 / -81.0 | -132.3 / 25.1 / -128.5

All 36 trials passed the checks for 3456 fresh application requests,
7680 persistent probes and 3072 MiB per direction. No CPU throttling,
application errors or disconnects were observed. There were 128 passing
regression tests. The combined and standalone binaries each matched
their own rebuild. The combined SHA-256 was
`46e30965fc43bfe6ec6eb00c74076b809c41fec0a9dff9052de592a32e05889d`.

Steady solo download rose from 59.144 to 59.147 Mbps, with an ideal
60 Mbps payload ceiling offering at most 1.015 times the reference.
Steady solo P95 changed from 242.582 to 242.848 ms. A 100-fold gain
would require about 2.43 ms, below the simulated 40 ms access RTT.
Steady two-user download changes ranged from −3.20% to +3.25%.

## Decision

Keep Rapid as the reference. Under solo capacity changes with no
injected loss the first restoration saved 133.0 to 133.8 ms in all
three pairs. The next restoration lost 22.9 to 50.5 ms. At 65 Mbps
restoration the same reversal appeared. With random loss even the
first event regressed in all pairs. At 100 Mbps restoration the
full solo transfer gained only 0.48% to 0.89% and every pair had
slightly worse first-byte P95. A short favorable interval alone
cannot establish a whole-transfer win.

For two competing downloads with capacity changes, median goodput
fell from 69.525 to 67.577 Mbps. Every pair lost throughput.
Pooled first-byte P95 fell from 301.108 to 287.028 ms, but one
pair was 7.24% worse. Median CPU rose from 9.34 to 9.85 seconds.
No trace of internal sender state was collected, so the measurements
do not identify why the second restoration differs from the first.

The [previous handshake breakdown](forwarding-first-wave-20261213.md)
found about 242 ms for repeated SOCKS requests under similar RTTs
before competing bulk traffic. Investigate exit setup alongside
queue control. The [combined overlay](benchmark_edge.md#combined-lab-build-for-exit-preparation-and-sender-feedback)
at f16c7e2 builds both packages. Their race tests run independently.
No combined treatment was measured here. Do not add isolated gains.

These short trials cannot establish 30-minute stability for Pulse
or a WAN gain. Leave it in the lab. To omit the experiment, use
the normal stock executable. No live settings need rollback.
