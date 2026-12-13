# Aligned download delivery and gated recovery, 2026-12-13

## Correcting the interpretation of middle goodput

The [previous weak comparison](forwarding-mihomo-shift-20261213.md)
measured a 24.59% decline between 16 and 48 MiB. Those thresholds
cross different phases of congestion. Bounded reached 16 MiB 1,385 ms
earlier by median, then reached 48 MiB 144 ms later. At 4 s it had
delivered 5.25 MiB more on average, at 8 s 3.18 MiB more and at 10 s
1.32 MiB less. Stock had 186 inter-chunk pauses above 200 ms versus
zero with Bounded. The mean 256 KiB completion time fell by 119 ms
even though the last chunk arrived 188 ms later by median. The
middle rate describes its own range accurately. It overstates the
whole-file cost and misses the earlier availability of bytes.

## Experiment and decision

Use the opt-in Bounded candidate for now. Lift retains its bank and
backoff. After an existing premium interval, it requires clean feedback,
at least 115% nominal delivery and half an interval of banked credit.
It temporarily raises the pacing target and flight limit from 125%
to 140% nominal, using minimum RTT for the flight budget. The trial
measures the combined change. Target rate is not measured wire rate.
No hard rate policy or multi-user fairness is established.

All six changing-capacity pairs improved download goodput by 1.00
to 5.34% against Bounded. At 10 s Lift delivered 2.83 MiB more in
the clean runs and 1.00 MiB more with loss. Median 64 MiB completion
advanced by 398 and 294 ms respectively. Steady performance was flat.
The weak third pair lost 10.86% on P95. Two additional slow opens at
1.69 and 2.69 s preceded the first restoration. Unmatched loss and
three samples per arm limit attribution. The request scheduled at
5.8125 s crossed the next capacity drop and its median rose by 10.109 ms
clean and 5.283 ms weak. Weak upload fell over 3.6% in two pairs.
Avoid promotion until a narrower flight budget is independently
tested against both the deadline cost and download benefit. Do not
schedule policy changes around known lab transition times.

## Scope

