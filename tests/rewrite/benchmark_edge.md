# Isolated forwarding profiles

Use a dedicated Linux test host with systemd, iproute2 (netem, prio, u32),
util-linux, Python 3.10+, OpenSSL, Nginx with stream and HTTP/2, and Xray.
The checkout must be accessible to nobody outside /home and /tmp. From
the repository root run the following as a systemd operator.

```sh
XRAY=/usr/local/lib/xcli/xray sh tests/rewrite/benchmark_edge.sh > edge.jsonl
```

Each case creates a private network namespace, verifies it has only lo,
shapes port 19443 in both directions (20 ms each), then drops privileges.
The services, targets, certificates and test users are temporary. No live
accounts, upstream providers or config files are used. The only permitted
direct test destination is a loopback echo server. The runner sets loopback MTU to 1500 and reports the congestion control
algorithm on stderr. Each unit has a 512 MiB memory limit, low CPU weight
and a timeout of 240 seconds plus the requested soak, paced and idle durations. No persistent
system settings are changed. Stop the transient unit to interrupt a trial.

The six baseline rows cover one and four workers for each transport.
Reality uses Vision through Nginx stream to a direct local target. WebSocket
uses TLS termination and Upgrade through Nginx. Hysteria2 uses QUIC with
server force-brutal at 60 Mbps and client BBR. Both fixed-exit profiles use
a local authenticated SOCKS fixture. There is no simulated provider RTT,
production routing table, or destination TLS handshake. Hysteria2 can reuse
its QUIC transport across new application streams.

* first_ms covers the first exchange on a fresh pair of processes after
  startup waits. new_ms covers the next 100 application connections.
* reuse_ms covers 100 sequential echoes on one established connection.
  Percentiles use nearest rank. Any failed exchange aborts the trial.
* mbps.d and mbps.u are four 4 MiB aggregate downloads and uploads each,
  including setup and payload validation. The client waits for upload ACK.
* cpu_s is server process CPU during the 32 MiB transfer phase. peak_rss_kib
  is each server process high-water mark since startup. throttles counts
  cgroup v2 CPU throttling events during the entire profile when available.
  Compare identical resource limits. A throttled run cannot establish link
  capacity.

## WebSocket comparisons

Run the same script with one of these arguments. Each profile starts fresh
processes. Fixed exits only reach the SOCKS fixture through a matching
inbound tag, user and TCP routing rule. The default route rejects traffic.

* `mux` runs three alternating pairs (4/0, 0/4, 4/0) with four parallel
  client workers. Only the Xray client's WebSocket Mux setting differs.
* `weak` reverses the order and applies 0.25% random loss in each direction
  at the public port. Linux offload may aggregate packets before netem.
* `reuse` and `reuse-weak` use the same orders with a limit of one stream
  per carrier. This mode reuses idle carriers without simultaneous sharing.
* `fault` exercises limits 0, 1, 2 and 4 in separate fixtures. A local
  bridge between the fixture Nginx and Xray closes exactly one WebSocket
  carrier with four active streams. Each stream gets a unique echo counter.
  The test checks the number of carriers and interrupted streams, probes
  the survivors in parallel and verifies ten distinct new requests. A
  timeout or payload mismatch fails the trial. The recovery interval includes
  the survivor checks. No test traffic or failure reaches a live listener.
* `soak-base`, `soak-reuse` and `soak-mux` keep one connection for 1800 seconds after
  the normal measurements. An eight-byte counter is checked once per
  second, overlapping three short exchanges every five seconds. Intermediate
  JSON rows report cumulative latency, file descriptors, CPU and RSS per
  server process. Require exit code zero and a final row with a completed
  soak. Any byte mismatch, timeout or disconnect aborts the run.

Never compare the earlier default loopback MTU and hard CPU quota runs
directly to these results. Pair on the same host, transport, payload and
RTT. Use first_ms separately from new_ms to expose cold carrier startup.

## Mihomo WebSocket and Hysteria2

Set `BENCH_MIHOMO` to an absolute executable path accessible to nobody
outside /tmp and /home. Run `sh tests/rewrite/benchmark_edge.sh mihomo`
or `sh tests/rewrite/benchmark_edge.sh mihomo-weak`. Each command runs three
four-worker WebSocket pairs in off/on, on/off, off/on order, followed by
a Hysteria2 control. The weak mode applies 0.25% loss per direction.
Only compare pairs from the same client. The Mihomo timing includes a
local SOCKS handshake. The fixture uses the local ephemeral CA certificate,
checks the normal server certificate and verifies initial payloads of
512, 2048, 8192 and 65536 bytes before bulk transfers.

The WebSocket candidate matches the optional fixed-exit fields in the
Clash renderer. Use the original client mode for Xray Mux tests. Mux and
early data are independent mechanisms and these trials never combine them.

## Two independently delayed legs

Use `sh tests/rewrite/benchmark_edge.sh chain` to compare disabled versus
idle-only reuse with three pairs (0/1, 1/0, 0/1), followed by Hysteria2.
The client edge keeps its 40 ms RTT. A second isolated queue applies 10 ms
in each direction only to port 19444, the synthetic authenticated SOCKS
endpoint. Its echo terminates there. There is no delay model beyond that
endpoint. Require seven complete rows with `exit_edge=true` and confirm
that reuse P50 is near 60 ms. Reject the run if the exit edge is absent.
Other modes keep the original local fixture with no added provider delay.

The shell runner requires systemd-run with `--expand-environment=no` to
pass named fixture variables to the nested shell without premature expansion. Benchmark
JSON is written to stdout. Redirect it separately from stderr diagnostics.

## Matched traffic and resource sampling

`sh tests/rewrite/benchmark_edge.sh paced` uses the two delayed legs with the
same three WebSocket pairs as chain. Each trial sends twelve batches at
five-second intervals. Every batch transfers 4 MiB down then 4 MiB up,
across four streams. This fixes volume at 96 MiB in one minute for both
profiles. The trial fails if a batch misses its slot by more than 250 ms
or the last batch exceeds the deadline.

In this mode the CPU and peak RSS fields include the client. The samples
array captures cumulative CPU seconds, current RSS in KiB and open file
descriptors for each process before each burst and after the final drain.
Compare changes between the first and last samples and the median of the
twelve post-burst samples. Peaks for different processes need not coincide.
An idle pooled connection holds descriptors even when there is no traffic.

`sh tests/rewrite/benchmark_edge.sh sustained` repeats the same pattern for
five minutes per variant (idle reuse followed by no mux). Each profile
checks 480 MiB in 60 batches. Every 30 seconds an intermediate JSON row
reports current process counters. For the final comparison require two rows
with 61 samples and 60 throughput entries per direction. This test complements
the 30-minute low-rate heartbeat check. It cannot prove memory stays bounded
for all traffic patterns.

## HTTP CONNECT and memory recovery

Use `chain-http` for the same two delays and pair order as `chain`, with
an authenticated CONNECT endpoint. Require seven rows marked `http-auth`.
The fixture accepts only the synthetic target and user. Bytes following
the header are preserved for the echo or data check. It never resolves
or dials the requested target.

Use `drain` for two one-minute paced SOCKS runs (reuse then disabled).
After each run, sample idle RSS and open descriptors at 30, 135, 270 and
330 seconds. Require four idle samples and a successful new echo reported
as `resume_ms`. CPU and peak RSS refer to the earlier transfer window.
This mode collects process counters without forcing garbage collection.

## Concurrent short requests and bulk transfers

Run each command separately on the isolated test host. Keep stderr and
the process exit code alongside each JSONL file. A failed command or
missing final row invalidates that run.

```sh
sh tests/rewrite/benchmark_edge.sh mixed > mixed.jsonl
sh tests/rewrite/benchmark_edge.sh mixed-weak > mixed-weak.jsonl
sh tests/rewrite/benchmark_edge.sh mixed-fault > mixed-fault.jsonl
BENCH_EXIT_BACKLOG=5 sh tests/rewrite/benchmark_edge.sh mixed-base > long-base.jsonl
BENCH_EXIT_BACKLOG=5 sh tests/rewrite/benchmark_edge.sh mixed-reuse > long-reuse.jsonl
```

Both sides have two local ports. The control sends both to one original
outbound. The candidate uses the client helper's second port with concurrency
1. The original port carries all bulk traffic. Each of twelve five-second
slots sends four simultaneous short requests alongside four downloads,
then four more alongside four uploads. Require six final rows in order
0/1, 1/0, 0/1 with 96 mixed probes, twelve batches in each direction,
13 process samples and zero CPU throttles per row. Use `mixed_ms` for the
concurrent probes. The earlier `new_ms` is an unloaded warm-up measurement.
Compare medians of the bulk batch rates separately for each direction.

The default synthetic exit listen backlog is 128. A backlog of five
recreates a constrained accept queue for eight simultaneous opens. Compare
only like queue sizes. The weak mode adds 0.25% loss per direction to the
client edge. The fault mode closes one interactive carrier and, in a fresh
trial, one original carrier. It checks the exact identity of all three
survivors and ten new exchanges on the affected port in each trial.

The two long modes each add a persistent numbered echo on the short-request
port. Every five seconds the echo overlaps a new batch. Any timeout,
unexpected EOF or incorrect byte fails the run. Require a final duration
of at least 1800 seconds, 361 echoes, 2880 mixed requests, 360 batches
per direction and 361 process samples. For normal queue comparisons omit
the backlog overrides on both sides. Progress rows have a `phase` field.

Use `mixed-http` to repeat the mixed comparison on the authenticated CONNECT
fixture. For a larger weak-network sample, run `tail-base` then `tail-reuse`.
Each lasts five minutes with 0.25% loss per client-edge direction and
records 480 individual mixed request times. With nearest-rank percentiles,
P99 selects the fifth slowest request in this run and the slowest request
in a 96-probe trial.

After each successful pair or series, validate the output locally.

```sh
python3 tests/rewrite/check_mixed.py mixed.jsonl
python3 tests/rewrite/check_mixed.py mixed-weak.jsonl
python3 tests/rewrite/check_mixed.py --tail tail-base.jsonl tail-reuse.jsonl
python3 tests/rewrite/check_mixed.py --long long-base.jsonl long-reuse.jsonl
```

The checker rejects missing final rows, unequal exit types, mismatched
backlog or loss, missing batches, invalid latency ordering and throttled
runs. It reports P95 reduction, ratios of median batch rates and changes
in each process peak. Examine P99, CPU and the time series separately.
Successful validation checks the data structure, not the performance target.

## Synchronized bursts and idle connections

```sh
sh tests/rewrite/benchmark_edge.sh burst > burst.jsonl
sh tests/rewrite/benchmark_edge.sh burst-pairs > burst-pairs.jsonl
```

Each run uses the two-port client, one Nginx worker in the server fixture,
the 40 ms access RTT and a 20 ms authenticated SOCKS exit RTT. The first
command compares normal idle reuse and no Mux. Each fresh process group
runs the following three rounds in order.

1. Start 32 local application connections at a barrier and verify unique
   eight-byte responses. Start timing each after the barrier.
2. After all replies and application closes, leave the client idle for 2,
   18 or 35 seconds respectively. Record open descriptors, RSS and CPU for
   each process at the specified offsets inside the gap.
3. Start four probes together, verify all replies and proceed immediately
   to the next round. Only the first 32-way spike is cold by construction.
   The four-probe P95 is a maximum.

`burst-gate` is a laboratory-only candidate. An additional local Nginx
stream process accepts loopback connections and admits at most four active
connections to the interactive port. Overflow uses the original port of
the same client, without a retry. This limits simultaneous reuse admissions.
It does not guarantee a fixed count of open or draining carriers. Include
the additional local process when comparing resource use.

`burst-pairs` compares ordinary idle reuse to this candidate in off/on,
on/off, off/on order. Require a zero exit status and six final JSON rows
without `phase`. Each must have 108 verified replies, three rounds, zero
throttles, both delays and the same backlog. Compare the second spike,
the eight-second idle sample in round two and the final idle samples.
The single client, local listener and short duration cannot establish
production capacity or an exact timeout for other versions.

## Xray cold WebSocket comparisons

From the repository root, use an authorized Linux test host with the
prerequisites above and Python 3.10+ on the local machine. The host and
paths below are examples. The SSH account must be able to launch the
transient systemd unit. Choose a scratch parent visible inside the unit.

```sh
python3 tests/rewrite/run_edge_remote.py lab-host cold-ws --parent /var/tmp --xray /usr/local/lib/xcli/xray > cold-ws.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host cold-weak > cold-weak.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host cold-split > cold-split.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host cold-fault > cold-fault.jsonl
```

The local runner sends only the shell runner, Python fixture and the
client and fixed-exit helpers over SSH. It uses a fresh temporary directory and removes it on
normal completion. It does not transfer a checkout or account data.
Inspect the exit code and retain stderr separately. A lost SSH connection
does not establish whether a transient unit finished. The same modes also
work directly with `sh tests/rewrite/benchmark_edge.sh MODE` on the host.

The first three modes alternate early data off/on, on/off and off/on
with both legs delayed. Require six final rows without a phase, no CPU
throttles and a successful command. The first two modes disable Mux.
Check `first_ms`, the percentiles for 100 new requests, and rates for four
batches per direction. Both arms verify echoes with 512, 2048, 8192 and
65536 application bytes after an opcode. Weak mode adds 0.25% loss in
each direction on the access leg. The split test uses the synchronized
burst sequence with idle reuse on the interactive port in both arms.
Compare the cold first spike, four requests after 35 seconds and warm
probes separately. The fault mode interrupts each port in a separate
trial with early data on the interactive port. Require exactly one lost
stream and ten new successful exchanges in each trial.

For the 30-minute early-data comparison, use the same backlog on both
sides. Keep idle reuse enabled in both runs. The checker requires exactly
one off row followed by one on row and rejects a simultaneous Mux change.

```sh
python3 tests/rewrite/run_edge_remote.py lab-host mixed-reuse > off.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host cold-soak > on.jsonl
python3 tests/rewrite/check_mixed.py --early-long off.jsonl on.jsonl
```

The reported P95 comparison is over 2880 warm short requests per profile.
Inspect the first exchange and separate cold burst trials for setup cost.

## TCP Fast Open on separate legs

