# Scoped HY2 sender, 30 minutes of continuous bidirectional traffic

## Test and scope

Project baseline main 7504db7. The [read-only inventory](forwarding-boundedcore-20261213.md)
identified Xray 26.10.21 at 1b1647c and a 60 Mbps force-brutal listener.
This run uses the [scoped Bounded controller](../../rewrite/core/README.md)
at 7e92496 with the [continuous runner](benchmark_edge.md#continuous-scoped-hy2-sender-comparison)
at 758690e. Both arms use the same lab binary with symbols, built from
the pinned source with Go 1.27.5. No Recall, Confirm, flight floor,
fair queue or speculative exit change is included. The binary is Linux
arm64. The earlier stripped amd64 evaluation package has only undergone
functional checks for port selection and rollback.

| Process | SHA-256 |
|---|---|
| Stock Xray client | 0263bd5bac2329ba421e59a04f989fedaf2937a66531626c7b7d7ada7120890c |
| Scoped server, both modes | c5cbcff050d5fab9b638f76b8d6fb0d06ef9da3181c930ebacd51c03ba261322 |

Two temporary offline Linux containers on the same physical host ran
concurrently with separate simulated links. Runs started a few seconds
apart on Dec 13 and finished Dec 14, Singapore time. One listener per
server. The control uses the stock sender inside the candidate binary.
The other process selects its own local UDP port. Both use ephemeral
synthetic accounts and local certificates. A SOCKS fixture terminates
requests on loopback. No production host, provider, subscription,
real credentials, public destination or DNS lookup is involved.

Each 30-second cycle sends a 12 MiB indexed download at second 0 and an
independently checked 12 MiB upload at second 10. These are repeated
bursts with idle periods, not constant saturation. A FIFO schedules UDP
with 40 ms base access RTT. Capacity is 40 Mbps except downstream at 16
Mbps during seconds 1 to 4, with a 105 ms tail-drop budget. No random
loss or added provider delay. Drops count simulated datagrams only.
The fixture sends 40 fresh requests per download slot and 20 per upload
slot, covering 5 seconds each including any trailing idle time. A single
long-lived stream sends a 16-byte indexed heartbeat every half second
over the same warm transport. All replies are checked through the last
byte. Scheduled times include dispatch delay. Heartbeats are sequential,
so a long delay can affect subsequent scheduled observations. Write-based
times start at each actual send instead.

This is one sustained session per arm. Windows share history and do not
constitute independent A/B pairs. The [short trials](forwarding-hy2-interactive-20261213.md)
have different load and connection counts. Results cannot be combined
as independent repetitions of this workload.

## Continuous results

The final persistent echo arrived at 1,800.062 s for stock and
1,800.072 s for Bounded. First cold sentinel exchanges were 140.580 and
146.380 ms, one observation per process. Final echoes took 43.757
and 47.037 ms. Each arm completed 60 downloads and 60 acknowledged
uploads (720 MiB each way), 3,600 fresh requests and 3,600 periodic
heartbeats with no failures, reconnects or missing replies. Three short
first reads in the stock arm completed correctly. Both controllers
were verified from the listener marker after the final sentinel.

All times below are ms. Percentiles use nearest ranks. Over 500 counts
individual scheduled samples, including delays behind earlier heartbeats.

Measurement | Sender | N | P50 | P95 | P99 | Worst | Over 500
---|---|---:|---:|---:|---:|---:|---:
Download slot | Stock | 2400 | 151.919 | 736.047 | 1172.069 | 2196.628 | 362
Download slot | Bounded | 2400 | 48.255 | 73.480 | 102.332 | 155.670 | 0
Upload slot | Stock | 1200 | 53.681 | 82.123 | 88.013 | 99.436 | 0
Upload slot | Bounded | 1200 | 53.330 | 81.758 | 90.831 | 119.527 | 0
Heartbeat scheduled | Stock | 3600 | 50.524 | 292.517 | 672.565 | 2196.415 | 76
Heartbeat scheduled | Bounded | 3600 | 49.013 | 69.240 | 85.780 | 154.642 | 0
Heartbeat from write | Stock | 3600 | 45.064 | 155.554 | 585.033 | 2196.271 | 48
Heartbeat from write | Bounded | 3600 | 44.612 | 68.979 | 84.772 | 113.321 | 0

Metric | Stock | Bounded
---|---:|---:
Median download Mbps | 22.374 | 20.813
Median upload Mbps | 37.705 | 37.710
Download Mbps across active transfer time | 22.3605 | 20.7465
Upload Mbps across active transfer time | 37.6626 | 37.0729
Largest gap between 64 KiB chunks, including startup, s | 2.3544 | 0.1694
Simulated upstream / downstream discards | 0 / 1038193 | 0 / 88
Server / client cumulative CPU s | 107.29 / 90.03 | 103.05 / 99.98
Server / client sampled peak RSS MiB | 29.60 / 37.34 | 25.31 / 24.75
Server / client first five minutes median idle RSS MiB | 27.34 / 33.55 | 23.82 / 22.75
Server / client last five minutes median idle RSS MiB | 28.90 / 35.34 | 24.91 / 23.74

The complete run shows a 90.02% (10.02x) reduction in download-slot
P95 and a 76.33% reduction in scheduled heartbeat P95. The six successive
five-minute download-slot P95 values were 732.61, 742.26, 735.03,
876.03, 739.10, 802.43 for stock and 75.54, 75.27, 65.80, 71.54,
66.77, 64.36 for Bounded. The median payload rate fell 6.98% downstream.
Client CPU time rose 11.05%, server time fell 3.95%, combined time
rose 2.89%. These are process CPU seconds, not CPU utilization or battery
measurements. No claim of memory leak freedom follows from 30 minutes.

### Timing sensitivity and next bottleneck

All windows were retained above. Hashing the executables after starting
the clock delayed first dispatch by 107.663 / 112.501 ms. In Bounded
windows 18 and 53 (zero based), forwarder P99 lag reached 18.375 and
8.000 ms. Removing indices 0, 18 and 53 from both series under the
pre-existing timing gates left 57 matched windows. Download-slot P95 was
736.727 / 71.105 ms, median download 22.390 / 20.815 Mbps. No replacement
windows were run.

The upload median masks a second cluster. A post-run 2.8 s threshold
separates ten Bounded uploads at 2.906–2.935 s (indices 6, 16, 19, 32,
38, 39, 42, 49, 50, 52) from the typical 2.669 s. The slowest stock
upload took 2.762 s. None of the ten overlap the timing exclusions.
The active-time aggregate upload rate fell 1.57%. The sender change
is downstream only. Upload completion includes the return acknowledgement
and this run did not timestamp intermediate upload delivery. Instrument
first write, exit-side receive milestones and the final acknowledgement
separately before attributing this gap to the sender.

Keep Bounded opt-in. This run verifies continuous operation on the
specified lab path. The throughput and client CPU costs, intermittent
upload delay, mixed-user contention and untested public path preclude
a blanket rollout. A 100x P95 reduction would require 7.36 ms here,
below the 40 ms access RTT. For rollback omit the port selector on
restart or use the stock server. No persistent service was changed.

In the evidence archive run shasum -a 256 -c SHA256SUMS and sh verify.sh.
The sanitized stock and bounded JSONL SHA-256 digests are respectively
`a93b1712c338e70d48fc6612252ddce2338c8cd1873fb4caed0edf5f030fe9a8`
and `ccd2ae60e0a33c19117cd1f609a9e542b21e479a721bd41ce7541ef85f080cd0`.
