# Moving the download capacity transition, 2026-12-13

The [idle shutdown study](forwarding-guardpeer-20261213.md)
found a recurring tail at request 48 even without forced closes.
This experiment changes the timing and rate of the second access
capacity reduction. No transport or exit policy changes between
arms. The [procedure](benchmark_edge.md#moving-the-capacity-transition)
is committed at 7fb5ff1. The project baseline is 7504db7.
The [inventory](forwarding-results-20261212.md) recorded dmit-la
rust-user-connections-7faiuhqa and Xray 26.10.21 at 1b1647c.
All traffic used synthetic identities and loopback endpoints in
private network namespaces on that host. The three profiles
overlapped in wall time and shared host CPU. No public path was
measured. Linux amd64 Go 1.27.5 lab core SHA-256
`5cd8847b8ae71140e007e8518cb4477239ebae8c9864548c607f46d40b10e7e7`.

## Contrasts

Two original Hysteria2 clients share a 100 Mbps bottleneck with
40 ms RTT. Bounded sends downstream. Each route prepares TCP and
method selection on its own 40 ms RTT SOCKS exit under Recovery.
The bulk user downloads and uploads 64 MiB per direction. Both
users open 72 requests at 125 ms intervals during download. The
interactive user also opens 72 in the upload phase. Both keep
an established echo stream at four requests per second.

The first 35 Mbps interval always spans seconds 2 to 4. The second
two-second interval starts at 5.750 versus 6.250 seconds in Shift,
5.969 versus 6.031 in Phase and 6.000 in both Sham arms. Only
the sham arm reapplies 100 Mbps in place of 25 Mbps. All arms
execute four queue changes. Each profile alternates AB, BA, AB.

## Local response around the third queue operation

Numbers below use one-based request positions and medians across
two correlated users in each of three runs. Lead is measured from
the last fresh open before the queue command to command start.
Fresh and Next are the first-byte latencies of that open and its
successor. Echo uses the nearest scheduled persistent heartbeat.
A match means the last pre-command open was independently the
slowest among requests 44 through 53. Raw indices are zero-based.

| Schedule | Last request | Lead ms | Fresh ms | Request 48 ms | Next ms | Echo ms | Peak matches |
|---|---|---|---|---|---|---|---|
| early | 46 | 62.39 | 251.10 | 161.87 | 186.33 | 170.37 | 6 / 6 |
| late | 50 | 62.33 | 250.96 | 161.48 | 175.06 | 170.66 | 6 / 6 |
| near | 48 | 31.41 | 250.29 | 250.29 | 177.04 | 169.97 | 6 / 6 |
| far | 48 | 93.39 | 251.15 | 251.15 | 212.16 | 142.89 | 6 / 6 |
| normal | 48 | 62.42 | 251.35 | 251.35 | 175.59 | 170.70 | 6 / 6 |
| sham | 48 | 62.43 | 161.12 | 161.12 | 161.30 | 80.58 | 0 / 6 |

## Whole-run controls

The latency columns use pooled P50/P95/P99 in ms over all fresh
download requests for each user. Rates and combined CPU seconds
are medians across three runs. RSS is the highest sampled sum
for the clients and core.

| Schedule | Bulk user | Interactive user | Down / up Mbps | CPU s | MiB | Preparation misses |
|---|---|---|---|---|---|---|
| early | 162.2/186.6/251.3 | 161.7/177.3/250.5 | 49.15 / 87.75 | 5.24 | 115.77 | 18 |
| late | 162.2/183.4/250.7 | 161.7/181.9/250.0 | 48.29 / 87.68 | 5.36 | 115.96 | 18 |
| near | 162.1/180.6/241.6 | 161.7/178.5/240.6 | 49.02 / 87.72 | 5.2 | 116.17 | 18 |
| far | 162.1/212.5/251.5 | 161.7/182.8/250.6 | 49.31 / 87.68 | 5.29 | 116.47 | 18 |
| normal | 162.1/180.7/251.7 | 161.7/178.6/250.9 | 48.98 / 87.65 | 5.21 | 116.84 | 18 |
| sham | 161.6/175.6/241.7 | 161.4/170.2/212.3 | 59.04 / 91.23 | 5.17 | 116.98 | 18 |

## Interpretation

Moving the third operation 500 ms moved the peak four request
intervals. Request 48 returned to about 162 ms in both shifted
arms. In all 30 user traces with a real reduction the last open
before the change had the highest latency in the local window.
None of the six sham traces matched. The fixed 48th position
cannot explain this peak. Within the three normal versus sham
pairs the mean over both users increased by 90.48, 89.90 and
90.20 ms for request 48 and 90.34, 89.98 and 89.98 ms for the
established echo at second six. Both arms reconfigured the queue.

Every run recorded six preparation misses and zero failed fills.
The aggregate counter cannot identify the miss status of a single
request. The established stream demonstrates that a new checkout
is unnecessary for the roughly 90 ms penalty. Changing only the
second rate in the sham comparison isolates the effect of reduced
capacity under this fixture. It does not locate the waiting bytes
inside QUIC, the kernel or the simulated bottleneck. Sham delivers
more bytes per second because it retains more capacity. No speedup
is claimed. Phase also shows why a single offset can mislead.
Moving the change by 62 ms raised the following open's median
from 177.04 to 212.16 ms while the preceding open stayed near 251 ms.

At 25 Mbps an additional 90 ms of serialization corresponds to
about 281 kB. This is a scale estimate, not measured queue depth.
Next align outstanding bytes, ACK delivery and downstream queue
backlog with the application samples. Test a smaller in-flight
allowance under bulk load against Bounded, keeping the timing
variation hidden from the sender algorithm. Reject gains bought
by reducing the offered workload or materially hurting goodput.

All 18 independent 40 s windows completed 3,960 correctly routed
opens, including 3,888 fresh echoes, and 5,760 persistent echoes
with no observed application error or disconnect. The 152 local
regression tests passed. This is short-run evidence. No production
changes were made. Omit the timing modes to use the original
schedule. No client, user permissions, fixed exits, subscriptions
or DNS changes are required.