Project reference 7504db7. [Reproduction](benchmark_edge.md#delivery-gated-recovery-with-mihomo)
at d80a3ac. Prior inventory on dmit-la found Xray 26.10.21 at 1b1647c
with one force-brutal listener at 60 mbps. Three concurrent private
loopback jobs on the host shared scheduling. Synthetic authenticated
SOCKS exit, 40 ms RTT per leg, 100 Mbps access changing to 35/100/25/100
at 2/4/6/8 s. Weak adds 0.25% loss per access direction. Steady holds
100 Mbps. Linux Mihomo v1.19.33 with the same Go 1.27.5 server build
in AB BA AB order per series. No provider or live traffic was tested.

The new trials cover 18 independent 40 s windows, 1,296 new exchanges
on warm QUIC during download, 2,880 persistent replies and 36 verified
64 MiB transfers. All three jobs exited zero. No new soak of Lift.
The four 45-window rows reanalyze historical Bounded and stock runs
from [step](forwarding-mihomo-hy2-20261213.md) and [weak](forwarding-mihomo-shift-20261213.md)
on a separate build. Do not combine their gains with this comparison.

## Tables

First-byte ms pool 216 requests per row. Payload Mbps are medians.
CPU sums client and server seconds per trial then takes the median.
RSS is peak sampled sum. Drops count downstream queue drops. Byte
milestones and largest adjacent chunk gaps are medians in ms. Mean
chunk time averages completion since phase start for all chunks.
Fixed-time values are mean complete MiB at 256 KiB resolution.
The last diagnostic uses a post hoc 285 ms threshold and scheduled
request positions. It is exploratory.

Profile | Mode | P50 | P95 | P99 | Over 500 ms | Down | Middle down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
lift-step | bounded | 242.316 | 264.766 | 312.762 | 0 | 48.755 | 43.021 | 87.751 | 4.4 | 110.51 | 0
lift-step | lift | 242.52 | 264.099 | 322.321 | 0 | 50.585 | 45.041 | 87.775 | 4.25 | 110.01 | 0
lift-weak | bounded | 242.325 | 265.004 | 313.006 | 0 | 48.425 | 42.684 | 91.034 | 4.29 | 111.33 | 270
lift-weak | lift | 242.43 | 270.174 | 321.729 | 0 | 49.745 | 43.505 | 87.628 | 4.36 | 110.86 | 281
lift-steady | bounded | 241.834 | 243.009 | 243.389 | 0 | 59.151 | 61.724 | 91.271 | 4.31 | 111.05 | 0
lift-steady | lift | 241.895 | 243.112 | 243.66 | 0 | 59.146 | 61.718 | 91.343 | 4.28 | 111.24 | 0

Profile | P95 reduction % | Down change % | Up change %
---|---|---|---
lift-step | -0.64, 0.36, -0.18 | 2.9, 2.52, 5.34 | 0.11, 3.96, -0.1
lift-weak | 1.29, 0.91, -10.86 | 1.0, 1.71, 2.96 | 0.62, -3.83, -3.64
lift-steady | -0.1, 0.07, 0.07 | -0.01, 0.0, 0.0 | 0.09, 0.01, -0.02

Source | Sender | N | 16 MiB | 32 MiB | 48 MiB | 64 MiB | Mean chunk time | Largest gap | Gaps >200 ms
---|---|---:|---:|---:|---:|---:|---:|---:|---:
stock | stock | 45 | 4401.723 | 5565.115 | 9005.705 | 10803.559 | 6033.411 | 1799.433 | 135
bounded | bounded | 45 | 3014.254 | 5616.783 | 9165.772 | 10984.196 | 5919.281 | 98.637 | 0
cycle-stock | stock | 45 | 4410.942 | 5564.423 | 9088.883 | 10873.872 | 6065.442 | 1809.423 | 186
cycle-bounded | bounded | 45 | 3025.749 | 5635.312 | 9233.057 | 11061.568 | 5946.38 | 132.07 | 0
lift-step | bounded | 3 | 3014.446 | 5662.23 | 9254.023 | 11011.669 | 5951.656 | 99.082 | 0
lift-step | lift | 3 | 3026.709 | 5569.26 | 8986.461 | 10613.237 | 5810.537 | 98.567 | 0
lift-weak | bounded | 3 | 3021.491 | 5640.196 | 9309.034 | 11086.634 | 5964.121 | 135.229 | 0
lift-weak | lift | 3 | 3020.425 | 5615.516 | 9194.55 | 10792.481 | 5896.766 | 137.886 | 0
lift-steady | bounded | 3 | 2553.242 | 4727.469 | 6902.2 | 9076.196 | 4745.152 | 38.865 | 0
lift-steady | lift | 3 | 2554.159 | 4728.248 | 6903.28 | 9077.021 | 4745.37 | 38.837 | 0

Source | Sender | 2 s | 4 s | 5 s | 6 s | 8 s | 9 s | 10 s | 11 s
---|---|---:|---:|---:|---:|---:|---:|---:|---:
stock | stock | 11.75 | 14.511 | 26.928 | 35.706 | 37.867 | 47.7 | 56.789 | 64.0
bounded | bounded | 11.75 | 19.75 | 26.417 | 35.35 | 41.017 | 46.511 | 55.328 | 63.706
cycle-stock | stock | 11.717 | 14.489 | 26.939 | 35.722 | 37.733 | 47.311 | 56.244 | 63.978
cycle-bounded | bounded | 11.717 | 19.739 | 26.289 | 35.189 | 40.917 | 46.289 | 54.928 | 63.328
lift-step | bounded | 11.75 | 19.75 | 26.25 | 35.167 | 40.75 | 46.167 | 54.833 | 63.333
lift-step | lift | 11.75 | 19.75 | 26.25 | 36.167 | 41.917 | 47.833 | 57.667 | 64.0
lift-weak | bounded | 11.75 | 19.75 | 26.167 | 35.0 | 40.75 | 46.0 | 54.75 | 63.417
lift-weak | lift | 11.75 | 19.75 | 26.0 | 35.583 | 41.417 | 46.667 | 55.75 | 64.0
lift-steady | bounded | 11.75 | 26.5 | 33.917 | 41.25 | 56.0 | 63.25 | 64.0 | 64.0
lift-steady | lift | 11.75 | 26.5 | 33.917 | 41.25 | 56.0 | 63.25 | 64.0 | 64.0

Profile | Sender | Slow before 4 s | Slow total | 5.8125 s median ms | 5.9375 s median ms
---|---|---:|---:|---:|---:
lift-step | bounded | 0 | 6 | 314.467 | 307.501
lift-step | lift | 0 | 6 | 324.576 | 307.607
lift-weak | bounded | 0 | 6 | 316.96 | 307.511
lift-weak | lift | 2 | 8 | 322.243 | 304.255

## Verification and rollback

* Lift binary SHA-256 f2f54e988765776bfb743e9ac90ac4c10ec0d8920b365d42511d9fdc47b967f9
* Earlier core SHA-256 41ecca6fdd70db65109749027c8005cc7664a94cfd559e74dddced98b8620777
* Mihomo SHA-256 09c2cb429cf45fb56884ceb91a0e5b17cc8b2c866c07811bcf75dfb59fef7662

174 Python tests and Go sender race tests passed. Rebuild from main
matched the trial byte for byte. In the evidence bundle run
shasum -a 256 -c SHA256SUMS then sh verify.sh. Choose bounded on
the trial binary or discard the temporary build. No deployment.
