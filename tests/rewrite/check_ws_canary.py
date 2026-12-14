"""Verify the generated fixed WS proxy with isolated Mihomo and Xray processes."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import uuid

HOST = "127.0.0.1"
PATH = "/connect/test/residential-41"
KEY = "clash_fixed_ws_early_data_users"


def port():
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def render(driver, public_port, account, uid, scope, key=KEY):
    settings = dict(public_ip=HOST, public_port=public_port, domain="panel.example.com",
                    hysteria2_port=8443, ws_path="/connect/test", reality_sni="www.example.com",
                    reality_public="p" * 43, short_id="0123456789abcdef",
                    residential_exits=[dict(tag="residential-41", label="US", exit_ip="8.8.4.4",
                                            country="US", ws_path=PATH, hysteria2=True)])
    if scope is not None:
        settings[key] = scope
    req = dict(settings=settings, user=dict(id=uid, uuid=account),
               policy=dict(base="standard", ai_outbound="proxy", rules="", managed=True))
    reply = json.loads(subprocess.check_output([driver], input=json.dumps(req).encode()))
    if not reply["ok"]:
        raise RuntimeError("render failed")
    proxy, = [p for p in reply["value"]["proxies"] if p.get("ws-opts", {}).get("path") == PATH]
    if proxy["server"] != HOST or proxy["port"] != public_port or not proxy["tls"] or proxy["skip-cert-verify"]:
        raise RuntimeError("unexpected endpoint")
    return reply["yaml"], proxy


async def connect(proc, p, host=HOST):
    for _ in range(100):
        if proc.poll() is not None:
            raise RuntimeError("local process exited")
        try:
            return await asyncio.open_connection(host, p)
        except ConnectionRefusedError:
            await asyncio.sleep(0.05)
    raise RuntimeError("listener unavailable")


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except ConnectionError:
        pass
    finally:
        writer.close()


async def run(args, root):
    account = str(uuid.uuid4())
    upstream = port()
    seen = []

    async def relay(client, tls):
        head = await client.readuntil(b"\r\n\r\n")
        seen.append(any(h.lower().startswith(b"sec-websocket-protocol:") for h in head.splitlines()))
        reader, writer = await asyncio.open_connection(HOST, upstream)
        writer.write(head)
        await asyncio.gather(pipe(client, writer), pipe(reader, tls))

    async def echo(reader, writer):
        if await reader.readexactly(3) != bytes.fromhex("050100"):
            raise RuntimeError("invalid outbound greeting")
        writer.write(bytes.fromhex("0500"))
        request = await reader.readexactly(10)
        if request != bytes.fromhex("050100017f000001") + dest.to_bytes(2, "big"):
            raise RuntimeError("unexpected synthetic destination")
        writer.write(bytes.fromhex("050000017f000001") + dest.to_bytes(2, "big"))
        await pipe(reader, writer)

    key, cert = root / "key.pem", root / "cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=panel.example.com", "-addext", "subjectAltName=DNS:panel.example.com",
                    "-keyout", key, "-out", cert], check=True, stderr=subprocess.DEVNULL)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    async with await asyncio.start_server(echo, HOST, 0) as target, \
            await asyncio.start_server(relay, HOST, 0, ssl=ctx) as edge:
        dest = target.sockets[0].getsockname()[1]
        public = edge.sockets[0].getsockname()[1]
        inbound = dict(listen=HOST, port=upstream, protocol="vless",
                       settings=dict(clients=[dict(id=account)], decryption="none"),
                       streamSettings=dict(network="ws", wsSettings=dict(path=PATH)))
        outbound = dict(protocol="socks", settings=dict(servers=[dict(address=HOST, port=dest)]))
        config = root / "xray.json"
        config.write_text(json.dumps(dict(inbounds=[inbound], outbounds=[outbound])))
        with subprocess.Popen([args.xray, "run", "-config", config], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as server:
            try:
                _, ready = await connect(server, upstream)
                ready.close()
                uid = "a" * 32
                original, _ = render(args.driver, public, account, uid, None)
                pairs = "clash_fixed_ws_early_data_pairs"
                match = [dict(user_id=uid, tag="residential-41")]
                for name, user, scope, enabled, key in [
                    ("control", uid, None, False, KEY), ("selected", uid, [uid], True, KEY),
                    ("unselected", "b" * 32, [uid], False, KEY), ("rollback", uid, [], False, KEY),
                    ("pair", uid, match, True, pairs),
                    ("other-user", "b" * 32, match, False, pairs),
                    ("other-exit", uid, [dict(user_id=uid, tag="residential-43")], False, pairs),
                    ("clear-pairs", uid, [], False, pairs),
                ]:
                    yaml, proxy = render(args.driver, public, account, user, scope, key)
                    if (yaml != original) != enabled:
                        raise RuntimeError("unexpected subscription change")
                    # Pin only the ephemeral lab certificate in this isolated client.
                    proxy["fingerprint"] = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
                    local = port()
                    cfg = {"socks-port": local, "allow-lan": False, "mode": "rule",
                           "proxies": [proxy], "rules": ["MATCH," + proxy["name"]]}
                    home = root / name
                    home.mkdir()
                    (home / "config.yaml").write_text(json.dumps(cfg))
                    with subprocess.Popen([args.mihomo, "-d", home], stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL) as client:
                        try:
                            seen.clear()
                            reader, writer = await connect(client, local)
                            writer.write(bytes.fromhex("050100"))
                            if await reader.readexactly(2) != bytes.fromhex("0500"):
                                raise RuntimeError("SOCKS greeting failed")
                            writer.write(bytes.fromhex("050100017f000001") + dest.to_bytes(2, "big"))
                            if (await reader.readexactly(10))[:4] != bytes.fromhex("05000001"):
                                raise RuntimeError("SOCKS connect failed")
                            for data in (bytes(range(16)), bytes(range(256)) * 256):
                                writer.write(data)
                                if await reader.readexactly(len(data)) != data:
                                    raise RuntimeError("payload mismatch")
                            writer.close()
                            if seen != [enabled]:
                                raise RuntimeError("unexpected handshake header")
                            print(name, "early_data", enabled, "echo_bytes", 65552)
                        finally:
                            client.terminate()
            finally:
                server.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("driver", "xray", "mihomo"):
        parser.add_argument(key, type=Path)
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(asyncio.wait_for(run(parser.parse_args(), Path(directory)), timeout=45))
