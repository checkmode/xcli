"""Render on the build host, replay only inside a disposable, offline Linux VM."""
import argparse
import asyncio
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import uuid

from check_ws_canary import HOST, PATH, connect, pipe, render

PUBLIC = 18443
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


def local_copy(yaml, fingerprint):
    lines = yaml.splitlines()
    selected = []
    for i, line in enumerate(lines):
        if not line.startswith('  - {"name":'):
            continue
        item = json.loads(line[4:])
        if item.get("ws-opts", {}).get("path") == PATH:
            item["fingerprint"] = fingerprint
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
def process(*command):
    with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        try:
            yield proc
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def edge_config(root):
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
        listen {HOST}:{PUBLIC} ssl;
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


async def trial(lab, root, name, enabled):
    home = root / name
    home.mkdir()
    for db in ("Country.mmdb", "geoip.dat", "geosite.dat"):
        shutil.copyfile(lab / db, home / db)
    config = home / "config.yaml"
    shutil.copyfile(lab / "profiles" / (name + ".yaml"), config)
    subprocess.run([lab / "mihomo", "-d", home, "-t"], check=True, stdout=subprocess.DEVNULL, timeout=12)
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert((root / "cert").read_text())).hexdigest()
    text, account = local_copy(config.read_text(), fingerprint)
    config.write_text(text)
    completed = []

    async def echo(reader, writer):
        try:
            if await reader.readexactly(3) != bytes.fromhex("050100"):
                return
            writer.write(bytes.fromhex("0500"))
            if await reader.readexactly(10) != request:
                return
            writer.write(response)
            completed.append(True)
            await pipe(reader, writer)
        finally:
            writer.close()

    async with await asyncio.start_server(echo, HOST, 0) as target:
        dest = target.sockets[0].getsockname()[1]
        addr = bytes.fromhex("017f000001") + dest.to_bytes(2, "big")
        request, response = b"\x05\x01\x00" + addr, b"\x05\x00\x00" + addr
        inbound = dict(listen=HOST, port=UPSTREAM, protocol="vless",
                       settings=dict(clients=[dict(id=account)], decryption="none"),
                       streamSettings=dict(network="ws", wsSettings=dict(path=PATH)))
        outbound = dict(protocol="socks", settings=dict(servers=[dict(address=HOST, port=dest)]))
        cfg = home / "xray.json"
        cfg.write_text(json.dumps(dict(inbounds=[inbound], outbounds=[outbound])))
        flags = root / "flags"
        flags.write_text("")
        with process(lab / "xray", "run", "-config", cfg) as server:
            _, ready = await connect(server, UPSTREAM)
            ready.close()
            with process(lab / "mihomo", "-d", home) as client:
                # Listener binding can precede rule initialization.
                _, ready = await connect(client, 7890)
                ready.close()
                await asyncio.sleep(.3)
                for n in range(COUNT):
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
    for _ in range(100):
        rows = flags.read_text().splitlines()
        if len(rows) >= COUNT:
            break
        await asyncio.sleep(.02)
    if rows != [f"101 {int(enabled)} {int(enabled)}"] * COUNT or len(completed) != COUNT:
        raise ValueError(("unexpected upgrade or exit count", rows, len(completed)))
    print(name, "upgrades", len(rows), "early_data", enabled, "echo_bytes", COUNT * 65552)


async def replay(lab, root):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=panel.example.com", "-addext", "subjectAltName=DNS:panel.example.com",
                    "-keyout", root / "key", "-out", root / "cert"], check=True, stderr=subprocess.DEVNULL)
    conf = root / "nginx.conf"
    conf.write_text(edge_config(root))
    with process("nginx", "-p", root, "-c", conf) as edge:
        _, ready = await connect(edge, PUBLIC)
        ready.close()
        for name, _, _, enabled in CASES:
            await asyncio.wait_for(trial(lab, root, name, enabled), 30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--prepare", type=Path)
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare, args.lab / "profiles")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(replay(args.lab.resolve(), Path(tmp)))
