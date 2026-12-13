"""Render on the build host, replay only inside a disposable, offline Linux VM."""
import argparse
import asyncio
from contextlib import contextmanager
import hashlib
import json
import os
import socket
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import tempfile
import time
import uuid

from check_ws_canary import HOST, PATH, connect, pipe, render

PUBLIC = 18443
UPLOAD_HOST = "127.0.0.3"
UPSTREAM = 18081
COUNT = 32
UID = "a" * 32
CASES = (("control", UID, None, False), ("selected", UID, [UID], True),
         ("unselected", "b" * 32, [UID], False), ("rollback", UID, [], False))


def prepare(driver, root):
    account = str(uuid.uuid4())
    root.mkdir()
    original, _ = render(driver, PUBLIC, account, UID, None)
    for name, user, scope, enabled in CASES:
        yaml, _ = render(driver, PUBLIC, account, user, scope)
        if (yaml != original) != enabled:
            raise ValueError("invalid subscription change")
        (root / (name + ".yaml")).write_text(yaml)


def local_copy(yaml, fingerprint, host=HOST):
    lines = yaml.splitlines()
    selected = []
    for i, line in enumerate(lines):
        if not line.startswith('  - {"name":'):
            continue
        item = json.loads(line[4:])
        if item.get("ws-opts", {}).get("path") == PATH:
            item["fingerprint"] = fingerprint
            item["server"] = host
            selected.append(item)
        elif item.get("type") == "fallback":
            item = dict(name=item["name"], type="select", proxies=item["proxies"])
        else:
            continue
        lines[i] = "  - " + json.dumps(item, ensure_ascii=False)
    proxy, = selected
    lines.insert(lines.index('"rules":') + 1, '  - ' + json.dumps(
        "IP-CIDR,127.0.0.1/32," + proxy["name"] + ",no-resolve", ensure_ascii=False))
    return "\n".join(lines) + "\n", proxy["uuid"]


