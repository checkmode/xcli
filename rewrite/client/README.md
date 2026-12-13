# Optional Xray WebSocket client profile

This is an experimental short-connection option. Keep the original profile
for sustained transfers. In a five-minute matched-volume test the server
Xray peak RSS increased from about 34 to 60 MiB with idle reuse.
See [the measured trade-offs](../../tests/rewrite/forwarding-results-20261212.md).

For a dedicated Xray client with a single TCP-only loopback SOCKS or
dokodemo-door inbound and one VLESS WebSocket TLS outbound, create a
separate short-connection profile from an existing local JSON configuration.

```sh
python3 rewrite/client/ws_mux.py client.json client-mux.json
xray run -test -config client-mux.json
```

The output is a new private file. It contains the same account material as
the input. Keep both outside version control. The tool makes no network
requests, does not start services and refuses existing output files. With the default command only
the outbound mux setting changes. Existing mux policies, multiple upstreams,
UDP, Reality and Vision are unsupported. Use the original client file to
roll back. No subscription or server changes are required.

Without early data or a separate port the tool defaults to `--concurrency 1`. Xray can reuse an idle WebSocket
for later connections, while each simultaneous stream has its own carrier.
The initial connection and a replacement after failure still pay for setup.
Use `--concurrency 2` or `--concurrency 4` only when accepting that a single
carrier failure can interrupt two or four active streams together. No mode
replays lost writes. Compare long downloads, network loss and tail latency
before adopting it.
This profile is specific to Xray clients. Do not import it as a Clash or
Shadowrocket subscription. See [test methodology](../../tests/rewrite/benchmark_edge.md).

## Separate loopback port for short requests

When one client handles both workloads, keep the existing port for uploads,
downloads and unknown traffic. For an otherwise unrouted profile, create
a second port for applications that explicitly opt into idle reuse.

```sh
python3 rewrite/client/ws_mux.py client.json client-split.json --interactive-port 1081
xray run -test -config client-split.json
```

Choose an unused local port. The output retains the first inbound and
default outbound, copies the inbound authentication and TLS settings, and
routes TCP from the second loopback port to a copy of the same fixed exit
with concurrency 1. Point only short-request applications at the new port.
For example, a TCP-only SOCKS client can use 1081 for API requests and
keep its existing port for file transfers. A dokodemo-door profile keeps
its original destination on both ports.

This mode has no automatic traffic classification. A large transfer sent
to the new port still incurs Mux buffering. Existing routing policies,
chained outbounds, transparent redirection, a second concurrency option
and port ranges are unsupported. The check cannot reserve a port. Test the
profile locally before switching applications. Roll back by returning
applications to the original port and using the original configuration.

## Optional Xray WebSocket early data

This mode may place authentication and application bytes in the
`Sec-WebSocket-Protocol` upgrade header. Use it only when every TLS
terminator is trusted, forwards this header unchanged and excludes its
value from logs and traces. Leave it off when any intermediary is unknown.
Stripping or rewriting the header can break connections. Do not replay
requests automatically after a failure.

For an existing dedicated profile, choose one of these commands.

```sh
python3 rewrite/client/ws_mux.py client.json client-early.json --early-data
python3 rewrite/client/ws_mux.py client.json client-split-early.json --interactive-port 1081 --early-data
```

The first command enables early data alone and preserves routing without
adding Mux. The second applies it only on the new interactive port with
idle reuse. Both use Xray's `?ed=2048` path option. Neither enables TLS
0-RTT. Existing query strings, subprotocol headers, ambiguous paths and
explicit `--concurrency` combinations are rejected. Use a simple absolute
path such as `/fixture`. Validate the new file with `xray run -test -config`
and test an actual short request through the complete trusted path.
Return to the original file or regenerate without the early-data option
to roll back. No server settings or subscription defaults are changed.

### Dedicated WebSocket fallback port

When a dedicated client file already contains only the authorized
WebSocket backup, enable both optimizations on its existing port with

```sh
python3 rewrite/client/ws_mux.py backup.json backup-candidate.json --idle-reuse --early-data
xray run -test -config backup-candidate.json
```

