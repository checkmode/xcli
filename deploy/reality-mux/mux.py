"""Supervise one dmit-la Reality gRPC ingress and extend only its owner's YAML."""
import hashlib, hmac, http.client, http.server, json, os, re, secrets, socket, sqlite3
import subprocess as sp
import sys, threading, time, uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path("/opt/xcli-reality-mux")
STATE = Path("/var/lib/xcli-reality-mux")
RUN = Path("/run/xcli-reality-mux")
PIN = Path("/opt/xcli-main-preview/account")
DB = "file:/var/lib/xray-gateway/gateway.sqlite?mode=ro"
CORE = Path("/etc/xray-gateway/core.json")
SOCK = "/run/xcli-reality-origin.sock"
LABEL = "dmit-la-reality-mux"
GROUP = LABEL + "-warm"
PORT = 21443
WEB = 18890
SERVICE = "xcli-reality-mux"
CHECK = "https://www.gstatic.com/generate_204"
BINARY_HASH = "9e99867f356249704e5315a2f48c91855467f42d4f23de6cb26e738f1cbda195"


def account():
    with closing(sqlite3.connect(DB, uri=True, timeout=1)) as db:
        rows = db.execute(
            """SELECT id,uuid,token FROM users
            WHERE name='main' AND deleted=0 AND enabled=1 AND expires=0 AND quota=0
            AND NOT EXISTS (SELECT 1 FROM metadata WHERE key='external_proxy_only:'||users.id)"""
        ).fetchall()
    if len(rows) != 1:
        return None
    uid, ver, token = rows[0]
    if (
        not re.fullmatch("[a-f0-9]{32}", uid)
        or uid != PIN.read_text().strip()
        or not ver
        or not re.fullmatch("[A-Za-z0-9_-]{43}", token)
    ):
        return None
    return rows[0]


def path_for(row):
    return "/s/" + row[2] + "/clash.yaml"


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(dump(obj))
    tmp.replace(path)


def credentials(row):
    path = STATE / "identity.json"
    identity = hashlib.sha256(dump(row).encode()).hexdigest()
    old = json.loads(path.read_text()) if path.exists() else {}
    if old.get("identity") != identity:
        old = dict(identity=identity, uid=str(uuid.uuid4()), sid=secrets.token_hex(8))
        write(path, old)
    if str(uuid.UUID(old["uid"])) != old["uid"] or not re.fullmatch(
        "[a-f0-9]{16}", old["sid"]
    ):
        raise ValueError("invalid mux identity")
    return old


def core_config(src, row, key):
    [source] = [
        x for x in src["inbounds"] if x["tag"] == "reality" and x["protocol"] == "vless"
    ]
    real = dict(source["streamSettings"]["realitySettings"], shortIds=[key["sid"]])
    if source["streamSettings"]["security"] != "reality" or real.get("xver", 0) != 0:
        raise ValueError("unsupported Reality target")
    client = dict(id=key["uid"], email=row[0] + "@reality-mux")
    inbound = dict(
        tag="reality-mux",
        listen="0.0.0.0",
        port=PORT,
        protocol="vless",
        settings=dict(decryption="none", clients=[client]),
        streamSettings=dict(
            network="grpc",
            security="reality",
            realitySettings=real,
            grpcSettings=dict(serviceName=SERVICE),
        ),
    )
    out = [x for x in src["outbounds"] if x["tag"] in ("direct", "blocked")]
    rules = [
        r
        for r in src["routing"]["rules"]
        if r.get("outboundTag") == "blocked" and r.get("ip") and not r.get("inboundTag")
    ]
    if [(x["tag"], x["protocol"]) for x in out] != [
        ("direct", "freedom"),
        ("blocked", "blackhole"),
    ] or not rules:
        raise ValueError("missing production egress policy")
    return dict(
        log=dict(access="none", loglevel="warning"),
        inbounds=[inbound],
        outbounds=out,
        routing=dict(domainStrategy="IPIfNonMatch", rules=rules),
    )