@contextmanager
def process(*command, **kwargs):
    with subprocess.Popen(command, **kwargs, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        try:
            yield proc
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def edge_config(root, bounded=False, host=HOST):
    limits = {False: "", True: " sndbuf=384k rcvbuf=384k",
              "send": " sndbuf=640k", "receive": " rcvbuf=768k",
              "wide": " sndbuf=640k rcvbuf=768k"}[bounded]
    return f"""
daemon off;
pid {root}/pid;
error_log /dev/null crit;
events {{}}
http {{
    map $http_sec_websocket_protocol $sent {{ default 1; "" 0; }}
    map $upstream_http_sec_websocket_protocol $received {{ default 1; "" 0; }}
    log_format flags '$status $sent $received';
    access_log {root}/flags flags;
    server {{
        listen {host}:{PUBLIC} ssl{limits};
        ssl_certificate {root}/cert;
        ssl_certificate_key {root}/key;
        location = {PATH} {{
            proxy_pass http://{HOST}:{UPSTREAM};
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection "upgrade";
        }}
    }}
}}
"""


async def ready_connection(reader, writer, row):
    # Exercise local DIRECT forwarding, without replaying any business data.
    nonce = secrets.token_bytes(16)

    async def reply(source, sink):
        try:
            if await source.readexactly(len(nonce)) == nonce:
                sink.write(nonce)
                await sink.drain()
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            sink.close()

    async with await asyncio.start_server(reply, "127.0.0.2", 0) as target:
        port = target.sockets[0].getsockname()[1]
        request = bytes.fromhex("050100017f000002") + port.to_bytes(2, "big")
        for attempt in range(1, 65):
            row["probes"] = attempt
            try:
                async with asyncio.timeout(.1):
                    writer.write(bytes.fromhex("050100"))
                    if await reader.readexactly(2) != bytes.fromhex("0500"):
                        raise ValueError("invalid probe greeting")
                    writer.write(request)
                    if (await reader.readexactly(10))[:4] != bytes.fromhex("05000001"):
                        raise ValueError("invalid probe response")
                    writer.write(nonce)
                    if await reader.readexactly(len(nonce)) != nonce:
                        raise ValueError("probe mismatch")
                    break
            except (OSError, asyncio.IncompleteReadError):
                await asyncio.sleep(.001)
            finally:
                writer.close()
            reader, writer = await asyncio.open_connection(HOST, 7890)
        else:
            writer.close()
            raise TimeoutError("local forwarding unavailable")
    return await asyncio.open_connection(HOST, 7890)


async def first_request(client, request, response, delay, row):
    row["stage"] = "listener"
    start = time.monotonic()
    while client.poll() is None:
        try:
            reader, writer = await asyncio.open_connection(HOST, 7890)
            break
        except ConnectionRefusedError:
            await asyncio.sleep(.001)
    else:
        raise RuntimeError("client exited before bind")
    bound = time.monotonic()
    row["bind_ms"] = round(1000 * (bound - start), 3)
    try:
        if delay == "echo":
            row["stage"] = "probe"
            reader, writer = await ready_connection(reader, writer, row)
        elif delay:
            await asyncio.sleep(delay / 1000)
        begin = time.monotonic()
        row["wait_ms"] = round(1000 * (begin - bound), 3)
        row["stage"] = "greeting"
        writer.write(bytes.fromhex("050100"))
        if await reader.readexactly(2) != bytes.fromhex("0500"):
            raise ValueError("greeting")
        row["stage"] = "connect"
        writer.write(request)
        if (await reader.readexactly(10))[:4] != response[:4]:
            raise ValueError("connect")
        for stage, data in (("small", bytes(range(16))), ("large", bytes(range(256)) * 256)):
            row["stage"] = stage
            writer.write(data)
            if await reader.readexactly(len(data)) != data:
                raise ValueError("payload")
            if stage == "small":
                row["small_ms"] = round(1000 * (time.monotonic() - begin), 3)
        row["stage"] = "done"
    finally:
        writer.close()


async def trial(lab, root, name, enabled, cold=None, batch=None):
    home = root / name
    home.mkdir()
    for db in ("Country.mmdb", "geoip.dat", "geosite.dat"):
        shutil.copyfile(lab / db, home / db)
    config = home / "config.yaml"
    shutil.copyfile(lab / "profiles" / (name + ".yaml"), config)
    if cold is None:
        subprocess.run([lab / "mihomo", "-d", home, "-t"], check=True, stdout=subprocess.DEVNULL, timeout=12)
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert((root / "cert").read_text())).hexdigest()
    fixed = getattr(batch, "fixed_exit", None)
    host = UPLOAD_HOST if getattr(fixed, "sender", None) else HOST
    text, account = local_copy(config.read_text(), fingerprint, host)
    reserve = getattr(fixed, "reserve", None)
    if reserve is not None:
        text = text.replace("IP-CIDR,127.0.0.1/32,", "IP-CIDR,192.0.2.1/32,", 1)
    config.write_text(text)
    completed = []

    async def echo(reader, writer):
        try:
            if fixed:
                if await fixed.authenticate(reader, writer) is False:
                    return
            elif await reader.readexactly(3) != bytes.fromhex("050100"):
                return
            else:
                writer.write(bytes.fromhex("0500"))
            if await reader.readexactly(10) != request:
                return
            if fixed:
                fixed.connect(writer)
            writer.write(response)
            completed.append(True)
            if batch is not None and hasattr(batch, "serve"):
                await batch.serve(reader, writer)
            else:
                await pipe(reader, writer)
        finally:
            if fixed:
                fixed.closed(writer)
            writer.close()

    async with await asyncio.start_server(echo, HOST, fixed.port if fixed else 0, reuse_address=True) as target:
        dest = target.sockets[0].getsockname()[1]
        addr = bytes.fromhex("017f000001") + dest.to_bytes(2, "big")
        if reserve is not None:
            addr = bytes.fromhex("01c000020101bb")
        request, response = b"\x05\x01\x00" + addr, b"\x05\x00\x00" + addr
        inbound = dict(listen=HOST, port=UPSTREAM, protocol="vless",
                       settings=dict(clients=[dict(id=account)], decryption="none"),
                       streamSettings=dict(network="ws", wsSettings=dict(path=PATH)))
        outbound = dict(protocol="socks", settings=dict(servers=[dict(address=HOST, port=dest)]))
        if fixed:
            fixed.configure(target.sockets[0], outbound)
        cfg = home / "xray.json"
        cfg.write_text(json.dumps(dict(inbounds=[inbound], outbounds=[outbound])))
        flags = root / "flags"
        flags.write_text("")
        options = fixed.options(home) if reserve is not None else {}
        with process(lab / "xray", "run", "-config", cfg, **options) as server:
            _, ready = await connect(server, UPSTREAM)
            ready.close()
            with process(lab / "mihomo", "-d", home) as client:
                if cold is not None:
                    try:
                        await asyncio.wait_for(first_request(client, request, response, cold["delay"], cold), 6)
                    except (OSError, asyncio.IncompleteReadError, ValueError) as exc:
                        cold["error"] = type(exc).__name__
                elif batch is not None:
                    await batch.run(client, request, response)
                else:
                    await steady(client, request, response)
    expected = batch.count if batch is not None else (COUNT if cold is None else 1)
    for _ in range(100):
        rows = flags.read_text().splitlines()
        if len(rows) >= expected:
            break
        await asyncio.sleep(.005 if cold is not None else .02)
    valid = rows == [f"101 {int(enabled)} {int(enabled)}"] * expected and len(completed) == expected
    if cold is not None:
        cold.update(exit_count=len(completed), upgrades=len(rows), valid=valid)
        print(json.dumps(cold), flush=True)
        return
    if not valid:
        raise ValueError(("unexpected upgrade or exit count", rows, len(completed)))
    if batch is not None:
        return
    print(name, "upgrades", len(rows), "early_data", enabled, "echo_bytes", COUNT * 65552)