This applies to all TCP traffic in that file. Use a dedicated short
request workload. The helper retains the existing inbound, user, TLS
verification and route. It neither creates a Hysteria2 path nor chooses
between transports. Idle reuse alone is equivalent to concurrency one.
Early data still requires explicit opt-in and the trusted, header-safe
path described above. For an unknown intermediary omit --early-data.
Keep the original client file for rollback. The
[paired benchmark](../../tests/rewrite/benchmark_edge.md#first-requests-after-an-active-peer-replacement)
measures the initial cost separately from steady-state latency.

## Mihomo fixed exits

The Rust panel accepts the optional boolean `clash_fixed_ws_early_data`
in its settings. It defaults to false. When true, newly rendered Clash
profiles add `max-early-data: 2048` and
`early-data-header-name: Sec-WebSocket-Protocol` only to the WebSocket
leg of fixed VLESS exits. The Hysteria2 preference, destination, node
names and user permissions stay unchanged. No changes are needed to the
Shadowrocket or generic subscription.

For a single fixed exit per test user, omit both the global and user-list
keys. Use the internal user ID and the exact managed exit tag. Example
with synthetic values only

```json
{
  "clash_fixed_ws_early_data_pairs": [
    {"user_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","tag":"residential-41"}
  ]
}
```

Up to 1,000 distinct pairs are accepted. The renderer checks both fields
on each authorized fixed WebSocket. Missing and dynamic exits have no effect.
Selection follows the tag, so remove stale entries before reassigning tags.
Clear the array, reload settings and refresh the affected subscriptions to
roll back. Existing connections retain their original transport. Compare
the same fixed HTTPS exit before and after refreshing, with an unchanged
control user. Record which transport actually carried the request, since
normal fallback still prefers HY2. Never log handshake header values.
Keep the global, per-user and pair settings mutually exclusive.

For a limited rollout, omit the global key entirely and set
`clash_fixed_ws_early_data_users` to an array of internal panel user IDs
(up to 1,000 distinct 32-character lowercase hexadecimal strings). Do not
use usernames, node UUIDs or subscription tokens. An empty list enables
nobody. The panel rejects mixed global and scoped settings, even when the
global flag is false. An older renderer ignoring the list retains its
disabled default. This setting changes all managed fixed WS legs for
the selected users only. It grants no additional nodes. Validate before
applying, then reload the panel settings and refresh affected subscriptions.
Rollback requires removing the list or clearing it, reloading settings
and refreshing the same clients. Cached subscriptions can outlive rollback.

[Local handshake verification and deployment checks](../../tests/rewrite/forwarding-ws-canary-20261214.md).

Validate the complete TLS termination path before enabling this setting.
The WebSocket upgrade header can carry the first protocol bytes, including
authentication data. Use only with trusted intermediaries that forward this
header unchanged and exclude it from logs. Clients or intermediaries without
support can fail to connect. To roll back, remove the key or set it to false,
reload panel settings and refresh the client subscription. The test runner
uses only synthetic profiles. See [Mihomo comparisons](../../tests/rewrite/benchmark_edge.md).

## Hybrid client experiment

Use only with a dedicated Xray test endpoint that already serves both
WebSocket over HTTP/1.1 and XHTTP stream-one over HTTP/2 on the same
verified TLS host and port. Both paths must authorize the same account
and route to the same exit. The generator cannot verify server routing.
There is no automatic discovery or fallback. Existing WebSocket-only
endpoints cannot use this option. Keep the original file for rollback.

```sh
python3 rewrite/client/ws_mux.py client.json hybrid.json \
    --interactive-port 1081 --bulk-xhttp-path /bench/
xray run -test -config hybrid.json
```

The path above is for the isolated fixture. Use the matching XHTTP
directory on your test endpoint. The original port sends all its traffic
through XHTTP. Direct interactive applications explicitly to the second
loopback port, which uses WebSocket with concurrency one. The tool copies
the identity, TLS verification settings and socket options. It requires
a plain WebSocket path, no extra WebSocket headers and no existing routing
policy. The client file contains private account data. Keep it local.
Restore the original profile to return both workloads to WebSocket.

## Passive transport selection for short operations

[TransportBreaker](transport_breaker.py) is an experimental in-process
Python policy for a caller that already owns two authorized transports
to the same fixed exit. It runs no server and makes no connections on
its own. The [fixture](../../tests/rewrite/benchmark_forward.py) uses
Hysteria2 as primary and WebSocket as secondary. Existing subscriptions,
Clash, Shadowrocket and Xray binaries do not invoke this Python policy.

Use a separate instance per account, exit and workload class. Check
both routes' permissions and fixed-exit mapping before use. Rebuild the
instance when those mappings change. Never substitute a direct path.
Only use for short operations whose response deadline and completion
the caller understands. File transfers, streams and slow application
responses can look like a stall. A failure after writing may mean that
the remote side already processed the operation.

```python
from transport_breaker import TransportBreaker

policy = TransportBreaker(adaptive=True)

def request_once(operation, primary, secondary):
    ticket = policy.begin()
    transport = primary if ticket is not None else secondary
    ok = False
    try:
        reply = transport.exchange_verified(operation, timeout=2)
        ok = True
        return reply
    finally:
        policy.finish(ticket, success=ok)
```

The example assumes an application-provided exchange function that raises
on transport failure. Valid application error responses also prove that
the transport works. Do not feed local validation errors into this policy.
Bound application concurrency and always finish in a finally block.
The policy retains one ticket per outstanding primary operation, stores
up to 32 recent timings, and ignores late results from a prior generation.
A secondary failure propagates to the caller. No request is replayed.

The default hard stall is 450 ms. The optional adaptive threshold uses
1.5 times the recent primary P95 after eight successes, with a 50 ms
floor capped by the hard threshold. While a reply is overdue, new work
can use the secondary. A success before the hard trip allows immediate
return. A hard trip also occurs on an uncontradicted transport failure.
After a 32 s cooldown only one new operation tests the primary. Other
operations continue on the secondary until the test succeeds. All
decisions are made on application activity. There are no timer threads
or synthetic probes. To roll back, route new operations through the
original transport and allow outstanding operations to finish.

### One late primary reply

For a short operation with a two-second deadline and a potentially slow
origin, `TransportBreaker(adaptive=True, late_window=1)` permits a
verified success from the sole outstanding operation to end a silence
cooldown during its first second. This exception is disabled by default.
It never applies to an explicit failure, concurrent pending calls,
an expired window or a new probe. This late reply is excluded from
the normal latency history. It can still be followed by a real outage.
A successful reply only proves progress up to that instant. Set
`late_window=0` to restore strict cooldown.

### Limiting isolated timing spikes

For an application with occasional unusually slow replies and
a separate authorized backup, `TransportBreaker(adaptive=True,
limit_jitter=True)` bounds the recent P95 estimate to 1.1 times the
recent P75 before computing the soft threshold. For example, with
P75 at 142 ms and P95 at 192 ms, the threshold becomes about 234 ms
instead of 288 ms. A new operation at 250 ms can then take the backup.
Sustained slow replies also raise P75. The hard timeout and cooldown
are unchanged. This option can divert work during benign delays.
Keep the default disabled when avoiding unnecessary switches matters
more than recovering the next short request. Disable it to roll back.

## Native Xray session lifetime experiment

The [offline builder](build_mux_trial.py) uses a temporary Go overlay
against a clean Xray source tree at commit
`1b1647cd9ddf0abc34b981d4611fc03bcac1ca74`. It checks the original
outbound handler hash, leaves that tree intact and creates a new binary.
Use a trusted source checkout. The handler checksum alone does not
verify the rest of the tree. The client is for isolated experiments,
outside the normal distribution and deployment process.

```sh
set -e
src=/path/to/clean/Xray-core
test "$(git -C "$src" rev-parse HEAD)" = 1b1647cd9ddf0abc34b981d4611fc03bcac1ca74
test -z "$(git -C "$src" status --porcelain)"
GOOS=linux GOARCH=amd64 CGO_ENABLED=0 python3 rewrite/client/build_mux_trial.py "$src" ./mux-trial
```

Only the test build recognizes `XCLI_WS_SESSIONS=1024`. It increases
the cumulative number of sessions admitted by a TLS WebSocket Mux
worker tagged `interactive-out` with concurrency one. This matches the
separate port generated by `ws_mux.py --interactive-port`. The limit
on simultaneous sessions remains one. A different tag, transport,
concurrency or environment value leaves the original strategy in
place. XUDP has its own unchanged strategy. There is no server patch,
protocol negotiation, proactive opening or application retry.

Use the [isolated runner](../../tests/rewrite/benchmark_edge.md#native-xray-session-budget)
to compare the two limits. Early data in that fixture is a separate
option. Roll back by discarding the experiment binary and using the
original Xray client. Omit the variable for the original lifetime in
the test build. Existing installed clients, Clash and Shadowrocket
do not read this switch.

### Experimental Linux timer for interactive connections

Upstream trials reduced pooled P99 but increased P95 and retransmissions.
Keep this disabled outside controlled experiments. For a dedicated
Xray Linux client on a stable low-RTT path with sporadic
upstream loss, test a separate profile on a spare port.

```sh
python3 rewrite/client/ws_mux.py client.json client-rto.json --interactive-port 1081 --linux-rto-60ms
```

This adds TCP_RTO_MIN_US=60000 only to the interactive WebSocket dialer.
Existing custom socket options on that dialer are incompatible. Use only
with a target kernel and Xray supporting this option. Generation is offline
and cannot verify those capabilities. Check actual timers on the target.
A lower minimum can cause extra retransmissions on variable-delay paths.
The original port and downstream server are unchanged. Revert by using
the original profile. No subscription or mobile client changes are needed.
See the [directional trials](../../tests/rewrite/forwarding-rto-20261213.md)
for measured conditions and limitations.

The [mixed-load follow-up](../../tests/rewrite/forwarding-load-20261213.md)
found little pooled client-only P99 improvement under bidirectional
loss and jitter. Bulk rates and heartbeat tails varied considerably.
Do not enable the flag for general use on the strength of the
single-direction results.