Run only in the isolated Linux runner. The systemd unit must have a
different network namespace from its caller and only a loopback interface.
The Fast Open modes set the
[client and listener bits](https://docs.kernel.org/networking/ip-sysctl.html#tcp-variables)
inside this namespace.
The host sysctl and live listeners are not modified. The client-facing
listener uses 127.0.0.1 and the authenticated SOCKS fixture uses 127.0.0.2
so the two destinations cannot share a cached Fast Open cookie. All pairs
use 40 ms access RTT and 20 ms exit RTT, backlog 128 and zero added loss.

```sh
python3 tests/rewrite/run_edge_remote.py lab-host fast-exit > exit.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-hy2 > hy2.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-fallback > fallback.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-access > access.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-both > both.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-stack > stack.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-fault > fault.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-base > base.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host fast-soak > soak.jsonl
python3 tests/rewrite/check_mixed.py --fast-long base.jsonl soak.jsonl
```

The first six commands each compare the dialing socket option off/on,
on/off and off/on with listeners held constant. The first connection
primes kernel state. Check the 100 new requests separately from this
cold sample. Require three pairs, confirmed active and passive kernel
counts, zero throttles and exit status zero. With a single supporting
leg expect 100 successful opens on each side when enabled, 200 with both
legs and zero for disabled or unsupported cases. The method-to-auth,
auth-to-CONNECT and CONNECT-to-first-data intervals are measured on the
synthetic exit for the initial and 100 subsequent requests. They include
scheduling and do not measure the prior TCP setup.

* `fast-exit` uses idle-only WebSocket reuse and tests the fixed SOCKS
  dial. `fast-hy2` tests the same exit with Hysteria2. `fast-fallback`
  leaves the SOCKS listener without the Fast Open option.
* `fast-access` and `fast-both` use ordinary WebSocket with no Mux.
  `fast-stack` also enables WebSocket early data in both arms.
* `fast-fault` cuts either an interactive or ordinary carrier with exit
  Fast Open disabled then enabled. Verify three survivors and ten new
  exchanges for each of four cases.
* `fast-base` and `fast-soak` differ only in the SOCKS outbound option.
  Both use the split profile without early data. The 30-minute check
  requires 5862 successful active and passive opens on the enabled arm
  after priming. This includes 100 new requests, a reusable echo, the
  sentinel and 360 batches of eight short requests plus eight transfers.

These trials do not test a real provider, middlebox packet loss, or TCP
Fast Open support beyond the local kernel. Verify support separately
before considering an opt-in. The per-tag helper creates a new private
file. It never replaces a live file or reloads Xray.

```sh
python3 rewrite/deploy/fast_open.py core.json candidate.json --tag fixed-out
xray run -test -config candidate.json
```

Use an existing unique fixed SOCKS outbound tag. Keep both files private
and outside version control. The candidate is a snapshot. Subsequent
changes to managed outbounds can replace its socket settings. Check the
rendered file after edits. Keep the original file for rollback. This
option is experimental and not part of any automatic installation.

## Matched combined and HTTP/2 experiments (2026-12-13)

Run each mode separately. Use the same Linux host, Xray build, BBR and
Nginx build with HTTP/2, stream and gRPC modules. Keep stdout as JSONL.

```sh
set -e
for mode in combined combined-wide combined-weak h2-mixed h2-weak h2-single h2-single-weak h2-split h2-split-weak h2-window h2-fault h2-split-fault
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    case "$mode" in
        combined*) python3 tests/rewrite/check_mixed.py --combined "$mode.jsonl" ;;
        h2-window|h2-fault|h2-split-fault) cat "$mode.jsonl" ;;
        h2-*) python3 tests/rewrite/check_mixed.py --h2 "$mode.jsonl" ;;
    esac
done
```

The paced trials use A/B, B/A, A/B order with new processes in each arm.
Every five seconds for one minute run a download then an upload. Release
four echo probes and four transfers together at a barrier per direction.
Time each probe from barrier release through the checked reply. Bulk Mbps
includes dispatch and setup for a total of 4 MiB per direction per batch.
The exit is the authenticated SOCKS fixture with 20 ms RTT beyond the
40 ms access RTT. Weak modes apply 0.25% random loss each way on access.
Compare medians of the 12 bursts per direction. Inspect raw probe tails,
CPU and memory before interpreting a throughput improvement.

* Combined compares ordinary one-port WebSocket against the split client
  with idle-only reuse for probes and outbound TCP Fast Open for the
  fixture. Both arms have a capable listener. Early data stays off.
  Wide uses 16 probes and 16 transfers with the same total bytes. Expect
  293 (wide 869) active and passive successes after priming in B and zero
  in A. This measures a package of changes, not their independent effects.
* HTTP/2 compares one-port WebSocket to XHTTP stream-one over TLS with
  ALPN h2, Nginx grpc_pass and 256 KiB request preread. The location
  rejects other HTTP versions. Both arms disable Xray Mux, early data
  and Fast Open. Single modes restrict XHTTP to one active stream per
  connection, retaining idle reuse. Split modes use a second loopback
  port for single-stream probes and the regular shared pool for bulk.
  Both terminate at the same XHTTP inbound. Use separate files per policy.
* h2-window changes only the preread size (64 versus 256 KiB), in the
  same alternating order with four unpaced bursts per direction and
  no mixed probes. CPU and RSS omit the client in this mode.
* h2-fault establishes four verified streams, then cuts the first TLS
  carrier inside the fixture. Compare ordinary WebSocket, shared H2 and
  single-stream H2. Count survivors and ten verified new operations.
  Interrupted writes are never replayed. Carrier selection can vary.
* h2-split-fault uses two probe streams followed by four bulk streams.
  Cut the first probe connection, then in a fresh run the first bulk
  connection. Verify all streams in the other pool remain usable.

All modes are confined to temporary fixtures. Discard the fixture to roll
back. No listener, subscription or client profile is installed.

## HTTP/2 pool budget and persistent streams

The two split variants differ only on the interactive outbound. The first
uses XMUX maxConcurrency 1. The second uses maxConnections 4, which lets
active probes share a carrier. Both keep the same request and lifetime
ranges and leave the bulk outbound untouched. This is a pool setting,
not a process-wide limit on sockets. Use the same host and defaults for
each file. Check each completed SSH command before consuming the output.

```sh
set -e
for mode in h2-bound h2-bound-weak h2-bound-fault h2-base h2-split-soak h2-bound-soak
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
done
python3 tests/rewrite/check_mixed.py --bound h2-bound.jsonl
python3 tests/rewrite/check_mixed.py --bound h2-bound-weak.jsonl
python3 tests/rewrite/check_mixed.py --h2-long h2-base.jsonl h2-split-soak.jsonl
python3 tests/rewrite/check_mixed.py --h2-long h2-base.jsonl h2-bound-soak.jsonl
python3 tests/rewrite/check_mixed.py --bound-long h2-split-soak.jsonl h2-bound-soak.jsonl
```

The short comparisons alternate A/B, B/A, A/B. Each soak lasts 1800 s.
Keep two TCP sessions open for the full run, one through each application
path (the same local listener twice for WebSocket). Send distinct sequence
numbers during every download and once at the end. Never reconnect either
session. Read the probe reply first. Bulk heartbeat time therefore includes
any wait for the probe reply and is an upper bound. Use these streams for
continuity checks. Mixed percentiles use independent short connections.
Each completed soak must contain 361 samples for both streams, 2880 mixed
samples and 360 verified transfers per direction. Compare RSS and open file
descriptors at the same points in each run. A short spike in descriptor
counts during setup alone does not establish a leak.

The h2-bound-fault workload opens eight interactive streams before four
bulk streams and checks that the interactive streams use four carriers.
Separate trials cut the first carrier in either pool. All streams in the
other pool must survive. Count affected streams rather than assuming one
loss per disconnection. Ten new exchanges must succeed with unique data.

## Hybrid WebSocket and HTTP/2

The hybrid fixture serves an exact WebSocket location and a separate
XHTTP directory on one Nginx TLS listener. Both Xray inbounds require the
same fixture user and can reach only the same fixed SOCKS exit. The client
uses the optional [hybrid profile](../../rewrite/client/README.md#hybrid-client-experiment).
Only the dedicated interactive port uses idle WebSocket reuse. A row
with layer h2 and hybrid true uses HTTP/2 for bulk and WebSocket for
probes. Its top-level ws_mux field refers to the default outbound only.
All comparisons use ordinary single-port WebSocket controls.

```sh
set -e
for mode in hybrid hybrid-weak hybrid-fault h2-base hybrid-soak
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
done
python3 tests/rewrite/check_mixed.py --hybrid hybrid.jsonl
python3 tests/rewrite/check_mixed.py --hybrid hybrid-weak.jsonl
python3 tests/rewrite/check_mixed.py --hybrid-long h2-base.jsonl hybrid-soak.jsonl
```

The fault workload is identical to h2-bound-fault except that eight
active interactive streams must have eight independent carriers. The
bulk carriers can still interrupt several bulk streams at once.

### Large transfers

```sh
set -e
for mode in hybrid-large hybrid-large-four
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_mixed.py --hybrid-large "$mode.jsonl"
done
```

Both modes run three matched WebSocket versus hybrid pairs at zero
configured loss. Each trial sends four batches spaced 20 seconds apart,
each with 32 MiB down then 32 MiB up. The first mode uses one transfer
per direction and the second uses four concurrent transfers of 8 MiB each.
The same four probes start 350 ms after each transfer barrier, with their
own latency clock starting after that delay. Fail the trial if the main
thread has already observed batch completion at probe start. Byte checks
and setup remain in the bulk timer. Compare within each workload. These
short runs cannot establish sustained link capacity.

Use the same 32 MiB workload to isolate preread size, then compare a
larger candidate directly against ordinary WebSocket. These are isolated
capacity experiments. Multi-MiB preread can multiply memory requirements
across concurrent requests and is never installed by this runner.

```sh
set -e
for mode in hybrid-window hybrid-window-four hybrid-4m hybrid-4m-four
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    case "$mode" in
        hybrid-window*) python3 tests/rewrite/check_mixed.py --hybrid-window "$mode.jsonl" ;;
        hybrid-4m*) python3 tests/rewrite/check_mixed.py --hybrid-large "$mode.jsonl" ;;
    esac
done
```

Window pairs change only HTTP/2 preread from 256 to 2048 KiB. The 4m
pairs compare the one-port WebSocket client with the hybrid fixture at
4096 KiB preread. The suffix four uses four concurrent transfers.

## Existing transports after idle gaps

Use Xray on both sides. The fixture exposes WebSocket over TCP and
Hysteria2 over UDP at the same numeric access port. Both match the same
synthetic user and the same authenticated SOCKS exit. The client keeps
its default WebSocket outbound for bulk. Its interactive port uses either
idle WebSocket reuse (one active stream per carrier) or Hysteria2. QUIC
uses client BBR and the server's 60 Mbps force-brutal profile.

```sh
set -e
for mode in dual-idle dual-mixed dual-weak dual-timeout dual-client-only
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
done
python3 tests/rewrite/check_dual.py --idle dual-idle.jsonl
python3 tests/rewrite/check_dual.py dual-mixed.jsonl
python3 tests/rewrite/check_dual.py dual-weak.jsonl
python3 tests/rewrite/check_dual.py --timeout dual-timeout.jsonl
```

The idle case issues four simultaneous numbered echoes, waits 2, 18 or
35 seconds and repeats the four-way wave. Each gap has its own initial
wave. Report the maximum per wave. The two mixed modes use the standard
4+4 workload with 12 batches at five-second intervals. The weak mode adds
0.25% loss in each access direction. All paired modes alternate A/B, B/A,
A/B in fresh namespaces. UDP counts are namespace-wide OutDatagrams,
including both directions, acknowledgments and traffic after a wave.
Only Hysteria2 uses UDP in this fixture. No application keepalive is sent.

### Idle lifetime and peer loss

The timeout variants compare four interactive requests after each of
35 and 50 seconds of inactivity. The control leaves QUIC parameters at
their defaults. The timeout candidate requests 45 seconds on both sides.
The client-only single trial is a negative control. The keepalive variant
instead applies a 12-second QUIC keepalive to the interactive client
outbound only. No extra proxy stream or application heartbeat is opened.

```sh
set -e
for mode in dual-keepalive dual-keepalive-check dual-recover
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
done
python3 tests/rewrite/check_dual.py --timeout dual-timeout.jsonl
python3 tests/rewrite/check_dual.py --keepalive dual-keepalive.jsonl
```

The single keepalive check exercises the same candidate once more.
Compare the idle UDP counter at eight seconds with the final counter to
exclude much of the post-wave traffic. File descriptors at 34 and 49
seconds help distinguish retention from a new handshake.

The recovery trial deliberately ends only the disposable server child
inside the private network namespace 25 seconds into the gap. A fresh
child starts with the same temporary profile. At 35 seconds the client
starts sixteen unique operations spaced three seconds apart, each with
a two-second receive timeout. A null value denotes a failed operation.
A WebSocket control follows the first attempt. Check failures explicitly,
since the test records them without retrying and exits successfully if
the measurement completed. A live production process is never selected.

### Recovery controls and exit setup

```sh
set -e
for mode in dual-short dual-short-recover dual-fast dual-fast-recover
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
done
python3 tests/rewrite/check_dual.py --short dual-short.jsonl
python3 tests/rewrite/check_dual.py --fast dual-fast.jsonl
```

Short asks the client for a three-second keepalive and eight-second
maximum idle timeout. These are requested settings. Measure the actual
behavior, particularly after a peer change. The Fast Open comparison
keeps both QUIC timers at their defaults and uses a 35-second gap only.
The first wave primes the isolated fixture. Check exact kernel active and
passive success counts for four post-gap dials when enabled and zero
when disabled. Both arms have a capable listener. Fast recovery checks
17 dials after priming, including the independent WebSocket control.
The namespace is discarded at exit. No host TCP setting is changed.

Use the following gate for each recovery file. It requires all 16 fresh
operations to succeed on both sides and rejects missing samples. For the
Fast Open pair it also checks kernel counts on both arms. Both keepalive
experiments failed this gate in the December 13 runs.

```sh
python3 tests/rewrite/check_dual.py --recovery dual-fast-recover.jsonl
python3 tests/rewrite/check_dual.py --recovery dual-recover.jsonl
python3 tests/rewrite/check_dual.py --recovery dual-short-recover.jsonl
```

## Active peer replacement and passive recovery

Run each mode separately on the isolated test host. Each file contains
three pairs in control/candidate, candidate/control, control/candidate
order. Use stdout for measurements and stderr for diagnostics.

```sh
set -e
for mode in breaker-loss breaker-clean breaker-weak adaptive-loss adaptive-clean adaptive-weak adaptive-busy
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_breaker.py --gate "$mode.jsonl"
done
```

Both arms expose the same two loopback ports, user, server listeners,
authenticated fixed exit, 60 Mbps Hysteria2 profile and default QUIC
timers. The control always selects Hysteria2. The candidate invokes the
[passive policy](../../rewrite/client/README.md#passive-transport-selection-for-short-operations)
before each new operation, with WebSocket as the secondary. Adaptive
trials start both arms with 24 sequential verified primary operations.
The fixed policy starts without that history. Compare within pairs.

Verify one live primary stream. In loss and busy trials, replace only
the disposable server child immediately after its reply, retaining the
client. In clean and weak trials keep the peer alive and verify the same
stream after the measurement. Weak trials apply 0.25% random packet
loss per access direction. The other modes have no configured packet
loss. The target allows 55 seconds of silence on the healthy control
stream, avoiding the usual ten-second fixture read timeout.

After the new peer's 160 ms startup allowance or a matched wait,
schedule independent numbered echoes for 40 seconds at four per second,
or ten per second in busy mode. Each operation has a two-second socket
read timeout. The local loopback connect has its own timeout. Record the
outcome, chosen path, dispatch lag and elapsed time even for a failure.
The benchmark neither retries writes nor migrates an existing stream.
The active stream to a replaced peer is necessarily lost and excluded
from new-operation statistics. No request is sent to a real provider.

First reply time is the minimum of scheduled offset plus measured lag
and successful operation duration. Successful latency percentiles exclude
failed attempts, so always report failure counts too. The gate requires
fewer failed operations and earlier first success in each replacement
pair. Healthy runs must have no errors or secondary selections. All
candidates must finish the last second successfully on the primary.
A run can yield valid data while failing the gate. Omit --gate to inspect
such a run. The gate does not imply a fixed improvement factor.

To isolate secondary connection reuse, keep adaptive selection and peer
replacement in both arms. Compare ordinary WebSocket with the existing
single-stream mux profile, permitting reuse after an exchange completes.

```sh
set -e
for mode in secondary-reuse secondary-busy
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_breaker.py --secondary --gate "$mode.jsonl"
done
```

The secondary gate requires equal fallback counts, all fallback exchanges
successful, lower fallback P95, no increase in total failures and verified
return to the primary in both arms. It does not require the first fallback
exchange to improve. That exchange still pays for a cold connection.

## Repeated recovery soak

Keep the same Xray client, Nginx, selector and application pool for
45 consecutive 40-second windows per arm. Each block of three starts
with replacement of the synthetic server, followed by two healthy
windows. Each healthy window checks the same sentinel stream before
and after its 160 new requests. Only the first window has 24 warmups.
Do not concatenate single trials to simulate a soak.

```sh
set -e
python3 tests/rewrite/run_edge_remote.py lab-host recovery-plain > plain.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host recovery-reuse > reuse.jsonl
python3 tests/rewrite/check_recovery.py --gate plain.jsonl reuse.jsonl
```

Both arms select the secondary adaptively. The candidate adds idle
WebSocket reuse. Require at most one failed new operation and first
verified success within one second per fault. Require every window
to finish on the primary, zero failed fallback exchanges, zero healthy
failures or diversions and equal fallback counts per fault. Require at
least 30% lower fallback P95 in every block and overall, with at most
5% higher healthy P95. Report resource costs separately.

Nine snapshots per window cover the start through second 40 in
five-second steps. CPU sums deltas for the two persistent processes
and counts each disposable server from launch through its last sample.
Small gaps before server replacement and after final sampling are not
counted. Python fixture costs are excluded. Sampled simultaneous RSS
sums can double count shared pages and miss transient peaks. Resting
client descriptor counts are taken after the second healthy window.

## Slow application or lost transport

```sh
set -e
for mode in delayed-origin delayed-fault
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_breaker.py --delayed --gate "$mode.jsonl"
done
```

Both arms use adaptive selection with idle WebSocket reuse. Compare
strict cooldown with a one-second allowance for a lone verified late
reply. In delayed-origin, hold only the first numbered echo for 600 ms
at the synthetic destination. All other operations stay on schedule.
After 40 s, check the original stream for continuity and record failures
separately. Require zero new request errors in both arms, a surviving
candidate sentinel and earlier return to primary within one second.
Return time is the scheduled offset immediately after the last fallback
operation. In delayed-fault replace the peer instead of holding an echo.
Require at most one candidate failure, no additional failed operations
and first success within 50 ms of the control or earlier. Require both
arms to recover by the final second in every comparison.

## Repeated mixed recovery

A 32 s cooldown at exactly four requests per second can expire just
before or after a scheduled request. For a separate comparison, set
31.875 s in both arms so the boundary falls midway between requests.
This timing is specific to the experiment. Keep the library default.
Both arms enable a one-second late reply window and alternate peer
replacement, one slow origin reply and a healthy window, 15 times.
Only the candidate enables idle WebSocket reuse.

```sh
set -e
python3 tests/rewrite/run_edge_remote.py lab-host mixed-recovery-plain > mixed-plain.jsonl
python3 tests/rewrite/run_edge_remote.py lab-host mixed-recovery-reuse > mixed-reuse.jsonl
python3 tests/rewrite/check_recovery.py --mixed --gate mixed-plain.jsonl mixed-reuse.jsonl
```

Apply the repeated recovery requirements to faults and healthy controls.
For each delayed window require no failed new requests, a surviving
original stream, a diversion and a return within one second. Require no
more than 10% increase in summed CPU time or peak sampled RSS and no
more than two additional resting client FDs between first and last
blocks in the candidate. These guardrails describe this workload only.
An intentionally destroyed server has no surviving sentinel requirement.
Do not pool the fixed-cooldown and mixed experiments.

## First requests after an active peer replacement

```sh
set -e
for mode in backup-cold backup-busy backup-weak
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_backup.py --gate "$mode.jsonl"
done
```

Run three AB, BA, AB pairs per mode with a new namespace and processes
for every arm. Use adaptive Hysteria2 selection, one live stream per
WebSocket carrier and a 31.875 s cooldown in both arms. Only B sends
early data in the WebSocket upgrade over verified fixture TLS. Use
synthetic data and a trusted terminator with request logging disabled.
The 40 s schedule offers 4/s, 10/s in busy mode, or 4/s with 0.25%
random loss in each access direction in weak mode.

Count established server-side TCP connections to the isolated loopback
WebSocket frontend at 2, 5, 20 and 30 s. These snapshots do not count
every connection ever opened. Report the first three fallback durations
in dispatch order, percentiles over all successful fallback exchanges,
and the same percentiles excluding the first three. Measure first reply
from the start of the schedule, including the wait for a new request.
The gate requires equal first fallback sequence and fallback count,
no failed fallback, no additional failures, successful final primary
second, at least 20 ms improvement on both the first fallback operation
and first successful reply, and at most 5% higher warm P95 in each pair.
Do not infer an improvement in P99 from the cold gate.

For an independent control with no peer loss, send 390 sequential
verified exchanges on the early-data interactive port at 3/s and 4/s.
After each echo assign local ordinal IDs to established TCP sockets
observed at the loopback TLS listener. Only the ordinals leave the
namespace. This measures socket turnover separately from reply latency.

```sh
set -e
for mode in rollover-3 rollover-4
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_backup.py --rollover "$mode.jsonl"
done
```

## Controlled warmup spike

```sh
set -e
for mode in jitter-loss jitter-weak jitter-healthy
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_backup.py --jitter --gate "$mode.jsonl"
done
python3 tests/rewrite/run_edge_remote.py lab-host jitter-backup > jitter-backup.jsonl
python3 tests/rewrite/check_backup.py --gate jitter-backup.jsonl
```

Add 50 ms at the synthetic target only on the twelfth of 24 primary
warmups. Keep early data enabled and compare the existing adaptive
threshold with the optional limit in three interleaved pairs.
Use 4/s, no injected loss for jitter-loss and 0.25% random packet loss
per access direction for the others. Jitter-healthy retains the peer
and checks the original connection after 40 seconds. Require zero
healthy errors or diversions, at most 5% higher healthy P95 and no
lost healthy stream. On actual peer loss require fewer failures,
at most one failed request and at least 150 ms earlier first reply
per pair. The final jitter-backup test holds the limited threshold
constant in both arms and varies early data using the cold gate.
Do not merge these trials with naturally occurring packet loss results.

### Two warmup spikes

```sh
set -e
for mode in double-loss double-weak double-healthy
do
    python3 tests/rewrite/run_edge_remote.py lab-host "$mode" > "$mode.jsonl"
    python3 tests/rewrite/check_backup.py --jitter --gate "$mode.jsonl"
done
python3 tests/rewrite/run_edge_remote.py lab-host double-backup > double-backup.jsonl
python3 tests/rewrite/check_backup.py --gate double-backup.jsonl
```

Hold warmups 12 and 19 for an extra 50 ms each. Compare the previous
1.1 times P90 cap (fixture control only) to 1.1 times P75. Apply the
same gates as for a single spike. In double-backup keep P75 in both
arms and vary only early data. The jitter modes at commit 9287169 used
P90 for the limited arm. Their original records predate the spikes
and bound_percentile fields. Current single-spike modes compare
uncapped against P75. Use the original commit for historical replication.

## Native Xray session budget

Build the [temporary Linux client](../../rewrite/client/README.md#native-xray-session-lifetime-experiment)
for the designated test host. The examples use the same test executable
for every client, a stock Xray server, synthetic credentials, a trusted
loopback TLS endpoint with early data, one active session per WebSocket
carrier, 40 ms simulated access RTT and 20 ms fixed SOCKS RTT. The
runner transfers only the specified client and the usual fixture sources.
It verifies the client digest before use and runs the binary as nobody
inside a temporary private network unit. No binary is installed.

```sh
set -e
for mode in pairs mixed weak cut aged soak-128 soak-1024
do
    python3 tests/rewrite/run_edge_remote.py lab-host "native-$mode" --trial-client ./mux-trial > "$mode.jsonl"
done
for mode in pairs mixed weak cut aged
do
    python3 tests/rewrite/check_native.py "$mode" "$mode.jsonl" --gate
done
python3 tests/rewrite/check_native.py soak soak-128.jsonl soak-1024.jsonl --gate
```

Pairs, mixed and weak use six fresh units in AB, BA, AB order. The
soak uses one long-lived client in each arm. Only the client session
budget changes from 128 to 1024. Send 390 verified eight-byte echoes
at 4/s in the short test and 7,200 in 30 minutes in the soak. The
single-stream test records established TLS socket identities as local
ordinals after each exchange. Require new carriers at exactly the
expected boundaries, at least 50% fewer replies over 200 ms, and
no more than 5% higher P95. The soak additionally limits the increase
in aggregate CPU and sampled peak RSS to 10% and the increase in peak
sampled client descriptors to two. Record process counters every 20
requests and once at completion. RSS sums include possible shared
pages, and the driver and synthetic target are excluded.

Mixed runs use independent probe dispatch and retain a persistent echo
on the unchanged original port. Check 98 heartbeats, 390 probes and
20 alternating 1 MiB transfers on the original port, beginning with
download. Transfer rates include connection setup and exclude scheduled
gaps. The weak variant adds random 0.25% access loss per direction.
Require at most 5% higher probe P95 in each pair and median paired
throughput ratios at least 0.95 per direction. Do not equate latency
outliers with connection turnover under loss.

The cut test interrupts one of four independent live connections and
checks the other three plus ten fresh requests. Aged repeats that test
after 180 successful exchanges. A separate aged run checks actual
socket release after 35 seconds without requests, followed by ten
verified new echoes. The idle run omits the fault relay, which has
its own eight-second timeout. All timing tests use monotonic clocks.
Missing payloads, timeouts or mismatches abort the affected trial.

### Directional TCP loss

Use Linux with TCP_RTO_MIN_US, iproute2 netem seed support, USER_HZ 100
and Xray with integer customSockopt. The downlink trial requires Nginx
inherited listening socket support. Run on an isolated test host.

```sh
for direction in up down; do
    sh tests/rewrite/benchmark_edge.sh "rto-$direction" > "$direction.jsonl" || exit 1
    python3 tests/rewrite/check_rto.py "$direction" "$direction.jsonl" || exit 1
done
```

Each direction uses three seeded pairs, alternating stock and 60 ms
minimum RTO. Only packets to or from the front listener in the chosen
direction see 3% random loss. Each trial verifies 108 sequential echoes
on a single carrier. The checker excludes eight warmups, verifies both
socket timers, and reports dispatch and scheduled timing separately.
Kernel event deltas cover the entire private namespace from the previous
response to this response, including the idle gap. They cannot identify
which exact packet triggered a loss probe. The seed fixes the random
sequence, not application packetization or the number of drops.

### Bidirectional mixed-load TCP timers

Use the directional prerequisites above plus the pfifo qdisc. The
`mixed` trial changes only the interactive Xray client dialer. The
`paired` trial additionally changes the private Nginx listener, including
bulk and heartbeat connections. Each has its own unchanged control.
Both access directions get separate 20 ms ±10 ms netem queues with 1%
loss and FIFO children. The exit stays at a constant 10 ms each way.

```sh
for mode in mixed paired; do
    sh tests/rewrite/benchmark_edge.sh "rto-$mode" > "$mode.jsonl" || exit 1
    python3 tests/rewrite/check_rto_load.py "$mode" "$mode.jsonl" || exit 1
done
```

Each arm runs 30 seconds at four independently scheduled echo requests
per second including cold start. The original client port carries a
persistent 1 Hz heartbeat and alternating 1 MiB downloads and uploads
every five seconds. Bulk rates divide verified payload bits by summed
individual transfer time including setup, excluding idle time. The
checker verifies counts, timers and ordering. A valid file can still
show a performance regression. Compare individual pairs before pooling.

### One single-use exit connection

Run from the checkout on the isolated Linux fixture with stock Xray.
The optional loopback bridge is hardwired to the authenticated synthetic
SOCKS server on 127.0.0.1 port 19444. No remote exit is configurable.

```sh
for mode in clean long cut; do
    sh tests/rewrite/benchmark_edge.sh "reserve-$mode" > "$mode.jsonl" || exit 1
    python3 tests/rewrite/check_reserve.py "$mode" "$mode.jsonl" || exit 1
done
```

Clean and long have 20 and 40 ms simulated exit RTT respectively with
40 ms access RTT, no injected loss. Both run stock and reserve in AB,
BA, AB order. Cut closes every tenth prepared socket before checkout,
at 20 ms exit RTT. Every trial schedules 120 full echo requests over
30 seconds, six alternating 1 MiB transfers and 30 heartbeats. One
initial exchange opens the heartbeat before the scheduled phase.
Use the stock arm to remove the bridge completely. No system tuning
or deployment is required.

### Native exit reserve

This Go overlay is confined to the synthetic TCP target 192.0.2.1:443
and a SOCKS server at 127.0.0.1:19444 with a configured user. The
stock client remains in place. Use a clean Xray checkout at
`1b1647cd9ddf0abc34b981d4611fc03bcac1ca74`, Go 1.27.5, and the
[isolated fixture prerequisites](#isolated-forwarding-profiles).
The builder checks both original SOCKS file hashes and never overwrites
the output. Use a fresh scratch directory outside the checkout.

```sh
cd tests/rewrite
python3 build_reserve.py "$XRAY_SOURCE" --race
python3 build_reserve.py "$XRAY_SOURCE" --race --window --ttl 3
export GOOS=linux GOARCH=amd64 CGO_ENABLED=0
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/one"
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/one3" --ttl 3
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/four" --window
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/four3" --window --ttl 3
digest=$(shasum -a 256 "$OUT/one" | cut -d ' ' -f1)
for mode in cut pairs paths weak soak-stock soak-warm; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-$mode" --trial-server "$OUT/one" > "$OUT/$mode.jsonl" || exit 1
done
for mode in cut pairs paths weak; do
    python3 check_dial.py "$mode" "$digest" "$OUT/$mode.jsonl" || exit 1
done
python3 check_dial.py soak "$digest" "$OUT/soak-stock.jsonl" "$OUT/soak-warm.jsonl"
for name in one one3 four four3; do
    case "$name" in four*) slots=4 ;; *) slots=1 ;; esac
    python3 run_edge_remote.py "$LAB_HOST" dial-burst --trial-server "$OUT/$name" > "$OUT/$name.jsonl" || exit 1
    digest=$(shasum -a 256 "$OUT/$name" | cut -d ' ' -f1)
    python3 check_dial.py burst "$digest" "$OUT/$name.jsonl" --slots "$slots" || exit 1
done
```

Run the race checks on a supported host with cgo enabled before setting
the cross-build environment. Pair modes alternate stock and warm as AB,
BA, AB within each profile. Stock uses the same trial binary with the
reserve disabled. The first-byte clock starts before opening the local
application socket and stops after the first echo byte. The remaining
seven bytes are still checked. Report scheduled delay separately.
The heartbeat initializes its connection before the scheduled phase.

`dial-pairs` runs split WebSocket at 40 then 20 ms simulated exit RTT.
`dial-paths` uses the original single port without Mux or early data
for Hysteria2, direct Reality and WebSocket in that order. Reality has
no exit delay. Hysteria2 uses 60 Mbps force-brutal and no Nginx process.
`dial-soak-*` uses split WebSocket at 40 ms exit RTT for 30 minutes.
`dial-weak` uses that split profile for three short pairs, with 0.25%
random loss in each access direction and no additional exit loss.
`dial-cut` closes each tenth spare after method selection. `dial-burst`
runs ten cycles spaced 2.5 s apart with four simultaneous requests
followed by one at 0.5 s and one at 1 s. It has no background traffic.
The four-slot build is for the burst trial only. The checker reports
both the first burst and subsequent behavior through separate aggregates.

The SSH runner sends the verified server executable to a temporary
directory and launches it only inside the unprivileged private fixture.
No installed executable or service is replaced. Return to the standard
runner modes without a trial binary to remove the experiment.

### Hysteria2 metering and demand

Use the same clean source and machine prerequisites as the native exit
reserve. Run the commands from `tests/rewrite`. Set `OUT` to a fresh
scratch directory and `LAB_HOST` to an authorized isolated Linux host.

```sh
python3 build_reserve.py "$XRAY_SOURCE" --race --meter
python3 build_reserve.py "$XRAY_SOURCE" --race --meter --demand
python3 build_reserve.py "$XRAY_SOURCE" --race --meter --predict
export GOOS=linux GOARCH=amd64 CGO_ENABLED=0
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --meter
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/demand" --meter --demand
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/predict" --meter --predict
for mode in meter demand predict soak-stock soak-append soak-mapped; do
    case "$mode" in demand|predict) binary="$OUT/$mode" ;; *) binary="$OUT/trial" ;; esac
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$binary" > "$OUT/$mode.jsonl" || exit 1
    case "$mode" in soak-*) continue ;; esac
    digest=$(shasum -a 256 "$binary" | cut -d ' ' -f1)
    python3 check_dial.py "hy2-$mode" "$digest" "$OUT/$mode.jsonl" || exit 1
done
digest=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
python3 check_dial.py hy2-soak "$digest" "$OUT/soak-stock.jsonl" "$OUT/soak-append.jsonl" "$OUT/soak-mapped.jsonl"
```

All cases use Hysteria2 at 60 Mbps force-brutal, 40 ms access RTT,
40 ms fixed SOCKS RTT and no imposed loss. Three short comparisons rotate
the order of preparation disabled, append-per-event and mapped counting.
Each long arm uses the same 30-minute workload as the split WebSocket
run, on the ordinary Hysteria2 port without Mux. Read process write
syscall deltas from /proc/PID/io. These include network writes. The
mapped variant creates a single 48-byte shared snapshot in the private
working directory. The driver reads it after traffic settles.

Demand trials only use short echoes, no bulk transfers or heartbeat
that could prime the exit. Each fresh process set retains its demand
history across four phases. The deterministic trial compares eager,
two-gap cooldown and strict recent-demand admission. The seeded trials
compare eager, cooldown and gap prediction with exact scheduled offsets
in the raw records. The policies select whether to prepare another
socket. They never block foreground dials or reuse authenticated sockets.
The one-second expiry and one-spare limit are unchanged. All trials
use the same loopback-only builder guard. Omit trial flags and select
an ordinary runner mode to remove the experiment.

To check whether simultaneous starts consume the only spare, run three
matched pairs with the same one-second expiry. Use the original append
instrumentation in both binaries. The four-slot build fills on demand.
This test uses the ordinary Hysteria2 mixed workload for 30 seconds.

```sh
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/one"
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/four" --window
for entry in 1-one 2-four 3-four 4-one 5-one 6-four; do
    python3 run_edge_remote.py "$LAB_HOST" dial-hy2-overlap --trial-server "$OUT/${entry#*-}" > "$OUT/overlap-$entry.jsonl" || exit 1
done
one=$(shasum -a 256 "$OUT/one" | cut -d ' ' -f1)
four=$(shasum -a 256 "$OUT/four" | cut -d ' ' -f1)
python3 check_dial.py hy2-overlap "$one,$four" "$OUT"/overlap-*.jsonl
```

### Overlap and arrival groups

Use the same one and four binaries and their hashes above. Run from
tests/rewrite with absolute paths and a dedicated isolated Linux lab.
Use a fresh output directory. For each long run allow 30 minutes plus
startup. The old binaries use append counters.

```sh
for bin in one four; do
    python3 run_edge_remote.py "$LAB_HOST" dial-hy2-soak-append --trial-server "$OUT/$bin" > "$OUT/long-$bin.jsonl" || exit 1
done
python3 check_dial.py hy2-overlap-soak "$one,$four" "$OUT/long-one.jsonl" "$OUT/long-four.jsonl"
```

The next modes all run the same binary using mapped counters. Run
the race detector with native Go and cgo before cross compilation.
Use Xray 1b1647c and Go 1.27.5.

```sh
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 python3 build_reserve.py "$XRAY_SOURCE" --race --meter --cohort
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 build_reserve.py "$XRAY_SOURCE" "$OUT/group" --meter --cohort
sha=$(shasum -a 256 "$OUT/group" | cut -d ' ' -f1)
for mode in group group-pairs group-weak group-cut group-single-soak group-soak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/group" > "$OUT/$mode.jsonl" || exit 1
    python3 check_dial.py "hy2-$mode" "$sha" "$OUT/$mode.jsonl" || exit 1
done
```

The group mode uses three schedules, rotating single, eager (up to
four) and adaptive. Each schedule includes widely spaced quadruplets,
regular pairs plus two staggered arrivals, variable bursts and a return
to regular traffic. Each phase ends with time to drain one-second
spares. Demand history persists between phases. The other modes use
the mixed heartbeat, bulk and short workload above. The short runs
alternate single and adaptive in AB BA AB order. Weak adds unseeded
0.25% netem loss on the access leg in both directions. Cut shuts down
every tenth prepared socket per slot before handoff. The number of
cuts is the sum of per-slot floors, so up to nine preparations per
slot may remain after subtracting ten per cut. The two soak modes run
single and adaptive respectively. Always compare like workloads and counters. Drop
the trial server and use a standard mode to remove the experiment.

### Hysteria2 first wave

Use the stock executable on an isolated Linux host. Run from tests/rewrite.
Each arm starts fresh processes, with no preflight traffic through the
proxy. One burst of four simultaneous echoes starts each second for five
seconds. The first burst includes transport setup. The next four open
new application connections while the underlying transport can persist.
The fixed synthetic TCP exit checks credentials, destination and payload.
No alternate provider or production credentials are needed.

```sh
for arm in wave access exit both; do
    python3 run_edge_remote.py "$LAB_HOST" "hy2-first-$arm" > "$OUT/$arm.jsonl" || exit 1
done
python3 check_first_wave.py "$OUT" > "$OUT/summary.json"
```

Within each profile the protocol order is SOCKS, HTTP, HTTP, SOCKS,
SOCKS, HTTP. Access and exit RTTs in ms are 40/40, 20/40, 40/20 and 20/20
respectively. Predict the last median as the sum of the middle two
medians minus the first. The residual measures error on that held-out
profile. Slopes are local estimates over this range only. For each sequence ID the seven monotonic timestamps
relative to the first scheduled burst are due, application start,
local TCP open, exit handler entry, CONNECT reply sent, full payload
received at the fixture and first echoed byte read by the application.
All times share a process clock. The benchmark verifies the rest of
the echo before accepting the timing. Use the standard modes to
omit the instrumentation.

### Overlap ingress setup with a known readiness interval

Run from tests/rewrite in the same isolated environment as the first
wave sweep. Use an empty output directory and stock Xray.

```sh
for arm in socks http fault; do
    python3 run_edge_remote.py "$LAB_HOST" "hy2-lead-$arm" > "$OUT/$arm.jsonl" || exit 1
    python3 check_lead.py "$arm" "$OUT/$arm.jsonl" > "$OUT/$arm.json" || exit 1
done
```

All arms have a fixed 120 ms interval between the synthetic demand
signal and the first four application requests. The original five
bursts remain unchanged. Both client inbounds share the same Hysteria2
outbound. The additional stream uses an exact loopback test listener
on port 19446, restricted by fixture user, inbound, protocol, IP and
port. The ordinary echo must use the fixed exit. Verify exactly four
exit TCP accepts per burst after the first local application socket
opens. The two legs have 40 ms RTT each. One preparation per fresh
process starts 120, 40 or zero ms before application readiness, or
is omitted entirely. Timing starts at the original signal.

The fault arm delays the local listener by 600 ms and closes without
replying. Record its close time and the client's observed EOF, reset or
timeout within a further 250 ms. Compare the latest first byte in the
initial group to the listener close time. The data requests do not
join the probe future. Normal modes omit both the route and probe.

### Joint ingress and exit preparation

Use the same restricted Linux host, stock client and pinned Xray
source as in [the arrival tests](#overlap-and-arrival-groups).
Run from tests/rewrite. Use a fresh absolute output directory.
The original three comparisons used the overlay at 2c81dad. To
rebuild it, extract only the builder and includes from that commit
in the repository root and run the extracted builder for OLD.
Use the current runner and verifier throughout.

```sh
mkdir -p "$OUT/previous"
git -C ../.. archive 2c81dad tests/rewrite | tar -xf - -C "$OUT/previous"
OLD="$OUT/previous/tests/rewrite/build_reserve.py"
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 python3 build_reserve.py "$XRAY_SOURCE" --race --meter --cohort
export GOOS=linux GOARCH=amd64 CGO_ENABLED=0
python3 "$OLD" "$XRAY_SOURCE" "$OUT/old" --meter --cohort
python3 build_reserve.py "$XRAY_SOURCE" "$OUT/new" --meter --cohort
for mode in pairs quads boundary feedback cut long-adaptive long-observed; do
    case "$mode" in
        pairs|quads|boundary) bin="$OUT/old" ;;
        *) bin="$OUT/new" ;;
    esac
    sha=$(shasum -a 256 "$bin" | cut -d ' ' -f1)
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-joint-$mode" --trial-server "$bin" > "$OUT/$mode.jsonl" || exit 1
    case "$mode" in
        long-*) continue ;;
    esac
    python3 check_joint.py "$mode" "$sha" "$OUT/$mode.jsonl" || exit 1
done
python3 check_joint.py long "$sha" "$OUT/long-adaptive.jsonl" "$OUT/long-observed.jsonl"
```

The signal precedes actual application readiness by 120 ms in all
arms. The two-by-two comparison enables neither optimization, one
or the other, or both. Pairs arrive every 500 ms and quads each
second. Boundary compares adaptive and eager with ingress preparation.
Feedback rotates adaptive, eager and observed within each of three
schedules. Sparse quadruplets are 1.6 seconds apart. In the output,
"both" means ingress plus the original adaptive policy. Cut shuts down
every tenth prepared socket per slot, alternating with a clean control.
Long trials issue four requests per second for 30 minutes. The first
request socket stays open to carry one additional heartbeat after
every group. No heartbeat opens an extra exit socket.

All joint runs wait 1.3 seconds after traffic to count expired
preparations. Exit handler entry may precede local socket open for
a hit. The verifier checks that these early handlers match recorded
hits, all preparations are accounted for, and total accepts match
verified requests plus discarded preparations. Use ordinary modes
without a trial binary to remove both experiments.

### Separating idle expiry from failed spares

Run from tests/rewrite with the same private Linux lab, stock Xray
client and 1b1647c fixture source as the joint trials. Use a new
absolute output directory. The Go race detector runs natively.
The trial server uses a Linux amd64 overlay only.

```sh
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 python3 build_reserve.py "$XRAY_SOURCE" --race --meter --cohort
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 build_reserve.py "$XRAY_SOURCE" "$OUT/server" --meter --cohort
sha=$(shasum -a 256 "$OUT/server" | cut -d ' ' -f1)
for mode in repair spacing peer; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-joint-$mode" --trial-server "$OUT/server" > "$OUT/$mode.jsonl" || exit 1
    python3 check_joint.py "$mode" "$sha" "$OUT/$mode.jsonl" || exit 1
done
```

Each schedule compares observed and recovery using AB BA AB order.
All groups contain four requests. Repair closes each slot on its
tenth preparation. The first schedule uses 1 s intervals. The second
delays groups 11 and 12 by 20 ms. Spacing uses 1.6 s, 1 s and a
transition from two 1.6 s gaps to two 1.02 s gaps. Peer uses 1.02 s
intervals. The synthetic exit closes idle connections accepted from
second 2 up to second 8 if they have not started authentication within
250 ms of method selection. This only tests idle socket loss. Verify
the first group, affected groups and subsequent groups separately.
Omit the test server and choose ordinary modes to roll back.

### Equal-volume Hysteria2 transfers

Use the isolated host setup and absolute directories described above.
The first three modes run the stock client and server. The last two
use the same trial binary for both admission policies. Build it with
the command in [the recovery trials](#separating-idle-expiry-from-failed-spares).
Run from tests/rewrite.

```sh
sha=$(shasum -a 256 "$OUT/server" | cut -d ' ' -f1)
for mode in hy2-flow hy2-flow-weak hy2-flow-short dial-hy2-flow-chain dial-hy2-flow-loss; do
    case "$mode" in
        *weak|*loss) loss=0.25% ;;
        *) loss=0% ;;
    esac
    case "$mode" in
        hy2-flow-short) python3 run_edge_remote.py "$LAB_HOST" "$mode" > "$OUT/$mode.jsonl" || exit 1
                        python3 check_flow.py "$loss" "$OUT/$mode.jsonl" --exit-rtt 20 || exit 1 ;;
        dial-*) python3 run_edge_remote.py "$LAB_HOST" "$mode" --trial-server "$OUT/server" > "$OUT/$mode.jsonl" || exit 1
                python3 check_flow.py "$loss" "$OUT/$mode.jsonl" --digest "$sha" || exit 1 ;;
        *) python3 run_edge_remote.py "$LAB_HOST" "$mode" > "$OUT/$mode.jsonl" || exit 1
           python3 check_flow.py "$loss" "$OUT/$mode.jsonl" || exit 1 ;;
    esac
done
```

The short mode halves exit RTT to 20 ms while keeping access RTT at 40 ms.
Each mode starts six fresh process pairs in AB BA AB order. One
persistent echo opens before measurement and carries 160 verified
heartbeats at 250 ms intervals over 40 seconds. Each arm downloads
4 MiB at time zero and uploads 4 MiB after 20 seconds. Stock A uses
one stream, B uses four independent 1 MiB streams sharing one client
outbound. There is no application-level striping or change to the
user's protocol. The dependent workload instead uses one stream
for the payload, following two sequential short exchanges on fresh
connections. A disables preparation. B uses recovery admission with
mapped counters. Compare only within a mode.

All stream timestamps in each direction are ns relative to scheduled
start on one monotonic clock. The core series is application start,
first payload byte at the receiver, 25%, 50%, 75%, all payload bytes
received and application completion. Upload completion requires an
ACK from the fixture after checking every byte. The dependent modes
prepend the first exchange start and both prerequisite completions.
Total Mbps uses 4 MiB divided by scheduled start to last completion.
Receive Mbps uses the interval from the earliest payload byte to the
latest receiver finish. This includes ramp-up and cannot estimate
steady-state link capacity. Idle gaps between transfers are excluded.
Active echoes are those started before the operation finishes,
including its setup. Only the uploaded or downloaded payload counts
toward useful bits. The ordinary modes omit this instrumentation.

## Longer Hysteria2 transfers and access queues

Use the same isolated hosts and stock Xray as the short transfers.
From tests/rewrite, with LAB_HOST and OUT set, run each series separately
to minimize host interference.

```sh
for mode in long cc cap cap-weak paced paced-weak; do
    case "$mode" in *-weak) loss=0.25% ;; *) loss=0% ;; esac
    path="$OUT/hy2-flow-$mode"
    python3 run_edge_remote.py "$LAB_HOST" "hy2-flow-$mode" > "$path.jsonl" || exit 1
    python3 check_flow.py "$loss" "$path.jsonl" --mode "${mode%-weak}" > "$path.json" || exit 1
done
```

Each AB BA AB comparison uses a fresh process pair per run. A is
always one stream, server force-brutal at 60 Mbps. Access and exit
each have 40 ms RTT. The client uses BBR in every run.

| Mode | B | Access shaping in both arms |
|---|---|---|
| long | Four independent streams, same server | Delay only |
| cc | Single stream, server BBR | Delay only |
| cap | Single stream, server BBR | Separate 100 Mbps queues |
| paced | Single stream, server force-brutal at 85 Mbps | Separate 100 Mbps queues |

The optional -weak suffix requests unseeded 0.25% loss in both
directions. Capped modes use netem limit 320 per direction. They
record qdisc counters for the whole trial, including warm-up,
echoes and ACKs. Handle 20: is client to server and 40: is server
to client. Drops can reflect either configured loss or queue limits.
Uncapped modes share a delay qdisc and do not collect these counters.
Changing congestion mode also removes the fixed server send rate.
Use a capped comparison to evaluate the tradeoff at a fixed access
speed. Neither experiment keeps the application sending budget fixed.

The 40-second schedule matches the short transfers. Each direction
now sends 64 MiB in 256 KiB chunks with stream and sequence numbers.
The receiver verifies each chunk and records its completion on the
same monotonic clock. The raw streams contain start, first byte,
one timestamp per verified chunk and application completion. Aggregate
quartiles use the 64th, 128th, 192nd and 256th completions across
streams. Middle Mbps uses the 32 MiB between completions 64 and 192.
This estimates delivery to the application over part of a transfer.
It can include buffered data and host scheduling effects. It does
not measure a long-run wire rate. Active echo summaries pool all
echoes started during the corresponding operation across the three
runs in each arm. Short operations have fewer such samples.

## Dynamic downstream capacity with a fixed server setting

Use a clean, unpacked Xray tree outside GOMODCACHE at
1b1647cd9ddf0abc34b981d4611fc03bcac1ca74 and Go 1.27.5.
The overlay checks the original brutal.go digest, adds one controller
per sender only in the adaptive arm and leaves the checkout untouched.
Run from tests/rewrite with a fresh OUT and an authorized isolated
Linux LAB_HOST as above. The output binary is for this test only.

```sh
set -e
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 python3 build_pacing.py "$XRAY_SOURCE"
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 build_pacing.py "$XRAY_SOURCE" "$OUT/pacing"
sha=$(shasum -a 256 "$OUT/pacing" | cut -d ' ' -f1)
for profile in steady step step-weak fixed fixed-weak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$profile" --trial-server "$OUT/pacing" > "$OUT/$profile.jsonl"
    python3 check_pacing.py "$profile" "$OUT/$profile.jsonl" "$sha" > "$OUT/$profile.json"
done
```

All arms use a stock BBR client, the same verified trial server and
one 64 MiB stream each way. Server force-brutal stays configured at
60 Mbps. A runs the original logic. B bases pacing and the flight
limit on delivery and RTT, with a ceiling at the configured rate.
The stock loss compensation can boost A above the configured value.
The fixed profiles explicitly disable that option for both arms.
The adaptive branch always uses its own bounded rate. The weak
profiles request independent unseeded 0.25% access loss.

The fixture runs as nobody. In the transient network namespace,
flow_step.py waits for its monotonic clock origin then changes only
the return queue from 100 to 35 Mbps at 2 s and back at 6 s. Steady
leaves it at 100. The checker requires each change command to finish
within 100 ms of schedule. Existing packets and delayed ACKs can
cross the transition. Upload at 20 s serves as a reverse-path check.
The script records both command boundaries and full-trial queue
counters. Use a standard runner mode to omit this experiment.

Window rates count completed 256 KiB chunks and can reflect buffered
delivery. The 1 s rebound window has about 2.1 Mbps granularity.
Scheduled heartbeat times include waiting for earlier replies and
are grouped by intended tick. The separate echo measurement uses
actual dispatch and groups by actual send time. A delayed response
can leave many intended ticks in a window with few actual sends.
Neither latency is a request first-byte distribution.

## Fresh connections during repeated Hysteria2 capacity changes

Rebuild the pacing overlay at this revision with the commands above.
Use the same stock client, LAB_HOST and a fresh OUT. Run in tests/rewrite.
Each short comparison is AB BA AB with one common server digest.

```sh
set -e
sha=$(shasum -a 256 "$OUT/pacing" | cut -d ' ' -f1)
for mode in adaptive flight rapid rapid-weak rapid-fixed rapid-steady soak-stock soak-rapid; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-wave-$mode" --trial-server "$OUT/pacing" > "$OUT/$mode.jsonl"
    python3 check_wave.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

The downlink starts at 100 Mbps and changes to 35, 100, 25 and
100 Mbps at seconds 2, 4, 6 and 8. Steady omits these changes.
The weak mode adds unseeded 0.25% access loss per direction. Fixed
and both soak modes disable loss compensation on both arms. All
other modes retain the stock compensation setting.

- Adaptive is the previous delivery and delay controller.
- Flight applies the adaptive flight limit with the original pacer.
- Rapid uses the full adaptive controller and increases its rate
  by 25% after two consecutive loaded low-delay samples. The normal
  probe is 6.25%. Idle, sparse and high-delay samples reset evidence.
  The rate stays bounded by the configured 60 Mbps setting.

A persistent echo warms the access transport. A 64 MiB download
starts at zero and a 64 MiB upload starts at 20 s. During download,
an independent scheduler opens 72 fresh application connections at
8/s, starting at 62.5 ms. Each sends an eight-byte ID to the echo
fixture over a fresh authenticated SOCKS exit connection. The clock
starts immediately before the local TCP open and stops on the first
reply byte. The driver checks the entire ID. Up to 40 workers allow
new requests to proceed while earlier ones wait. The checker requires
every dispatch within 50 ms of schedule and a matching exit count.
One failed request invalidates the run. It never retries or discards
slow samples. Each window is classified by actual request start.

Soak modes repeat 45 windows in one process pair and reuse the same
live socket across all 7,200 heartbeats. Only the first window sends
the echo operation byte. Each subsequent window checks a distinct
four-byte marker on the existing connection. Expect 75 exit accepts
in the first window and 74 thereafter. Queue counters after the
first window are deltas. The checker validates ordering, clock gaps,
CPU continuity and all 3,240 fresh requests per arm. Each soak lasts
at least 30 minutes. It exercises periodic bursts with idle gaps.
Use a standard non-trial mode to omit all overlay and shaping changes.

## Bounded recovery allowance

Use the isolated repeated-drop runner above. Rebuild the trial binary
with build_pacing.py from the revision being tested. All modes keep
the 60 Mbps setting and the original client's configuration.

- Credit estimates the unused fraction of nominal pacing time over
  loaded control intervals at reduced rates. It converts that time
  into a temporary allowance at a 25% premium, capped at four seconds.
  This is an estimate at the pacer, not a packet-level byte quota.
  Two clean loaded samples and a return to the nominal rate are
  required before boosting. An expired deadline, sparse traffic,
  rising delay or insufficient delivery stops the boost. Idle state
  expires after three observation intervals. Disabling compensation
  bypasses this feature entirely.
- Carry changes just the admission rule before a boost. It preserves
  the saved allowance across one low-delivery interval without earning
  more on that interval. A second consecutive thin interval discards
  it. An interval under 16 KiB still clears it immediately.
- The narrow control restores only 65 Mbps after each reduction and
  keeps that rate through the reverse upload. Its initial rate is
  100 Mbps. The ordinary control restores 100 Mbps.
- The pair suffix selects Rapid for A. The direct suffix selects
  Credit for A and Carry for B. Otherwise A is the original controller.
  Fixed disables compensation on both sides. Steady omits the drops.
  Weak requests independent 0.25% random access loss.

Use fresh output paths and the build procedure above. The first group
was recorded at ecf0238. The second group requires the later Carry
overlay. Within each mode the executable must be identical for all
six trials. Compare only matched arms. Rebuilding at a newer revision
may change the digest.

```sh
set -e
sha=$(shasum -a 256 "$OUT/pacing" | cut -d ' ' -f1)
for mode in credit credit-weak credit-narrow credit-fixed credit-steady credit-pair \
            carry carry-weak carry-narrow carry-pair carry-direct; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-wave-$mode" --trial-server "$OUT/pacing" > "$OUT/$mode.jsonl"
    python3 check_wave.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

At ecf0238 run only the credit modes. These variants live in the
fixture overlay. Select the normal stock binary to omit them.

### Two users sharing a Hysteria2 access link

Run from tests/rewrite with the same pinned Xray tree and isolated Linux
lab as above. Use an empty output directory. The two stock clients use
separate processes, credentials and local ports. The same server routes
each user to a differently authenticated SOCKS outbound on the same
synthetic endpoint. A marker inside each application connection must
match the authenticated exit. Neither user can use the default blackhole
to deliver a successful probe.

After both sentinel connections work, a barrier starts both downloads
at a common origin. Each user requests 64 MiB in each direction with
upload starting at 20 s, runs 160 persistent echoes, and opens 72 fresh
requests over the warm transport during the first nine seconds. The
fixture verifies 75 exit connections per user. A run lasts 40 s.
Each profile uses stock/Rapid, Rapid/stock, stock/Rapid. Both users
run the same arm. The 100 Mbps shared access cap applies per direction.
Weak adds 0.25% loss. Step changes downstream to 35/100/25/100 Mbps at
2/4/6/8 s. Fixed disables compensation on both arms at steady capacity.

Compute total goodput using both payloads and the later completion,
including upload acknowledgement. For each complete second from t=1 s
until the earlier last payload chunk, count delivered 256 KiB chunks
per user. Report Jain fairness, seconds with either count zero and
seconds with both zero. Exclude all-zero seconds only from Jain.
Process CPU, sampled RSS and queue counters cover the entire group
and are taken from one observer. Never sum observers.

```sh
set -e
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 build_pacing.py "$XRAY_SOURCE" "$OUT/pacing"
sha=$(shasum -a 256 "$OUT/pacing" | cut -d ' ' -f1)
for m in share share-weak share-step share-fixed; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$m" --trial-server "$OUT/pacing" > "$OUT/$m.jsonl"
    python3 check_share.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
```

### Sharing rate proposals between two senders

Balance compares Rapid with a lab-only coordinator. Both clients are
unchanged. Two senders behind the known shared bottleneck publish
their own Rapid proposals under a lock once per qualifying sample,
never once per packet. A sender uses the midpoint only if the other
sample is recent (at most two observation intervals), has the same
ceiling and is not from the future. Tiny ACK samples do not renew an
offer. The coordinator has exactly two slots for the lifetime of this
isolated process. It must never be enabled for unrelated routes.

Use the build and hash procedure in the previous section. Repeat
the same loop with this list of modes.

```sh
for m in balance balance-weak balance-step balance-fixed balance-late; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$m" --trial-server "$OUT/pacing" > "$OUT/$m.jsonl"
    python3 check_share.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
```

Fixed is a repeatability control as neither algorithm boosts above
the ceiling. Late delays only the second user's bulk download by two
seconds. Both clients start their probes together. Report rates from
the common phase origin, including that delay. Count full shared
seconds from t=3 s for late downloads. Count payload chunks completed
strictly after the earlier final payload chunk as tail chunks. The
completion gap includes the final application acknowledgement on upload.

### Bounded progress correction

Catchup compares Balance against a bounded adjustment using the ACK
byte difference since each sender's current bulk period began. Each
sender adds one quarter of the other sender's lead in bytes to its
midpoint rate in bytes/s. A negative lead reduces the rate. The change
is limited to one eighth of the midpoint and the available room to
the original floor and ceiling. A gap over three sample intervals
between qualifying bulk samples resets progress. Small echo-only
samples cannot extend the period. The counter measures transport
delivery and has no knowledge of request sizes or completion targets.

Rebuild the lab overlay, compute its SHA-256 as above, then run

```sh
for m in catchup catchup-step catchup-weak catchup-late; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$m" --trial-server "$OUT/pacing" > "$OUT/$m.jsonl"
    python3 check_share.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
```

Each pair includes both users' download completion changes in ms.
Positive values mean that user finished later. Inspect these alongside
aggregate goodput. Equal test payloads are a favorable case for aligning
completion times. This experiment cannot establish fairness across
unrelated flows or justify sharing state across production users.

Use sum_elapsed_ms for the combined transfer duration experienced by
both clients. Subtract the actual socket open start from the completion
timestamp independently for each transfer, then sum the two durations.
This excludes the intentional two-second delay. Positive changes mean
more combined waiting even if the final user finishes sooner.

### Shorter recovery feedback with independent senders

Pulse compares against Rapid using the same 60 Mbps configured rate
and the same flight limit. The normal observation interval is the
larger of 80 ms and two minimum RTTs. While below the ceiling Pulse
can evaluate after half an interval only if the last sample was clean,
current excess smoothed RTT is below max(1 ms, minimum RTT / 24),
the sample covers at least 16 KiB, and observed delivery is at least
90% of the current pacing rate. No credit, cross-user state or change
to the client's BBR algorithm is enabled.

Use the pinned Xray source and private Linux lab described above.
Run from tests/rewrite with Go 1.27.5 and an empty output directory.

```sh
set -e
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 build_pacing.py "$XRAY_SOURCE" "$OUT/pacing"
sha=$(shasum -a 256 "$OUT/pacing" | cut -d ' ' -f1)
for m in pulse pulse-weak pulse-narrow pulse-steady; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-wave-$m" --trial-server "$OUT/pacing" > "$OUT/$m.jsonl"
    python3 check_wave.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
for m in duet duet-step; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$m" --trial-server "$OUT/pacing" > "$OUT/$m.jsonl"
    python3 check_share.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
```

The solo modes use the previous wave workload. Narrow restores 65 Mbps
instead of 100. Weak uses 0.25% access loss. Steady and duet omit
capacity changes. Duet and duet-step use the two-user fixture. Each
profile runs Rapid/Pulse, Pulse/Rapid and Rapid/Pulse.

The recovery arrays count completed 256 KiB chunks in the first
500 ms and 1000 ms from the actual end of each restore command. The
32nd completion is timed from that same origin. Exclude completions
exactly at the origin or at the next command start. Stop at the earlier
of two seconds and that next command. A null time means fewer than
32 completions within the window. For dual clients merge application
completion timestamps in order. The first chunk per stream can include
bytes delivered before the change. The metric counts progress visible
to the application and cannot tell when individual packets were sent.

### Combined lab build for exit preparation and sender feedback

The optional pacing flag on the reserve builder maps the pinned SOCKS
and Hysteria2 replacements into a single Go overlay. It does not set
a policy or change any normal runner profile. This allows later
factorial experiments to keep the same executable across treatments.
The package tests exercise the components separately.

```sh
set -e
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 build_reserve.py "$XRAY_SOURCE" "$OUT/paired" --pacing --meter --cohort
```

Keep the fixture-only executable outside service directories. The
Pulse results use the standalone pacing build, without this option.

### Factorial comparison of exit preparation and Rapid

Use the combined --pacing --meter --cohort build above. The first
component of each arm name is the Hysteria2 sender, stock or Rapid.
The second is the fixed synthetic SOCKS exit, stock or warm. A warm
slot has completed TCP setup and method selection only. The application
must still authenticate, request CONNECT, and receive its own response.
The fixture never shares authenticated streams. Only synthetic clients
and the loopback exit are eligible.

Each of three blocks runs all four arms in the order checked by
check_factor.py. Every arm creates a fresh process pair and private
network. The warm transport carries one sentinel, 72 fresh requests
and two 64 MiB bulk transfers, download then upload. Count all TCP
accepts at the exit separately from the 75 completed handshakes.
Extra accepts must reconcile with expired unused slots. The controller
and exit overlay both reside in the same binary in every arm.

From tests/rewrite, with an empty output directory containing paired,
run

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for profile in steady step weak fixed; do
    for block in 1 2 3; do
        python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-factor-$profile-$block" --trial-server "$OUT/paired" > "$OUT/$profile-$block.jsonl"
    done
    cat "$OUT/$profile-1.jsonl" "$OUT/$profile-2.jsonl" "$OUT/$profile-3.jsonl" > "$OUT/$profile.jsonl"
    python3 check_factor.py "$profile" "$OUT/$profile.jsonl" "$sha" > "$OUT/$profile.json"
done
```

Access and exit have 40 ms RTT each. Steady holds 100 Mbps. The other
profiles use the downstream 35/100/25/100 Mbps steps at 2/4/6/8 seconds.
Weak adds 0.25% random access loss. Fixed turns off loss compensation
for every arm, holding the same configured 60 Mbps sender ceiling.
Do not compare across profiles to estimate a treatment effect. The
contrasts use within-block differences and ratios, including warm
versus stock with Rapid already enabled.

### Sustained combined comparison

The three additional modes keep one live echo connection across
45 consecutive 40 s windows, each with two access drops. All three
disable loss compensation. Stock uses the stock sender and no reserve,
rapid changes the sender alone, and both adds exit preparation. No
sender or exit process restarts within an arm.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for m in soak-stock soak-rapid soak-both; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-factor-$m" --trial-server "$OUT/paired" > "$OUT/$m.jsonl"
    python3 check_factor.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
```

Queue counters are per window. The exit's TCP accepts, completed
handshakes and mapped reserve counters are cumulative. The first
window requires 75 authenticated connections, each subsequent one
74. The verifier checks monotonic counts, expired sockets, continuous
timestamps, process CPU and all 45 sets of replies. Do not count
windows of a single run as independent replications.

### A second request after idle

Build paired again with --pacing --meter --cohort at the revision
containing the rebound experiment. Use a fresh output directory.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
python3 run_edge_remote.py "$LAB_HOST" dial-hy2-rebound --trial-server "$OUT/paired" > "$OUT/rebound.jsonl"
python3 check_factor.py rebound "$OUT/rebound.jsonl" "$sha" > "$OUT/rebound.json"
```

This test holds Rapid and the fixed compensation setting constant.
Recovery is the earlier exit budget. Rebound allows one spare when
two requests reach the outbound in the same 100 ms group after a
gap of at least 1.1 seconds. Single sparse arrivals do not trigger
the exception. It is inactive during failure cooldown and leaves
the original one-second slot lease unchanged.

Each process pair lasts three 40 s windows, carrying one sentinel
across windows. The order is recovery/rebound, rebound/recovery,
recovery/rebound. The first window establishes history. Score the
second and third windows for the after-idle first-byte metrics.
Download starts at the window origin, then fresh requests are due
at 62.5 and 187.5 ms and every 125 ms thereafter through 8.9375 s.
The second request metric refers to the second fresh request, after
the bulk start. Counts and resource metrics include all windows.

### Cross-path controls for the combined binary

Use the f16c7e2 paired build, without the later second-arrival variant.
The comparison runs the plain workload with the stock client on each
of Hysteria2 with a fixed SOCKS exit, Reality direct and WebSocket with
a fixed SOCKS exit. Each path uses stock/warm, warm/stock, stock/warm
on the same executable. Warm enables Rapid and the recovery group
policy. Hysteria2 uses its normal 60 Mbps setting with compensation.
The other transports have no Hysteria2 sender. Reality never calls
the SOCKS handler. The verifier rejects nonempty exit accounting
on the direct path.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
python3 run_edge_remote.py "$LAB_HOST" dial-combined-paths --trial-server "$OUT/paired" > "$OUT/paths.jsonl"
python3 check_dial.py combined-paths "$sha" "$OUT/paths.jsonl" > "$OUT/paths.json"
```

Each 30 s run has 120 scheduled fresh echoes, 30 persistent echoes
and six 1 MiB transfers alternating between download and upload.
Include setup in the effective rates. Do not compare these rates
directly to the 64 MiB workload.

### Ledger sender and compensated stability

Use the isolated Linux host procedure above and the pinned 1b1647c
source. Run from tests/rewrite with an empty local output directory.
Use a fresh namespace per trial and only synthetic endpoints.

```sh
set -e
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 build_reserve.py "$XRAY_SOURCE" "$OUT/paired" --pacing --meter --cohort
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for m in step weak narrow fixed steady; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-ledger-$m" --trial-server "$OUT/paired" > "$OUT/$m.jsonl"
    python3 check_ledger.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
for a in stock rapid ledger; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-sustain-$a" --trial-server "$OUT/paired" > "$OUT/sustain-$a.jsonl"
    python3 check_ledger.py "sustain-$a" "$OUT/sustain-$a.jsonl" "$sha" > "$OUT/sustain-$a.json"
done
```

Short trials rotate stock, Rapid and Ledger across three triplets.
All arms use the recovery exit policy with synthetic SOCKS authentication.
The normal step case changes the downstream capacity at 2/4/6/8 s to
35/100/25/100 Mbps. Weak adds 0.25% random loss. Narrow restores
65 Mbps at both recoveries. Fixed disables sender loss compensation
and Ledger then uses Rapid. Steady holds 100 Mbps.

Each short trial records per-sender telemetry on sends up to 17 s
from the first packet, at least 100 ms apart. The columns are ns
relative to workload start, cumulative QUIC send bytes, cumulative
bytes sent with an above-nominal target, interval peak and current
target in bytes/s and saved nominal send time in ns. Retransmissions
count. Above-nominal bytes include the entire packet. Trace timestamps
use a wall to monotonic offset measured before the run and checked at
the end. The targets are internal pacing inputs, not wire rates.

The 45-window controls use the step workload with compensation enabled,
one persistent sentinel, no trace writes and cumulative exit checks.
Keep different arms in separate namespaces. The CLI requires all 45
windows. The optional partial verifier is for monitoring only.
Stop using the experimental build to roll back. These modes have no
production installer or client configuration changes.

### Separating recovery pacing from the flight limit

Use the same pinned combined build procedure as Ledger. Compare
Rapid, Ledger and bounded in rotating triplets. Bounded retains
the 25% pacing premium but computes the congestion window from the
unboosted rate. At the nominal input and a 40 ms minimum RTT, the
window during a premium falls from 491,520 to 393,216 bytes.
These are controller limits, not measurements of the actual queue.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for p in step narrow weak steady; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-bounded-$p" --trial-server "$OUT/paired" > "$OUT/bounded-$p.jsonl"
    python3 check_ledger.py "bounded-$p" "$OUT/bounded-$p.jsonl" "$sha" > "$OUT/bounded-$p.json"
done
```

Examine all first-byte samples, paired goodput and the last open
before each downstream capacity change. Transition keys combine
the new capacity and one-based request index. For example, 25@48
identifies the request scheduled at 5.9375 s before the capacity
falls to 25 Mbps. The across count checks whether the reply came
after the change completed. Other groups all remaining opens.
Steady has no changes. There are only three opens per transition
per arm, so check all three values before interpreting a percentile.

### Ledger cross-path controls

Use the paired binary from 0925b31, identical to the compensated
stability build. Run the current harness against that executable.
The sender label records the environment selection for the server.
Only Hysteria2 invokes that sender. WebSocket exercises the same
prepared exit. Direct Reality exercises neither component and must
produce empty exit accounting. The order and workload match the
earlier combined path controls.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
python3 run_edge_remote.py "$LAB_HOST" dial-ledger-paths --trial-server "$OUT/paired" > "$OUT/ledger-paths.jsonl"
python3 check_dial.py ledger-paths "$sha" "$OUT/ledger-paths.jsonl" > "$OUT/ledger-paths.json"
```

### Sustained flight bounds

Use the 3d0d55d paired build for all arms with compensation enabled.
Run the sustained procedure above with stock, ledger and bounded.
The launcher and verifier accept dial-hy2-sustain-bounded and
sustain-bounded respectively. The short Ledger comparison still uses
Rapid as its middle arm. Verify 45 consecutive windows, the persistent
sentinel, cumulative exit counts and all four transition positions.
Compare each arm's first and last five window peaks and final FD
counts as well as pooled latency and per-transfer median goodput.

### Access delay sensitivity

Keep the 3d0d55d binary, 40 ms exit RTT, 320 packet queue limit and
step schedule fixed. The alternate access profiles set **both**
directions at setup and preserve that one-way delay on every rate
change. The verifier also checks idle echo medians against the sum
of both simulated RTTs in both directions of the bulk workload.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for rtt in 20 60; do
    mode=bounded-rtt$rtt
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/paired" > "$OUT/$mode.jsonl"
    python3 check_ledger.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Use paired results within each profile. Absolute first-byte times
include the access delay itself. The 245 ms diagnostic threshold
from the 40 ms study is not an acceptance threshold at other RTTs.

### Wait for one in-progress SOCKS greeting

Build the paired executable with pacing, meter and cohort enabled.
The join arm uses the same recovery admission policy as its control.
One request can wait for a pending TCP connection and SOCKS method
selection when no spare is ready. The time estimate is the preceding
tracked setup duration. A wait is eligible only during its final third,
with a maximum timer of 30 ms. No lock is held while waiting. The
caller checks out a socket normally after notification or timeout.
Every checkout still needs its own user authentication and CONNECT.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for rtt in 20 40 60; do
    m=join-$rtt
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$m" --trial-server "$OUT/paired" > "$OUT/$m.jsonl"
    python3 check_ledger.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
for m in join-spacing join-peer; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-joint-$m" --trial-server "$OUT/paired" > "$OUT/$m.jsonl"
    python3 check_joint.py "$m" "$sha" "$OUT/$m.jsonl" > "$OUT/$m.json"
done
```

The first three modes use bounded pacing and the 40 s step workload.
The first probe starts 62.5 ms after the download origin, on warm QUIC.
It follows a sentinel and a bulk open. Report this probe separately
from pooled latency. The last two modes repeat the original spacing
and peer closure schedules with a stock sender and 120 ms ingress
lead. Compare each in recovery/join, join/recovery, recovery/join
order. These schedules check admission and fallback outside the bulk
test. They do not guarantee an active waiter at the instant of a cut.

### Continuous exit preparation after idle

Build once with pacing, meter and cohort. Keep the bounded sender
and 40 ms RTT on both legs in all three runs. Each arm runs 45
consecutive 40 s windows with the same sentinel. The bounded arm
uses recovery admission. Join waits for a nearly ready fill.
Cadence adds one learned admission on a matching idle interval.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for arm in bounded join cadence; do
    m=sustain-$arm
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$m" --trial-server "$OUT/paired" > "$OUT/$m.jsonl"
    python3 check_ledger.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
```

Separate the first window, the first recurrence and the remaining
43 windows. Compare the first two fresh opens as well as the pooled
latency, bulk rates, FD counts, memory and exit accounting. The
second window is the first chance to observe an idle return after
an upload. Nothing in the sender or exit code reads the schedule.

### First request offset and exit delay

Use the ff852b2 paired build. Each mode compares recovery and join
with bounded pacing in AB, BA, AB order. The first number is the exit
RTT in ms and the last is the first fresh probe offset in microseconds.
Access RTT stays at 40 ms. Only the first fresh probe changes time.
The second remains at 187.5 ms and the rest follow every 125 ms.
Reject a run if the first probe starts 5 ms late or more.

```sh
set -e
sha=$(shasum -a 256 "$OUT/paired" | cut -d ' ' -f1)
for spec in 20-30000 20-62500 40-30000 40-62500 40-95000; do
    m=arrival-$spec
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$m" --trial-server "$OUT/paired" > "$OUT/$m.jsonl"
    python3 check_ledger.py "$m" "$OUT/$m.jsonl" "$sha" > "$OUT/$m.json"
done
```

The first probe follows the sentinel and bulk open. Compare paired
latencies and actual exit counts within each mode. No arrival offset
is passed to the server controller. An idle echo validates the total
access plus exit delay in each phase.

See [Cadence under irregular demand](forwarding-irregular-20261213.md) for the paired idle, missed follow-up and peer-close procedures.

### Direct sender replication and cross-path checks

Run from tests/rewrite on a development machine with Python 3.13.
Use the pinned Xray source 1b1647c and Go 1.27.5 toolchain described
above. Set LAB_HOST to the isolated lab host and XRAY_SOURCE to
the Xray checkout. Use a fresh output directory. The original
measurement pinned the test executable independently of the runner.

```sh
set -eu
OUT=$(mktemp -d)
git -C ../.. archive 3d0d55d tests/rewrite | tar -xf - -C "$OUT"
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 "$OUT/tests/rewrite/build_reserve.py" "$XRAY_SOURCE" --race --pacing --meter --cohort
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 "$OUT/tests/rewrite/build_reserve.py" "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for profile in paired-step paired-weak paired-steady paired-step-repeat sustain-stock sustain-bounded bounded-paths bounded-http; do
    case "$profile" in
        paired-step-repeat) mode=dial-hy2-paired-step ;;
        bounded-*) mode=dial-$profile ;;
        *) mode=dial-hy2-$profile ;;
    esac
    python3 run_edge_remote.py "$LAB_HOST" "$mode" --trial-server "$OUT/trial" > "$OUT/$profile.jsonl"
done
python3 check_bounded_stage.py "$OUT" "$sha" > "$OUT/summary.json"
```

Each short series starts six trials in AB BA AB order with
a new client and core per trial. The three 40 s paired profiles
hold exit preparation constant and vary only the Hysteria2 sender.
They use the existing traced 64 MiB workload. Reuse the sustained
flight bounds procedure for two 45-window runs without tracing.
The other two profiles use the 30 s plain path workload. On SOCKS
the warm arm selects recovery admission. HTTP CONNECT uses stock
exit handling in both arms and varies only the Hysteria2 sender.
Reality has no fixed exit. The recorded profiles overlapped on the
same host. This example runs sequentially to reduce interference.

The verifier reports signed changes in percent, with a negative
value for lower P95. It also checks the same threshold over all
three pairs without rounding and records latency from scheduled
arrival to first byte. In the paths section p95_reduction_pct uses
the existing convention of positive reductions. Inspect CPU,
memory, transfer rates and all paths before drawing conclusions.

### Upload progress and client ProbeRTT

Run from tests/rewrite with the pinned Xray 1b1647c checkout, Go
1.27.5 and an isolated Linux lab host. UPLOAD_MIB selects the initial
and maximum Hysteria2 server stream receive window. The ordinary
client runs in the upload series. The probes series runs the same
temporary build as both client and server to observe the client's
BBR state. Only the server enables upload byte counters. Only the
instrumented client writes BBR phase events. Never mix client types
within a comparison.

```sh
set -eu
OUT=$(mktemp -d)
for kind in upload probes; do
    set -- --pacing --meter --cohort --upload
    if [ "$kind" = probes ]; then set -- "$@" --probe-events; fi
    GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
        python3 build_reserve.py "$XRAY_SOURCE" --race "$@"
    GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
        python3 build_reserve.py "$XRAY_SOURCE" "$OUT/$kind" "$@"
    sha=$(shasum -a 256 "$OUT/$kind" | cut -d ' ' -f1)
    for shape in step steady weak; do
        mode="$kind-$shape"
        python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/$kind" > "$OUT/$mode.jsonl"
        python3 check_upload.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
    done
done
```

Use the same 40 s, 64 MiB per direction workload as direct sender
replication. Hold Bounded and recovery admission fixed. Use 8/2,
2/8 and 8/2 MiB in that order. Each trial uses a new client and
server. No production client changes are required. Remove the
temporary binary or omit the two build flags to return to the
previous experiment.

Each series timestamps 256 KiB boundaries at local sendall return,
server QUIC read, SOCKS writer return and verified exit receive.
The server clocks are converted to the runner's monotonic epoch.
The verifier requires absolute drift below 5 ms over the window.
Protocol headers and batched I/O can shift boundaries slightly.
A send completion shows local acceptance. It cannot establish wire
delivery. At the midpoint of each exit gap over 100 ms the checker
counts completed chunks at all four locations and records their
enclosing intervals. Only a complete enter, drained and leave
sequence can match a midpoint to a client ProbeRTT interval.

### Rising queue delay with two users

Use the Xray 1b1647c checkout and Go 1.27.5 described above.
From tests/rewrite, set LAB_HOST to the isolated Linux lab host
and XRAY_SOURCE to the source checkout. Run each series into a
fresh directory. The same test core serves both arms.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for mode in slope slope-step slope-weak light light-step light-weak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_share.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Each profile uses Bounded/Slope, Slope/Bounded and Bounded/Slope
in that order. Slope checks a growing smoothed RTT after half a
sampling interval, with a minimum of 16 KiB acknowledged. It uses
the same reduction formula as Bounded. No communication between
senders is needed. Both use ordinary SOCKS exits without preparation.

Two original Xray clients use distinct synthetic users. A bulk
client downloads 64 MiB, then uploads 64 MiB at second 20 and
makes 72 fresh requests at 125 ms intervals during download.
In slope profiles both clients carry this load. In light profiles
the second client makes only 72 fresh requests in each phase.
Both clients keep one persistent echo with four probes per second.
Each new open includes authentication and CONNECT on a fixed route.
The fixture checks the user at the exit and rejects a route mismatch.

The interactive client starts probes over nine seconds of each
phase. For upload inspect both active and idle buckets, split by
the time of the last verified bulk chunk. A gap means two verified
chunk completions more than 100 ms apart. The during_gap bucket
uses request start times. No client BBR event tracing is enabled.
The two step profiles retain the last two requests per client
before each measured capacity reduction. Inspect P99, per-user
P95, goodput and fairness when assessing the candidate.

## Independent fixed exits with shared access

Use the preceding two-user setup with Xray 1b1647c. Run from
tests/rewrite on an isolated lab host with two loopback SOCKS
listeners. The runner starts each trial in a private network namespace.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for mode in split-step split-weak split-steady split-cut split-bulk; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_share.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Both senders use Bounded. The two users reach distinct synthetic
listeners on ports 19444 and 19447 with the same 40 ms exit RTT.
Each request must match the listener, SOCKS identity and actor byte.
Only the TCP connection and SOCKS method selection can be prepared.
Authentication and CONNECT run separately on every request.
The checker reconciles listener accepts, unused connections and
each user's completed requests with the server counters.

Compare stock/warm, warm/stock and stock/warm. In split-cut the
pair is warm/cut and every tenth preparation per slot is shut down.
Use split-steady for a constant rate. All other profiles change the
download rate at seconds 2, 4, 6 and 8 to 35, 100, 25 and 100 Mbps.
Only split-weak adds 0.25% loss. Only split-bulk has two bulk users.
In the report peer0 and peer1 refer to fresh opens during download.
The interactive user also opens requests during the upload phase.
Read upload_active and upload_idle separately. Aggregate rates in
split-bulk use both transfers and the last completion per direction.

## Second spare after intermittent idle shutdown

Use the independent fixed exits setup above, with stepped capacity,
one interactive user and one bulk user. Keep method preparation
enabled throughout. Compare recovery and guard in AB, BA, AB
order using the same core and client.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for mode in guard-clean guard-cut guard-down; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_share.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Clean has no forced close. Cut closes every tenth fresh preparation
in each slot. Down closes all preparations, while the ordinary
on-demand path stays healthy. Inspect the recorded exposure counts
because opening a second slot can change both cut timing and count.
The checker requires zero hits and at most 32 preparations in each
40 s down run. This is a workload-specific regression threshold.

On finding a closed idle socket, guard remembers the event for
two seconds. A busy route can replace one consumed socket with
two if no other slot is active, the previous request was less than
500 ms ago and the recovery policy admits the fills. An idle gap
clears this permission. Neither failure nor timer expiry triggers
an autonomous dial. The additional slot requires a successful
checkout. No authenticated connection is retained.

## Moving the capacity transition

Run the same private two-user fixture as above. Reuse a single
verified build for all trials. The experiment changes only the
private downstream queue schedule. Neither client nor sender
receives the schedule as a control input. Use Bounded, recovery,
warm preparation and no injected shutdown in all arms.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for mode in timing-shift timing-phase timing-sham; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_share.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

All three profiles alternate AB, BA, AB. The first drop to 35 Mbps
and recovery at 2 and 4 seconds remain fixed. Shift places the
second drop at 5.750 or 6.250 seconds. Phase uses 5.969 or 6.031
seconds. Both restore after two seconds. Sham compares a 25 Mbps
drop at 6 seconds with a reapplication of 100 Mbps at the same
instant. Both apply 100 Mbps at 8 seconds. Sham changes available
capacity, so rate differences do not measure an optimization.

Inspect runs[].transition in the JSON. The index is the last fresh
request starting before the measured queue operation. The peak is
selected independently in the fixed zero-based index range 43–52.
The checker requires both operations of the second interval to
finish within 10 ms of schedule. Compare both users within a run
as correlated observations. The test has three pairs per profile.

The persistent control uses the 250 ms heartbeat scheduled nearest
the third operation. The checker records its actual offset and
duration and rejects a start 50 ms or more from the operation.
This echo does not require a new checkout. It follows a different
schedule from fresh opens and is an independent check on whether
a fresh handshake is needed to reproduce the delay.

## Flight window margin under a sudden rate change

Use the two-user setup above with the same trial binary on both
sides of each comparison. Keep the Bounded pacing target and warm
Recovery exits. Compare the existing flight cap with a reduced
margin in base/trim, trim/base, base/trim order.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for mode in margin-step margin-far margin-weak margin-steady margin-trace; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_share.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Both caps multiply the sender's current delivery rate by a time.
Base allows 1.25 times the minimum RTT. Trim uses the smaller of
that duration and minimum RTT plus 2 ms. The existing datagram
floor and initialization behavior stay in force. The algorithm
has no input from the schedule. Step uses the original reductions,
far delays the second interval 31 ms, weak adds 0.25% loss and
steady holds capacity at 100 Mbps.

Trace repeats Step separately. Only this mode samples ACK events
and the downstream netem queue. The sender starts recording after
1 MiB acknowledged, restricting the trace to the bulk connection.
It samples at most once per 5 ms on congestion callbacks. The
fixture retains the second around the third queue change, relative
to the application clock. Flight rows contain nanoseconds, cumulative
ACK bytes, prior in-flight bytes, window bytes, current rate in
bytes/s, minimum and smoothed RTT in ns. Queue rows contain start
and finish ns, backlog bytes, packet count and cumulative drops.
The checker recomputes the cap from each sample, checks clock drift
and reports the median prior flight in the preceding 100 ms plus
the sampled queue and smoothed RTT peaks over roughly 300 ms.
Netem backlog includes packets held for the simulated delay.
Sampled maxima can miss short peaks. Keep traced throughput results
separate from uninstrumented comparisons.

## Credit-backed flight expansion

Use the same private two-user fixture, schedules and Base sender
as the flight margin experiment. Compare Base and Lease in AB,
BA, AB order for each profile. The trace profile is separate.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for mode in lease-step lease-far lease-weak lease-steady lease-trace; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_share.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Lease limits headroom to 2 ms except while the sender spends
earned credit at the 25% premium. Each normal sampling interval
requires two consecutive clean loaded samples and sufficient
credit for renewal. A smoothed RTT increase over minimum of at
least max(3 ms, minimum RTT / 12) cancels the premium immediately
on a nonempty ACK batch. Credit depletion also ends the premium.

Trace retains the windows 4 to 6.5 s and 8 to 10 s. Flight rows
append the current pacing target in bytes/s and credit in ns.
Xray 1b1647c parses `60 mbps` with a binary multiplier, giving
7,864,320 bytes/s and a 9,830,400 bytes/s premium. Application
rates and ACK rates in the reports use decimal megabits/s.
ACK rates count acknowledged QUIC bytes between the first and
last samples in each two-second recovery window. Boosted sample
counts describe callback observations, not continuous time.

## Independent window and revocation controls

Use the Lease fixture and the same temporary binary for all four
arms. Maintain the same fresh and persistent demand, fixed exits,
transfer sizes and access schedule within each four-run block.
The two switches are independent in the temporary overlay.

| Arm | Limit excess flight to 2 ms outside premium | Revoke on first congested ACK |
|---|---|---|
| base | no | no |
| elastic | yes | no |
| revoke | no | yes |
| lease | yes | yes |

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for mode in cross-step cross-far cross-weak cross-trace; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_share.py "$mode" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Each raw file contains 12 separate 40 s runs. The first block uses
base, elastic, lease, revoke. The second reverses it. The third
uses elastic, base, revoke, lease. This alternates the direction
of the two comparisons inside the first two blocks. The order is
not fully balanced with three replicates.

In blocks each metric reports absolute differences. Window alone
is elastic minus base and window with revocation is lease minus
revoke. Revocation alone is revoke minus base and revocation with
the reduced window is lease minus elastic. Interaction is the
difference of these two window effects. Negative latency and
positive rate differences favor the added control. Rates are in
decimal Mbps and time differences are in ms. Do not pool trace
runs with uninstrumented runs. Each run also reports time from
upload phase start to the 64th chunk, elapsed time to deliver the
remaining 192 chunks and the largest interval between successive
completions within the first 64 chunks.

The overlap field splits persistent echoes of each user and fresh
interactive opens according to their send time. Include starts
from 250 ms after upload phase start up to the completion of
chunk 64, excluding that endpoint. Inside means between consecutive
chunk completions separated by more than 100 ms, including the
left endpoint only. This classification is observational and
does not identify the client's congestion controller state.

For fresh upload-phase opens, opens_by_index also matches within
a profile, policy and request index. Each cell must include at
least one start inside a gap and one outside. The delta is the
mean inside latency minus the mean outside latency for that cell.
No matching across policies or interpolation of missing cells
is allowed. Cells can share a trial and are not independent.

## Sustained two-user comparison

Use the independent fixed exits setup above. Each mode runs one
uninterrupted process group for 45 windows and takes just over
30 minutes. Use a fresh output directory.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for arm in base elastic lease join cadence; do
    mode=dualrun-$arm
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-$mode" --trial-server "$OUT/trial" > "$OUT/$mode.jsonl"
    python3 check_dualrun.py "$arm" "$OUT/$mode.jsonl" "$sha" > "$OUT/$mode.json"
done
```

Base uses Bounded, Elastic enables the conditional flight window,
and Lease adds immediate revocation. Each user keeps one socket
from the first through the last window. Each 40 s window sends
160 numbered heartbeat payloads per user. The driver also checks
an application echo on the original sockets at entry and exit.
Expected routed opens on the two listeners are 75 and 145 in
window zero and 74 and 144 thereafter. Extra or missing opens,
mismatched route identities and a failed echo abort the run.

The second capacity reduction and restoration alternate between
the original timing in even zero-based windows and 31 ms later in
odd windows. Both use the same zero-loss stepped bottleneck.
Preparation counters and kernel queue counts are per-window
deltas. The same cumulative preparation counters must reconcile
with every preceding window. Process CPU is cumulative. Both
observers sample the same three processes, so count one only.

The checker requires exactly 45 consecutive windows by default.
The optional --partial flag checks a live prefix for diagnosis.
Require complete=true and a successful runner exit before using
a run as endurance evidence. Compare per-offset statistics and
the three successive 15-window blocks. Windows share controller
history and sockets, so they are repeated measures within one
session per policy.

The optional Join and Cadence arms keep the Lease sender and
change the preparation policy only. Join permits one waiter for
a pending setup near completion. Cadence additionally permits
one fill on a matching long idle interval after a useful follow-up
was observed. It consumes this prediction even if no follow-up
arrives. Compare these two arms to Lease and each other. The
first window creates both sentinel connections, which can seed
the reserve. The repeated field describes only windows 1–44.
First, second and third refer to fresh opens during download.
Primary percentiles include the entire scheduled sequence.

## Recurring first-request pairs

Reuse the sustained comparison build and digest. From tests/rewrite
use an empty output directory and a dedicated isolated lab host.

```sh
set -eu
for profile in clean weak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-recur-$profile" --trial-server "$OUT/trial" > "$OUT/$profile.jsonl"
    python3 check_recur.py "$profile" "$OUT/$profile.jsonl" "$sha" > "$OUT/$profile.json"
done
```

Each series has six fresh process groups with four consecutive
40 s windows each. Join and Cadence share the Lease sender.
First fresh opens are due at 30, 62.5 and 95 ms respectively
for pairs AB, BA and AB. This moves the first request in both
download streams and in the interactive upload stream. Later
requests stay on the original clock. The second rate reduction
alternates between normal and +31 ms within each group. Weak
adds 0.25% loss per access direction. Loss draws are independent.

The primary summary includes window zero and all scheduled
positions. Repeated excludes only window zero. Pair reductions
are positive when Cadence has lower P95. Compare unused sockets
at equal successful request counts to measure extra dials.
Each offset has a single pair per profile. Require both runner
success and a complete audit. The --partial flag permits live
diagnostics only. These four-window runs cannot replace a full
45-window endurance trial.

## Early follow-up comparison

Rebuild the split-exit trial with the Follow implementation before
running both arms. Use the same build flags as the sustained run.
From tests/rewrite with a fresh output directory run

```sh
set -eu
for profile in clean weak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-follow-$profile" --trial-server "$OUT/trial" > "$OUT/follow-$profile.jsonl"
    python3 check_recur.py "$profile" "$OUT/follow-$profile.jsonl" "$sha" --follow > "$OUT/follow-$profile.json"
done
```

This fixes the first fresh request at 30 ms throughout. A is
Cadence and B is Follow, with three independent AB BA AB pairs
per profile. Only Follow retains a pending idle interval for
one additional observation when the second arrival precedes
the normal pending setup wait range. The third arrival must
fit the original one-second horizon measured from the burst
head. The prediction remains single-use. No timer starts a dial.

Primary comparison uses all four windows and all fresh opens.
Also report the second fresh request from the transferring user
after window zero. This is the first position that can use a
setup started by the bulk transfer when the first fresh open
arrives too early. Report misses, unused connections, CPU,
memory, bulk goodput, interactive tail and upload gaps alongside
that targeted diagnostic. Keep the two builds' datasets separate.

## Matched upload requests and stream credit

Use the original recurring and Follow JSONL files with the same
arguments and digest as check_recur.py. Replace the checker with
check_matched_upload.py to reproduce paired upload diagnostics.
It checks the original active percentiles before reporting the
same window and index intersection, first 40 positions and all
72 positions. The first 40 must all start during upload on both
arms. Heartbeat comparisons use even zero-based positions 2–38
with actual send times within 150 ms after the scheduled peer's
heartbeat. Settled starts at position 16. The two samples share
a path and differ in dispatch time and work.

For the receive-credit comparison use the sustained split-exit
build with the Follow support and a new output directory.
The sender is Lease and both exits use Cadence. The user clients
retain the original configuration. From tests/rewrite run

```sh
set -eu
for profile in clean weak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-creditpair-$profile" --trial-server "$OUT/trial" > "$OUT/$profile.jsonl"
    python3 check_creditpair.py "$profile" "$OUT/$profile.jsonl" "$sha" > "$OUT/$profile.json"
done
```

This varies only the initial and maximum stream receive credit
on the test server. Each series uses three independent pairs
in AB BA AB order, A at 8192 KiB and B at 704 KiB. Each session
has four consecutive 40 s windows at a 30 ms first offset. Weak
adds 0.25% access loss per direction. Use the fixed 40-position
P95 as the primary upload interaction result. Also inspect common
positions, all requests, persistent echo latency, aggregate rates
and download-phase tails. A negative delta_ms denotes less delay
with B. Require full runner success plus complete=true. Never
count --partial results toward acceptance. These lab values only
apply to this fixture's 100 Mbps and 40 ms access RTT.

For the second independent comparison replace dial-hy2-creditpair-
with dial-hy2-creditwide- and pass --candidate 1152 to the checker.
Use a separate output directory. This pairs 1152 KiB with a new
8192 KiB baseline using the same order. Compare each candidate
only to its own control. The default checker rejects 1152 KiB.

## Late-frame receive credit

Use the pinned Xray checkout, quic-go 184d081eef3e and the
split-exit setup. The credit builder creates private copies of
the source and dependency and uses a temporary Go module file.
It checks for the pacing, reserve and receive markers. Dependency
race coverage here consists of the added trigger test. It does
not run the upstream quic-go test suite.

```sh
set -eu
OUT=$(mktemp -d)
GOOS=$(go env GOHOSTOS) GOARCH=$(go env GOHOSTARCH) CGO_ENABLED=1 \
    python3 build_reserve.py "$XRAY_SOURCE" --race --pacing --meter --cohort --split-exit --credit
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 \
    python3 build_reserve.py "$XRAY_SOURCE" "$OUT/trial" --pacing --meter --cohort --split-exit --credit
sha=$(shasum -a 256 "$OUT/trial" | cut -d ' ' -f1)
for profile in clean weak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-rx-$profile" --trial-server "$OUT/trial" > "$OUT/$profile.jsonl"
    python3 check_rx.py "$profile" "$OUT/$profile.jsonl" "$sha" > "$OUT/$profile.json"
done
```

The three arms A, B and C are fixed 8192 KiB, fixed 704 KiB,
and 704 KiB with a 2048 KiB ceiling. Run ABC BCA CAB with fresh
processes per arm and four consecutive windows per process group.
Keep the previous creditpair load, timing and loss profiles.
All arms count non-final frame offsets through the first advance
to at least 64 MiB. Each upload writes one line of aggregate
counters. In order these are initial window bytes, advancing
frame count, advances with under 64 KiB remaining, minimum
remaining bytes, late frames, late frames at least 128 KiB
behind, maximum lag bytes, high-water offset at first deep
lag, high-water offset at growth and window size at recording.
All offsets and sizes are bytes. A zero growth offset indicates
no promotion before the sample. Late frames can include duplicates
and reordered delivery. Remaining space is the controller's
receive limit minus the advancing offset. It cannot directly
measure the sender's blocked time.

Only C may grow, once per stream on the next eligible update
after a deep lag. Smaller late arrivals alone never trigger it.
Connection credit and authentication are unchanged. The audit
requires 36 windows and runner success for a full series. Use
--partial for live diagnostics only. Compare the first 40 peer
requests during upload and aggregate rates against A and B
within each rotation. Do not count the four windows as four
independent process runs.

To verify a new build independently, replace dial-hy2-rx-
with dial-hy2-rx-verify- in the runner and add --verify-build
to check_rx.py. Use a separate directory and the new binary's
digest. This executes exactly one ABC rotation per profile.
The audit returns build_verified=true and complete=false on
success. This abbreviated series cannot satisfy a full comparison.

## Early stream credit updates

Build the same split-exit credit overlay from this revision using
the commands under Late-frame receive credit. Use the new SHA,
an empty output directory, and the following runner modes.

```sh
set -eu
for profile in clean weak; do
    python3 run_edge_remote.py "$LAB_HOST" "dial-hy2-rx-early-$profile" --trial-server "$OUT/trial" > "$OUT/$profile.jsonl"
    python3 check_rx.py "$profile" "$OUT/$profile.jsonl" "$sha" --early > "$OUT/$profile.json"
done
```

Each ABC BCA CAB rotation compares A (fixed 8 MiB), B (the
previous adaptive policy) and C (adaptive with earlier credit
updates). Both B and C start at 704 KiB and can grow to 2 MiB
after a frame arrives at least 128 KiB behind the greatest end
offset observed. Only C can update after consuming 1/16 instead
of 1/4 of the stream window. This applies while the prior grant's
read position is below 8 MiB and the stream has not grown. The
prior position is used so a queued grant cannot disappear when
the current read position crosses the boundary.

Three extra counters follow the original ten in each trace.
They count positive stream limit updates, the subset emitted
under the early threshold, and low-headroom advances through
8 MiB. These are local controller observations. A grant can
be coalesced or delayed before reaching a sender. Each early
grant consumes at least 44 KiB, limiting the early count to
187 per upload. Keep any zero counts on streams that grew before
their first such grant.

Compare time through 8 MiB, the first 16 MiB, summed-duration
upload goodput and fixed-prefix peer P95 against both controls.
The segments_ms arrays report time through 2 MiB, then 2–4,
4–8, 8–16 and 16–64 MiB, then the acknowledgement interval.
Require a successful runner exit and complete=true. The abbreviated
build verification is not part of this comparison.

## Separate initial and refill credit

Repeat the early stream credit build at the revision containing
Glide. Replace dial-hy2-rx-early- with dial-hy2-rx-glide- and
pass --glide in place of --early. Keep an independent output
directory and verify the new digest. The three arms are the
8 MiB base, prior adaptive policy and Glide in ABC BCA CAB
order. The client, traffic and exit configuration stay the same.

Glide advertises 8 MiB at stream start but uses a 704 KiB
refill target. It lets the original grant drain until at most
528 KiB remains before the next update. Without a deep late
frame the next limit increases by at least 176 KiB, with a
further 704 KiB available from the latest read offset. With
a qualifying late frame the next eligible update restores
the full 8 MiB target once. No issued credit is withdrawn.
The initial field measures the advertised limit, final measures
the local refill target. The recorded early update count must
be zero. Do not pool observations with the earlier binary.

### Sustained stream refill

Build as for the Glide rotations. Run one isolated unit per cell.
Use a fresh directory and a synthetic test host with sufficient headroom.

```sh
set -eu
digest=$(shasum -a 256 "$trial" | cut -d' ' -f1)
for profile in clean weak; do
    for arm in base glide; do
        python3 run_edge_remote.py "$host" "dial-hy2-endure-$profile-$arm" \
            --trial-server "$trial" > "$profile-$arm.jsonl"
    done
    python3 check_glidesoak.py "$profile" "$profile-base.jsonl" \
        "$profile-glide.jsonl" "$digest" > "$profile.json"
done
```

Each file must contain 45 consecutive 40 s windows with the same
two persistent connections. The arms share the Cadence exit policy,
Lease sender, 30 ms first probe and 8 MiB initial stream limit.
Weak applies 0.25% loss to each access direction. The paired checker
requires matching window and request positions, rejects repeated
request series and checks heartbeat continuity, process counters,
credit traces and payload delivery. The first 40 requests per upload
must all start before both uploads finish. Compare the entire run and
three successive 10 minute blocks. Blocks share transport history.
Use --partial only on equal length prefixes for diagnostics. Never
splice separate sessions to fill gaps.

### Restore on a deep late frame

Build a fresh --credit binary for all arms. Run
`dial-hy2-rx-restore-clean` and `dial-hy2-rx-restore-weak`
with --trial-server and pass each JSONL to
`python3 check_rx.py PROFILE FILE SHA256 --restore`.
Use the complete nine sessions per link in ABC BCA CAB order
with A Base, B Glide, C Restore. The wire grant starts at
8 MiB throughout. On a non-final frame ending at least 128 KiB
behind the high-water mark Restore changes the local target
from 704 KiB to 8 MiB under the flow-controller mutex. It
leaves the advertised limit alone. The next read tests the
ordinary threshold, and the normal update path still controls
publication. The promotion offset must equal the first trigger
offset. A trace ends at the first advance through 64 MiB.

### Forecasting the first peer open

Build the split-exit overlay with --pacing --meter --cohort --split-exit.
Use a fresh working directory. The test runs two original clients on
separate synthetic exits. No receiver overlay is needed.

```sh
set -eu
digest=$(shasum -a 256 "$trial" | cut -d' ' -f1)
for profile in clean weak; do
    python3 run_edge_remote.py "$host" "dial-hy2-forecast-$profile" \
        --trial-server "$trial" > "$profile.jsonl"
    python3 check_forecast.py "$profile" "$profile.jsonl" "$digest" > "$profile.json"
done
```

Compare Cadence and Forecast in AB BA AB order. Each session uses
four 40 s windows with 30 ms first dispatch. Timestamp the peer's
first fresh request in each phase at handler entry, method selection,
authentication receipt, CONNECT receipt and receipt of all echo bytes.
Only relative times are recorded. A negative method offset relative
to dispatch indicates that the method negotiation started in advance.
The initial persistent echo can already prepare a spare in both arms.

Forecast learns two consecutive idle gaps within 400 ms after busy
bursts. The minimum qualifying gap is three seconds, maximum one
minute. Eight successful checkouts qualify each prior burst and
eight are needed again before arming. The next arrival cancels or
reschedules the sole outbound timer. The lead is the last setup
duration plus half the one-second socket lease. Busy slots, recovery
and cut mode suppress speculative work. Only a loopback TCP dial and
SOCKS method selection are allowed. Authentication and CONNECT remain
on the request path. A failed prediction cannot self-schedule.

An accepted spare can cross a window boundary. Preserve raw listener
counts and cumulative prepared counts. Account for that spare at
use or expiry, check the balance independently, and wait 1.5 s after
the last measured window to reconcile the final unused prediction.
The last measured process sample precedes this drain. Include the
first upload in all-window results and separate the later three
uploads to expose learning cost. Report the entire prefix as well
as first opens. No real provider should be used for these modes.

### Forecast under shifting idle intervals

Build the same split-exit server as the Forecast comparison.
Use the four modes below in isolated units on a synthetic test host.
Each invocation holds two connections across all 45 windows.

```sh
set -eu
digest=$(shasum -a 256 "$trial" | cut -d' ' -f1)
for profile in clean weak; do
    for arm in cadence forecast; do
        python3 run_edge_remote.py "$host" "dial-hy2-idle-$profile-$arm" \
            --trial-server "$trial" > "$profile-$arm.jsonl"
    done
    python3 check_forecastsoak.py "$profile" "$profile-cadence.jsonl" \
        "$profile-forecast.jsonl" "$digest" > "$profile.json"
done
```

The first 15 windows follow the regular schedule. Before windows
16–30 add 100, 300 and 480 ms cyclically to the quiet interval
before the next pair of persistent checks. The last 15 windows
return to regular timing. This changes demand timing without
moving scheduled probes inside either active phase. The total
additional quiet time is 4.4 s. The same synthetic users and
processes span all blocks. The blocks are dependent observations.

Reconcile every carried pre-authentication socket with raw listener
counts and the mapped counter. Inspect process descriptors again
after the final 1.5 s drain with both persistent connections still
open. The checker rejects missing or extra windows, misplaced
or out-of-range idle delays, unmatched request series, a final
outstanding spare and an unexpected receive overlay. Use --partial
only for diagnostics with equal prefixes.

### Centering a one-second lease

Build with --pacing --meter --cohort --split-exit. Compare
`dial-hy2-center-clean` and `dial-hy2-center-weak` with
--trial-server. Audit each output with
`python3 check_forecast.py PROFILE FILE SHA256 --center`.
The same binary runs Forecast and Center in AB BA AB order.
Each four-window session adds a pause before windows 2, 3 and 4.
The three pairs rotate 100/300/480, 300/480/100 and 480/100/300 ms.
Both arms in a pair receive the same sequence.

Center remembers up to four preceding gaps of three to sixty
seconds, each following at least eight successful checkouts.
A short or sparse interval resets this history. With at least
two samples it targets the midpoint of the range only when
the spread is at most 800 ms. An outlier remains in the range
until displaced. The 500 ms lead plus measured setup time,
one-second expiry, one-shot timer, separate exit ownership,
authentication and ordinary checkout remain the same.

### Center under sustained weak access

Run `dial-hy2-idle-weak-forecast` and `dial-hy2-idle-weak-center`
with the same Center-enabled trial binary in two fresh isolated
units. Use the 45-window timing and the 1.5 s final drain above.
Run `python3 check_forecastsoak.py weak weak-forecast.jsonl weak-center.jsonl SHA256 --center`.
Do not substitute a Forecast arm from a different binary or pair
a short-session file with a sustained run. The two comparison modes
share the same traffic, timestamp and accounting checks.

### Peer stages under bounded stream refill

Build a fresh pinned server with --pacing --meter --cohort
--split-exit --credit. Run `dial-hy2-stage-clean` and
`dial-hy2-stage-weak` using --trial-server. Validate both files
with `python3 check_stage.py PROFILE FILE SHA256`. The profiles
use Center on separate synthetic exits. Each group of three
sessions uses the same idle shifts as one centered-lease pair.
The arms rotate Base, Glide and Step in ABC BCA CAB order.

All arms advertise 8 MiB. Base keeps that target. Glide and Step
initially refill 704 KiB. After a non-final frame ends at least
128 KiB behind the high-water mark, the next eligible update
changes the refill target once. Glide restores 8 MiB and Step
raises the target to 896 KiB. The normal 25% consumption threshold
then gives Step a nominal 224 KiB update interval. Neither arm
withdraws credit. The update count is local to the receiver.

Capture timestamps for all 72 fresh peer requests per phase
using their synthetic sequence numbers. Validate phase, order of
stage times, head consistency and dispatch-to-reply containment.
Authentication includes time from dispatch through receipt of
the authentication request. It includes access delay and any
exit setup delay. CONNECT, payload and reply measure intervals
after authentication. Method receipt before dispatch indicates
advance preparation. These measurements cannot isolate individual
kernel queues. Compare positions 2–40 separately from the first
open, the complete first 40 and all 72. The paired checker
requires the first 40 positions to overlap payload delivery
in both arms. Replay only complete rotations for reporting.

### Capped recovery on standalone Hysteria2

Build from the pristine module described in [the candidate guide](../../rewrite/core/README.md)
using the native Go 1.27.5 toolchain with race support. This lab binary
can switch between bounded and ceiling. The released candidate does
not implement ceiling. Use the same trial executable for both arms.

```sh
python3 -B tests/rewrite/build_ceiling.py "$src"
python3 -B tests/rewrite/build_ceiling.py "$src" ./ceiling-trial
digest=$(sha256sum ./ceiling-trial | cut -d' ' -f1)
for profile in step weak steady; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-ceiling-$profile" \
        --trial-server ./ceiling-trial > "$profile.jsonl"
    python3 -B tests/rewrite/check_ceiling.py "$profile" "$profile.jsonl" "$digest"
done
```

Set lab to an authorized isolated test host with the stock client. Each
profile runs six independent 40 s trials in AB BA AB order. Both policies
use the Xray setting `60 mbps` (62.91456 decimal Mbps). Ceiling suppresses recovery credit
and probes at least half the remaining gap after two clean intervals.
It limits the pacer's target. Token bucket bursts and buffered application
reads can still exceed that rate over short intervals. Compare median
fastest contiguous 8 MiB delivery and the number of completed 256 KiB
chunks in each first second after capacity returns. The first chunk
may have been partially received before restoration.

### Independent pacing ceiling and recovery step

Use the same pristine source, toolchain and dedicated lab prerequisites
as the capped recovery experiment. These modes require a separate lab
binary. Build on a host with a native C compiler for race tests.

```sh
set -eu
python3 -B tests/rewrite/build_grid.py "$src"
python3 -B tests/rewrite/build_grid.py "$src" ./grid-trial
digest=$(sha256sum ./grid-trial | cut -d' ' -f1)
for profile in step weak steady; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-grid-$profile" \
        --trial-server ./grid-trial > "$profile.jsonl"
    python3 -B tests/rewrite/check_grid.py "$profile" "$profile.jsonl" "$digest"
done
```

Each series has four blocks of four new processes. Within a block all
four combinations occur once. Across the series each combination occurs
once per position and follows each other combination once within blocks.
The first digit in gridXY suppresses credit and thus excess pacing when
set. The second selects the accelerated clean step when set. The arms
00 and 11 correspond to the previous Bounded and Ceiling modes with
measurement added. Keep the stock client and synthetic exit unchanged.

The server records the bytes passed to BrutalSender.OnPacketSent
and highest target in each complete 100 ms bin for 15 seconds from
the first packet. Empty bins are explicit. The checker verifies the
initial target, rejects duplicate request series, checks full-volume
coverage and evaluates windows with a 100 ms stride. The largest excess
is the maximum over contiguous complete bins of sent bytes minus
nominal budget. This does not bound bursts shorter than a bin.
QUIC callback bytes include retransmissions and exclude lower-layer
headers. These values describe sender scheduling and can differ from
physical interface counters and in-order application delivery.

For this pinned Xray, infra/conf/transport_method.go Bandwidth.Bps
parses `60 mbps` as 60 × 1,048,576 / 8 = 7,864,320 bytes/s.
Decimal Mbps are used for the measured results. The nominal sender
target is 62.91456 Mbps and the 125% target is 78.6432 Mbps.
This unit conversion applies to the Xray setting only. Linux netem
and measured application Mbps are still decimal.

### Delivery feedback before large increases

Use the same pristine module, lab host and toolchain as the independent
pacing study. This optional test overlay adds three sender modes and
records the base RTT, smoothed RTT excess, delivered bytes/s, old and
new rate, remembered delivery rate and decision flag. Only relative
timestamps and synthetic traffic measurements leave the fixture.

```sh
set -eu
python3 -B tests/rewrite/build_grid.py --feedback "$src"
python3 -B tests/rewrite/build_grid.py --feedback "$src" ./feedback-trial
digest=$(sha256sum ./feedback-trial | cut -d' ' -f1)
for profile in step weak steady; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-feedback-$profile" \
        --trial-server ./feedback-trial > "$profile.jsonl"
    python3 -B tests/rewrite/check_feedback.py "$profile" "$profile.jsonl" "$digest"
done
```

Each profile rotates three policies through three positions across
three independent blocks. All retain the 125% credit mechanism.
The base arm uses the original Bounded controller. Fast can probe
halfway to nominal after two clean intervals. The feedback arm allows
that larger jump only after delivery reaches both 110% of the latest
congested sample and 95% of the current rate. Without that evidence
it retains the original recovery rule. Inactivity clears the memory.

The checker replays rate transitions from recorded observations.
It distinguishes large jumps during reduced capacity from those
in the first second after restoration using the fixture's measured
change times. Decisions use wall clock samples converted to the runner's
monotonic timeline with an endpoint drift check. The next two decisions
must arrive within 250 ms. Delay is smoothed RTT minus minimum RTT.
It includes effects outside the simulated access queue.

### Reversible one-RTT probe

Use the same dedicated Linux host, pristine Xray module and toolchain
as the feedback series. The overlay is only included with --probe.

```sh
set -eu
python3 -B tests/rewrite/build_grid.py --probe "$src"
python3 -B tests/rewrite/build_grid.py --probe "$src" ./pulse-trial
digest=$(sha256sum ./pulse-trial | cut -d' ' -f1)
for profile in step weak steady; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-rttprobe-$profile" \
        --trial-server ./pulse-trial > "$profile.jsonl"
    python3 -B tests/rewrite/check_rttprobe.py "$profile" "$profile.jsonl" "$digest"
done
```

The baseline uses Bounded with the same sender meter and decision log.
After a clean sample below two thirds of nominal, the treatment raises
the pacing target for one minimum RTT. It preserves the flight limit.
The planned excess is bounded by 12.5% of one RTT of traffic at the
current rate, four milliseconds at that rate, and 16 KiB. The first
send callback at or after the deadline restores the prior target. The
next complete observation can allow a larger increase if two minimum
RTTs elapsed, delivery reached 102% of the unprobed rate and delay
stayed below the greater of 2 ms and one twenty-fourth of minimum RTT.

The checker reconstructs the rate transitions, start and stop pairs,
confirmation decisions and planned budgets. Observed excess is the
QUIC sender's callback bytes through the stopping packet minus the
pre-probe rate multiplied by elapsed time. This estimate includes
scheduling bursts, retransmissions and the final packet. It can be
negative and does not isolate additional bytes caused by the change.

### Delivery threshold under shifted restorations

Use the same dedicated host and pinned module as the one-RTT probe.
The --threshold lab build includes Bounded (rttbase), the 102% rule
(rttprobe) and a 101% rule (rttloose). The threshold is relative
to the current reduced target, before the temporary probe increment.
All other tests and the existing 125% recovery credit are unchanged.

```sh
set -eu
python3 -B tests/rewrite/build_grid.py --threshold "$src"
python3 -B tests/rewrite/build_grid.py --threshold "$src" ./threshold-trial
digest=$(sha256sum ./threshold-trial | cut -d' ' -f1)
for profile in step early late early-weak late-weak; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-threshold-$profile" \
        --trial-server ./threshold-trial > "$profile.jsonl"
    python3 -B tests/rewrite/check_threshold.py "$profile" "$profile.jsonl" "$digest"
done
```

Each series rotates three modes through three positions in three blocks.
The two reductions still begin at 2 and 6 seconds. Only the restorations
at 4 and 8 seconds move by minus or plus 250 ms. Weak adds 0.25% access
loss per direction. The checker verifies actual change times, replays
each decision and counts restorations followed by an accepted probe
within one second, including probes started just before restoration.
A crossing is any observation touching the actual change command.
Phase P95 uses the shifted scheduled boundaries. Compare arms within
a profile because the duration of reduced capacity changes by design.

### Align stream delivery to restoration decisions

Use the same pinned Xray module and isolated host as the delivery
threshold experiment. Run with Go 1.27.5, Python 3.10+ and native race
support. The build makes temporary copies of Xray and its pinned
apernet/quic-go module and checks the two QUIC source files it edits.
The targeted race run covers the added milestone test and the sender
tests. It does not run the upstream QUIC test suite.

```sh
set -eu
python3 -B tests/rewrite/build_timeline.py "$src"
python3 -B tests/rewrite/build_timeline.py "$src" ./timeline-trial
digest=$(sha256sum ./timeline-trial | cut -d' ' -f1)
for profile in step early-weak late-weak; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-timeline-$profile" \
        --trial-server ./timeline-trial > "$profile.jsonl"
    python3 -B tests/rewrite/check_timeline.py "$profile" "$profile.jsonl" "$digest"
done
```

The client and server both use the measured binary. The client keeps
the original congestion control. The sender marks each 64 KiB offset
when first selecting new stream bytes for framing. The receiver marks
the first frame covering the offset, the first missing range moving
past it, and the stream read cursor reaching it. Per-stream buffers
deduplicate retransmissions. Only a stream reaching 64 MiB writes
its offset arrays to the temporary directory. No payload is logged.
Go wall timestamps are converted to relative offsets with a Python
wall-to-monotonic sample. The runner checks drift over the window.

The synthetic origin and reader also mark 256 KiB payload completions.
These boundaries differ slightly from the QUIC offsets because the
stream includes a response header. Source lead includes buffering
and backpressure. The final read interval includes header skew and
payload verification. Neither is a pure socket latency measurement.

A sustained interval completes when two adjacent 768 KiB ranges,
both wholly in the first second after restoration, each cover at
least 95% of the nominal 62.91456 Mbps. Missing measurements stay
missing. Compare counts and matched byte totals alongside these times.

### QUIC loss and retry timing

Use the same pinned source, disposable build and isolated lab as the
offset timeline above. Start with new output paths.

```sh
set -eu
python3 -B tests/rewrite/build_timeline.py --retry "$src"
python3 -B tests/rewrite/build_timeline.py --retry "$src" ./retry-trial
digest=$(sha256sum ./retry-trial | cut -d' ' -f1)
for profile in step early-weak late-weak; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-retransmit-$profile" --trial-server ./retry-trial > "$profile.jsonl"
    python3 -B tests/rewrite/check_retransmit.py "$profile" "$profile.jsonl" "$digest" > "$profile.json"
done
```

The optional overlay records stream byte ranges and callback times
on both endpoints without payload. The sender retains the last 4096
frame selections per stream. The checker requires exact coverage of
an observed gap by lost frames and by corresponding retry and arrival
fragments. Ambiguous or incomplete joins stay out of timing estimates.
The last arriving fragment defines closure. Selection precedes actual
transmission and a loss callback need not mean a physical packet drop.
Use only on the single lab host with a common clock. Discard the test
executables to remove recording.

### Standalone HY2 with an unmodified Mihomo client

Use the standalone candidate from rewrite/core. Both executable paths
below are local Linux amd64 files. For this study the official
mihomo-linux-amd64-v1.19.33.gz has SHA-256
132f6f3edf9a65e62f04853aed3358472e0b2b7666daa8419edfa2ddf5bb6323.
Verify before decompressing. Run against an isolated lab host only.

```sh
set -eu
server=$(sha256sum ./xray | cut -d' ' -f1)
client=$(sha256sum ./mihomo | cut -d' ' -f1)
for p in step weak steady stock bounded; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-mihomo-$p" \
        --trial-server ./xray --mihomo ./mihomo --xray "$remote_xray" > "$p.jsonl"
    python3 -B tests/rewrite/check_wave.py "core-$p" "$p.jsonl" "$server" \
        --mihomo-digest "$client" > "$p.json"
done
```

The first three profiles create six new processes per side in AB BA AB
order. The last two each keep one session for 45 windows. A leaves
XCLI_HY2_PACING unset. B enables bounded on the server only. Time
includes the local SOCKS handshake on each fresh request. The client
uses a synthetic localhost identity, certificate verification, and one
MATCH rule sending every request to the Hysteria2 fixture. No live
profile is imported. The checker rejects missing or mixed client hashes.
Discard temporary binaries to remove the experiment.

### Mihomo weak upload schedule

Use the same standalone binaries and digest variables as above.
Keep the 250 ms heartbeat schedule, 40 s window, 64 MiB transfers,
and access loss of 0.25% per direction. Only the upload worker waits.
Its start must be within 100 ms of the requested offset. The checker
excludes this artificial delay from upload goodput, first byte and
duration, and pre-upload heartbeats from the active sample.

```sh
set -eu
for p in now-weak plus3-weak plus7-weak cycle-stock cycle-bounded; do
    mode=weak
    shift=0
    case "$p" in
        plus3-weak) shift=3 ;;
        plus7-weak) shift=7 ;;
        cycle-*) mode=$p ;;
    esac
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-mihomo-$p" \
        --trial-server ./xray --mihomo ./mihomo --xray "$remote_xray" > "$p.jsonl"
    python3 -B tests/rewrite/check_wave.py "core-$mode" "$p.jsonl" "$server" \
        --mihomo-digest "$client" --upload-shift "$shift" > "$p.json"
done
```

The first three commands use AB BA AB at second 20, 23 or 27.
Each cycle command runs one controller on a continuous session for
45 windows. The nine offsets 0,0,3,0,7,3,3,7,7 repeat five times.
Each ordered transition occurs once per cyclic block, except the
final wrap which is absent. Both modes see the same order without
matched loss seeds. No client timing, queue or routing changes persist.

### Delivery-gated recovery with Mihomo

Use the same lab, Mihomo binary, pinned Xray source and local toolchain
as the standalone comparison. The temporary Lift build changes both
pacing and flight capacity only after confirmed elevated delivery.
Its upper target is 140% of nominal. Do not use with a hard rate cap.

```sh
set -eu
python3 -B tests/rewrite/build_lift.py "$src"
python3 -B tests/rewrite/build_lift.py "$src" ./lift
server=$(sha256sum ./lift | cut -d' ' -f1)
client=$(sha256sum ./mihomo | cut -d' ' -f1)
for p in lift-step lift-weak lift-steady; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-mihomo-$p" \
        --trial-server ./lift --mihomo ./mihomo --xray "$remote_xray" > "$p.jsonl"
    python3 -B tests/rewrite/check_wave.py "core-${p%-step}" "$p.jsonl" "$server" \
        --mihomo-digest "$client" > "$p.json"
done
```

Each series runs Bounded and Lift in AB BA AB order. After validation,
check_delivery.delivery(row) measures first completion of each successive
256 KiB at the client. Fixed times count only complete chunks. Completion
times start at the phase origin and include setup. Maximum gaps exclude
setup and the first chunk. Compare entire transfers alongside byte ranges.
Discard the trial executable to remove the experiment.

### Fixed pacing with two recovery flight limits

From the same environment and pinned inputs as the Lift trial, run

```sh
set -eu
python3 -B tests/rewrite/build_lift.py --caps "$src"
python3 -B tests/rewrite/build_lift.py --caps "$src" ./cap-trial
server=$(sha256sum ./cap-trial | cut -d' ' -f1)
client=$(sha256sum ./mihomo | cut -d' ' -f1)
for p in cap-step cap-weak cap-steady; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-mihomo-$p" \
        --trial-server ./cap-trial --mihomo ./mihomo --xray "$remote_xray" > "$p.jsonl"
    python3 -B tests/rewrite/check_flightcap.py "$p" "$p.jsonl" "$server" "$client" > "$p.json"
done
```

Each group rotates Bounded, Lift and Lift125 through all three
positions. Both Lift policies can target 140% of nominal pacing.
Lift125 keeps the 125% nominal flight limit at minimum RTT during
that phase. Lift allows 140%. The trial writes one small local file
on the first elevated window calculation per connection. The marker
confirms entry into that branch, without measuring duration or bytes
in flight. The checker requires a marker for both Lift policies on
variable bandwidth. The original build without --caps is unchanged.
Discard all temporary executables after testing.

### QUIC activation scheduling

Use the same pristine Xray module, lab host and original Mihomo as
the previous standalone study. Both arms keep Bounded pacing.

```sh
set -eu
python3 -B tests/rewrite/build_turn.py "$src"
python3 -B tests/rewrite/build_turn.py "$src" ./turn-trial
server=$(sha256sum ./turn-trial | cut -d' ' -f1)
client=$(sha256sum ./mihomo | cut -d' ' -f1)
for p in turn-step turn-early-weak turn-late-weak; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-mihomo-$p" \
        --trial-server ./turn-trial --mihomo ./mihomo --xray "$remote_xray" > "$p.jsonl"
    python3 -B tests/rewrite/check_turn.py "$p" "$p.jsonl" "$server" "$client" > "$p.json"
done
```

FIFO uses the ordinary stream queue. First gives a newly active stream
one priority dequeue when backlog exists, then requires one regular
dequeue. Both paths record activation to first dequeue completion for
nonempty frames starting below 64 KiB, including reactivation.
The sample excludes lock acquisition before insertion, transmission
and downstream delay. A queue entry can be stale. No application bytes
or stream identities are logged. The trace flushes once on selecting
64 MiB. The weak trials shift the second drop and restoration together
by minus or plus 250 ms. Discard the temporary build after the study.

### Standalone HY2 and fixed SOCKS Fast Open

Use the same standalone Bounded executable and unmodified Mihomo paths
and digests as in the standalone HY2 comparison. Use a lab Linux host
supporting isolated network namespaces and per-namespace Fast Open.

```sh
set -eu
for p in tfo-step tfo-weak tfo-steady tfo-fallback-weak; do
    python3 -B tests/rewrite/run_edge_remote.py "$lab" "dial-hy2-mihomo-$p" \
        --trial-server ./xray --mihomo ./mihomo --xray "$remote_xray" > "$p.jsonl"
    python3 -B tests/rewrite/check_mihomo_tfo.py "$p" "$p.jsonl" "$server" "$client" > "$p.json"
done
```

The listener enables TCP Fast Open except in fallback. AB BA AB
toggles only the fixed outbound's tcpFastOpen option via the config
generator. Both sides use separate namespace-local access and exit
addresses. The first persistent exchange runs before the load clock
and primes the TCP path. Check its kernel counts separately from the
74 following connections. Each accepted request still goes through
method selection, independent authentication and CONNECT. The private
network disappears when the unit exits. Discard candidate configs
to revert. No provider capability or path behavior can be inferred.

To count only candidate-compatible SOCKS configurations on disk,
run `python3 -B rewrite/deploy/fast_open.py core.json --summary`.
This reads one file without writing configurations, dialing providers
or listing addresses or users. Eligibility describes the shape of the
configuration. It does not demonstrate Fast Open support or that TCP
metrics are available on the live path.

### Dual HY2 listener competition on one simulated access link

From the repository root, on an isolated Linux arm64 machine, use Go 1.27.5,
a native C compiler for race tests, Python 3.13 and OpenSSL. Set XRAY_SOURCE to the pinned Xray module specified
in [the scoped core build](../../rewrite/core/README.md). OUT must exist,
with no previous baseline or floor subdirectory. No root privileges or
external connections are needed during the trial. Use the same CPU budget
for both builds. Lab binaries include Go symbols.

```sh
set -eu
python3 -B tests/rewrite/build_hy2_fair.py "$XRAY_SOURCE" "$OUT/baseline" --arch arm64
python3 -B tests/rewrite/build_hy2_fair.py "$XRAY_SOURCE" "$OUT/floor" --arch arm64 --floor
cmp "$OUT/baseline/stock" "$OUT/floor/stock"
python3 -B tests/rewrite/test_hy2_fair.py
python3 -B tests/rewrite/hy2_fair.py "$OUT/baseline/stock" "$OUT/baseline/candidate" \
    --compare "$OUT/floor/candidate" off both 0 1 1 0 both off off both 0 1 > "$OUT/fair.jsonl"
python3 -B tests/rewrite/check_hy2_fair.py --compare "$OUT/fair.jsonl"
```

Each build tests the nominal window, low rate, capped RTT and unchanged
control listener under the race detector. Each adjacent pair runs two fresh
server processes in alternating build
order. Each server has two force-brutal 60 Mbps HY2 listeners with distinct
random test accounts. Each unmodified Xray client uses one listener.
Off uses the original sender on both ports, both selects Bounded globally,
0 or 1 selects only that client's listener. The floor build adds a minimum
flight allowance at the existing 10% pacing floor for one smoothed RTT
capped at four minimum RTTs. It does not change pacing or stock mode.

An in-process UDP forwarder schedules packets in a common FIFO per
direction. Each direction adds 20 ms propagation and charges 28 bytes of
IPv4/UDP overhead per datagram. At arrival, service is 40 Mbps, except
downstream at seconds 1–4 where it is 16 Mbps. Queued service keeps its
original duration. Arrivals requiring more than 105 ms of queued service
including the incoming packet are dropped. The SOCKS fixture terminates
locally with no added exit delay. No random loss, provider, real accounts
or Internet destinations are involved.

Two 12 MiB downloads use indexed 64 KiB chunks. Each client schedules 40
fresh 16-byte echoes at 125 ms intervals on the warm transport. Timing
includes dispatch delay and stops on the first byte. All remaining bytes
must match. The checker counts short first reads separately from failed
requests. For additional close-order testing, use --paired instead of
--compare and omit the second candidate path in the runner, then pass
--paired to the checker. This alternates immediate exit close and waiting
for client close after the echo.

Share uses complete chunks delivered before or at the earlier of 5 seconds
and either download completing. Jain index is computed on those counts.
Goodput uses both full downloads and the later completion. Stall is the
largest gap between successive chunk completions including startup.
CPU seconds and sampled aggregate RSS cover the server and both clients,
excluding the Python harness. The checker rejects a shaper P99 scheduling
lag of 5 ms or more, or individual probe dispatch delays of 50 ms or more.

### HY2 interactive user competing with one download

Use the stock client and scoped candidate from the preceding Linux arm64
baseline build. The same offline dual-listener setup now has only one
12 MiB download. Both users continue issuing 40 echoes. Off leaves both
senders stock. Bulk and light enable only the downloader's or interactive
user's listener respectively. Both selects both. Three rounds swap the
download port, reverse mode order and alternate queue order within pairs.

```sh
set -eu
python3 -B tests/rewrite/test_hy2_fair.py
python3 -B tests/rewrite/test_hy2_interactive.py
python3 -B tests/rewrite/hy2_interactive.py "$OUT/baseline/stock" "$OUT/baseline/candidate" > "$OUT/interactive.jsonl"
python3 -B tests/rewrite/check_hy2_interactive.py "$OUT/interactive.jsonl"
```

The FIFO arm uses the original scheduler. The fair arm changes downstream
only. It queues separately by test client, using the lowest virtual finish
time among waiting heads. Each packet adds its full service cost to its
flow's last pending finish or the current virtual time. Over 105 ms of
aggregate work, including unfinished service, evict from the tail of the
largest waiting workload. The packet currently transmitting always finishes.
Propagation and serialization are unchanged. The comparison therefore
includes scheduling and admission together. It represents a controllable
access bottleneck, not a queue installed by Xray or a host kernel qdisc.

Use the first 32 scheduled probes per user (0 through 3.875 seconds),
before either profile can finish the transfer. Check integrity and count
failures on all 40. Pooled P50/P95/P99 use nearest rank over successful
measurements including dispatch lag. The per-trial P95 list retains run
order. Rates use completed payload through the last chunk, including
startup. CPU, peak RSS, and total downstream drops are medians of three
trials. Interactive drops are summed over all three. The UDP forwarder
only counts its own discards. Discard the fixture to remove all shaping.

If a timing gate fails, keep the original file and repeat both arms of
every rejected pair in ascending order. For example, for pairs 7 and 8,
append `--pair 7 --pair 8` to the runner, write to a separate file and
supply that file to the checker with `--retry`. The checker accepts only
pairs rejected for timing, matches listener roles, queue order and binary
digests, and applies all original thresholds again. Keep both files.
For another timing rejection, repeat only the remaining failing pairs
and append another --retry in chronological order. Each retry must replace
all and only the remaining timing failures before the final validation.

### Recovery with a remembered delivery rate

Use the same offline Linux arm64 dual-listener setup as the interactive
test. Only one user downloads. Both use Bounded. The access queue stays
FIFO. Build from the same pinned module with a native race toolchain.
The earlier baseline directory must exist. Use fresh variant directories.

```sh
set -eu
for variant in recall confirm; do
    python3 -B tests/rewrite/build_hy2_fair.py "$XRAY_SOURCE" "$OUT/$variant" --arch arm64 "--$variant"
    cmp "$OUT/$variant/stock" "$OUT/baseline/stock"
    python3 -B tests/rewrite/hy2_recovery_pair.py "$OUT/baseline/stock" "$OUT/baseline/candidate" \
        "$OUT/$variant/candidate" > "$OUT/$variant.jsonl"
    python3 -B tests/rewrite/check_hy2_recovery_pair.py "$OUT/$variant.jsonl"
done
```

The early and late profiles drop from 40 to 16 Mbps at second 1 and
restore 40 at second 2.5 or 4. Hold stays at 16 through the transfer.
Steady stays at 40. Each mode uses three independent alternating pairs.
The downloading user swaps ports across repeats. Each transfer delivers
192 indexed chunks of 64 KiB. Both users schedule 40 checked echoes
from 0 through 4.875 s. All enter the latency summary, including any
after download completion. The first percentile triple corresponds
to the downloading user, the second to the other user. Compare byte
counts by elapsed time at restoration and in the next 250 ms. No
trigger receives the link schedule or a topology hint.

The additional window and controller race tests run before building.
Only experiment binaries log probe counts, at most once per second
per active controller during continuous traffic. Counts cover both
connections, without identifiers. The existing 5 ms shaper and 50 ms
dispatch thresholds still apply. Use --pair N on the runner to
repeat both arms of each timing rejection. Pass additional JSONL
files to the checker in retry order. Each must cover precisely all
then-failing pairs in ascending order. Each profile order is checked
against the same server and stock client hashes.

### Continuous scoped HY2 sender comparison

Use the Linux arm64 baseline pair from the shared-FIFO build. Run
one copy per arm in separate offline Linux containers with only
loopback, a read-only copy of the scripts and binaries, a writable
temporary directory, Python 3.13 and OpenSSL. The two arms use separate
queues and independent processes on one physical host. Run the following
command once per container, capturing stdout on the host. Set MODE to
stock or bounded. Use --smoke only for a one-window functional check.

```sh
python3 -B tests/rewrite/hy2_scoped_soak.py "$OUT/baseline/stock" "$OUT/baseline/candidate" "$MODE"
```

The scoped candidate serves both modes. Stock omits optimization and
bounded selects the single local UDP listener by its configured port.
The client always uses the unmodified binary. A persistent stream opens
before the timer, exchanges an indexed token every half second and
checks one final reply after 1,800 seconds. A new UDP source, failed
heartbeat, process exit, wrong policy marker, failed upload acknowledgement,
or missing or corrupt payload invalidates the run. Short-request failures
are counted separately. The initial sample times the first sentinel
exchange after connecting to the local TCP listener.

Each 30 s window drops the shared simulation's downstream from 40 to
16 Mbps during seconds 1 through 4. There is only one client per arm.
A 12 MiB indexed download starts at second 0. A 12 MiB indexed upload
starts at second 10 and completion requires a fixture acknowledgement.
The fixture uses no Internet route and adds no SOCKS provider RTT. The
downstream probe schedule is 40 fresh streams at 125 ms intervals from
zero. The upstream schedule is 20 at 250 ms intervals from second 10.
These intervals include any post-transfer idle time. Probe timing includes
dispatch lag and local open. Only the first byte is timed and the entire
token must match. Report heartbeat times both from scheduled dispatch
and from the actual write. A delayed sequential heartbeat can delay the
next, so these distributions answer different questions.

```sh
python3 -B tests/rewrite/test_hy2_scoped_soak.py
python3 -B tests/rewrite/check_hy2_scoped_soak.py stock.jsonl bounded.jsonl
```

Check the complete series including timing outliers. As a sensitivity
check also compare the matched window indices where both arms meet
the pre-existing shaper P99 below 5 ms and probe dispatch below 50 ms.
No window replacements or reconnects are allowed. The original run included executable
hashing in the timer. New runs finish hashing before the first window. Per-process
CPU deltas and RSS pairs list server then client. RSS peaks are sampled
at about 50 ms intervals and end-of-window RSS is taken after the last
scheduled heartbeat. The CPU samples exclude the harness and small gaps
at window boundaries. Report sums of simulated discards in up/down order.
Stop the temporary processes to remove all traffic and shaping.

### Locating HY2 upload gaps

Use the same offline binaries, isolated links and synthetic targets as in
the continuous run. For an eight-window diagnostic run, pass
`--trace-windows 8` to both runners and to the paired checker. The default
checker still requires 60 windows. For independent runs with client
phase diagnostics, start two offline Linux containers. In one execute
the loop below, in the other use the reverse mode choices for each slot.
For a second series use offset 9 and interchange the container roles.

```sh
for m in stock bounded stock; do
  HYSTERIA_BBR_DEBUG=1 python3 -B tests/rewrite/hy2_scoped_soak.py \
    /lab/stock /lab/candidate "$m" --smoke --upload-offset 10 || exit 1
done > phase-a.jsonl
# After collecting both containers at both offsets
python3 -B tests/rewrite/check_hy2_upload_phases.py stock 10 phase-a.jsonl phase-b.jsonl
python3 -B tests/rewrite/check_hy2_upload_phases.py bounded 9 offset-a.jsonl offset-b.jsonl
```

The offset shifts the upload and its associated probes together. All
timestamps are relative to scheduled upload start. The ms vector contains
dispatch, opcode write completion, final client write completion, exit
opcode read, first 64 KiB, first MiB, complete payload, remaining time
to client completion, total, and maximum exit block gap. Block numbers
start at one. The remaining time includes socket teardown. The exit
checks each block before timestamping it. The largest gap includes the
initial block but excludes waiting for the opcode. Polling client output
every 5 ms gives observed phase boundaries, subject to scheduling delay.
Only intervals ending in a recorded phase transition contribute to overlap.
No packet payloads, real endpoints or raw client logs are exported.

### HY2 client minimum RTT expiry

Use the pinned Go module and Go 1.27.5 from the scoped sender procedure.
The diagnostic build copies the source and overlays the BBR sender only.
This build targets Linux arm64 and is for synthetic tests only.

```sh
python3 -B tests/rewrite/build_hy2_bbr_trace.py "$src" ./trace
python3 -B tests/rewrite/test_hy2_minimum.py
```

Follow the fresh-process phase comparison above with /lab/trace as
the client. Use offsets 10 and 13, reversing the initial roles for 13.
Run an additional pair of three-session loops at 13 using /lab/stock.
Keep the same server, shaper, payloads and heartbeat schedule. Run the
following checks against unedited stdout from each container.

```sh
python3 -B tests/rewrite/check_hy2_minimum.py min-10a.jsonl min-10b.jsonl min-13a.jsonl min-13b.jsonl
python3 -B tests/rewrite/check_hy2_upload_phases.py bounded 13 min-orig13a.jsonl min-orig13b.jsonl
```

The optional minimum array records Linux monotonic time relative to
window start in seconds, event name, internal timestamp age in ns,
previous minimum and incoming sample in ns, expiry flag and exit from
quiescence flag. Entry/exit records use zero sample. A new lower sample
restarts the ten-second clock. Expiry requires a subsequent valid sample
strictly after the deadline. A sender exiting quiescence can update the
minimum without entering PROBE_RTT. Phase exit also refreshes the clock.
The reported due time extrapolates the last pre-upload reset only.
Later samples can invalidate that projection. Read intervals directly
for observed transitions. Minimum events come from the diagnostic
client only. Neither debug logging nor this overlay is for deployment.

### Randomized upload pairs and server recovery

Use three separate offline arm64 Linux containers on a local host.
In each, run one group (0, 1 or 2) with the original client, scoped
candidate and no debug flags. Save stdout to random-0.jsonl through
random-2.jsonl. Python 3.13, seed 20261214. The schedule shuffles
one offset per group from each of 7–9, 10–12 and 13–15 seconds, then
shuffles order within groups. Each offset gets one fresh matched pair,
alternating which mode starts. Upload probes follow the upload. The
other load is unchanged from the continuous runner. Each trial lasts
30 seconds and requires a new session, final echo and policy check.

```sh
python3 -B tests/rewrite/hy2_offset_pairs.py /lab/stock /lab/candidate 20261214 "$group"
python3 -B tests/rewrite/check_hy2_offset_pairs.py 20261214 random-0.jsonl random-1.jsonl random-2.jsonl
python3 -B tests/rewrite/test_hy2_offset_pairs.py
```

Paired rows always list stock then Bounded. Blocks count completed 64 KiB
reads at seconds 1, 2, 3, 4, 4.25 and 4.5. The checker retains all pairs
and separately shows those meeting both timing limits. The sign count
enumerates flips of the measured upload completion differences in
microseconds. These are descriptive because groups share a host and
the starting mode alternates deterministically.

For decision traces, build a separate diagnostic server from the same
verified source. In a fourth offline container use its stock and
candidate binaries. Keep these three windows separate from paired data.

```sh
python3 -B tests/rewrite/build_hy2_fair.py "$src" ./rate --arch arm64 --trace-rate
python3 -B tests/rewrite/hy2_scoped_soak.py /lab/stock /lab/candidate bounded --trace-windows 3 > rate-control.jsonl
python3 -B tests/rewrite/check_hy2_rate.py rate-control.jsonl
```

The trace records window-relative monotonic seconds, ACK observation
duration, minimum and smoothed RTT in ns, old rate, acknowledged rate
and new base rate in bytes/s for intervals passing the controller's
minimum-volume check. Threshold times are ms since simulated recovery
at second 4, restricted to observations before the last download read.
Null means no such observation. Delivery counts QUIC-acknowledged bytes
and differs from application payload. Diagnostic logging adds overhead.

### Probing with spare HY2 flight capacity

Use the verified source and toolchain for the earlier recovery pairs.
Build a normal scoped control and two separate lab overlays. Verify
TestHeadroom ran in each build and TestTailSample ran for the latter.

```sh
python3 -B tests/rewrite/build_hy2_fair.py "$src" ./control --arch arm64
python3 -B tests/rewrite/build_hy2_fair.py "$src" ./headroom --arch arm64 --headroom
python3 -B tests/rewrite/build_hy2_fair.py "$src" ./tail --arch arm64 --tail
```

For each experiment mount the original client at /lab/stock, the
control candidate at /lab/baseline and the experiment at /lab/candidate.
Keep experiments separate. Run each group in an offline arm64 Linux
container. Groups 0, 1, 2 respectively use pair numbers 1–4, 5–8 and
9–12. Run the three groups concurrently, retaining stdout separately.

```sh
python3 -B tests/rewrite/hy2_recovery_pair.py /lab/stock /lab/baseline /lab/candidate \
    --pair 1 --pair 2 --pair 3 --pair 4 > group-0.jsonl
# After collecting the other two groups in the same way
cat group-0.jsonl group-1.jsonl group-2.jsonl > runs.jsonl
python3 -B tests/rewrite/check_hy2_recovery_pair.py runs.jsonl
```

If the shaper or dispatch timing check fails, rerun every affected
pair in the original order and append the retry file as an argument
to the checker. Keep the originals. Steps count probe launches and
commits count additional growth decisions across both listeners.
The diagnostic prints are local to the experimental overlay. Neither
build changes the shipped sender or any existing deployment.

For the third series substitute `--backoff` for `--tail` in a fresh
output directory and verify both TestTailSample and TestProbeBackoff.
This variant keeps the second sampling method. An unconfirmed attempt
postpones the next eligible probe by 4, 8 or 16 controller intervals
after evaluation, capped at 16. Confirmation returns the cooldown to
two intervals after evaluation. An idle reset forgets the failure count.

### HY2 recovery from acknowledged traffic

Follow the preceding spare-flight comparison with two new mutually
exclusive variants. Keep the original scoped sender as baseline.

```sh
python3 -B tests/rewrite/build_hy2_fair.py "$src" ./relief --arch arm64 --relief
python3 -B tests/rewrite/build_hy2_fair.py "$src" ./dual --arch arm64 --dual
```

The builder checks that TestRelief ran, and also TestTwoSamples for
dual. Run pairs 1–4, 5–8 and 9–12 in three offline containers for relief.
Run pairs 1–6 and 7–12 in two containers for dual. Within each study
concatenate JSONL in pair order. Use the same recovery checker including
timing retries. The relief array records seconds since trial start
on Linux CLOCK_MONOTONIC, minimum RTT and smoothed excess delay in ns,
then the congestion reference rate, delivery rate, previous rate,
total step and extra step in bytes/s. It combines both listeners.
Compare event times to 2.5 and 4 seconds for early and late. On hold
all events precede restoration. These timestamps are taken during the
control decision and are distinct from application delivery times.
Look at each matched control separately. No debug or test binary is
needed on the production host.

### Repeated HY2 bandwidth recovery on one stream

Follow the single-sample relief build above. Use its unmodified stock
client, normal scoped control and relief server. In three local offline
Linux arm64 containers run the following with rep equal to 0, 1 and 2.
Do not mix the two server builds in one trial.

```sh
python3 -B tests/rewrite/hy2_cycles.py /lab/stock /lab/baseline /lab/candidate "$rep" cycles hold > "cycles-$rep.jsonl"
# Collect each container's stdout in repetition order
cat cycles-0.jsonl cycles-1.jsonl cycles-2.jsonl > cycles.jsonl
python3 -B tests/rewrite/test_hy2_cycles.py
python3 -B tests/rewrite/check_hy2_cycles.py cycles.jsonl
```

Each arm starts fresh, then checks 1,152 consecutive indexed 64 KiB
blocks on a single stream. Two distinct clients each launch 160 new
16-byte echo streams at 125 ms intervals through second 19.875. The
server selector and synthetic exit match the shorter experiments.
The simulator charges each downstream datagram at arrival using 16 Mbps
in [1,3), [5,8), [10,11.5) and [13,16.5), otherwise 40 Mbps. Hold
keeps 16 Mbps from second 1. Upstream stays at 40 Mbps. A changed client
UDP address aborts the run. All clocks use the container's monotonic
time. Probes cover the common first 20 seconds only.

Report full-payload aggregate Mbps and paired changes. Count fully
checked blocks in (start,end] without interpolation. Compare each
low interval and each first second after restoration. Hold uses those
same clock intervals without recovery. Growth times are ms within
each one-second window. A trial with shaper P99 at least 5 ms or probe
dispatch at least 50 ms requires a fresh matched pair. Rerun the same
rep with just the affected profiles, concatenate in original order,
and append the replacement file to the checker. Preserve every attempt.

For a separate guarded series, replace `--relief` with `--guarded` in
the candidate build. Require both TestRelief and TestGuarded in the
race test log. Keep the same scoped control and rerun all pairs.
The guarded reference is the higher of delivery and base pacing rate
at the pressure observation, capped at 125% of that delivery. All
subsequent growth conditions use that reference. Neither controller
has access to the simulator schedule. Aggregate low_blocks and
recovery_blocks are sums over the four cycle windows using the same
clock in both profiles, including hold where there is no actual
restoration. These counts describe the common first 20 seconds.

### Flight limits at sudden capacity cuts

Use the repeated 72 MiB procedure and its fixed seeds (repetition IDs)
with `--drain` or `--reserve` in place of `--relief`. Use the original
scoped controller for every baseline. The Go race checks cover the
untouched control port, nominal and low rates, exact RTT threshold,
restoration and reserve plateau. Compare each series separately.

```sh
python3 -B tests/rewrite/test_hy2_drain.py
python3 -B tests/rewrite/check_hy2_drain.py runs.jsonl
```

The checker accepts additional files of complete timing retries, in
order, as for the cycle checker. It verifies queue and payload totals.
For scheduled downstream links the simulator now emits nonempty
10 ms bins of index, offered bytes including 28 bytes per datagram,
maximum admitted queue service in microseconds including the arriving
packet, and discarded datagrams. Service time excludes the extra
20 ms propagation. A bin containing solely drops has a zero admitted
peak. Queue depth is measured at admission, not on a fixed timer.
For each capacity reduction report the first 60 ms offered rate,
the maximum admitted service time within 500 ms, number of bins
reaching 80 ms and first such bin. Report all drop bins separately.
A bin timestamp is its left edge. The sender has no schedule access.
The shaper P99 limit still applies with telemetry active.

For a steady control with the same two builds, also collect pairs 4,
8 and 12 from the 12 MiB recovery runner. These use constant 40 Mbps
without the scheduled-link bins. Include the output via the optional
`--steady` argument. The checker requires the same three hashes and
compares steady only within its own matched group.

```sh
python3 -B tests/rewrite/hy2_recovery_pair.py /lab/stock /lab/baseline /lab/candidate \
    --pair 4 --pair 8 --pair 12 > steady.jsonl
python3 -B tests/rewrite/check_hy2_drain.py runs.jsonl --steady steady.jsonl
```

### Three HY2 senders sharing one synthetic bottleneck

From repository root use Go 1.27.5 and the pinned Xray source directory
in $src from rewrite/core/README.md. Build on Linux arm64. Run the trials
offline with Python 3.13 and OpenSSL. Each repetition may run in a
separate container with its own loopback. Concatenate in rep order.

```sh
set -eu
python3 -B tests/rewrite/build_hy2_fair.py "$src" base --arch arm64
python3 -B tests/rewrite/build_hy2_fair.py "$src" reserve --arch arm64 --reserve
cmp base/stock reserve/stock
for i in 0 1 2
do
  python3 -B tests/rewrite/hy2_threeway.py base/stock base/candidate reserve/candidate "$i" step far loss near > "rep$i.jsonl"
done
cat rep0.jsonl rep1.jsonl rep2.jsonl > threeway.jsonl
python3 -B tests/rewrite/check_hy2_threeway.py threeway.jsonl
```

[Results and limitations](forwarding-hy2-threeway-20261214.md).

### Conditional one-RTT growth on Reserve

Use the pinned source and Linux arm64 Go environment from the preceding
three-sender experiment. Start with fresh output directories. The first
server is Reserve from 171a070, the second adds only the partial ACK
window experiment. Clients are stock in every trial.

```sh
set -eu
python3 -B tests/rewrite/build_hy2_fair.py "$src" reserve --arch arm64 --reserve
python3 -B tests/rewrite/build_hy2_fair.py "$src" short --arch arm64 --short-ack
cmp reserve/stock short/stock
python3 -B tests/rewrite/hy2_recovery_pair.py reserve/stock reserve/candidate short/candidate > short.jsonl
python3 -B tests/rewrite/check_hy2_recovery_pair.py short.jsonl
```

The recorded run split pairs 1–6 and 7–12 into two offline containers
with repeated `--pair N` arguments and concatenated in order. To analyze
in-order progress from a separate 30-minute 40/16/40 run, use
`python3 -B tests/rewrite/check_hy2_download_phases.py stock.jsonl bounded.jsonl`.
Inputs must use the original 12 MiB payload and second-10 upload offset.
Columns are completed MiB in (0,1], (1,4], (4,4.25] and the remainder.
These are receiver observations. Reassembly can release earlier packets
after a gap and inflate apparent rates within a phase.

### HY2 ACK, flight and ordered-read alignment

Use the pinned Xray module, Go 1.27.5 and offline Linux arm64 runtime as
in the three-sender experiment. The trace binary toggles Reserve off/on.
Use a different build without instrumentation to measure the ramp itself.

```sh
set -eu
python3 -B tests/rewrite/build_hy2_fair.py "$src" trace --arch arm64 --flight-trace
for i in 0 1 2
do
  python3 -B tests/rewrite/hy2_flight_pair.py trace/stock trace/candidate "$i" > "flight$i.jsonl"
done
cat flight0.jsonl flight1.jsonl flight2.jsonl > flight.jsonl
python3 -B tests/rewrite/check_hy2_flight_pair.py flight.jsonl
python3 -B tests/rewrite/build_hy2_fair.py "$src" reserve --arch arm64 --reserve
python3 -B tests/rewrite/build_hy2_fair.py "$src" sustained --arch arm64 --sustained
cmp reserve/stock sustained/stock
python3 -B tests/rewrite/hy2_recovery_pair.py reserve/stock reserve/candidate sustained/candidate > sustained.jsonl
python3 -B tests/rewrite/check_hy2_recovery_pair.py sustained.jsonl
```

For flight traces repeat a complete repetition (both profiles and both
policies) if shaper P99 is at least 5 ms or probe dispatch delay reaches
50 ms. Pass each round of replacements as an additional file in original
repetition order. The checker rejects partial, duplicate or unnecessary
replacements. For the separate ramp test rerun only affected pairs with
`--pair` as in previous recovery studies. Preserve every input file.

### Dual downloads with sustained low-delay growth

Use the Reserve and sustained builds from the ACK alignment section.
Keep the same stock client throughout. Each repetition runs sequentially
in an independent offline Linux arm64 container. As in the earlier
three-sender matrix, concatenate results in repetition order.

```sh
set -eu
for i in 0 1 2
do
  python3 -B tests/rewrite/hy2_threeway.py --ramp reserve/stock reserve/candidate sustained/candidate "$i" step far loss near > "ramp$i.jsonl"
done
cat ramp0.jsonl ramp1.jsonl ramp2.jsonl > ramp.jsonl
python3 -B tests/rewrite/check_hy2_threeway.py --ramp ramp.jsonl
```

An optional timing replacement file must contain every affected
(repetition, profile) triplet in original order, including both controls.
Keep originals. The last column counts sustained growth decisions across
both senders. The original three-way comparison still runs without
`--ramp`. Do not combine the independent series as matched trials.

### Time-limited recovery after queue pressure

Use the pinned source, Reserve and sustained builds from the previous
two sections. The stock binary is always the client. Check that its
SHA-256 agrees across builds. Run within isolated Linux arm64 containers.

```sh
set -eu
python3 -B tests/rewrite/build_hy2_fair.py "$src" limited --arch arm64 --limited
cmp reserve/stock limited/stock
python3 -B tests/rewrite/hy2_recovery_pair.py reserve/stock reserve/candidate limited/candidate > limited.jsonl
python3 -B tests/rewrite/check_hy2_recovery_pair.py limited.jsonl
for i in 0 1 2
do
  python3 -B tests/rewrite/hy2_threeway.py --limited limited/candidate reserve/stock reserve/candidate sustained/candidate "$i" step far loss near > "three$i.jsonl"
done
cat three0.jsonl three1.jsonl three2.jsonl > limited3.jsonl
python3 -B tests/rewrite/check_hy2_threeway.py --limited limited3.jsonl
```

The limited comparison rotates Reserve, sustained and limited as servers.
For the two-user experiment the three server hashes and the separate
stock client hash must be distinct. Timing replacement rules are the
same as the preceding three-way trial. All growth counters include both
connections. The one-user comparison counts steps in the same way.

### Reserve AMD64 translated continuous and offset trials

Use the verified Xray source and Go toolchain from rewrite/core/README.md.
Build the unstripped pair on the host, then run in offline Linux containers
with Python 3.13 and OpenSSL. For the recorded run each container used
ARM64 Python with Rosetta enabled for both AMD64 Xray processes. Set
`src` to the pristine module tree and mount the resulting directory
read-only along with the runner files.

```sh
set -eu
python3 -B tests/rewrite/build_hy2_fair.py "$src" amd --arch amd64 --reserve
for mode in stock bounded
do
  python3 -B tests/rewrite/hy2_scoped_soak.py amd/stock amd/candidate "$mode" > "$mode.jsonl"
done
for n in 0 1 2
do
  python3 -B tests/rewrite/hy2_offset_pairs.py amd/stock amd/candidate 20261214 "$n" > "offset$n.jsonl"
done
python3 -B tests/rewrite/check_hy2_scoped_soak.py stock.jsonl bounded.jsonl
python3 -B tests/rewrite/check_hy2_download_phases.py stock.jsonl bounded.jsonl
python3 -B tests/rewrite/check_hy2_soak_gaps.py stock.jsonl bounded.jsonl
python3 -B tests/rewrite/check_hy2_offset_pairs.py 20261214 offset0.jsonl offset1.jsonl offset2.jsonl
```

Run the two modes and the three offset groups in separate containers
for the parallel schedule. The recorded offset groups started during
the second half of the continuous runs. The bounded selector activates
Reserve in this build. Stock uses the same candidate executable with
the selector off. Neither arm is the deployed server binary.

Each stall record contains the zero-based window, one-based block,
maximum receiver gap in ms, elapsed ms from local sendall completion
for that block to the receiver mark, and whether the window passes the
timing checks. This elapsed time includes intervening queues. The
threshold is 100 ms on the longest gap within each 12 MiB upload.

### Shared recovery gate

Use the same clean Xray source, Reserve and limited builds as above.
Run trials in offline Linux ARM64 environments. Each server process
models just one shared bottleneck. Never group unrelated paths this way.

```sh
set -eu
python3 -B tests/rewrite/build_hy2_fair.py "$src" gate --arch arm64 --gate
cmp reserve/stock gate/stock
for i in 0 1 2
do
  python3 -B tests/rewrite/hy2_threeway.py --gate gate/candidate gate/stock reserve/candidate limited/candidate "$i" step far loss near > "gate3-$i.jsonl"
done
cat gate3-0.jsonl gate3-1.jsonl gate3-2.jsonl > gate3.jsonl
python3 -B tests/rewrite/check_hy2_threeway.py --gate gate3.jsonl
```

See [the gate results](forwarding-hy2-gate-20261214.md) for the decision.

### Full Clash profile through Nginx under packet loss

This is a first-byte comparison only. Use the synthetic profiles, databases,
and binaries from [the Nginx fixture](forwarding-ws-canary-20261214.md).
Use a disposable Linux guest with no NIC, a private loopback and no other
workloads. The guest needs Python 3.13, OpenSSL, Nginx, iproute2 with JSON
statistics, and kernel support for sch_prio, sch_netem and cls_u32.
Copy bench_ws_tail.py, check_ws_canary.py and check_ws_nginx.py to / in
the guest. Place synthetic profiles and test binaries under /lab. Run
the following in the disposable guest only, saving console output on the host.

```sh
set -eu
ip link set lo up
tc qdisc add dev lo root handle 1: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
tc qdisc add dev lo parent 1:2 handle 20: netem delay 20ms loss 0.25%
tc filter add dev lo parent 1: protocol ip prio 1 u32 match ip dport 18443 0xffff flowid 1:2
tc filter add dev lo parent 1: protocol ip prio 2 u32 match ip sport 18443 0xffff flowid 1:2
python3 -B /bench_ws_tail.py /lab --count 600
tc -s qdisc show dev lo
echo FINISHED
```

On the host, validate all six arms and their order, counters, shaping
parameters, completion marker and durations. Check the guest output for
errors before accepting results. Each successful arm requires one matching
Nginx upgrade and one simulated exit connect per request. An error aborts
the series. No application request is retried. Four asynchronous workers
share a queue. All use a new SOCKS connection for each two-byte exchange.
The latency starts before opening SOCKS and stops on the first echo byte.
The second byte is checked before closing. Child CPU includes client
validation and both short-lived processes, excluding the running Nginx
and Python. Retransmissions cover the entire isolated guest, including
control traffic. Loss events are independent between arms.

```sh
python3 -B tests/rewrite/test_ws_tail.py
python3 -B tests/rewrite/check_ws_tail.py tail600.log
```

The initial smoke test uses --count 8 on both commands that take a count.
For a small smoke test there may be no drops. The full run requires
observed drops and retransmissions per arm. The final diagnostic divides
each run into non-overlapping windows of 100 in request assignment order.
These windows share processes and cannot be counted as independent trials.

### WebSocket mixed-load endurance

Use a separate diskless guest for each arm as in the full Clash profile
test. Include bench_ws_soak.py at the guest root. Keep the same filters
and replace the netem line during setup with the command below. Both
directions deliberately share one 100 Mbps queue. Do not change the
host network. In each fresh guest run exactly one of the two arms,
followed by the final statistics and marker only if the arm succeeds.

```sh
tc qdisc add dev lo parent 1:2 handle 20: netem delay 20ms loss 0.25% rate 100mbit
# After installing the filters, set arm to control or early.
set -eu
case "$arm" in
    control) python3 -B /bench_ws_soak.py /lab --seconds 1800 ;;
    early) python3 -B /bench_ws_soak.py /lab --seconds 1800 --early ;;
    *) exit 2 ;;
esac
tc -s qdisc show dev lo
echo FINISHED
```

Preserve each complete console log. The checker reads the final queue
statistics in the Debian bookworm iproute2 format. Run on the host:

```sh
python3 -B tests/rewrite/test_ws_soak.py
python3 -B tests/rewrite/check_ws_soak.py mixcontrol.log
python3 -B tests/rewrite/check_ws_soak.py mixearly.log --early
```

One persistent connection echoes an initial greeting, a unique sequence
each second and a final marker after the requested duration. Every ten
seconds two fresh connections simultaneously request a 4 MiB download
and upload. Both peers verify ordered block contents and acknowledge
completion. Twenty additional connections per window each echo eight
bytes at half-second intervals. A failed exchange aborts the run.
The harness verifies the exact number of upgrades and SOCKS connects,
including a single long connection, and checks header presence.

Short and heartbeat times start at scheduled dispatch. Short latency
ends at the first echo byte. Lag measures actual short dispatch minus
schedule. The two fixed slots launch and second start at offsets zero
and 500 ms from the planned bulk launch. The transfer rates use total
payload divided by summed active durations per direction, including
setup and confirmation. CPU is the difference in guest process ticks
across the heartbeat interval, and RSS is the sampled peak sum across
client, server and Nginx processes, including shared pages in each.
The cold value measures the initial exchange after the local readiness
probe. No-traffic startup is outside these measurements. Arrays give
nearest-rank P50, P95, P99 and maximum in ms.

The current runner schedules new connections independently of heartbeat
reads and prior windows. It records heartbeat dispatch lag separately.
The --legacy verifier option is solely for the archived first experiment
at c71c7b0, where a slow request could delay the next window. Never pool
these two scheduler versions. The reported second slot is the planned
500 ms offset even when launch is late. Check both dispatch lag arrays.

### WebSocket direction and listener buffer comparison

Use the same offline ARM64 guest setup, filters, default netem queue
limit and shared 100 Mbps rate as the mixed-load endurance experiment.
Include bench_ws_direction.py along with the soak files. Keep the selected
profile with Early Data enabled throughout. For each scenario start
three fresh guests numbered 0, 1 and 2. Run one pair per guest. The
middle guest runs the modified listener first. In the other two the
original listener runs first. Execute only inside a disposable guest
with no NIC. After adding the filters:

```sh
set -eu
case "$scenario" in
    direction)
        # Guest defaults for both socket limits are 212992 bytes.
        python3 -B /bench_ws_direction.py /lab "$rep"
        ;;
    widedir)
        # These settings last for this diskless guest only, for both arms.
        echo 2097152 > /proc/sys/net/core/wmem_max
        echo 2097152 > /proc/sys/net/core/rmem_max
        python3 -B /bench_ws_direction.py /lab "$rep" --wide
        ;;
    *) exit 2 ;;
