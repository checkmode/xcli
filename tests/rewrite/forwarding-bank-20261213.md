# QUIC refill and peer stage times, 2026-12-13

## Decision

Reject Step for general use. On weak access the 896 KiB target
cut upload goodput by 8.35–10.90% against Base across three
rotations. The prefix P95 advantage was only 0.806–1.973 ms
and all-position P95 regressed on the third comparison.
The median last 48 MiB took 4.72–4.86 seconds compared with
4.24–4.26 for Base. The cost persisted past initial setup.
Local remaining credit is not a measurement of sender blocking.

Clean trials had no promotions. Here Glide and Step follow
the same refill logic. The pooled later P95 fell from 182.7
to roughly 172 ms. Mean dispatch through authentication fell
by about 7 ms, while the three remaining stages stayed near
40 ms each. All three policies had method selection in advance
for 465 of 468 later requests. The next investigation should
separate access queueing and server dispatch before changing
exit CONNECT. Neither these observations nor the 30-minute
[Center results](forwarding-centersoak-20261213.md) establish
a general speedup or a production rollout decision.

## Method

Project baseline main 7504db7. The [historical inventory](forwarding-results-20261212.md)
recorded dmit-la release rust-user-connections-7faiuhqa with
Xray 26.10.21 at 1b1647c. Only private loopback units with
synthetic identities and endpoints were exercised. Clean and
weak cases shared host scheduling. No production traffic or
public-path tests. No production changes.

Both unmodified clients used Hysteria2, separate authenticated
synthetic SOCKS exits and Center scheduling. Access and exit
RTTs were 40 ms each. Capacity stepped through 100/35/100/25/100
Mbps downstream with 100 Mbps upload. Weak adds 0.25% loss per
access direction. Three independent rotations per profile use
four windows per session and the same rotated idle pauses within
each comparison. Base maintains 8 MiB. Both candidates initially
advertise 8 MiB and use 704 KiB refills. After a deep late frame
Glide returns to 8 MiB while Step grows to 896 KiB at the next
eligible update. All 12 weak uploads per candidate triggered
growth. The first 40 upload positions were active in both arms.
All 15,552 fresh requests, 23,040 timed persistent replies and
144 bulk transfers completed. The verifier reconciled 10,368
peer stage traces. No long-duration result is claimed for Step.

## Per-session measurements

Later covers positions 2–40 during upload. Echo covers the
corresponding persistent peer phase ticks 2–20. Triples give
P50/P95/P99 in ms. Goodput uses total verified bytes over
summed durations in decimal Mbps. Combined CPU in seconds
and sampled peak RSS in MiB cover both clients and the core.

| Link | Round | Arm | Later | Echo | Down | Up | CPU | Peak |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | 170.6/180.5/201.3 | 90.1/99.9/120.8 | 48.85 | 90.19 | 20.3 | 122.57 |
| clean | 1 | glide | 162.3/172.0/201.7 | 81.7/91.4/120.8 | 48.88 | 91.09 | 20.25 | 122.26 |
| clean | 1 | step | 162.4/171.8/202.1 | 81.9/91.1/121.4 | 48.54 | 92.02 | 20.71 | 122.38 |
| clean | 2 | glide | 162.3/173.7/202.7 | 81.9/91.5/120.6 | 48.77 | 89.19 | 20.29 | 122.41 |
| clean | 2 | step | 162.1/172.2/201.6 | 81.7/90.4/121.0 | 49.06 | 90.10 | 20.48 | 121.57 |
| clean | 2 | base | 170.3/181.3/201.5 | 89.7/102.2/120.9 | 48.78 | 89.20 | 20.17 | 121.58 |
| clean | 3 | step | 162.3/172.6/201.5 | 81.7/91.6/121.1 | 49.04 | 91.08 | 19.94 | 121.98 |
| clean | 3 | base | 172.2/186.2/201.1 | 91.8/104.7/120.4 | 49.00 | 89.28 | 20.3 | 121.95 |
| clean | 3 | glide | 162.4/171.3/201.5 | 82.0/91.9/121.3 | 48.71 | 90.18 | 20.42 | 122.18 |
| weak | 1 | base | 164.9/175.7/242.3 | 83.9/95.0/121.3 | 48.94 | 91.95 | 20.45 | 122.21 |
| weak | 1 | glide | 165.9/182.4/232.3 | 84.9/99.4/120.3 | 48.80 | 90.84 | 20.3 | 123.21 |
| weak | 1 | step | 165.0/174.9/218.3 | 84.4/92.7/122.1 | 48.90 | 82.28 | 19.5 | 122.09 |
| weak | 2 | glide | 166.5/176.4/255.5 | 85.7/94.7/156.3 | 48.94 | 89.25 | 20.16 | 121.88 |
| weak | 2 | step | 164.8/174.6/241.9 | 84.2/93.2/120.4 | 48.86 | 81.06 | 19.62 | 121.97 |
| weak | 2 | base | 165.0/176.6/201.5 | 84.2/95.5/144.5 | 48.95 | 90.98 | 19.73 | 122.43 |
| weak | 3 | step | 164.9/174.5/201.0 | 84.2/93.3/120.4 | 49.16 | 82.34 | 19.68 | 122.79 |
| weak | 3 | base | 164.4/175.4/242.0 | 84.0/92.7/147.1 | 48.70 | 89.85 | 20.26 | 123.04 |
| weak | 3 | glide | 164.5/174.2/201.1 | 83.9/92.3/120.5 | 48.85 | 91.80 | 20.02 | 122.45 |

