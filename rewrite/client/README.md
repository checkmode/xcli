# Optional Xray WebSocket client profile

For a dedicated Xray client with a single TCP-only loopback SOCKS or
dokodemo-door inbound and one VLESS WebSocket TLS outbound, create a
separate short-connection profile from an existing local JSON configuration.

```sh
python3 rewrite/client/ws_mux.py client.json client-mux.json
xray run -test -config client-mux.json
```

The output is a new private file. It contains the same account material as
the input. Keep both outside version control. The tool makes no network
requests, does not start services and refuses existing output files. Only
the outbound mux setting changes. Existing mux policies, multiple upstreams,
UDP, Reality and Vision are unsupported. Use the original client file to
roll back. No subscription or server changes are required.

Xray shares a carrier across up to four concurrent logical streams. This
can reduce repeated WebSocket handshakes. The first connection still pays
for setup. A stalled or closed carrier can affect multiple streams, so
compare long downloads, network loss and tail latency before adopting it.
This profile is specific to Xray clients. Do not import it as a Clash or
Shadowrocket subscription. See [test methodology](../../tests/rewrite/benchmark_edge.md).