esac
tc -s qdisc show dev lo
echo FINISHED
```

Save serial output as direction0.log through direction2.log and widedir0.log
through widedir2.log. Use Python 3.13 in the guest and on the host.

```sh
python3.13 -B tests/rewrite/test_ws_direction.py
python3.13 -B tests/rewrite/check_ws_direction.py direction[012].log
python3.13 -B tests/rewrite/check_ws_direction.py --wide widedir[012].log
```

Each arm runs 16 five-second windows. Each group of four contains
idle, download, upload and simultaneous transfer once. Each mode
occupies every position once. Transfer sizes are 4 MiB per direction.
Ten fresh short requests per window use fixed half-second spacing.
The scheduled 500 ms slot has 12 observations per mode per arm across
the three guests. The overall percentiles for each mode use all 120
short requests per arm. Queue backlog is a single tc snapshot for each
window, starting 450 ms after its scheduled launch. The verifier requires
the read to complete before the 500 ms slot. This includes packets held
for emulated propagation. The wide calibration reads back SO_SNDBUF and
SO_RCVBUF on a separate local test socket and does not inspect Nginx file
descriptors. The listener options are lab-only. Shut down the disposable
guest to discard all changes.

For the third experiment, repeat the widedir guest setup including both
guest-only ceilings. Replace --wide with --split. Each of the three guests
rotates the order of unmodified, send-only and receive-only listeners.
Save as splitdir0.log through splitdir2.log. Compare these arms against
the unmodified listener from the same guest series. Use
`python3.13 -B tests/rewrite/check_ws_direction.py --split splitdir[012].log`.

### Independent directions and queue policy

Use the same disposable QEMU ARM64 guests and synthetic TLS profiles as
the direction comparison. No NIC or disk is needed. Use separate guest
series for topology and queue policy. Each guest has one loopback device,
4 virtual CPUs and 2 GiB. In the initramfs include the previous direction
runner and its imports plus bench_ws_duplex.py and both guest shell scripts
at the root. Use Debian 6.1.0-58-arm64, iproute2 from bookworm, Python 3.13
and /sbin/tc. The queue policy series needs sch_tbf.ko at the root from
the same kernel package and built-in FQ-CoDel. Boot one guest per index
0 through 3 in each series. Source the chosen script as PID 1 after
mounting proc, sys and devtmpfs, bringing up lo and loading sch_netem,
sch_prio and cls_u32. Set rep to the guest index, leave smoke unset
and arrange to power off on shell exit. The scripts require PID 1 and
only lo. They create a new queue tree per arm. Never run them on the host.

* For topology, source /bench_ws_topology_guest.sh in four disposable
  guests. Keep the original 65536 loopback MTU. Alternate a single
  shared netem queue with two independent netem queues. Both cases
  use netem rate 100 Mbps per queue, 20 ms and random loss 0.25%.
  Save serial output as topology0.log through topology3.log.
* For queue policy, source /bench_ws_duplex_guest.sh in a fresh group.
  Each direction has its own netem delay and random loss, followed by
  a 100 Mbps token bucket with 96 KiB burst and a leaf queue. MTU 1500
  does not disable guest offloads. FIFO uses pfifo on both directions.
  Down changes only the queue matching TCP source port 18443 to FQ-CoDel.
  Both uses FQ-CoDel on both paths. Fair uses a 10 s CoDel interval
  instead of 100 ms to test flow isolation with less active dropping.
  Check observed leaf drops. Save as duplex0.log through duplex3.log.

All modes keep Early Data enabled. Each arm checks 177 upgrades with
matching headers and synthetic SOCKS connections. The queue series uses
eight seconds per window, retaining ten requests in the first five seconds.
The topology series uses the original five-second windows. Heartbeats
continue every second. The report includes observed transfers crossing a
window boundary. Backlog is a single snapshot near 450 ms and counts
the leaf only for queue policy, the entire netem queue for topology.
Do not sum parents and children. Each series changes only its own
comparison factor. Do not infer policy effects from cross-series ratios.

```sh
python3.13 -B tests/rewrite/test_ws_duplex.py
python3.13 -B tests/rewrite/check_ws_duplex.py duplex[0123].log
python3.13 -B tests/rewrite/check_ws_duplex.py --topology topology[0123].log
```

### WebSocket loss and handshake timing

Use the four independent-direction queue guests described above. In each
fresh guest set experiment=phases before sourcing /bench_ws_duplex_guest.sh
as PID 1, with rep set to 0, 1, 2 or 3. Leave smoke unset. Include the
updated runner and its imports in the guest. No host networking is used.
Save the four complete console logs as phases0.log through phases3.log.

The four treatments are the cross product of Early Data off/on and netem
random loss 0/0.25% per direction. All use MTU 1500, independent 20 ms
one-way delays, 100 Mbps token buckets and 1000-packet FIFO leaves. The
orders balance both position and immediate predecessor. Guest loopback
may still use segmentation offloads. The netem probability is not a
measurement of public Internet loss. Full trials use sixteen 8 s windows
per arm. Ten scheduled short requests occupy the first five seconds of
each window, with the original four transfer patterns. Stop and inspect
any incomplete series before comparing results.

```sh
python3.13 -B tests/rewrite/test_ws_phases.py
python3.13 -B tests/rewrite/check_ws_phases.py phases[0123].log
```

The short request begins with a synthetic marker and eight-byte sequence.
For each request, the guest monotonic clock measures the scheduled time,
actual dispatch, writing the sequence after the local SOCKS reply, the
synthetic exit reading all eight bytes and the client receiving the first
echo byte. The checker reports local setup, time from sequence write to
exit, time from exit to first echo byte and end-to-end time from schedule.
The last value includes dispatch lag. Percentiles of individual stages
must not be added. The outbound stage includes connection establishment,
proxy forwarding and queueing. Retransmission counts are guest-wide and
cannot assign individual stalls to TCP. Transfer rates include connection
setup and completion confirmation as in the direction trial.

For a separate diagnostic paired series use experiment=recovery instead,
with four fresh guests. This keeps Early Data on, alternates the loss
setting and additionally reads TcpExt counters from /proc/net/netstat
at arm boundaries. Save as tcpdiag0.log through tcpdiag3.log. Run
`python3.13 -B tests/rewrite/check_ws_phases.py --diagnostic tcpdiag[0123].log`.
These counters cover all guest connections and can overlap. Do not
sum different categories as if they represented disjoint loss events.

### Per-listener TCP comparison

Use the previous phase guest setup with the same unmodified client
and a fresh group of four diskless guests for each series. Supply
/inet_diag.ko, /tcp_diag.ko and /tcp_bbr.ko from the matching guest
kernel, /ss from iproute2, and the libraries required by ss. The guest
default congestion control must be cubic. Keep the same FIFO, loss,
delay, MTU, synthetic SOCKS destination and 100 Mbps per direction.

* Set experiment=cc before sourcing bench_ws_duplex_guest.sh as PID 1.
  This compares cubic and bbr on the synthetic TLS listener at each loss
  setting, with Early Data enabled. Save as ccbench0.log to ccbench3.log.
* Set experiment=bbr for the second series, using bbred0.log to bbred3.log.
  This keeps the listener at bbr and varies Early Data and loss.

The runner sets TCP_CONGESTION only on a new loopback listening socket
passed to the test Nginx using the NGINX environment variable and pass_fds.
It closes the parent copy. Before scheduling transfers, ss must observe
one established heartbeat socket in each direction, with the intended
server algorithm and cubic on the client. The runner does not modify
guest-wide congestion control. With no listener option Nginx creates
its own socket as in the earlier trials. The VM checks sample one actual
connection per arm, not every short-lived connection.

```sh
python3.13 -B tests/rewrite/test_ws_listener.py
python3.13 -B tests/rewrite/check_ws_phases.py --listener cc ccbench[0123].log
python3.13 -B tests/rewrite/check_ws_phases.py --listener bbr bbred[0123].log
```

### Authenticated fixed SOCKS and WebSocket handshakes

Use the [per-listener setup](#per-listener-tcp-comparison) in eight new
diskless Linux VMs with no network devices except loopback. Include
bench_ws_fixed.py alongside the duplex scripts. In the first four VMs
set experiment=fixed and rep to the guest index 0 through 3. In the
remaining four also set fallback=--fallback. Source bench_ws_duplex_guest.sh
from the disposable guest init after loading sch_netem, sch_prio and cls_u32.
Never source it on a host. Only PID 1 in the guest sets the guest TCP
Fast Open mask to 3. Poweroff discards the change. Do not use smoke
for measurement. Capture complete serial logs in index order.

```sh
python3.13 -B -m unittest discover -s tests/rewrite -p 'test_ws_*.py'
python3.13 -B tests/rewrite/check_ws_fixed.py fixedpair[0123].log
python3.13 -B tests/rewrite/check_ws_fixed.py --fallback fixedback[0123].log
```

Each guest rotates through base-off, base-on, fast-off and fast-on
in a balanced order. The prefix controls only Xray's SOCKS outbound
tcpFastOpen option. The suffix controls the selected user's Early Data
fields on a synthetic fixed WS route. The TLS listener stays on BBR.
The access path has two independent 100 Mbps queues with 20 ms delay
and 0.25% random loss in each direction. A separate fourth band adds
20 ms delay each way to the synthetic SOCKS server on port 19444, with
no added rate cap or loss. Authentication and CONNECT happen on every
connection. The destination is a local echo fixture after CONNECT.

The SOCKS listener explicitly enables TCP_FASTOPEN except in fallback
guests. Each accepted socket reports Linux TCP_INFO TCPI_OPT_SYN_DATA.
Require SYN data on all 176 subsequent connections when both sides
support it, and zero when either side is off. The initial heartbeat
connection can reuse a cookie from an earlier arm in the same guest.
Keep that observation separate. Fallback tests ordinary lack of server
support, leaving silent packet drops by middleboxes untested.

The four independent rotations are the units for repeatability.
Percentiles are nearest ranks from original samples. Within each guest
compare fast-on with base-off for joint effect, fast-on with base-on
for marginal TFO effect and fast-on with fast-off for marginal Early
Data effect. Do not add percentage changes or use measurements across
support and fallback guests as paired observations.

### Slow request attribution on fixed SOCKS exits

Use the [authenticated experiment](#authenticated-fixed-socks-and-websocket-handshakes)
with the current fixed guest scripts. The new bench_ws_fixed.py automatically
traces all short connections. Run two fresh rotations, four guests each,
keeping the separate fallback condition. Do not combine the earlier
untraced measurements with these. The diagnostic adds two guest-wide
counter reads per short request plus a delayed sample for slow requests.

```sh
python3.13 -B tests/rewrite/check_ws_trace.py tracepair[0123].log
python3.13 -B tests/rewrite/check_ws_trace.py --fallback traceback[0123].log
```

All timestamps use the same guest monotonic clock. Trace rows use the
existing 8-byte echo sequence ID, matched to the SOCKS writer only once
that ID arrives. No cross-connection ordering assumption is needed.
The seven adjacent durations in ms are measured from dispatch to the
local write, then to the SOCKS accept callback, greeting completed,
password subnegotiation received, CONNECT received, application payload
received and first echo byte at the client. Schedule lag is separate.
Accept timing includes scheduling and can occur earlier with SYN data.
No individual segment isolates TLS, application processing or DNS.

The counter delta spans just before the local connection through payload
receipt. Each request still waiting after 750 ms triggers a single
/proc/net/tcp snapshot counting IPv4 SYN_SENT rows for the synthetic
TLS and SOCKS destination ports. Only delay and aggregate counts are
logged. Counts and TCPSynRetrans are guest-wide. Concurrent requests
or bulk transfers can overlap the same event. Do not add these deltas
as if they were unique packet losses. A slow request with the delay
concentrated before accept and pending access connections indicates
where to experiment next, without proving individual retransmission.

### One-shot exit preparation with WS Early Data

Use the same eight offline guests as in the authenticated trace trial.
Use two builds of the synthetic SOCKS overlay from a writable checkout of
Xray 1b1647c with unmodified SOCKS sources. Use Go 1.27.5 and the matching
gofmt. From tests/rewrite, with XRAY_SOURCE set to this source tree and
OUT an empty directory, build and race-test both configurations.

```sh
set -eu
for variant in reserve burst; do
    set -- --meter --demand
    if test "$variant" = burst; then set -- "$@" --burst; fi
    python3.13 -B build_reserve.py "$XRAY_SOURCE" --race "$@"
    GOOS=linux GOARCH=arm64 CGO_ENABLED=0 python3.13 -B build_reserve.py "$XRAY_SOURCE" "$OUT/$variant" "$@"
