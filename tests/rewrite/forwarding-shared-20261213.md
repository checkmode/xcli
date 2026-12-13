# Two Hysteria2 users on one access link, 2026-12-13

Reference 7504db7, round start b2a5c5c, [lab procedure](benchmark_edge.md#two-users-sharing-a-hysteria2-access-link)
at 28c70e4. The prior read-only dmit-la inventory recorded
rust-user-connections-7faiuhqa and Xray 26.10.21 at 1b1647c with
60 Mbps server force-brutal. This round reused the Go 1.27.5 linux/amd64
test build from the previous round. SHA-256 was
`cc420b89c3b4ff3169059f6d50d52fd5b0dd1e9dd4ab939ab85dfda7438ddc71` for both arms.

Two stock BBR client processes used independent identities and
separate authenticated routes to a synthetic SOCKS fixture. Each
temporary network namespace on dmit-la had only loopback. Access
and exit RTT were each 40 ms. Profiles overlapped on the host, so
CPU scheduling and sampled peaks can vary. Only one pair of users
shared a queue. No public traffic or production credentials were used.

## Fresh application requests over warm transports

Each arm includes three 40 s runs and 432 first-byte samples. Times
are milliseconds from local open to first echo byte. The two user
percentiles each cover 216 requests. The last column counts requests
over 500 ms.

Profile | Arm | P50 | P95 | P99 | User 0 P95 | User 1 P95 | Slow
---|---|---:|---:|---:|---:|---:|---:
share | stock | 334.16 | 605.831 | 974.125 | 701.654 | 601.545 | 54
share | rapid | 246.155 | 258.359 | 263.956 | 258.417 | 258.359 | 0
share-weak | stock | 334.051 | 598.31 | 737.485 | 597.009 | 602.655 | 58
share-weak | rapid | 245.682 | 259.317 | 264.85 | 259.228 | 261.773 | 0
share-step | stock | 582.379 | 1733.765 | 2049.627 | 1733.765 | 1746.379 | 240
share-step | rapid | 244.287 | 300.156 | 342.23 | 301.464 | 300.156 | 0
share-fixed | stock | 317.352 | 546.578 | 664.289 | 547.075 | 544.58 | 34
share-fixed | rapid | 245.533 | 259.87 | 262.731 | 259.946 | 259.374 | 0

## Relative change per matched pair

Positive P95 values mean faster responses. A negative throughput
change means less payload delivered per second. Each cell lists
three percentages in chronological pair order.

Profile | P95 reduction | Download change | Upload change
---|---|---|---
share | 59.99, 56.09, 57.66 | -5.34, -3.5, -3.58 | 2.42, 1.13, 0.48
share-weak | 63.07, 56.04, 56.28 | -4.29, -1.9, -0.91 | -1.07, 0.44, 1.67
share-step | 83.22, 78.36, 80.62 | -3.08, -2.2, -2.62 | 2.04, -0.91, -1.53
share-fixed | 52.32, 52.28, 52.76 | -1.44, -3.13, -4.12 | -0.14, 1.87, -1.11

## Delivery and cost

Goodput in Mbps and total process CPU seconds are medians. RSS in
MiB is the highest sampled sum. Drops count downstream queue drops
including artificial losses across all three runs. Jain is the worst
one-second fairness value during shared delivery, with 1 for equal
delivery. Gap is the longest time in ms from first byte to a completed
chunk or between successive 256 KiB chunks. Slashes separate down and up.

Profile | Arm | Mbps | Jain | Gap | Drops | CPU | RSS
---|---|---:|---:|---:|---:|---:|---:
share | stock | 91.911 / 89.304 | 0.7353 / 0.9067 | 1178.832 / 295.267 | 57763 | 9.05 | 151.42
share | rapid | 88.462 / 90.312 | 0.9764 / 0.8227 | 167.345 / 383.993 | 0 | 9.33 | 129.8
share-weak | stock | 91.883 / 89.883 | 0.7847 / 0.9 | 942.878 / 298.573 | 59840 | 8.93 | 154.81
share-weak | rapid | 90.135 / 90.257 | 0.9833 / 0.9093 | 215.792 / 485.423 | 614 | 9.03 | 127.56
share-step | stock | 71.632 / 91.384 | 0.5 / 0.9878 | 2672.724 / 284.945 | 77459 | 9.16 | 159.95
share-step | rapid | 69.423 / 90.744 | 0.9615 / 0.965 | 228.892 / 285.573 | 0 | 8.67 | 119.99
share-fixed | stock | 92.198 / 89.885 | 0.9509 / 0.965 | 625.638 / 305.036 | 37956 | 9.12 | 138.88
share-fixed | rapid | 89.306 / 90.458 | 0.9764 / 0.9204 | 167.265 / 316.039 | 0 | 9.48 | 125.92

stock 8 of 242 full shared seconds with at least one user receiving no complete chunk.

rapid 0 of 238 full shared seconds with at least one user receiving no complete chunk.

## Decision

Keep Rapid as the latency candidate in the lab. All 12 matched pairs
improved P95 by at least 52%. In the two-drop profile, worst downstream
fairness moved from a one-sided second to 0.9615 and the longest delivery
gap fell from 2673 to 229 ms. Both users benefited. All 3456 fresh
requests, 7680 persistent probes and 3072 MiB per direction completed.
Queue drops still occurred under injected loss. Absence of an entire
second without delivery does not exclude shorter pauses.

Every pair also lost download goodput, by 0.91% to 5.34%. At 91.911
Mbps on a steady 100 Mbps link, even perfect use of every bit could
only yield 1.088x the stock aggregate payload rate. With two nominal
60 Mbps senders the shared access queue is a tighter limit. This
does not establish 100x, public latency or cold-start performance.
Three of four profiles had lower worst upload fairness under Rapid.
The stock clients control upload pacing. A separate upload-first
control would distinguish a history effect from run-to-run variation.

The next candidate should shorten the time the remaining download
takes to regain its rate after the first download finishes. Compare
the completion gap and time series against Rapid with staggered starts
and no change to authentication or rate ceilings. Hold back changes
that raise interactive P95 or leave one user without delivery.

The [30-minute soak](forwarding-wave-soak-20261213.md) covered one
user. The 24 short trials here do not certify two-user endurance.
To omit the experiment use the stock binary and normal runner.
No deployed settings or live service need rollback.
