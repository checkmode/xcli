"""Linux loopback benchmark for XCLI's TLS WebSocket to SOCKS path.

Run as an unprivileged user on a test host with Xray, nginx stream and openssl.
Set XRAY to the binary path and BENCH_STREAMS to 1 or 4. No production
configuration is read. The in-process SOCKS fixture terminates all traffic.
Set BENCH_LAYER=reality for a loopback Reality client with an ephemeral TLS target.
Set BENCH_COLD=target-first or core-first with reality to compare staggered
first requests with the local TLS endpoint started before or after Xray.
Offsets are from fixture readiness, not from process creation.
Set BENCH_LAYER=stream to vary the outer TCP buffer while holding the
WebSocket buffer at 16 KiB. The default varies the WebSocket buffer.
0 KiB means nginx defaults. Speeds are decimal Mbit/s, CPU time is per
256 MiB trial. First-byte and echo samples are sequential in both modes.
"""
from concurrent.futures import ThreadPoolExecutor
import contextlib, json, os, socket, socketserver, statistics, subprocess, tempfile, threading, time, uuid
from pathlib import Path

HOST = "127.0.0.1"
XRAY = os.getenv("XRAY", "/usr/local/lib/xray-gateway/xray")
CHUNK = bytes(range(256)) * 256
LAYER = os.getenv("BENCH_LAYER", "websocket")
if LAYER not in ("websocket", "stream", "reality"):
    raise ValueError("BENCH_LAYER must be websocket, stream, or reality")
COLD = os.getenv("BENCH_COLD", "")
if COLD not in ("", "target-first", "core-first"):
    raise ValueError("BENCH_COLD must be target-first or core-first")
if COLD and LAYER != "reality":
    raise ValueError("BENCH_COLD requires BENCH_LAYER=reality")
PARALLEL = int(os.getenv("BENCH_STREAMS", "1"))
if PARALLEL not in (1, 4):
    raise ValueError("BENCH_STREAMS must be 1 or 4")
COUNT = 512 // PARALLEL
BLOCKS = CHUNK * COUNT


def receive(s, size):
    data = bytearray()
    while len(data) < size:
        chunk = s.recv(min(size - len(data), 262144))
        if not chunk:
            raise EOFError(len(data))
        data.extend(chunk)
    return data


class Target(socketserver.BaseRequestHandler):
    def handle(self):
        s = self.request
        s.settimeout(10)
        version, n = receive(s, 2)
        assert version == 5 and 0 in receive(s, n)
        s.sendall(bytes([5, 0]))
        assert receive(s, 10) == bytes([5, 1, 0, 1, 192, 0, 2, 1, 1, 187])
        s.sendall(bytes([5, 0, 0, 1, 127, 0, 0, 1, 0, 0]))
        op = s.recv(1)
        if op == b"d":
            s.sendall(BLOCKS)
        elif op == b"u":
            if receive(s, len(BLOCKS)) == BLOCKS:
                s.sendall(b"K")
        elif op == b"e":
            while True:
                data = s.recv(1024)
                if not data:
                    break
                s.sendall(data)


def port():
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def process(cmd, env=None):
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, env=env)
    try:
        time.sleep(0.16)
        if p.poll() is not None:
            raise RuntimeError(cmd[0])
        yield p
    finally:
        if p.poll() is None:
            p.terminate()
        p.wait(timeout=5)


