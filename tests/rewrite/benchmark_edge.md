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
direct test destination is a loopback echo server. Each unit expires after
180 seconds and has a 512 MiB memory limit and 75% of one CPU. No persistent
system settings are changed. Stop the transient unit to interrupt a trial.

The six expected rows cover one and four workers for each transport.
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
  capacity. This is a latency baseline, not a sustained stability test.