## Matched comparisons

Step minus the named control. Prefix covers positions 1–40,
Common covers all positions started before both last payload
chunks and All includes all 72. Latency changes in ms, goodput
changes in percent. Negative latency and positive rate favor Step.

| Link | Round | Control | Prefix P95 | Prefix mean | Common P95 | All P95 | Down % | Up % |
|---|---|---|---|---|---|---|---|---|
| clean | 1 | base | -7.519 | -6.61 | -7.77 | -9.324 | -0.64 | +2.03 |
| clean | 1 | glide | -0.27 | 0.033 | -0.066 | 0.158 | -0.70 | +1.02 |
| clean | 2 | base | -8.214 | -6.585 | -9.857 | -8.355 | +0.56 | +1.01 |
| clean | 2 | glide | -0.628 | -0.399 | -0.447 | 0.086 | +0.59 | +1.02 |
| clean | 3 | base | -12.85 | -8.42 | -16.706 | -17.189 | +0.07 | +2.01 |
| clean | 3 | glide | -0.285 | -0.283 | -0.258 | 0.281 | +0.67 | +0.99 |
| weak | 1 | base | -0.806 | -1.757 | -0.747 | -0.287 | -0.09 | -10.53 |
| weak | 1 | glide | -7.467 | -2.36 | -7.119 | -7.472 | +0.19 | -9.43 |
| weak | 2 | base | -1.973 | -0.33 | -2.206 | -0.238 | -0.20 | -10.90 |
| weak | 2 | glide | -1.774 | -2.527 | -2.047 | -1.313 | -0.17 | -9.17 |
| weak | 3 | base | -0.875 | -1.201 | -0.318 | 1.275 | +0.94 | -8.35 |
| weak | 3 | glide | 0.326 | 0.343 | 0.719 | 0.983 | +0.63 | -10.31 |

## Attribution by stage

Pool positions 2–40 from the twelve uploads per arm. Ready counts
requests whose method arrived at the exit before dispatch. The
four mean times in ms cover dispatch to exit authentication,
then receipt of CONNECT, then receipt of all echo bytes, then
first reply at the client. Ready P95 uses only the prepared
subset and can differ in composition. Later P95 includes all.

| Link | Arm | Ready | Auth | CONNECT | Payload | Reply | Ready P95 | Later P95 |
|---|---|---|---|---|---|---|---|---|
| clean | base | 465 | 51.736 | 40.073 | 40.122 | 40.149 | 182.113 | 182.701 |
| clean | glide | 465 | 44.544 | 40.074 | 40.121 | 40.172 | 171.298 | 172.049 |
| clean | step | 465 | 44.320 | 40.078 | 40.119 | 40.171 | 171.487 | 171.851 |
| weak | base | 463 | 47.092 | 40.081 | 40.123 | 40.608 | 175.001 | 175.735 |
| weak | glide | 463 | 48.118 | 40.079 | 40.129 | 40.155 | 178.937 | 180.387 |
| weak | step | 464 | 46.433 | 40.084 | 40.129 | 40.280 | 174.026 | 174.595 |

## Receiver and continuity

Promotions and early gaps count affected uploads out of twelve.
Gaps exceed 100 ms between successive 256 KiB chunks through
16 MiB. Low counts advancing frame offsets leaving under 64 KiB
of local credit. Updates count positive grants at the receiver.
Head counts prepared first opens across all uploads. Settled
counts sum three processes after each session's final drain.

| Link | Arm | Promotions | Gaps | Low | Updates | Head | Settled |
|---|---|---|---|---|---|---|---|
| clean | base | 0 | 11 | 0 | 372 | 9 | 24/24/24 |
| clean | glide | 0 | 9 | 0 | 3942 | 9 | 24/24/24 |
| clean | step | 0 | 6 | 0 | 3943 | 9 | 24/24/24 |
| weak | base | 0 | 5 | 0 | 369 | 9 | 24/24/24 |
| weak | glide | 12 | 7 | 23 | 336 | 9 | 24/24/24 |
| weak | step | 12 | 8 | 84 | 2758 | 9 | 24/24/24 |

## Weak upload cost by phase

For each session report median time to the 16 MiB chunk and
median duration from that chunk to the last payload chunk
in ms. Final acknowledgement is excluded here and included
in the whole-transfer goodput above.

| Round | Arm | First 16 | Rest |
|---|---|---|---|
| 1 | base | 1542.54 | 4242.28 |
| 1 | glide | 1611.39 | 4241.95 |
| 1 | step | 1811.55 | 4717.65 |
| 2 | glide | 1700.43 | 4241.85 |
| 2 | step | 1762.22 | 4855.62 |
| 2 | base | 1648.91 | 4242.08 |
| 3 | step | 1720.96 | 4791.82 |
| 3 | base | 1703.79 | 4258.88 |
| 3 | glide | 1545.29 | 4244.04 |

## Reproduction and rollback

Use [the stage procedure](benchmark_edge.md#peer-stages-under-bounded-stream-refill)
at 482ed6f with Xray 1b1647c, apernet/quic-go 184d081eef3e and
Go 1.27.5 linux/amd64. The rebuilt SHA-256 matched byte for byte.

    79b1a6a94f496eda84fe547780f6660b02fac730fd60ff9ad59208c764a0aefc

The 158 Python tests passed. Race checks covered SOCKS, the sender
and added QUIC tests. Run shasum -a 256 -c SHA256SUMS and sh verify.sh
in the extracted bundle. Select Base or discard the temporary overlay
to remove the trial policy. No production rollback is required.
