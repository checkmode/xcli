"""Loopback-only dual HY2 listener selection and rollback, using a stock Xray client."""
import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import socket
import socketserver
import subprocess
import tempfile
import threading
import time

HOST = "127.0.0.1"


class Echo(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(8)
        # Terminate SOCKS locally. The reserved test destination is never dialled.
        with self.request.makefile("rb") as reader:
            version, count = reader.read(2)
            if version != 5 or 0 not in reader.read(count):
                return
            self.request.sendall(b"\x05\x00")
            if reader.read(10) != bytes([5, 1, 0, 1, 192, 0, 2, 1, 1, 187]):
                return
            self.request.sendall(bytes([5, 0, 0, 1, 127, 0, 0, 1, 0, 0]))
            while data := reader.read1(65536):
                self.request.sendall(data)


def ports(kind):
    with socket.socket(type=kind) as a, socket.socket(type=kind) as b:
        for sock in (a, b):
            sock.bind((HOST, 0))
        return [s.getsockname()[1] for s in (a, b)]


@contextmanager
def launch(binary, config, log, mode=""):
    env = dict(os.environ, XCLI_HY2_PACING=mode)
    with log.open("wb") as output:
        proc = subprocess.Popen([binary, "run", "-config", "stdin:"], stdin=subprocess.PIPE,
                                stdout=output, stderr=subprocess.STDOUT, env=env)
        try:
            with proc.stdin:
                proc.stdin.write(json.dumps(config).encode())
            yield proc
        finally:
            proc.terminate()
            try:
                proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise


def exchange(client, server, port):
    deadline = time.monotonic()+5
    while True:
        if client.poll() is not None or server.poll() is not None:
            raise RuntimeError("local Xray exited before transfer")
        try:
            stream = socket.create_connection((HOST, port), timeout=5)
            break
        except ConnectionRefusedError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(.05)
    with stream:
        payload = secrets.token_bytes(65536)
        stream.sendall(payload)
        with stream.makefile("rb") as reader:
            if reader.read(len(payload)) != payload:
                raise RuntimeError("local echo mismatch")


def profiles(root, echo):
    cert, key = root/"cert.pem", root/"key.pem"
    cnf = root/"openssl.cnf"
    cnf.write_text("[req]\ndistinguished_name=dn\nprompt=no\nx509_extensions=ext\n"
                   "[dn]\nCN=localhost\n[ext]\nsubjectAltName=DNS:localhost\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-config", cnf, "-out", cert, "-keyout", key], check=True, stderr=subprocess.DEVNULL)
    udp, tcp = ports(socket.SOCK_DGRAM), ports(socket.SOCK_STREAM)
    srv = dict(log=dict(loglevel="info", access="none"), inbounds=[], outbounds=[dict(protocol="socks", settings=dict(servers=[dict(address=HOST, port=echo)]))])
    clients = []
    for i, port in enumerate(udp):
        auth = secrets.token_hex(24)
        srv["inbounds"].append(dict(
            tag=f"scope-{i}", listen=HOST, port=port, protocol="hysteria",
            settings=dict(version=2, clients=[dict(auth=auth, email=f"fixture-{i}")]),
            streamSettings=dict(network="hysteria", security="tls", hysteriaSettings=dict(version=2),
                tlsSettings=dict(alpn=["h3"], certificates=[dict(certificateFile=str(cert), keyFile=str(key))]),
                finalmask=dict(quicParams=dict(congestion="force-brutal", brutalUp="60 mbps")))))
        clients.append(dict(
            inbounds=[dict(listen=HOST, port=tcp[i], protocol="dokodemo-door",
                           settings=dict(address="192.0.2.1", port=443, network="tcp"))],
            outbounds=[dict(protocol="hysteria", settings=dict(version=2, address=HOST, port=port),
                streamSettings=dict(network="hysteria", security="tls", hysteriaSettings=dict(version=2, auth=auth),
                    tlsSettings=dict(serverName="localhost", alpn=["h3"],
                        certificates=[dict(usage="verify", certificateFile=str(cert))]),
                    finalmask=dict(quicParams=dict(congestion="bbr"))))]))
    return srv, clients, udp, tcp


def run(stock, candidate, root, echo):
    srv, clients, udp, tcp = profiles(root, echo)
    cases = [("first", f"bounded-port:{udp[0]}", ["bounded", "stock"]),
             ("second", f"bounded-port:{udp[1]}", ["stock", "bounded"]),
             ("invalid", "bounded-port:0", ["stock", "stock"]),
             ("global", "bounded", ["bounded", "bounded"]),
             ("off", "", ["stock", "stock"]),
             ("rollback", "", [])]
    for name, mode, expected in cases:
        log = root/"server.log"
        with launch(candidate if expected else stock, srv, log, mode) as server:
            for cycle in range(2):
                with ExitStack() as stack:
                    workers = [stack.enter_context(launch(stock, c, root/f"client{i}.log"))
                               for i, c in enumerate(clients)]
                    for i in (cycle, 1-cycle):
                        exchange(workers[i], server, tcp[i])
        markers = re.findall(r"XCLI HY2 sender=(\w+) port=(\d+)", log.read_text())
        if sorted(markers) != sorted(zip(expected, map(str, udp))):
            raise RuntimeError(f"{name}: unexpected sender markers {markers}")
        print(name, expected or ["upstream"], "4 verified echoes", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, socketserver.ThreadingTCPServer((HOST, 0), Echo) as target:
        thread = threading.Thread(target=target.serve_forever, daemon=True)
        thread.start()
        try:
            run(args.stock.resolve(), args.candidate.resolve(), Path(directory), target.server_address[1])
        finally:
            target.shutdown()
            thread.join()