done
```

Use the first binary as /lab/xray in four fresh guests, and the second in
another four. Set experiment=reserve in both series before sourcing the
duplex guest script from PID 1. Keep rep=0 through 3. Save the full
serial logs by index. No provider, route or real account is involved.
The synthetic requested destination is 192.0.2.1 port 443, carried solely
as a SOCKS request field. The fixture validates this field then echoes
locally. The actual exit socket connects to loopback port 19444.

```sh
python3.13 -B -m unittest discover -p 'test_ws_*.py'
python3.13 -B check_ws_reserve.py reservews[0123].log
python3.13 -B check_ws_reserve.py burstws[0123].log
```

Each rotation crosses Early Data and preparation. Both control and
treatment use the same build within a guest. No Fast Open. Each
treatment enables the strict demand gate, with no refill on the first
isolated request. The base build keeps a spare for at most one second.
The burst build extends the idle limit to four seconds after at least
three consecutive gaps below one second. Gaps are between take calls,
not completed transfers. The history saturates and resets on a long
gap. There is at most one spare. It never contains authenticated state.
Checkout is exclusive. A preparation may overlap the next arrival,
which dials independently on a miss. There is no post-handoff replay.

The checker requires one authentication and CONNECT for each of the 177
requested connections per arm, with extra accepted sockets accounted
for by pre-authentication EOF and the native preparation counter.
It permits one remaining spare closed at process exit. A greeting that
arrived before client send is a lower bound on prepared short requests.
A simultaneous bulk transfer can take the only spare. Keep the first
two short requests in each window separate from later requests. Never
feed these logs to the ordinary trace parser, which assumes accept is
after client send. Revert by using the stock lab binary and experiment=fixed.

### Fixed WS upload phases and client congestion control

Use the [single-use exit setup](#one-shot-exit-preparation-with-ws-early-data)
with the burst build in all eight fresh offline ARM64 guests. Include
the full Debian iproute2 6.1.0-3 arm64 /bin/ip as /ipfull alongside the
existing libraries. Use experiment=reserve, rep=0 to 3 and set sender=cubic
in four guests and sender=bbr in another four before sourcing
bench_ws_duplex_guest.sh from the disposable init. Capture serial logs
with the indicated prefixes. Do not apply the route outside the VM.

```sh
python3.13 -B -m unittest discover -p 'test_ws_*.py'
python3.13 -B check_ws_upload.py cubic upcubic[0123].log --compare-bbr upbbr[0123].log
python3.13 -B check_ws_upload.py bbr upbbr[0123].log
```

The guest pins congestion control on a host route for 127.0.0.3 only,
with source 127.0.0.1. The selected temporary proxy and Nginx TLS listener
use .3, retaining certificate pinning. Both simulations use this route.
The Nginx listener stays on BBR. The Xray and authenticated SOCKS exit
continue on .1 with no change to the default congestion control.
The existing ss check observes both sides of the established heartbeat
in every arm. It does not sample every one of the bulk sockets.

Use one extra byte after the synthetic upload marker to identify its
window. The fixture rejects any corrupted block. Retain all 64 block
completion times per upload. Join on the window number, including late
transfers, and require the final confirmation timestamp to equal the
existing elapsed time. All measurements use guest monotonic time.

For each transfer subtract dispatch lag, then split elapsed time at
marker receipt, completion of the first 64 KiB and completion of the
last block. This captures the full access and exit setup together with
the marker, time to the first block, time for the remaining 63 blocks
and final acknowledgement. Sender drain is concurrent and must not be
added. The longest gap uses adjacent block timestamps after block one.
Rate divides aggregate payload bits by aggregate active seconds. Only
arithmetic means of these four phases can be added to recover the mean
total. Keep both single-direction and simultaneous transfers.

Without sender the original experiment, upload format and .1 endpoint
remain available. Powering off the diskless VM removes the route.

### Upload queue isolation on stock Xray

Use the [client congestion control guest](#fixed-ws-upload-phases-and-client-congestion-control)
with the same iproute2 files, but restore the unmodified Linux ARM64 Xray
1b1647c as /lab/xray in every guest. SHA-256 of the binary used here is
0263bd5bac2329ba421e59a04f989fedaf2937a66531626c7b7d7ada7120890c.
The Debian guest must provide sch_fq_codel. In the offline guest init
set experiment=upstream and sender=cubic or sender=bbr, with rep=0
through 3 for each. Use all eight complete logs. Every arm uses the
selected Early Data profile, the same synthetic authenticated SOCKS
destination and no Fast Open or speculative exit socket. The --reserve
argument in the guest selects the same synthetic destination and zero
meter check. Only warm-prefixed policies can enable the experimental
reserve. None of the queue policies have that prefix.

```sh
python3.13 -B -m unittest discover -p 'test_ws_*.py'
python3.13 -B check_ws_upstream.py cubic faircubic[0123].log
python3.13 -B check_ws_upstream.py bbr fairbbr[0123].log
```

The four policies rotate within each guest. fifo-on keeps both FIFO
leaves. flow-on changes only the upload leaf to FQ-CoDel with a 10 s
interval to study flow scheduling with a long control interval.
aqm-on uses the same upload leaf with a 100 ms interval. dual-on uses
100 ms FQ-CoDel in both directions. All FQ leaves use 1024 buckets,
a 1000 packet limit, 5 ms target, 1514 byte quantum and no ECN.
Do not infer a lack of active drops from the interval setting alone.
Inspect leaf drops, overlimit and activation counters. Activations count
queue transitions, not distinct users or connections. Parent and leaf
drops can overlap. Do not add them.

The two 100 Mbps token buckets are simulated bottlenecks. Their leaves
are not a substitute for configuring a remote server's egress. Match
each comparison against FIFO in the same guest. Rates use aggregate
active time. Report duplex windows separately, selecting heartbeats by
scheduled second. The guest clock continues through slow operations.

### Server-to-client queue isolation

Start with the [stock Xray setup](#upload-queue-isolation-on-stock-xray).
Also place sch_fq.ko from the matching Debian 6.1.0-58 arm64 kernel
in the guest root. Leave the guest's upload leaf as FIFO. Run two
independent series with experiment=downstream and experiment=limits
respectively. Each series uses four fresh guests per sender, rep=0..3,
sender=cubic or sender=bbr. The disposable init sources the guest script
as PID 1. Preserve serial logs, including guest MTU and termination.

```sh
python3.13 -B -m unittest discover -p 'test_ws_*.py'
for sender in bbr cubic; do
    python3.13 -B check_ws_upstream.py --experiment downstream "$sender" down"${sender}"[0123].log
    python3.13 -B check_ws_upstream.py --experiment limits "$sender" lim"${sender}"[0123].log
