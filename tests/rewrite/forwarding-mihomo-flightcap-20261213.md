# Recovery flight limits at matched Mihomo pacing, 2026-12-13

## Decision

Retain the standalone Bounded candidate. In all six changing-capacity
blocks Lift125 shortened the scheduled 5.8125 s request by 9.678 to
20.848 ms relative to Lift. That request spans the drop at second six.
Download goodput fell 0.909 to 3.546% in the same six contrasts.
Against Bounded, Lift125 lost download goodput in five of six.
Increasing the pacer target alone did not consistently help.

The [preceding Lift result](forwarding-mihomo-lift-20261213.md)
suggested a penalty for requests crossing a sudden capacity drop.
Reducing the flight limit brought pooled P99 down from 324.280 to
314.018 ms clean and 325.773 to 310.122 ms with loss. The weak
pooled P95 rose from 268.913 to 271.433 ms. Weak download-phase
heartbeat P95 also rose from 98.856 to 130.129 ms. A specific
scheduled sample cannot stand in for overall responsiveness.

At 40 ms minimum RTT and 62.91456 decimal Mbps nominal, 15 percentage
points of flight budget correspond to about 47,186 bytes or 15.10 ms
of service at 25 Mbps. This is an illustrative full-window calculation.
Neither instantaneous occupancy nor actual delivery at that rate was
measured. Next isolate bulk stream scheduling from short requests
under independently shifted drops. Keep client behavior unchanged and
avoid inferring an impending capacity change from the test schedule.

## Method

