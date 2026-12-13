# Fixed SOCKS Fast Open with Bounded and Mihomo, 2026-12-13

## Decision

Retain TCP Fast Open as a per-exit option after provider validation.
Keep it off by default. With a supporting listener, all nine pairs
reduced warm first-byte P95 by 39.662 to 42.715 ms (15.123 to 16.430%).
This is approximately one 40 ms exit RTT. No material cold benefit
was observed. Both subsequent SOCKS intervals remained near 40 ms.
All requests still authenticated and issued their own CONNECT.

The fallback listener completed all requests without Fast Open success.
One pair increased P95 by 38.780 ms and the pooled increase was 5.591 ms.
Random loss was not matched. This is insufficient to attribute the
outlier or establish safe behavior when a network silently drops
Fast Open packets. One supported weak pair lost 3.531% upload and
another gained 3.990%. No steady-state throughput gain is inferred.

Read-only summary on dmit-la found 11 structurally eligible SOCKS
outbounds, all 11 containing users, zero excluded SOCKS outbounds
and host tcp_fastopen value 1. The [summary tool](../../rewrite/deploy/fast_open.py)
at 1bf558f checks configuration shape only. It emits counts and
makes no connections. The earlier inventory identified Xray 26.10.21
1b1647c and force-brutal at 60 mbps. No provider capability has been
verified. Do not extrapolate synthetic measurements to these 11 exits.

## Reproduction and scope

Reference main 7504db7. [Runner](benchmark_edge.md#standalone-hy2-and-fixed-socks-fast-open)
at 756fd80. Original Linux Mihomo v1.19.33 and the standalone Go
1.27.5 Bounded server in every run. Each profile uses AB BA AB
with fresh processes and private loopback namespaces on dmit-la.
Only the fixed synthetic SOCKS outbound changes between A and B.
The network setting for TFO is scoped to each temporary namespace.
Parallel series share host scheduling at low CPU weight. Two initial
SSH connections timed out before launching the steady and fallback
jobs. Both were rerun in full. All four completed jobs exited zero.

* Server SHA-256 41ecca6fdd70db65109749027c8005cc7664a94cfd559e74dddced98b8620777
* Client SHA-256 09c2cb429cf45fb56884ceb91a0e5b17cc8b2c866c07811bcf75dfb59fef7662

Access and exit each add 40 ms RTT. Step changes the 100 Mbps
downstream cap to 35/100/25/100 at 2/4/6/8 seconds. Weak adds 0.25%
random access loss each way. Steady holds 100 Mbps. Fallback-weak
uses the weak profile with a listener that does not enable TFO.
No real provider or production traffic took part.

Each 40 s trial verifies one cold persistent exchange, 72 new
application opens during download over warm QUIC, 160 persistent
replies and two 64 MiB transfers. Across 24 trials this totals
1,800 independent SOCKS handshakes, 1,728 warm requests, 3,840
persistent replies and 48 transfers. The checker requires matching
active and passive kernel successes for each of 74 warm dials in
each enabled, supported trial (666 in total), zero cold successes,
and zero failure and listen overflow counts. Enabled fallback
recorded 74 warm cookie requests per trial with zero successes.
No sustained soak of this exact combination is claimed.

## Results

Cold is median initial exchange time. Warm percentiles pool 216
first-byte samples per row in ms. CPU is median combined client and
server seconds, RSS peak sampled sum, drops downstream queue drops.
Payload rates are median Mbps. SOCKS stage times are median ms at
the test endpoint. Echo P95 pools active download heartbeats.
Positive time savings and rate changes indicate improvement.


Profile | TFO | Cold | Warm P50 | P95 | P99 | Over 500 | Down | Up | CPU s | RSS MiB | Drops
---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:
step | off | 325.862 | 242.466 | 264.191 | 314.961 | 0 | 48.362 | 87.693 | 4.48 | 110.72 | 0
step | on | 326.15 | 202.299 | 222.911 | 274.27 | 0 | 48.898 | 87.682 | 4.27 | 109.05 | 0
weak | off | 326.097 | 242.363 | 264.764 | 313.348 | 0 | 48.875 | 87.778 | 4.32 | 110.67 | 271
weak | on | 325.918 | 202.3 | 222.797 | 287.009 | 0 | 48.976 | 87.644 | 4.23 | 110.68 | 283
steady | off | 326.006 | 241.84 | 242.921 | 243.225 | 0 | 59.151 | 91.36 | 4.09 | 110.65 | 0
steady | on | 326.043 | 201.863 | 203.053 | 203.401 | 0 | 59.412 | 91.301 | 4.16 | 109.16 | 0
fallback-weak | off | 326.221 | 242.344 | 264.218 | 313.948 | 0 | 49.067 | 87.612 | 4.33 | 111.49 | 258
fallback-weak | on | 325.631 | 242.422 | 269.809 | 312.952 | 0 | 48.672 | 87.702 | 4.42 | 111.51 | 273

Profile | TFO | Negotiated | Method to auth | Auth to CONNECT | Middle down | Echo P95
---|---|---:|---:|---:|---:|---:
step | off | 0 | 40.065 | 40.061 | 43.291 | 103.414
step | on | 222 | 40.056 | 40.055 | 43.507 | 101.736
weak | off | 0 | 40.062 | 40.061 | 43.294 | 130.655
weak | on | 222 | 40.056 | 40.054 | 43.075 | 129.707
steady | off | 0 | 40.059 | 40.055 | 61.721 | 81.425
steady | on | 222 | 40.057 | 40.054 | 61.72 | 81.703
fallback-weak | off | 0 | 40.066 | 40.063 | 43.743 | 121.739
fallback-weak | on | 0 | 40.064 | 40.062 | 43.644 | 121.966

Profile | Pair | P95 saved ms | P95 reduction % | Down % | Up %
---|---|---:|---:|---:|---:
step | 1 | 41.421 | 15.678 | 1.192 | 4.096
step | 2 | 40.865 | 15.499 | 1.573 | -0.026
step | 3 | 42.439 | 15.988 | 0.244 | -0.085
weak | 1 | 42.553 | 16.051 | 0.207 | 0.232
weak | 2 | 42.715 | 16.162 | -1.17 | -3.531
weak | 3 | 40.039 | 15.123 | 0.52 | 3.99
steady | 1 | 39.879 | 16.43 | 0.443 | -0.065
steady | 2 | 39.942 | 16.428 | 0.436 | 0.114
steady | 3 | 39.662 | 16.332 | 0.443 | -0.229
fallback-weak | 1 | -38.78 | -14.677 | -0.755 | 0.256
fallback-weak | 2 | 4.748 | 1.761 | -0.029 | 0.037
fallback-weak | 3 | -2.618 | -0.998 | -0.811 | 0.508

## Verification and rollback

178 Python tests passed, with 39 targeted tests rerun after adding
the cookie counter check. In the offline archive run shasum -a 256
-c SHA256SUMS and sh verify.sh to replay all four profiles. Discard
the generated candidate to retain the original configuration.
No service, production configuration or host network settings changed.