done
```

The four-way series rotates paced fq (limit 1000, flow_limit 1000),
FIFO and two FQ-CoDel intervals (10 seconds and 100 ms), with 1000
packet leaf limits. The two-way series alternates AB/BA with fq set
to the observed production limits (10000 aggregate, 100 per flow)
as A and the four-way fq parameters as B. Both limits change together.
Neither series reproduces the production NIC or qdisc hierarchy. Linux
6.1 fq here lacks the newer band configuration seen on the live host.
Report changes relative to the first policy in each series, not
between groups of independent VMs. A snapshot of fq flows is not a
cumulative activation count. Keep queue and random-loss counters
separate, and include every window in the full workload results.

### Silent loss after SOCKS Fast Open cookie acquisition

Use the [authenticated fixed exit setup](#authenticated-fixed-socks-and-websocket-handshakes)
with four fresh diskless Debian ARM64 guests per series. Build with Go
1.27.5 and the matching gofmt. XRAY_SOURCE is the pinned pristine Xray
module used by rewrite/core/build.py. From tests/rewrite run

```sh
python3.13 -B build_tfo_guard.py "$XRAY_SOURCE" "$OUT/guardcore"
python3.13 -B -m unittest discover -p 'test_ws_*.py'
```

The builder verifies the source tree before and after copying it. It
runs the native race test and emits only an experimental Linux ARM64
executable. Use the following PID 1 variables before sourcing
bench_ws_duplex_guest.sh with rep from 0 through 3. Leave sender, smoke
and fallback unset. Each guest has only lo. The experiment programs
disposable guest loopback queues and has no external network dependency.

experiment | /lab/xray | log prefix | treatment
---|---|---|---
blackhole | original 1b1647c | black | ordinary TCP versus Fast Open under fault
guardloss | guardcore | guardloss | Fast Open with guard off/on under fault
guard | guardcore | guard | Fast Open with guard off/on without fault

The extra loss lane selects loopback IPv4 SYNs without ACK to 19444
with a 20 byte IP header and TCP header length at least 48 bytes.
This is a cookie-sized header proxy specific to this guest, not a
general payload classifier. Ordinary SYNs and short cookie requests
use the normal path. Verify the loss counter, receiver TCP_INFO flags,
SYN retransmission totals and the exit connection count together.
Normal access loss remains independent. Recheck the trace as follows

```sh
python3.13 -B check_ws_blackhole.py black[0123].log
python3.13 -B check_ws_blackhole.py --mode guardloss guardloss[0123].log
python3.13 -B check_ws_blackhole.py --mode guard guard[0123].log
```

XCLI_LAB_TFO_GUARD=on is set only in the trial guest treatment.
The first two outbound exchanges are admitted one at a time for
Fast Open. Concurrent arrivals during either trial use ordinary TCP.
A dial or SOCKS handshake error, or 800 ms total time to complete
CONNECT, suppresses Fast Open on that client instance for five minutes.
The original request is never replayed by this logic. A slow target
can also trip the guard. No claim of attribution to the TCP layer
follows from this signal. Remove the experimental binary to roll back.

### Mid-session TFO failure, recovery and relapse

Use the [silent-loss guests](#silent-loss-after-socks-fast-open-cookie-acquisition)
and the same Go 1.27.5 toolchain. In tests/rewrite, build two binaries
from the same pinned source. The unmodified stock binary is the same
as in the initial silent-loss study.

```sh
python3.13 -B build_tfo_guard.py "$XRAY_SOURCE" "$OUT/guardcore"
python3.13 -B build_tfo_guard.py --adaptive "$XRAY_SOURCE" "$OUT/adaptivecore"
python3.13 -B -m unittest discover -p 'test_ws_*.py'
```

Add bench_ws_cycle.py at guest root. In each disposable initramfs use
exactly one experiment from this table and set rep to 0 through 3 in
four independent boots. Leave sender, fallback and smoke unset.

experiment | /lab/xray | guard | outbound Fast Open
---|---|---|---
cycleplain | stock | plain | disabled
cycleoff | guardcore | off | enabled
cycleon | guardcore | on | enabled with fixed five-minute cooldown
cycleauto | adaptivecore | adaptive | enabled with bounded concurrency and backoff

The VM has no external NIC. The Python child of PID 1 changes only
the guest's lo filter at seconds 31, 95 and 351. The synthetic failure
queue stays present throughout, making its drop count cumulative.
An established heartbeat stays open for 384 seconds. The workload
repeats the 16-window schedule three times without restarting any
process. Each window contains ten new echoes and zero to two 4 MiB
transfers. At the seventh second of each window record the cumulative
exit accepts, authentications, received SYN data and fault drops.
The first window excludes the initial cookie acquisition from those
deltas. Check after clean guest shutdown, using the experiment names
as log prefixes.

```sh
python3.13 -B check_ws_cycle.py plain cycleplain[0123].log
python3.13 -B check_ws_cycle.py off cycleoff[0123].log
python3.13 -B check_ws_cycle.py on cycleon[0123].log
python3.13 -B check_ws_cycle.py adaptive cycleauto[0123].log
```

The checker rejects missing timestamps, misplaced SYN data, loss
outside the fault periods, partial authentications, incomplete traffic
and missing heartbeat samples. Check first resumed window separately
from pooled latency. A window is eight seconds, numbered from zero.
All arms have the same synthetic Early Data profile. Comparisons
across boots share schedules but not a random-loss seed or CPU affinity.
Recovery in this experiment should not be equated with an improvement
over ordinary TCP. Preserve the plain control in rollout decisions.

### Single HY2 listener and unequal client RTT

Use the pristine Xray module and Go 1.27.5 environment from the
[shared recovery experiment](#shared-recovery-gate). Build the default
Bounded pair, Reserve and both experimental caps into new directories.

```sh
set -eu
cd tests/rewrite
python3.13 -B build_hy2_fair.py "$src" "$OUT/bounded" --arch arm64
for arm in reserve ceiling flight-ceiling; do
    python3.13 -B build_hy2_fair.py "$src" "$OUT/$arm" --arch arm64 "--$arm"
    cmp "$OUT/$arm/stock" "$OUT/bounded/stock"
