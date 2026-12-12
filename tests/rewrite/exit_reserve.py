"""Single-use, pre-authentication socket reserve for the loopback fixture only."""
import contextlib
import select
import socket
import socketserver
import threading
import time

EXIT = ("127.0.0.1", 19444)


def read_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size-len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return bytes(data)


def negotiate(greeting):
    sock = socket.create_connection(EXIT, timeout=2)
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.sendall(greeting)
        if read_exact(sock, 2) != b"\x05\x02":
            raise ValueError("fixture requires authentication")
        return sock
    except BaseException:
        sock.close()
        raise


class Reserve:
    def __init__(self, cut=False):
        self.lock = threading.Condition()
        self.spare = None
        self.pending = None
        self.closed = False
        self.cut = cut
        self.stats = dict(hit=0, miss=0, stale=0, prepared=0, failed=0, cut=0)

        self.worker = threading.Thread(target=self.fill, daemon=True)
        self.worker.start()

    def fill(self):
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.closed or self.pending is not None)
                if self.closed:
                    return
                greeting = self.pending
            try:
                sock = negotiate(greeting)
            except (OSError, EOFError, ValueError):
                with self.lock:
                    self.pending = None
                    self.stats["failed"] += 1
                continue
            with self.lock:
                self.pending = None
                if self.closed:
                    sock.close()
                    return
                self.stats["prepared"] += 1
                if self.cut and self.stats["prepared"] % 10 == 0:
                    sock.shutdown(socket.SHUT_RDWR)
                    self.stats["cut"] += 1
                self.spare = greeting, sock, time.monotonic() + 1
                if not self.lock.wait_for(lambda: self.spare is None, timeout=1):
                    self.spare = None
                    sock.close()
                    self.stats["stale"] += 1

    def take(self, greeting):
        ready = None
        with self.lock:
            if self.closed:
                raise RuntimeError("closed")
            if self.spare:
                prior, sock, deadline = self.spare
                self.spare = None
                if (prior != greeting or time.monotonic() >= deadline
                        or select.select([sock], [], [], 0)[0]):
                    sock.close()
                    self.stats["stale"] += 1
                else:
                    ready = sock
            if self.pending is None:
                self.pending = greeting
                self.lock.notify()
            self.stats["hit" if ready else "miss"] += 1
        # Fall back only before accepting any authentication or application bytes.
        return ready if ready else negotiate(greeting)

    def close(self):
        with self.lock:
            self.closed = True
            if self.spare:
                self.spare[1].close()
                self.spare = None
            self.lock.notify()
        self.worker.join(timeout=5)


class Bridge(socketserver.BaseRequestHandler):
    def handle(self):
        client = self.request
        client.settimeout(5)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        head = read_exact(client, 2)
        greeting = head + read_exact(client, head[1])
        if greeting not in (b"\x05\x01\x02", b"\x05\x02\x00\x02"):
            raise ValueError("unexpected fixture greeting")
        with self.server.reserve.take(greeting) as remote:
            client.sendall(b"\x05\x02")
            peers = {client: remote, remote: client}
            while peers:
                readable = select.select(list(peers), [], [], 5)[0]
                if not readable:
                    raise TimeoutError("fixture relay idle")
                for src in readable:
                    data = src.recv(65536)
                    if data:
                        peers[src].sendall(data)
                    else:
                        peers.pop(src).shutdown(socket.SHUT_WR)


@contextlib.contextmanager
def fixture(mode):
    if mode == "off" or mode == "stock":
        yield None
        return
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Bridge) as server:
        server.reserve = Reserve(cut=mode == "cut")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server
        finally:
            server.shutdown()
            server.reserve.close()