def cpu(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().split()
    return (int(fields[13]) + int(fields[14])) / os.sysconf("SC_CLK_TCK")


def run():
    if not __debug__:
        raise RuntimeError("payload validation requires assertions")
    if not os.getuid():
        raise RuntimeError("run as unprivileged user")
    with tempfile.TemporaryDirectory() as root, socketserver.ThreadingTCPServer(
        (HOST, 0), Target
    ) as target:
        os.chdir(root)
        threading.Thread(target=target.serve_forever, daemon=True).start()
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "ec",
                "-pkeyopt",
                "ec_paramgen_curve:P-256",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=DNS:localhost",
                "-keyout",
                "key.pem",
                "-out",
                "cert.pem",
            ],
            check=True,
            stderr=subprocess.DEVNULL,
        )
        ports = set()
        while len(ports) < 4:
            ports.add(port())
        front, tls, ws, local = ports
        client_id = str(uuid.uuid4())
        stream = dict(network="ws", wsSettings=dict(path="/bench"))
        server = dict(
            log=dict(loglevel="error", access="none"),
            stats={},
            policy=dict(
                levels={
                    "0": dict(
                        statsUserUplink=True,
                        statsUserDownlink=True,
                        statsUserOnline=True,
                    )
                }
            ),
            inbounds=[
                dict(
                    listen=HOST,
                    port=ws,
                    protocol="vless",
                    settings=dict(
                        decryption="none", clients=[dict(id=client_id, email="fixture")]
                    ),
                    streamSettings=stream,
                )
            ],
            outbounds=[
                dict(
                    protocol="socks",
                    settings=dict(
                        servers=[dict(address=HOST, port=target.server_address[1])]
                    ),
                )
            ],
        )
        client = dict(
            log=dict(loglevel="error", access="none"),
            inbounds=[
                dict(
                    listen=HOST,
                    port=local,
                    protocol="dokodemo-door",
                    settings=dict(address="192.0.2.1", port=443, network="tcp"),
                )
            ],
            outbounds=[
                dict(
                    protocol="vless",
                    settings=dict(
                        vnext=[
                            dict(
                                address=HOST,
                                port=front,
                                users=[dict(id=client_id, encryption="none")],
                            )
                        ]
                    ),
                    streamSettings=dict(
                        **stream,
                        security="tls",
                        tlsSettings=dict(
                            certificates=[
                                dict(usage="verify", certificateFile=root + "/cert.pem")
                            ],
                            serverName="localhost",
                            alpn=["http/1.1"],
                        ),
                    ),
                )
            ],
        )
        if LAYER == "reality":
            key = subprocess.check_output([XRAY, "x25519"], text=True)
            parts = [
                line.split(":", 1)[1].strip()
                for line in key.splitlines()
                if ":" in line
            ]
            short_id = os.urandom(8).hex()
            inbound = server["inbounds"][0]
            outbound = client["outbounds"][0]
            inbound["settings"]["clients"][0]["flow"] = "xtls-rprx-vision"
            outbound["settings"]["vnext"][0]["users"][0]["flow"] = "xtls-rprx-vision"
            inbound["streamSettings"] = dict(
                network="tcp",
                security="reality",
                tcpSettings=dict(acceptProxyProtocol=True),
                realitySettings=dict(
                    target=f"{HOST}:{tls}",
                    serverNames=["localhost"],
                    privateKey=parts[0],
                    shortIds=[short_id],
                    xver=0,
                ),
            )
            outbound["streamSettings"] = dict(
                network="tcp",
                security="reality",
                realitySettings=dict(
                    serverName="localhost",
                    fingerprint="chrome",
                    publicKey=parts[1],
                    shortId=short_id,
                ),
            )
        for name, config in [("server", server), ("client", client)]:
            Path(name + ".json").write_text(json.dumps(config))
        env = dict(os.environ, SSL_CERT_FILE=root + "/cert.pem", GOMAXPROCS="2")
        with contextlib.ExitStack() as stack:

            def start_pair():
                server_proc = stack.enter_context(
                    process([XRAY, "run", "-c", "server.json"], env)
                )
                stack.enter_context(process([XRAY, "run", "-c", "client.json"], env))
                return server_proc

            if COLD != "target-first":
                core = start_pair()
            trials = [0, 16, 8, 8, 16, 0, 16, 0, 8, 0, 8, 16]
            if LAYER == "stream":
                trials = [0, 32, 32, 0, 32, 0, 0, 32]
            if LAYER == "reality":
                trials = [0]
            for size in trials:
                ws_size = 16 if LAYER == "stream" else size
                extra = (
                    f"proxy_buffer_size {ws_size}k; proxy_buffers 4 {ws_size}k;"
                    if ws_size
                    else ""
                )
                tcp = (
                    f"proxy_buffer_size {size}k;" if LAYER == "stream" and size else ""
                )
                Path("nginx.conf").write_text(
                    f"""
load_module /usr/lib/nginx/modules/ngx_stream_module.so;
worker_processes 1;
daemon off;
master_process off;
pid {root}/nginx.pid;
error_log stderr error;
events {{ worker_connections 512; }}
stream {{
 map $ssl_preread_server_name $backend {{ localhost 127.0.0.1:{ws if LAYER=="reality" else tls}; default 127.0.0.1:9; }}
 server {{ listen 127.0.0.1:{front}; ssl_preread on; {tcp} proxy_pass $backend; proxy_protocol on; }}
}}
http {{
 access_log off;
 client_body_temp_path body;
 proxy_temp_path proxy;
 fastcgi_temp_path fcgi;
 uwsgi_temp_path uwsgi;
 scgi_temp_path scgi;
 server {{
  listen 127.0.0.1:{tls} ssl {"" if LAYER=="reality" else "proxy_protocol"};
  {"http2 on;" if LAYER=="reality" else ""}
  ssl_protocols TLSv1.2 TLSv1.3;
  ssl_certificate cert.pem;
  ssl_certificate_key key.pem;
  ssl_session_cache shared:SSL:1m;
  ssl_session_tickets off;
  location = /bench {{
   proxy_pass http://127.0.0.1:{ws};
   proxy_http_version 1.1;
   proxy_set_header Upgrade $http_upgrade;
   proxy_set_header Connection upgrade;
   proxy_set_header Host $host;
   proxy_buffering off;
   {extra}
  }}
 }}
}}
"""
                )
                with process(
                    [
                        "/usr/sbin/nginx",
                        "-e",
                        "stderr",
                        "-p",
                        root + "/",
                        "-c",
                        "nginx.conf",
                    ]
                ) as nginx:

                    def connect():
                        return socket.create_connection((HOST, local), timeout=10)

                    if COLD:
                        if COLD == "target-first":
                            start_pair()
                            # Match the nginx startup interval in core-first mode.
                            time.sleep(0.16)
                        start = time.monotonic()

                        def first_byte(offset):
                            time.sleep(max(0, start + offset - time.monotonic()))
                            sent = time.monotonic()
                            with connect() as sock:
                                sock.sendall(b"eX")
                                assert receive(sock, 1) == b"X"
                                return {
                                    "offset_ms": round((sent - start) * 1000),
                                    "first_byte_ms": round(
                                        (time.monotonic() - sent) * 1000, 2
                                    ),
                                }

                        offsets = [0, 1, 2, 3, 4, 4.8, 5.3, 6]
                        with ThreadPoolExecutor(max_workers=len(offsets)) as pool:
                            print(
                                json.dumps({COLD: list(pool.map(first_byte, offsets))})
                            )
                        continue

                    times = []
                    for _ in range(15):
                        t = time.perf_counter()
                        with connect() as s:
                            s.sendall(b"eX")
                            assert receive(s, 1) == b"X"
                            times.append((time.perf_counter() - t) * 1000)
                    lat = []
                    with connect() as s:
                        s.sendall(b"eX")
                        assert receive(s, 1) == b"X"
                        for _ in range(150):
                            t = time.perf_counter()
                            s.sendall(b"Y")
                            assert receive(s, 1) == b"Y"
                            lat.append((time.perf_counter() - t) * 1000)
                    speeds = {"d": [], "u": []}
                    base = cpu(nginx.pid)
                    start = cpu(core.pid)

                    def transfer(op):
                        with connect() as s:
                            s.sendall(op.encode())
                            if op == "u":
                                s.sendall(BLOCKS)
                                assert receive(s, 1) == b"K"
                                return None
                            return receive(s, len(BLOCKS))

                    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
                        for _ in range(4):
                            for op in speeds:
                                t = time.perf_counter()
                                results = list(pool.map(transfer, [op] * PARALLEL))
                                elapsed = time.perf_counter() - t
                                if op == "d":
                                    assert all(data == BLOCKS for data in results)
                                speeds[op].append(
                                    round(PARALLEL * len(BLOCKS) * 8 / elapsed / 1e6)
                                )
                                del results
                    print(
                        size,
                        "KiB",
                        LAYER,
                        speeds,
                        "first/echo/p95 ms",
                        *[
                            round(x, 3)
                            for x in [
                                statistics.median(times),
                                statistics.median(lat),
                                sorted(lat)[142],
                            ]
                        ],
                        "nginx/core CPU s",
                        round(cpu(nginx.pid) - base, 3),
                        round(cpu(core.pid) - start, 3),
                    )
                time.sleep(0.25)
        target.shutdown()


if __name__ == "__main__":
    run()
