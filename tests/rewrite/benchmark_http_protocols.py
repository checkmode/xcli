"""Offline panel protocol comparison. Run as non-root in an isolated loopback
namespace with nginx HTTP/2 + HTTP/3, openssl, python h2 and aioquic.
Use netem on the isolated loopback device to model RTT. No external traffic.
"""
import asyncio
import os
import ssl
import time
import tempfile
import subprocess
import statistics
from pathlib import Path
from h2.connection import H2Connection
from h2.events import DataReceived, StreamEnded, ResponseReceived
from aioquic.asyncio import connect, QuicConnectionProtocol
from aioquic.h3.connection import H3Connection, H3_ALPN
from aioquic.h3.events import DataReceived as Data3, HeadersReceived
from aioquic.quic.configuration import QuicConfiguration

HOST = "127.0.0.1"
PORT = 19443
COUNT = 12
BODY = b"x" * 1024
HEADERS = [
    (b":method", b"GET"),
    (b":scheme", b"https"),
    (b":authority", b"localhost"),
    (b":path", b"/fixture"),
]


class Three(QuicConnectionProtocol):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.http = H3Connection(self._quic)
        self.responses = {}
        self.done = asyncio.Event()

    def quic_event_received(self, event):
        for e in self.http.handle_event(event):
            if isinstance(e, HeadersReceived):
                assert dict(e.headers)[b":status"] == b"200"
            if isinstance(e, Data3):
                self.responses[e.stream_id].extend(e.data)
                if e.stream_ended:
                    assert self.responses.pop(e.stream_id) == BODY
                    if not self.responses:
                        self.done.set()

    async def batch(self):
        self.done.clear()
        for _ in range(COUNT):
            stream = self._quic.get_next_available_stream_id()
            self.responses[stream] = bytearray()
            self.http.send_headers(stream, HEADERS, end_stream=True)
        self.transmit()
        await self.done.wait()


async def http1(stream):
    reader, writer = stream
    for _ in range(COUNT // 6):
        writer.write(b"GET /fixture HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()
        assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200")
        assert await reader.readexactly(len(BODY)) == BODY


async def http2(stream, conn):
    reader, writer = stream
    pending = {}
    for _ in range(COUNT):
        i = conn.get_next_available_stream_id()
        pending[i] = bytearray()
        conn.send_headers(i, HEADERS, end_stream=True)
    while pending:
        writer.write(conn.data_to_send())
        await writer.drain()
        packet = await reader.read(65536)
        if not packet:
            raise EOFError
        for e in conn.receive_data(packet):
            if isinstance(e, ResponseReceived):
                assert dict(e.headers)[b":status"] == b"200"
            elif isinstance(e, DataReceived):
                pending[e.stream_id].extend(e.data)
                conn.acknowledge_received_data(e.flow_controlled_length, e.stream_id)
            elif isinstance(e, StreamEnded):
                assert pending.pop(e.stream_id) == BODY


async def trial(proto):
    async def measure(batch):
        await batch()
        warm = time.perf_counter()
        await batch()
        return (warm - start) * 1000, (time.perf_counter() - warm) * 1000

    if proto == "h3":
        cfg = QuicConfiguration(
            is_client=True, alpn_protocols=H3_ALPN, server_name="localhost"
        )
        cfg.load_verify_locations("cert.pem")
        start = time.perf_counter()
        async with connect(HOST, PORT, configuration=cfg, create_protocol=Three) as c:
            return await measure(c.batch)
    ctx = ssl.create_default_context(cafile="cert.pem")
    ctx.set_alpn_protocols([proto])
    start = time.perf_counter()
    streams = await asyncio.gather(
        *(
            asyncio.open_connection(HOST, PORT, ssl=ctx, server_hostname="localhost")
            for _ in range(6 if proto == "http/1.1" else 1)
        )
    )
    try:
        for _, writer in streams:
            assert writer.get_extra_info("ssl_object").selected_alpn_protocol() == proto
        if proto == "h2":
            conn = H2Connection()
            conn.initiate_connection()
            return await measure(lambda: http2(streams[0], conn))
        return await measure(lambda: asyncio.gather(*(http1(s) for s in streams)))
    finally:
        for _, writer in streams:
            writer.close()


async def main():
    results = {k: [] for k in ["http/1.1", "h2", "h3"]}
    for _ in range(int(os.environ.get("XCLI_HTTP_ROUNDS", "5"))):
        for proto, rows in results.items():
            row = await asyncio.wait_for(trial(proto), timeout=6)
            rows.append(row)
            print(proto, *[round(x, 2) for x in row])
    for k, rows in results.items():
        print(
            k,
            "median cold/warm ms",
            *[round(statistics.median(col), 2) for col in zip(*rows)],
        )


if __name__ == "__main__":
    if not __debug__ or not os.getuid():
        raise RuntimeError("use non-root Python with assertions")
    with tempfile.TemporaryDirectory() as root:
        os.chdir(root)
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
        Path("nginx.conf").write_text(
            f"""
daemon off;
master_process off;
pid {root}/nginx.pid;
error_log stderr error;
events {{ worker_connections 512; }}
http {{
 access_log off;
 client_body_temp_path body;
 proxy_temp_path proxy;
 fastcgi_temp_path fcgi;
 uwsgi_temp_path uwsgi;
 scgi_temp_path scgi;
 server {{
  listen {HOST}:{PORT} ssl;
  listen {HOST}:{PORT} quic reuseport;
  http2 on;
  http3 on;
  ssl_protocols TLSv1.3;
  ssl_certificate cert.pem;
  ssl_certificate_key key.pem;
  location = /fixture {{return 200 "{BODY.decode()}";}}
 }}
}}
"""
        )
        proc = subprocess.Popen(
            ["/usr/sbin/nginx", "-e", "stderr", "-p", root + "/", "-c", "nginx.conf"]
        )
        try:
            time.sleep(0.2)
            assert proc.poll() is None
            asyncio.run(main())
        finally:
            proc.terminate()
            proc.wait(timeout=4)