async def steady(client, request, response):
    reader, writer = await connect(client, 7890)
    reader, writer = await ready_connection(reader, writer, {})
    for n in range(COUNT):
        if n:
            reader, writer = await connect(client, 7890)
        writer.write(bytes.fromhex("050100"))
        if await reader.readexactly(2) != bytes.fromhex("0500"):
            raise ValueError("SOCKS greeting failed")
        writer.write(request)
        if (await reader.readexactly(10))[:4] != response[:4]:
            raise ValueError("SOCKS connect failed")
        for data in (bytes([n]) * 16, bytes(range(256)) * 256):
            writer.write(data)
            if await reader.readexactly(len(data)) != data:
                raise ValueError("echo mismatch")
        writer.close()
        await writer.wait_closed()


@contextmanager
def nginx(root, conf, cc, host=HOST):
    command = ("nginx", "-p", root, "-c", conf)
    if cc is None:
        with process(*command) as proc:
            yield proc
        return
    if cc not in ("cubic", "bbr"):
        raise ValueError("unknown guest congestion control")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_CONGESTION, cc.encode())
        sock.bind((host, PUBLIC))
        sock.listen(511)
        fd = sock.fileno()
        with process(*command, pass_fds=(fd,), env=dict(os.environ, NGINX=f"{fd};")) as proc:
            sock.close()
            yield proc


async def replay(lab, root, rounds, probe, benchmark=None, bounded=False, cc=None, host=HOST):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=panel.example.com", "-addext", "subjectAltName=DNS:panel.example.com",
                    "-keyout", root / "key", "-out", root / "cert"], check=True, stderr=subprocess.DEVNULL)
    conf = root / "nginx.conf"
    conf.write_text(edge_config(root, bounded, host))
    with nginx(root, conf, cc, host) as edge:
        _, ready = await connect(edge, PUBLIC, host)
        ready.close()
        if benchmark is not None:
            await benchmark(lab, root)
            return
        if rounds:
            delays = (0, 30, "echo") if probe else (0, 30)
            arms = [(name, enabled, delay) for delay in delays for name, _, _, enabled in CASES[:2]]
            for rep in range(rounds):
                order = arms if rep % 2 == 0 else arms[::-1]
                for name, enabled, delay in order:
                    row = dict(rep=rep, enabled=enabled, delay=delay)
                    await asyncio.wait_for(trial(lab, root, name, enabled, row), 30)
                    shutil.rmtree(root / name)
            return
        for name, _, _, enabled in CASES:
            await asyncio.wait_for(trial(lab, root, name, enabled), 30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--cold-rounds", type=int, default=0)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    if args.cold_rounds < 0 or (args.probe and not args.cold_rounds) or (args.prepare and args.cold_rounds):
        parser.error("use --probe only with positive --cold-rounds during replay")
    if args.prepare:
        prepare(args.prepare, args.lab / "profiles")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(replay(args.lab.resolve(), Path(tmp), args.cold_rounds, args.probe))