done
python3.13 -B -m unittest discover -p 'test_hy2_*.py'
```

Use the same disposable Linux ARM64 guest image as the WS series,
with loopback only, openssl, Python 3.13 and procfs. Copy
rewrite/core/check_hy2_scope.py and tests/rewrite/hy2_{fair,shared}.py
into the same relative paths. Under /binlab, name the stock executable
stock and each candidate after its arm. Run the following as separate
boots for each rep in 0, 1, 2. The init script must stop on error and
print FINISHED only after the given command succeeds.

```sh
python3 -B /tests/rewrite/hy2_shared.py /binlab "$rep"
python3 -B /tests/rewrite/hy2_shared.py --ceilings /binlab "$rep"
```

Capture serial logs and verify in rep order on the host.

```sh
python3.13 -B check_hy2_shared.py shared[012].log
python3.13 -B check_hy2_shared.py --ceilings ceil[012].log
```

Both authenticated clients share a single server UDP port via separate
loopback relays. Two FIFO service clocks, one per direction, are shared.
Each flow has its own propagation delay after serialization. Equal RTTs
use the same implementation. FIFO limits, short exchanges, download and
resource accounting follow hy2_fair.py. Only count delivery through the
earlier of five seconds or the first completed download for share. Near
means lower RTT, or client zero if equal. Weak uses 0.5% independent
loss per direction with seeded admission order. No actual provider or
public host is contacted. Preserve failed timing runs separately and
rerun the entire affected rotation, keeping the original timing gates.

### HY2 ACK decision cadence under unequal RTT and solo load

Use the [single-listener guests](#single-hy2-listener-and-unequal-client-rtt).
Use Go 1.27.5 and fresh output directories. From tests/rewrite build
the three policies with the same pinned Xray module and compare stock
client binaries. Place the common stock client in /binlab/stock and
each candidate in /binlab under its variant name.

```sh
set -eu
for arm in ceiling half-step cadence; do
    python3.13 -B build_hy2_fair.py "$src" "$OUT/$arm" --arch arm64 "--$arm"
    cmp "$OUT/ceiling/stock" "$OUT/$arm/stock"