Baseline 7504db7. [Reproduction](benchmark_edge.md#fixed-pacing-with-two-recovery-flight-limits)
at d757937. Previous read-only inventory on dmit-la identified
Xray 26.10.21 at 1b1647c with force-brutal at 60 mbps. Only temporary
private loopback networks on this host participated. Three jobs shared
CPU scheduling at low weight. All used Linux Mihomo v1.19.33, one
Go 1.27.5 trial binary, synthetic users and authenticated SOCKS exits.
Access and exit each add 40 ms RTT. Step changes the downstream cap
from 100 through 35/100/25/100 Mbps at 2/4/6/8 seconds. Weak adds
0.25% random access loss per direction without matched seeds.
Steady stays at 100 Mbps. No public or provider traffic was tested.

Three fresh-process rotations per profile put each policy in each
position once. Lift and Lift125 use the same rule for targeting
140% nominal pacing after elevated delivery. Lift125 keeps the
flight cap at 125% nominal times minimum RTT during that phase.
Lift permits 140%. Feedback can change the time spent in the phase.
A tiny file write on the first use confirms the elevated calculation
in all twelve variable Lift trials. It can perturb timing. Bounded
has no such write. No steady trial entered the elevated branch.

All three jobs returned zero. The 27 windows of 40 seconds covered
1,944 verified fresh opens over warm QUIC, 4,320 persistent replies
and 54 transfers of 64 MiB. There was no new 30-minute trial of
Lift125. No WAN gains or production readiness are claimed.

## Tables

First-byte percentiles in ms pool 216 requests per row during download.
Rates are median payload Mbps. CPU sums client and server seconds per
trial then takes the median. RSS is peak sampled sum. Drops count
downstream queue drops. Position columns show median latency in ms
at scheduled offsets. Byte milestones and maximum adjacent 256 KiB
completion gaps are medians in ms. Stalls count gaps over 200 ms.
Echo P95 pools active download heartbeats. The last table reports
Lift125 minus the reference within each block. Negative latency changes
are improvements. Positive throughput changes are improvements.


Profile | Mode | Marked | P50 | P95 | P99 | Over 500 | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | bounded | 0 | 242.449 | 264.447 | 312.772 | 0 | 49.019 | 43.733 | 87.693 | 4.41 | 110.26 | 0
step | lift | 3 | 242.467 | 264.31 | 324.28 | 0 | 49.56 | 44.127 | 87.689 | 4.31 | 111.73 | 0
step | lift125 | 3 | 242.284 | 264.703 | 314.018 | 0 | 48.765 | 43.297 | 87.67 | 4.39 | 110.33 | 0
weak | bounded | 0 | 242.331 | 266.089 | 310.729 | 0 | 48.571 | 43.569 | 87.72 | 4.44 | 111.26 | 259
weak | lift | 3 | 242.642 | 268.913 | 325.773 | 0 | 49.623 | 44.097 | 87.723 | 4.21 | 110.61 | 293
weak | lift125 | 3 | 242.669 | 271.433 | 310.122 | 0 | 48.894 | 43.681 | 87.677 | 4.52 | 111.59 | 294
steady | bounded | 0 | 241.827 | 242.868 | 243.517 | 0 | 59.151 | 61.737 | 91.363 | 4.11 | 111.03 | 0
steady | lift | 0 | 241.819 | 242.809 | 243.255 | 0 | 59.148 | 61.736 | 91.341 | 4.26 | 111.48 | 0
steady | lift125 | 0 | 241.812 | 242.77 | 243.142 | 0 | 59.153 | 61.722 | 91.352 | 4.11 | 110.58 | 0

Profile | Mode | 5.8125 s | 5.9375 s | 48 MiB | 64 MiB | Max gap | Stalls >200 ms | Download echo P95
---|---|---:|---:|---:|---:|---:|---:|---:
step | bounded | 314.476 | 305.592 | 9153.254 | 10952.286 | 97.761 | 0 | 98.309
step | lift | 326.669 | 307.013 | 9098.174 | 10832.637 | 127.117 | 0 | 103.219
step | lift125 | 314.602 | 308.068 | 9228.362 | 11009.316 | 97.151 | 0 | 104.304
weak | bounded | 316.336 | 307.641 | 9189.387 | 11053.248 | 167.837 | 0 | 102.86
weak | lift | 326.874 | 308.171 | 9110.751 | 10819.049 | 130.549 | 0 | 98.856
weak | lift125 | 313.28 | 308.081 | 9170.869 | 10980.357 | 108.83 | 0 | 130.129
steady | bounded | 241.775 | 241.773 | 6902.248 | 9076.321 | 38.84 | 0 | 81.434
steady | lift | 242.44 | 241.749 | 6901.996 | 9076.774 | 38.857 | 0 | 81.528
steady | lift125 | 241.568 | 241.61 | 6902.754 | 9075.89 | 38.848 | 0 | 81.259

Profile | Lift125 vs | P95 change ms | Down % | Up % | 5.8125 s change ms
---|---|---:|---:|---:|---:
step | bounded | -2.355 / 2.214 / 0.256 | -0.969 / -0.424 / -0.337 | 0.114 / -0.148 / -0.007 | 0.126 / -1.177 / 1.246
step | lift | -1.521 / 1.513 / 0.393 | -3.546 / -1.868 / -1.425 | 0.119 / -0.111 / -0.021 | -9.678 / -11.345 / -14.205
weak | bounded | -2.128 / -0.018 / 14.636 | -0.756 / -0.775 / 1.113 | 4.255 / -3.823 / -0.171 | -6.603 / 2.551 / -3.318
weak | lift | 0.38 / -5.2 / 15.803 | -2.86 / -2.263 / -0.909 | 4.1 / 0.207 / -0.174 | -17.141 / -20.848 / -12.146
steady | bounded | -0.033 / -0.145 / 0.054 | -0.01 / 0.007 / 0.003 | -0.012 / 0.115 / -0.046 | 0.567 / -0.459 / -0.087
steady | lift | -0.15 / -0.026 / 0.396 | -0.003 / 0.003 / 0.008 | -0.005 / 0.036 / 0.081 | -0.098 / -0.988 / -0.218

## Verification and rollback

* Server SHA-256 97c58c9670e9c7a4751f50bfd23bf6f6fbf35a3cb3f5d04cf04ecd39a26298ee
* Client SHA-256 09c2cb429cf45fb56884ceb91a0e5b17cc8b2c866c07811bcf75dfb59fef7662

175 Python tests and the sender race suite passed. The main rebuild
matched the measured executable byte for byte. Omitting --caps
reproduced the previous Lift executable. Verify the offline bundle
with shasum -a 256 -c SHA256SUMS and sh verify.sh. Discard the lab
build to roll back. Production services and settings are unchanged.