def transform(raw, key):
    # The panel emits one JSON object per YAML list entry. Preserve all other bytes.
    lines = raw.decode().splitlines(keepends=True)
    first = lines.index('"proxies":\n') + 1
    end = lines.index('"proxy-groups":\n')

    def items(start):
        for i in range(start, len(lines)):
            if not lines[i].startswith("  - {"):
                return
            yield i, json.loads(lines[i][4:])

    nodes = [x for i, x in items(first) if i < end]
    groups = list(items(end + 1))
    if any(x["name"] in (LABEL, GROUP) for x in nodes + [g for i, g in groups]):
        raise ValueError("duplicate name")
    [p] = [
        x
        for x in nodes
        if x["name"] == "REALITY" and x["type"] == "vless" and x.get("tls")
    ]
    if not p.get("reality-opts", {}).get("public-key"):
        raise ValueError("no Reality key")
    p.pop("flow", None)
    p.update(name=LABEL, network="grpc", port=PORT, uuid=key["uid"])
    p["reality-opts"]["short-id"] = key["sid"]
    p["grpc-opts"] = {
        "grpc-service-name": SERVICE,
        "max-connections": 1,
        "ping-interval": 20,
    }

    def entry(v):
        return "  - " + dump(v) + "\n"

    changed = 0
    for i, g in groups:
        if g["type"] == "select" and "REALITY" in g.get("proxies", []):
            g["proxies"].append(LABEL)
            lines[i] = entry(g)
            changed += 1
    if not changed:
        raise ValueError("no manual group")
    warm = dict(
        name=GROUP,
        type="url-test",
        proxies=[LABEL],
        url=CHECK,
        interval=120,
        lazy=False,
        hidden=True,
        timeout=5000,
    )
    lines.insert(groups[-1][0] + 1, entry(warm))
    lines.insert(end, entry(p))
    return "".join(lines).encode()


class Origin(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCK)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        s = self.server
        path = urlsplit(self.path)
        if (
            path.scheme
            or path.netloc
            or path.fragment
            or not hmac.compare_digest(path.path.encode(), path_for(s.owner).encode())
        ):
            return self.send_error(404)
        try:
            if s.child.poll() is not None or account() != s.owner:
                return self.send_error(503)
            with closing(Origin("us.xdistribute.tech", timeout=10)) as h:
                headers = {
                    k: v
                    for k, v in self.headers.items()
                    if k.lower()
                    in ("user-agent", "accept", "x-forwarded-for", "x-forwarded-proto")
                }
                h.request("GET", self.path, headers=headers)
                r = h.getresponse()
                raw = r.read(4194305)
                if (
                    r.status != 200
                    or len(raw) > 4194304
                    or r.getheader("Content-Encoding")
                ):
                    return self.send_error(502)
                body = transform(raw, s.key)
                if s.child.poll() is not None or account() != s.owner:
                    return self.send_error(503)
                fields = r.getheaders()
        except Exception:
            return self.send_error(502)
        self.send_response(200)
        for k, v in fields:
            if k.lower() not in (
                "date",
                "server",
                "connection",
                "transfer-encoding",
                "content-length",
                "etag",
                "last-modified",
                "keep-alive",
                "cache-control",
            ):
                self.send_header(k, v)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_GET


class Web(http.server.ThreadingHTTPServer):
    def handle_error(self, *args):
        pass

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(12)
        return conn, addr


def listening(proc):
    # Verify the listening socket belongs to this child. No unsolicited handshakes.
    fd = Path("/proc") / str(proc.pid) / "fd"
    owned = set()
    for f in fd.iterdir():
        try:
            owned.add(os.readlink(f))
        except FileNotFoundError:
            pass
    for tbl in ("tcp", "tcp6"):
        path = Path("/proc/net") / tbl
        if not path.exists():
            continue
        for line in path.read_text().splitlines()[1:]:
            cols = line.split()
            if (
                cols[3] == "0A"
                and cols[1].endswith(f":{PORT:04X}")
                and "socket:[" + cols[9] + "]" in owned
            ):
                return True
    return False


def serve():
    os.umask(0o077)
    row = account()
    if not row:
        raise RuntimeError("unavailable")
    binary = ROOT / "xray"
    if hashlib.sha256(binary.read_bytes()).hexdigest() != BINARY_HASH:
        raise ValueError("unexpected core")
    version = CORE.stat().st_mtime_ns
    key = credentials(row)
    config = RUN / "config.json"
    write(config, core_config(json.loads(CORE.read_text()), row, key))
    cmd = [str(binary), "run", "-c", str(config)]
    quiet = dict(stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    sp.run(cmd + ["-test"], timeout=8, check=True, **quiet)
    with Web(("127.0.0.1", WEB), Handler) as srv, sp.Popen(cmd, **quiet) as child:
        try:
            for _ in range(50):
                if child.poll() is not None:
                    raise RuntimeError("core stopped")
                if listening(child):
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("listener unavailable")
            srv.owner, srv.child, srv.key = row, child, key
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            print("mux ready", flush=True)
            while (
                child.poll() is None
                and account() == row
                and CORE.stat().st_mtime_ns == version
            ):
                time.sleep(1)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(2)
                except sp.TimeoutExpired:
                    child.kill()
    raise RuntimeError("refresh")


if __name__ == "__main__":
    try:
        serve()
    except Exception as e:
        print("mux unavailable", type(e).__name__, file=sys.stderr)
        sys.exit(1)
