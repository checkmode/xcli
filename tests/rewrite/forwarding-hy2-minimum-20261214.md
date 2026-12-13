# HY2 upload timing and minimum RTT expiry

[Earlier upload gaps](forwarding-hy2-upload-phases-20261214.md) only
coincided with PROBE_RTT on the scoped Bounded server. Moving the upload
and associated probes from second 10 to second 13 reproduced the delay
on stock as well. Do not infer a uniform upload penalty from a fixed
schedule. Retain the observed fixed-schedule regression in release gates.

## Diagnostic pairs

[Procedure at 0a73a42](benchmark_edge.md#hy2-client-minimum-rtt-expiry).
Reference 7504db7. The same server and offline arm64 environment as the
[soak](forwarding-hy2-scoped-soak-20261214.md) with a client that logs
minimum updates and probe transitions. SHA-256 of that diagnostic binary
is 2604e54ebc046b5afd482110c819a8ef2fcc1336564379622c5e7efcace2441b.
A repeat build compared byte for byte. Separate containers shared the
host, with overlapping series. Each trial is a fresh process pair with
one 30 s window, including the same 12 MiB indexed download and upload.
All twelve passed timing checks and every probe succeeded.

Offset s | Pair | Last reset before upload, stock / Bounded s | Probe start, stock / Bounded s | Upload total, stock / Bounded ms
---|---|---|---|---
10 | 1 | 4.484 / 4.527 | none / none | 2760 / 2761
10 | 2 | 4.542 / 0.756 | none / 10.757 | 2767 / 3017
10 | 3 | 4.504 / 0.336 | none / 10.336 | 2761 / 3015
13 | 1 | 4.483 / 4.814 | 14.483 / 14.814 | 3009 / 3019
13 | 2 | 4.486 / 4.761 | 14.486 / 14.761 | 3002 / 3009
13 | 3 | 4.541 / 4.837 | 14.542 / 14.837 | 3005 / 3014

All eight probe entries were within 0.6 ms of the projected deadline.
In each, the largest 64 KiB receive gap overlapped the measured probe
by 107–238 ms. In the four runs without entry the maximum gaps were
under 59 ms. Earlier low RTT samples can leave a stale minimum during
upload. For example at offset 10 pair 2 the Bounded client already saw
40.570 ms by 0.756 s. No later lower sample postponed its deadline
before upload. When the minimum refreshes after the bandwidth recovery
at second 4, expiry can instead coincide with an upload starting at 13.
If expiry falls on sparse traffic the quiescence flag can suppress entry.
These observations do not prove which server mechanism changed the
distribution of minimum timestamps.

## Unmodified client cross-check

At second 13, stock uploads took 3007, 3021 and 3020 ms. Bounded
took 3014, 3027 and 2760 ms. All five slow uploads overlapped a
PROBE_RTT interval observed through the original client's built-in
debug output. The last Bounded run did not show this transition and
its longest block gap was 56 ms. All six passed timing checks without
probe failures. Logging can shift timing, and samples are too small
to estimate relative incidence. None are public-path tests.

Keep both offsets as regression cases. Assess aggregate transfer costs
with randomized, paired offsets on the original client before changing
server pacing. Do not delay uploads, manufacture queueing or disable RTT
probes to optimize one schedule. No production changes or rollback needed.
