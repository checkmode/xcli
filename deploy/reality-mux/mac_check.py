"""Mac smoke test using the unmodified installed Mihomo in a private directory."""
import argparse, concurrent.futures as cf, contextlib, hashlib, json, os, socket
import subprocess as sp
import tempfile, time
from pathlib import Path

EXE = "/Applications/Clash Verge.app/Contents/MacOS/verge-mihomo"
PRO = "dmit-la-reality-pro"
MUX = "dmit-la-reality-mux"
TRACE = "https://chatgpt.com/cdn-cgi/trace"
URL = "https://chatgpt.com/robots.txt"
SSH = [
    "ssh",
    "-T",
    "-oBatchMode=yes",
    "-oConnectTimeout=12",
    "-S",
    os.getenv("XCLI_MUX_CONTROL", "none"),
    "dmit-la",
]


def remote(script):
    p = sp.run(
        SSH + ["cd /opt/xcli-reality-mux && python3 -B -"],
        input=script,
        capture_output=True,
        text=True,
        timeout=40,
    )
    if p.returncode:
        raise RuntimeError("remote validation failed")
    return json.loads(p.stdout)


def source(public):
    return remote(
        """
import mux,yaml,json,urllib.request as h,hashlib
with h.urlopen(BASE+mux.path_for(mux.account()),timeout=12) as f:
    data=yaml.safe_load(f.read())
ns=[v for v in data["proxies"] if v["name"] in ("dmit-la-reality-pro",mux.LABEL)]
[g]=[g for g in data["proxy-groups"] if g["name"]==mux.GROUP]
assert len(ns)==2 and g["proxies"]==[mux.LABEL]
import subprocess,os
trace=subprocess.check_output(["curl","-q4fsS","--max-time","10","--noproxy","*","https://chatgpt.com/cdn-cgi/trace"],text=True)
ip=next(x[3:] for x in trace.splitlines() if x.startswith("ip="))
assert ip==os.environ["SSH_CONNECTION"].split()[2]
print(json.dumps([ns,g,hashlib.sha256(ip.encode()).hexdigest()]))
""".replace(
            "BASE",
            repr("https://us.xdistribute.tech" if public else "http://127.0.0.1:18890"),
        )
    )


def sample(port, url, size=None):
    cmd = [
        "curl",
        "-q",
        "-fsS",
        "--noproxy",
        "",
        "--http2",
        "--socks5-hostname",
        f"127.0.0.1:{port}",
        "--connect-timeout",
        "8",
        "--max-time",
        "25",
        "-w",
        "\n%{http_code} %{ssl_verify_result} %{size_download} %{time_appconnect} %{time_starttransfer} %{time_total}",
    ]
    if url != TRACE:
        cmd += ["-o", "/dev/null"]
    p = sp.run(cmd + [url], capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise RuntimeError("curl failed " + str(p.returncode))
    body, values = p.stdout.rsplit("\n", 1)
    code, verify, n, tls, first, total = values.split()
    if code != "200" or verify != "0" or (size and int(n) != size):
        raise RuntimeError("unexpected status " + code + " bytes " + n)
    if url == TRACE:
        ip = next(x[3:] for x in body.splitlines() if x.startswith("ip="))
        return hashlib.sha256(ip.encode()).hexdigest()
    return dict(
        tls=round(float(tls) * 1000, 2),
        first=round(float(first) * 1000, 2),
        total=round(float(total) * 1000, 2),
        bytes=int(n),
    )


def emit(k, **fields):
    print(json.dumps(dict(event=k, **fields)), flush=True)


def run(args):
    ns, group, expected = source(args.public)
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        with contextlib.ExitStack() as held:
            ports = {}
            for a in (PRO, MUX):
                sock = held.enter_context(socket.socket())
                sock.bind(("127.0.0.1", 0))
                ports[a] = sock.getsockname()[1]
            config = {
                "proxies": ns,
                "proxy-groups": [group],
                "interface-name": args.iface,
                "listeners": [
                    dict(
                        name="local-" + a,
                        type="socks",
                        listen="127.0.0.1",
                        port=p,
                        proxy=a,
                    )
                    for a, p in ports.items()
                ],
                "rules": ["MATCH,REJECT"],
                "mode": "rule",
                "log-level": "debug",
            }
        conf = Path(tmp) / "config.yaml"
        conf.write_text(json.dumps(config))
        path = Path(tmp) / "log"
        log = stack.enter_context(path.open("w"))
        child = stack.enter_context(
            sp.Popen([EXE, "-d", tmp, "-f", str(conf)], stdout=log, stderr=log)
        )
        stack.callback(child.terminate)
        deadline = time.monotonic() + 7
        ready = False
        while time.monotonic() < deadline:
            if child.poll() is not None:
                raise RuntimeError("Mihomo startup failed")
            if any(
                "Health Checked" in s and MUX in s and "alive: true" in s
                for s in path.read_text(errors="ignore").splitlines()
            ):
                ready = True
                break
            time.sleep(0.1)
        emit(
            "preheat",
            ok=ready,
            elapsed=round(7 + time.monotonic() - deadline, 2),
            public=args.public,
        )

        def pair(k, j, url, size=None):
            with cf.ThreadPoolExecutor(2) as pool:
                tasks = {
                    a: pool.submit(sample, ports[a], url, size)
                    for a in ((PRO, MUX) if j % 2 else (MUX, PRO))
                }
                rows = {a: t.result() for a, t in tasks.items()}
            if url == TRACE:
                if any(x != expected for x in rows.values()):
                    raise RuntimeError("egress mismatch")
                emit(k, matched=True)
            elif size:
                emit(
                    k,
                    j=j,
                    retained=round(rows[PRO]["total"] / rows[MUX]["total"] * 100, 3),
                    **rows,
                )
            else:
                emit(k, j=j, **rows)

        pair("first", 0, URL)
        pair("egress", 0, TRACE)
        if not ready:
            raise RuntimeError("preheat not confirmed")
        if args.idle:

            def ports_now():
                return remote(
                    """import json
print(json.dumps(sorted(x.split()[2].split(':')[1] for f in ('/proc/net/tcp','/proc/net/tcp6') for x in open(f).read().splitlines()[1:] if x.split()[1].endswith(':%04X'%21443) and x.split()[3]=='01')))"""
                )

            before = ports_now()
            time.sleep(65)
            pair("idle", 0, URL)
            after = ports_now()
            emit(
                "idle_check",
                seconds=65,
                same=bool(before) and before == after,
                count=len(before),
            )
        for j in range(1, args.rounds + 1):
            if args.bulk:
                if not remote(
                    """import json,os,urllib.request as h
print(json.dumps(os.getloadavg()[0]<2 and json.load(h.urlopen('http://127.0.0.1:18080/healthz',timeout=3))['status']=='ok'))"""
                ):
                    raise RuntimeError("health gate")
                pair(
                    "bulk",
                    j,
                    "https://speed.cloudflare.com/__down?bytes=" + str(args.bulk),
                    args.bulk,
                )
            time.sleep(1)
            pair("fresh", j, URL)
        if args.rounds:
            pair("egress", 0, TRACE)
        emit("done")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--iface", required=True)
    p.add_argument("--public", action="store_true")
    p.add_argument("--idle", action="store_true")
    p.add_argument("--rounds", type=int, choices=range(13), default=0)
    p.add_argument("--bulk", type=int, choices=[0, 2097152, 8388608], default=0)
    run(p.parse_args())