done
python3.13 -B -m unittest discover -p 'test_hy2_*.py'
```

Use one of the following commands per guest boot, looping rep over 0,
1 and 2 for each. Have the guest init print FINISHED only on success.
Retain all six serial logs. No network interface other than lo is needed.

```sh
python3 -B /tests/rewrite/hy2_shared.py --cadence /binlab "$rep"
python3 -B /tests/rewrite/hy2_shared.py --single /binlab "$rep"
```

On the host verify the logs in rep order.

```sh
python3.13 -B check_hy2_shared.py --cadence cad[012].log
python3.13 -B check_hy2_shared.py --single solo[012].log
```

The dual-client matrix is unchanged. Single mode starts only one
client, one download and one set of 40 short requests on the same QUIC
transport. The second synthetic account stays idle. Check that zero
datagrams were received for it. Single-user RTTs are 100 ms (far),
100 ms with independent 0.5% random loss each way (far-loss), 160 ms
(long), and 100 ms without a capacity step (steady). The shared FIFO
limits are unchanged. For a companion loaded metric compare only the
first floor(8 * shortest download seconds) requests, capped at 40, in
each of the nine runs of that scenario. This uses scheduled start times.
Retain all 40 requests in the full statistics and include any errors.

### HY2 stock, Bounded and Ceiling under identical load

Use the single-listener build and guest setup above. Use the unmodified
stock binary as both client and stock server. Copy the default candidate
to /binlab/bounded and the --ceiling candidate to /binlab/ceiling.
Run one line per fresh guest for rep values 0, 1, 2. Record serial logs
as dual0.log through dual2.log, then solo0.log through solo2.log.

```sh
python3 -B /tests/rewrite/hy2_shared.py --baseline /binlab "$rep"
python3 -B /tests/rewrite/hy2_shared.py --baseline --single /binlab "$rep"
```

Verify on the host from tests/rewrite.

```sh
python3.13 -B check_hy2_shared.py --baseline dual[012].log
python3.13 -B check_hy2_shared.py --baseline --single solo[012].log
```

In each scenario use the same prefix across both users and all nine
trials. Stop before any actual probe dispatch reaches the earliest
download completion across the nine trials, using logged millisecond
dispatch offsets. Report per-run P95 from the planned start and count
failed probes separately. Responses may arrive after completion.
The earlier single-user scheduled-window statistic and five-second
totals are also retained. A change in the mix of active and idle
requests can otherwise affect comparisons between different senders.

### HY2 downlink accounting during capacity restoration

Repeat the preceding single-user setup with the same three executables.
In three fresh boots per series, first run the unmetered command and
then the metered command, keeping rep order 0, 1, 2 in each series.

```sh
python3 -B /tests/rewrite/hy2_shared.py --baseline --single /binlab "$rep"
python3 -B /tests/rewrite/hy2_shared.py --baseline --single --wire /binlab "$rep"
```

Check both sets from tests/rewrite with their respective serial logs.

```sh
python3.13 -B check_hy2_shared.py --baseline --single control[012].log
python3.13 -B check_hy2_wire.py meter[012].log
```

Each downlink row contains a 50 ms slot (−1 for warmup), UDP payload
bytes at ingress, FIFO overflow, injected loss and successful sendto,
then packet counts in the same order. Pending sizes account for queued
packets at shutdown. No datagram contents are stored. Bins use elapsed
monotonic time. The 3.5–4 s slice overlaps the 1–4 s slice. Prior
delivery estimates subtract all forwarded UDP bytes and a partial
64 KiB block from newly completed application bytes, flooring at zero.
These estimates cannot distinguish buffered TCP data, delayed application
reads or out-of-order QUIC reassembly. Timestamps can straddle a boundary.

### HY2 long RTT first clean window

Use the pinned build source and isolated guest from the preceding two
matrices. Keep stock and ceiling. Add the new candidate as /binlab/rebound.

```sh
python3.13 -B build_hy2_fair.py "$src" "$OUT/rebound" --arch arm64 --rebound
cmp "$OUT/rebound/stock" "$OUT/ceiling/stock"
```

In separate boots for each line and rep 0, 1, 2 with FINISHED on success,
run single-user accounting first and the two-user matrix second.

```sh
python3 -B /tests/rewrite/hy2_shared.py --rebound --single --wire /binlab "$rep"
python3 -B /tests/rewrite/hy2_shared.py --rebound /binlab "$rep"
```

On the host check the full series, with logs ordered by rep.

```sh
python3.13 -B check_hy2_wire.py --rebound solo[012].log
python3.13 -B check_hy2_shared.py --rebound dual[012].log
```

Only the server changes. The clean state from the previous decision
must be false and the current one true. Require base RTT at least 80 ms,
current rate below half the limit and ACK-derived delivery between 90%
and 110% of that rate. Raise the usual 1/16 increment to 1/3, clipping
only the extra growth at half the limit. The normal step still applies
near the boundary. No clock relative to the scripted capacity change
or simulator signal enters the controller.

### HY2 Rebound endurance at 100 ms

Build --rebound as above. Use identical Linux ARM64 guests with no NIC,
4 vCPUs and 2 GiB RAM each. Copy stock and candidate to /binlab as
stock and rebound. Include tests/rewrite/{hy2_fair,hy2_scoped_soak,
check_hy2_fair}.py and rewrite/core/check_hy2_scope.py at the same paths
under /. Use the same server executable in both arms. The stock arm leaves
the experimental controller off. The bounded arm selects its single
listener port. Use the unmodified client in every run. Preserve the
default 40 ms profile for historical results by omitting --rtt there.

Boot one guest for each mode in parallel. Print FINISHED only after
the command exits successfully and capture serial output.

```sh
python3 -B /tests/rewrite/hy2_scoped_soak.py /binlab/stock /binlab/rebound "$mode" --rtt 100
```

On the same host run a third guest at a time for six fresh boots in order
stock bounded bounded stock stock bounded. For these runs append
--trace-windows 2 to the preceding command. Save the serial logs in
launch order. From tests/rewrite on the host run

```sh
python3.13 -B check_hy2_rebound_soak.py long-stock.log long-bounded.log \
  0-stock.log 0-bounded.log 1-bounded.log 1-stock.log 2-stock.log 2-bounded.log
```

The checker requires 100 ms RTT metadata, identical binary digests, the
same ten-second upload offset, all final echoes, complete 30-minute and
one-minute runs and unique transfer traces. It reports failures explicitly.
Use the full results even if some windows exceed timing thresholds. The
timing subset requires both arms to pass each window. Matched active
samples use actual dispatch before both paired completions, with latency
from the intended start. Compare aggregate payload rates using total
bytes divided by total active time per direction. This is periodic burst
traffic with an uninterrupted heartbeat, not 30 minutes of saturation.

### Rebound upload tails by cycle and receiver progress

Use the same 100 ms guest and builds as the endurance pair above. Keep
both complete serial logs. Start three independent guest sequences
concurrently. In each sequence boot a fresh guest for each of the two
modes in order. At offsets 8 and 12 use stock then bounded, and at
offset 10 use bounded then stock. Print FINISHED only on success.

```sh
python3 -B /tests/rewrite/hy2_scoped_soak.py /binlab/stock /binlab/rebound "$mode" \
  --rtt 100 --trace-windows 4 --upload-offset "$offset"
```

Pass the serial logs in canonical stock then bounded order for each
offset regardless of launch order. Run from tests/rewrite on the host.

```sh
python3.13 -B check_hy2_upload_tail.py long-stock.log long-bounded.log --replicate \
  offsetrb8stock.log offsetrb8bounded.log offsetrb10stock.log offsetrb10bounded.log \
  offsetrb12stock.log offsetrb12bounded.log
```

The paired prefix uses actual dispatch before either transfer ends.
Receiver progress is complete 64 KiB blocks at that dispatch. Bin labels
0, 48, 96, 144 and 192 are inclusive lower bounds. The last bucket
represents a fully received upload still awaiting confirmation. The
experiment uses post-hoc 150 and 200 ms thresholds. Circular resampling
uses 2,000 draws of paired cycles with replacement at each of lengths
1, 5 and 10, seeds 20261214 plus block length. Each draw includes 60
cycles and recomputes the pooled P95 difference. This is a sensitivity
analysis of one session, not a population confidence interval.

### Upstream FIFO sensitivity during Rebound uploads

Use the 100 ms Rebound endurance guest setup. Run three independent
sequences concurrently with a fresh guest for each limit. In sequence
0 use 105, 50, 25 ms. In sequence 1 use 50, 25, 105 ms and in sequence
2 use 25, 105, 50 ms. This varies only the simulated upstream FIFO
limit. Downstream stays at 105 ms. The controller cannot see the limit.
Without --upstream-ms the default retains 105 ms with no snapshot fields.

```sh
python3 -B /tests/rewrite/hy2_scoped_soak.py /binlab/stock /binlab/rebound bounded \
  --rtt 100 --trace-windows 2 --upstream-ms "$limit"
```

After FINISHED, verify serial logs in sequence order from tests/rewrite.

```sh
python3.13 -B check_hy2_upstream.py \
  qrb0x105.log qrb0x50.log qrb0x25.log \
  qrb1x50.log qrb1x25.log qrb1x105.log \
  qrb2x25.log qrb2x105.log qrb2x50.log
```

Keys 0 and 1 denote the first and second uploads in each session.
Each snapshot is the nonnegative remaining simulated service time
in each direction just before the short request opens its local socket.
It excludes propagation and user-space buffering. It does not measure
the specific datagram's wait. Use the common prefix of starts before
all nine completions per phase. Early samples are positions 3 to 5,
chosen from the prior upload tail study. Retain errors and the full
five-second windows as well as the restricted comparisons.

### Server stream receive credit at two propagation delays

Use the preceding ARM64 Rebound guest setup with the original Xray client.
Run each matrix at 100 ms and 160 ms RTT separately. Keep both FIFO
limits at 105 ms. In each of three concurrent sequences start a fresh
guest per stream window size. Use 8192, 768, 640 KiB for sequence 0,
768, 640, 8192 for sequence 1 and 640, 8192, 768 for sequence 2.

```sh
python3 -B /tests/rewrite/hy2_scoped_soak.py /binlab/stock /binlab/rebound bounded \
 --rtt "$rtt" --trace-windows 2 --upstream-ms 105 --stream-kib "$kib"
```

Set both initStreamReceiveWindow and maxStreamReceiveWindow on the
single server listener. Leave the connection receive limits and client
settings untouched. Omit --stream-kib for the original generated profile.
Use the same FINISHED marker and file ordering as the preceding test.
From tests/rewrite on the host, for each RTT, substitute the appropriate
serial log names in the following command.

```sh
python3.13 -B check_hy2_upstream.py --stream-rtt "$rtt" \
  0x8192.log 0x768.log 0x640.log 1x768.log 1x640.log 1x8192.log \
  2x640.log 2x8192.log 2x768.log
```

Results are keyed by phase (0 or 1) and stream size in KiB. Compare
throughput and stalls as well as dispatch-time queue occupancy. Check
the first and second phases independently and compare the same prefix
of probe positions within each RTT. A small receive cap can harm a
longer path even when the access rate is unchanged.

### Native QUIC stream window growth during HY2 uploads

Use the pinned Rebound build and isolated guest from the server stream
credit experiment. Keep --upstream-ms 105 and repeat both RTT matrices.
Within each matrix start three sequences concurrently. Run fresh guests
in the following order, one at a time per sequence.

- 0 runs default, capped, auto
- 1 runs capped, auto, default
- 2 runs auto, default, capped

Set initial and maximum KiB respectively to 8192 and 8192 for default,
640 and 1024 for capped, 640 and 8192 for auto. Run inside each guest
with FINISHED only after success.

```sh
python3 -B /tests/rewrite/hy2_scoped_soak.py /binlab/stock /binlab/rebound bounded \
  --rtt "$rtt" --trace-windows 2 --upstream-ms 105 \
  --stream-kib "$initial" --max-kib "$maximum"
```

For each RTT verify the serial logs in sequence order from tests/rewrite.

```sh
python3.13 -B check_hy2_upstream.py --growth --stream-rtt "$rtt" \
  0default.log 0capped.log 0auto.log 1capped.log 1auto.log 1default.log \
  2auto.log 2default.log 2capped.log
```

These are receiver configuration bounds, not observations of negotiated
credit at a particular time. Consult the pinned flow_controller_base.go
and internal/protocol/params.go for the native update algorithm.

### RTT budget for QUIC stream receive credit

Build the Rebound overlay plus a temporary replacement of the pinned
quic-go module. Run the build on a Darwin or Linux host with the local
Go 1.27.5 toolchain and native race tests enabled. The client must
match the prior stock binary. Use a new output directory.

```sh
python3.13 -B build_hy2_fair.py "$src" "$OUT/rtt-credit" --arch arm64 --rtt-credit
cmp "$OUT/rebound/stock" "$OUT/rtt-credit/stock"
```

The modified server is for isolated experiments only. In the previous
guest setup use this candidate as /binlab/rebound. At each RTT (100,
160 ms) rotate default, adaptive and auto in three concurrent sequences,
starting each sequence at a different arm. Every arm is a fresh boot.
Use trace with 8192 KiB for default, rtt with 640 for adaptive, trace
with 640 for auto. Keep the maximum at 8192 for every arm.

```sh
XCLI_LAB_CREDIT="$policy" python3 -B /tests/rewrite/hy2_scoped_soak.py \
  /binlab/stock /binlab/rebound bounded --rtt "$rtt" --trace-windows 2 \
  --upstream-ms 105 --stream-kib "$initial" --max-kib 8192
```

Print FINISHED on success and retain the serial log. From tests/rewrite
verify each series in rotation order.

```sh
python3.13 -B check_hy2_upstream.py --adaptive --stream-rtt "$rtt" \
  0default.log 0adaptive.log 0auto.log 1adaptive.log 1auto.log 1default.log \
  2auto.log 2default.log 2adaptive.log
```

Each credit event records seconds from cycle start, stream ID, bytes
read, old and new window bytes, advertised offset, minimum and smoothed
RTT in ns. Growth summaries use seconds since scheduled upload start.
The flag affects the whole lab server process. Do not use it on a
shared production server. Restore the original executable for rollback.

For the 100 ms matrix direct the guest command output to /lab.log in
the guest RAM filesystem, then run /bin/busybox cat /lab.log before
FINISHED. Synchronous serial writes between timed windows can delay
the following requests. Retain the same flags and cold boots. The
160 ms runs in this series used direct serial output, so compare arms
within one matrix. The archive contains both 100 ms logging methods.

### HY2 stream consumption across upstream rates

Follow the RTT credit build above at the revision containing
TestMeasuredLimit. Keep Rebound active for every arm, including default.
Use 100 ms RTT, 105 ms queues, two cycles and RAM logging for every boot.
Repeat separately for upstream rates of 20, 40 and 80 Mbps. These settings
affect the link simulator only. Rotate the following rows in three parallel
sequences ABC, BCA and CAB with independent boots.

Arm | XCLI_LAB_CREDIT | Initial KiB
---|---|---:
default | trace | 8192
adaptive | rtt | 640
measured | measured | 384
same (replace default in separate 40 Mbps comparison) | measured | 640

```sh
XCLI_LAB_CREDIT="$policy" python3 -B /tests/rewrite/hy2_scoped_soak.py \
  /binlab/stock /binlab/rebound bounded --rtt 100 --trace-windows 2 \
  --upstream-ms 105 --upstream-mbps "$rate" --stream-kib "$initial" \
  --max-kib 8192 > /lab.log
/bin/busybox cat /lab.log
echo FINISHED
```

Save each serial log as sequence number followed by arm name.
For the separate comparison set rate=40, add --split and replace
default with same in all three filenames.

```sh
python3.13 -B check_hy2_upstream.py --adaptive --stream-rtt 100 --rate "$rate" \
  0default.log 0adaptive.log 0measured.log 1adaptive.log 1measured.log 1default.log \
  2measured.log 2default.log 2adaptive.log
```

Inspect timing and failure fields even if the command exits successfully.
The common prefix is recomputed per matrix and cycle. The active latency
includes dispatch delay. Compare only within that prefix and matrix.
The measured limit uses internal monotonic time. The trace timestamp is
taken afterwards, so the verifier checks grant consistency and growth
bounds while the Go test checks the formula with explicit times.

### Median of short QUIC receive intervals

Follow the preceding guest and build procedure with the revision including
TestBurstLimit. Check that the race test ran and the stock client is identical.
Rotate default, burst, measured. The burst arm uses XCLI_LAB_CREDIT=burst
and the same 384 KiB initial window as measured. Keep the 8192 KiB maximum.
Use separate sets of nine boots for 80, 20 and 40 Mbps upstream.

```sh
python3.13 -B check_hy2_upstream.py --adaptive --burst --stream-rtt 100 --rate "$rate" \
  0default.log 0burst.log 0measured.log 1burst.log 1measured.log 1default.log \
  2measured.log 2default.log 2burst.log
```

Compare the two 384 KiB arms to assess the combined change in sampling
and filtering. Compare burst with default to quantify any throughput cost.
Use the first growth event at or above rate times 12,500 bytes to locate
when the receive window reached one nominal bandwidth-delay product
at 100 ms. This diagnostic uses the configured simulator rate only after
the run. It does not establish the rate available on a real path.

### Reuse a rate estimate within one HY2 connection

Use the preceding Rebound test build with TestConnectionHint. Verify the
Go race test ran. The original QUIC connection and stream controller
files are separately hash checked. Use only in isolated guests. Repeat
three rotations with independent boots per second-cycle rate, in order
80, 20, 40 Mbps. Use default (trace, 8192), burst (burst, 384) and
hint (hint, 384) as arm names (policy, initial KiB). The first cycle
always has 80 Mbps upstream. The guest runs

```sh
XCLI_LAB_CREDIT="$policy" python3 -B /tests/rewrite/hy2_scoped_soak.py \
  /binlab/stock /binlab/rebound bounded --rtt 100 --trace-windows 2 \
  --upstream-ms 105 --upstream-mbps 80 --next-rate "$next" \
  --stream-kib "$initial" --max-kib 8192 > /lab.log
/bin/busybox cat /lab.log
echo FINISHED
```

Run this in tests/rewrite for each second-cycle rate, with logs named by
rotation and arm. The verifier checks that the first cycle has no reuse
and only the hint arm in the second cycle reports a seed, linked to the
upload stream. The five fields are stream ID, age in ns, cached estimate,
fresh estimate and seed in bytes. This verifier expects an eligible cached
estimate and is not intended for expiration tests.

```sh
python3.13 -B check_hy2_upstream.py --adaptive --stream-rtt 100 \
  --rate 80 --next-rate "$next" \
  0default.log 0burst.log 0hint.log 1burst.log 1hint.log 1default.log \
  2hint.log 2default.log 2burst.log
```

For idle expiry use three boots per command below, 100 ms RTT and
80 Mbps upstream. The synthetic SOCKS read timeout is 90 seconds here.
The first test with the 30 second fixture timeout is archived separately.
Use the same echo stream across four 12 MiB uploads with application
pauses of 2, 40 and 2 seconds. The relay rejects client UDP endpoint
changes. A failure with "client transport replaced" indicates a change
of source, not necessarily failure of a real reconnect. Keep raw logs,
including failures. Print FINISHED only on successful exit.

```sh
export XCLI_LAB_CREDIT=hint
idle=/tests/rewrite/hy2_hint_idle.py
python3 -B "$idle" /binlab/stock /binlab/rebound
python3 -B "$idle" /binlab/stock /binlab/rebound --keepalive
python3 -B "$idle" /binlab/stock /binlab/stock --native
python3 -B "$idle" /binlab/stock /binlab/stock --native --keepalive
```

Only --keepalive sets client keepAlivePeriod to 10 seconds. The native
pair uses unmodified binaries and no window or sender changes. The
experimental pair must have no hint on the first and third uploads,
and a hint on the second and fourth. Check each successful record with
check_idle(rows, native=native). Remove the temporary client field to
restore the default. No public endpoints or production settings are used.

For a direct stock stream survival measurement copy hy2_idle_echo.py
to the guest instead of hy2_hint_idle.py. Do not start any further
uploads or requests. Send two different echo tokens on one connection
separated by 40 seconds with a synthetic target timeout of 90 seconds.
Boot separately per command. Run in order off/on, on/off, off/on across
three concurrent rotations.

```sh
python3 -B /tests/rewrite/hy2_idle_echo.py /binlab/stock
python3 -B /tests/rewrite/hy2_idle_echo.py /binlab/stock --keepalive
```

FINISHED indicates a classified observation. Inspect failure and second
in the JSON before counting any echo as a success.

### HY2 server timer gated by open TCP streams

Build a pristine client and modified server from the same pinned Xray
tree using local Go 1.27.5, native race support and a new output path.
This experiment uses only the server idle timer patch. No Bounded,
Rebound, or receive window experiment is included.

```sh
export GOWORK=off GOFLAGS='' GOTOOLCHAIN=local GOENV=off
python3.13 -B build_hy2_idle.py "$src" "$OUT/hold" --arch arm64 > build.log
grep -- '--- PASS: TestIdleHolds' build.log
cmp "$OUT/rebound/stock" "$OUT/hold/stock"
```

Use the idle echo guest setup above with those two binaries. Each boot
runs exactly one arm. Rotate active/stock/off, stock/off/active,
off/active/stock in three parallel guests, then run abort in three
independent guests. Each guest has no external NIC. The abort arm kills
only the synthetic client process it started. Never run this against
a service. Name each log srvhold followed by zero-based rotation index,
the letter x, arm name and .log.

```sh
python3 -B /tests/rewrite/hy2_idle_echo.py /binlab/stock /binlab/candidate "$arm"
echo FINISHED
```

For three further fresh boots copy hy2_idle_series.py alongside the
other scripts. Run the command below with the same binaries. Save logs
as holdlong0.log through holdlong2.log. Each guest measures 180 seconds
of application silence with a 240 second exit read timeout.

```sh
python3 -B /tests/rewrite/hy2_idle_series.py /binlab/stock /binlab/candidate
echo FINISHED
```

With all fifteen logs and build.log in the same directory run
python3.13 -B check_hy2_idle.py "$directory". The verifier checks the
measurement structure, not the desired outcome. Inspect failure, second,
closed_ms and late. The two arrays for packets and bytes are upstream
then downstream in [2,40) seconds after the first reply. late counts
packets at least two seconds after local closure or process termination.

### Two Mihomo users on one HY2 listener

Use the server timer build from the preceding section, and Mihomo Meta
v1.19.33 Linux ARM64 SHA-256
8c73570d9a5f388bc2f58eee0b347ccfab84fb3cf1a0f8f2cf5eac7005fbcdc0.
Copy hy2_mihomo_idle.py, hy2_scoped_soak.py, hy2_fair.py,
check_hy2_fair.py and rewrite/core/check_hy2_scope.py into the same
guest layout. Use independent isolated boots and no external interface.
Use a fresh temporary CA certificate per guest, trusted only by its two
local clients via SSL_CERT_FILE. The destination 192.0.2.1:443 is
terminated by the local SOCKS fixture. Keep stdout in a serial log and
print FINISHED only on success.

Run clean, weak, idle in separate batches. For each batch run three
parallel sequences with different first arms, index 0, 1, 2 respectively.
Rotate active stock off, stock off active, off active stock.
Use the following command in each guest, naming logs mhhold followed by
mode, r, index, x, arm and .log, for example mhholdweakr1xactive.log.

```sh
python3 -B /tests/rewrite/hy2_mihomo_idle.py /binlab/stock /binlab/candidate \
  /lab/mihomo "$arm" "$mode" "$index"
echo FINISHED
```

In a separate comparison run only clean and weak. Use mhcc instead of
mhhold as the prefix and append --sender-series to the Python command.
Rotate bbr stock reno, stock reno bbr, reno bbr stock. This selects only
the stock server and records the configured congestion setting. Use
the same stock hash and a fresh stock control in both comparisons.
Run python3.13 -B check_hy2_mihomo_idle.py "$directory" on all 45
logs with build.log. Check errors, per-user rates, overlap, dispatch
and lag before interpreting the summaries. A positive overlap means all
short requests were dispatched before either concurrent transfer ended.

### Mihomo HY2 stock sender endurance and regression checks

Use the stock Xray from the two-user experiment above (Linux ARM64
0263bd5bac2329ba421e59a04f989fedaf2937a66531626c7b7d7ada7120890c),
the same Mihomo and fixture layout plus hy2_mihomo_soak.py,
hy2_mihomo_fast.py and hy2_mihomo_mixed.py. Boot a new offline guest per
sample. Keep all serial logs, including failed starts separately. Use a
shell with set -e, bring up lo, run one command and echo FINISHED only on
success. Arm is stock or bbr. No actual user data or network is needed.

For the 30 minute pair run both guests concurrently (one per arm). Record
mhretrystock.log and mhsoakbbr.log. Do not concatenate runs.

```sh
python3 -B /tests/rewrite/hy2_mihomo_soak.py /binlab/stock /lab/mihomo "$arm"
```

After both guests stop run the fast series sequentially. Use seed 0, 1,
2 with stock then bbr, bbr then stock, stock then bbr. Use the same order
for a separate mixed series. Name logs mhfastr${seed}x${arm}.log and
mhmixedr${seed}x${arm}.log. The latter requires the WS guest's tc,
sch_netem, sch_prio, cls_u32, OpenSSL and libraries. Source the shell
script as PID 1 only in this disposable initramfs with arm and seed set.

```sh
python3 -B /tests/rewrite/hy2_mihomo_fast.py /binlab/stock /lab/mihomo "$arm" "$seed"
# In a different boot
. /bench_hy2_mixed_guest.sh
```

On the host in tests/rewrite run the following commands. Match a common
prefix by scheduled offset plus dispatch delay before the earliest bulk
completion in the pair. Also retain the all-request distribution and
errors. Mark windows with simulator P99 lag at least 5 ms or request or
transfer dispatch delay at least 50 ms. Keep both sides of such windows
in the primary comparison. The endurance sensitivity summary excludes
the corresponding pair of windows. Inspect timing and incomplete reads
separately. A successful parser run alone cannot establish improvement.

```sh
python3.13 -B -m unittest test_hy2_mihomo_soak
python3.13 -B check_hy2_mihomo_soak.py "$logs/mhretrystock.log" "$logs/mhsoakbbr.log"
python3.13 -B check_hy2_mihomo_fast.py "$logs"
python3.13 -B check_hy2_mihomo_mixed.py "$logs"
```

### Stock HY2 BBR profiles on the asymmetric link

Repeat the six independent fast boots above with arm bbr and an explicit
bbrProfile. Set profile to standard then conservative at seeds 0 and 2,
reverse at seed 1. Save each mhprofiler${seed}x${profile}.log, including
the success marker. Compare against the newly measured standard controls.
The heartbeat loop samples at most 50 times per user per stage. Its peak
RSS samples may miss the end of transfers longer than 12.5 seconds.

```sh
python3 -B /tests/rewrite/hy2_mihomo_fast.py /binlab/stock /lab/mihomo bbr "$seed" "$profile"
echo FINISHED
# Host, from tests/rewrite
python3.13 -B check_hy2_mihomo_fast.py "$logs" --profiles
```

### HY2 bounded opening with continuous BBR feedback

Build in an isolated working directory using the pinned unmodified
1b1647c Xray module, Go 1.27.5 with the race detector available, and a
new output directory. Run from tests/rewrite. The experimental server
replaces force-brutal for every such listener. Use only in the guest.

```sh
python3.13 -B build_hy2_start.py "$source" "$output" --arch arm64
```

Use both executables as /binlab/stock and /binlab/candidate. Add
hy2_mihomo_start.py to the stock sender endurance layout. Run weak
then fast in separate batches. For each use independent offline boots
with stock then start for seeds 0 and 2 and start then stock for seed 1.
Save mhstart${mode}r${seed}x${arm}.log from each serial port.

```sh
set -e
python3 -B /tests/rewrite/hy2_mihomo_start.py /binlab/stock /binlab/candidate /lab/mihomo "$arm" "$seed" "$mode"
echo FINISHED
# Host
python3.13 -B check_hy2_mihomo_start.py "$logs"
```

Check overlap, lag, failures, each user's rate and the first MiB as well
as aggregate results. Weak runs use the earlier two-user short workload,
fast runs use the 200 Mbps two-stage download. These short runs do not
establish endurance. Discard the trial binary to revert.

### HY2 queue confirmation trial

Use the bounded opening procedure immediately above with these changes.
Build with build_hy2_switch.py and add hy2_mihomo_switch.py to the guest.
Both arms run the same instrumented candidate with a force-brutal
listener. Run fast first, then weak. Use instant then confirm at seeds
0 and 2, confirm then instant at seed 1. Save each serial log under
mhswitch${mode}r${seed}x${arm}.log. Do not collect Xray logs. The guest
exports only synthetic controller indices and timing or loss observations.

```sh
set -e
python3 -B /tests/rewrite/hy2_mihomo_switch.py /binlab/stock /binlab/candidate /lab/mihomo "$arm" "$seed" "$mode"
echo FINISHED
# Host
python3.13 -B check_hy2_mihomo_switch.py "$logs"
```

Each event contains its controller index, kind, age in microseconds,
minimum and smoothed RTT in microseconds, and losses reported in that
feedback batch. Only the first pending observation is emitted. Later
below-threshold observations reset the timer without another log entry.
Consequently the interval between pending and switch can span multiple
episodes. Use the state machine tests to check resets. Exclude both
trial binaries from any production build.

### HY2 opening guard under abrupt capacity loss

Use the preceding switch experiment layout and command, adding --guard
to the build_hy2_switch.py invocation. Use the same candidate for both
arms. Run separate step, fast and steady batches in that order. Each
batch has fresh instant then confirm guests for seed 0, confirm then
instant for seed 1 and instant then confirm for seed 2. Use
mhguard${mode}r${seed}x${arm}.log and the same FINISHED marker.
Run python3.13 -B check_hy2_mihomo_guard.py "$logs" in tests/rewrite.

For this build the open event carries guest wall time in microseconds.
All other events still use controller age. The step and steady logs
include the scheduled download origin on the same guest clock.
Use differences only within a guest. The step downlink begins at 200
Mbps, falls to 20 at 600 ms and rises to 40 at 3000 ms. The upload
phase and steady trial use 40 Mbps both ways. The 10 ms queue bins
contain offered bytes, peak admitted delay in microseconds and discarded
packet count. Peak delay excludes propagation. Loss injection is separate.
The fast series retains the earlier 200 Mbps workload. Its event record
covers both stages together. Do not sum it across the two summaries.

### Shortening the bandwidth filter after HY2 congestion

Follow the previous guard layout with build_hy2_window.py in place of
build_hy2_switch.py, omitting --guard. Add hy2_mihomo_window.py to the
guest. Use that entry point instead of hy2_mihomo_switch.py. Both arms
enable the guard. The feedback filter spans ten rounds in default. For
short, only the next eight round transitions use a length of two before
restoring ten. No samples are cleared explicitly. Each WIN record refers
to the sender index and the round at the handoff, not a packet count.

Use step then steady then fast, default then short at seeds 0 and 2,
short then default at seed 1. Keep mhwindow${mode}r${seed}x${arm}.log.
Run python3.13 -B check_hy2_mihomo_guard.py "$logs" --windows from
tests/rewrite. The verifier checks controller indices against the
handoff events, matches the actual transfer overlap and reports queue
discard counts after both connections switched. Check per-run results
before pooling. The guest still has no access to external networks.

### Early recovery probes with a low RTT

Use the preceding shortened-window layout and build_hy2_probe.py.
Both arms use a shortened window. Run the same hy2_mihomo_window.py
entry point, normal then early for seeds 0 and 2, early then normal for
seed 1. Keep mhprobe${mode}r${seed}x${arm}.log. Run
python3.13 -B check_hy2_mihomo_guard.py "$logs" --probe on the host.

PROBE records contain a local controller index, consecutive probe count,
round and guest time in microseconds. They include only transitions to
offset zero made by the new condition. Offset seven can also advance to
zero under the existing schedule. These counts do not measure additional
packets. Keep the per-connection budget and check the trigger against
each handoff round. The summary reports input to the simulated queue
over [3,3.5), [3.5,4), [4,4.5) and [4.5,5) seconds, including packet
headers and retransmissions. Use application bytes divided by elapsed
transfer time for goodput. No production installation is supported.
