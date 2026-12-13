"""Run isolated forwarding trials on a designated Linux test host over SSH."""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[2]
FILES = (
    "tests/rewrite/benchmark_edge.sh", "tests/rewrite/flow_step.py",
    "tests/rewrite/benchmark_forward.py", "tests/rewrite/exit_reserve.py", "tests/rewrite/demand_schedule.py",
    "rewrite/client/transport_breaker.py", "rewrite/client/ws_mux.py", "rewrite/deploy/fast_open.py",
)

# Keep paths and contents on stdin. No remote checkout or account data needed.
REMOTE = """
import json, os, pathlib, subprocess, sys, tempfile

job = json.load(sys.stdin)
base = pathlib.Path(job["parent"]).resolve(strict=True)
if not base.is_absolute() or base.parts[1:2] in (("tmp",), ("home",), ("root",)):
    raise SystemExit("choose a directory visible inside the isolated unit")
with tempfile.TemporaryDirectory(prefix="xcli-edge-", dir=base) as name:
    root = pathlib.Path(name)
    for relative in %r:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(job["files"][relative], encoding="utf-8")
        path.chmod(0o644)
    for path in root.rglob("*"):
        if path.is_dir():
            path.chmod(0o755)
    root.chmod(0o755)
    env = dict(os.environ, XRAY=job["xray"], BENCH_EXIT_BACKLOG=str(job["backlog"]))
    if "trial" in job:
        import base64, gzip, hashlib
        data = gzip.decompress(base64.b64decode(job["trial"]))
        if hashlib.sha256(data).hexdigest() != job["digest"]:
            raise SystemExit("trial checksum mismatch")
        executable = root / ("reserve-trial" if job["mode"].startswith("dial-") else "mux-trial")
        executable.write_bytes(data)
        executable.chmod(0o555)
        env["BENCH_TRIAL_SERVER" if job["mode"].startswith("dial-") else "BENCH_NATIVE_CLIENT"] = str(executable)
        env["BENCH_NATIVE_DIGEST"] = job["digest"]
    if "mihomo" in job:
        client = root / "mihomo"
        data = gzip.decompress(base64.b64decode(job["mihomo"]))
        if hashlib.sha256(data).hexdigest() != job["client_digest"]:
            raise SystemExit("client checksum mismatch")
        client.write_bytes(data)
        client.chmod(0o555)
        env["BENCH_MIHOMO"] = str(client)
    result = subprocess.run(
        ["sh", "tests/rewrite/benchmark_edge.sh", job["mode"]],
        cwd=root, env=env, stdin=subprocess.DEVNULL,
    )
    sys.exit(result.returncode)
""" % (FILES,)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SSH alias of the authorized test host")
    parser.add_argument("mode", help="benchmark_edge.sh mode")
    parser.add_argument("--parent", default="/var/tmp", help="remote scratch parent")
    parser.add_argument("--xray", default="/usr/local/lib/xcli/xray")
    parser.add_argument("--backlog", choices=(5, 128), type=int, default=128)
    parser.add_argument("--trial-client", type=Path, help="temporary Linux client for native-* trials only")
    parser.add_argument("--trial-server", type=Path, help="temporary Linux core for dial-* trials only")
    parser.add_argument("--mihomo", type=Path, help="temporary Linux Mihomo client for dial-hy2-mihomo-*")
    args = parser.parse_args()
    if args.mode.startswith("dial-hy2-mihomo-") != bool(args.mihomo):
        parser.error("provide --mihomo only and always for dial-hy2-mihomo-*")
    if args.mode.startswith("dial-") != bool(args.trial_server):
        parser.error("dial modes require an explicit temporary server, other modes forbid one")
    if args.mode.startswith("native-") != bool(args.trial_client):
        parser.error("native modes require an explicit temporary client, other modes forbid one")
    if not args.host or args.host.startswith("-"):
        parser.error("expected an SSH destination")
    if not all(value.startswith("/") for value in (args.parent, args.xray)):
        parser.error("remote paths must be absolute")
    job = dict(
        mode=args.mode,
        parent=args.parent,
        xray=args.xray,
        backlog=args.backlog,
        files={path: (ROOT / path).read_text(encoding="utf-8") for path in FILES},
    )
    binary = args.trial_client or args.trial_server
    if binary:
        data = binary.read_bytes()
        if not data.startswith(b"\x7fELF") or len(data) > 64 * 1024**2:
            parser.error("expected a Linux trial binary up to 64 MiB")
        job.update(trial=base64.b64encode(gzip.compress(data, compresslevel=2)).decode(),
                   digest=hashlib.sha256(data).hexdigest())
    if args.mihomo:
        data = args.mihomo.read_bytes()
        if not data.startswith(b"\x7fELF") or len(data) > 64 * 1024**2:
            parser.error("expected a Linux Mihomo binary up to 64 MiB")
        job.update(mihomo=base64.b64encode(gzip.compress(data, compresslevel=2)).decode(),
                   client_digest=hashlib.sha256(data).hexdigest())
    command = [
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=25",
        "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=6",
        "--", args.host, "python3 -I -c " + shlex.quote(REMOTE),
    ]
    return subprocess.run(command, input=json.dumps(job).encode()).returncode


if __name__ == "__main__":
    raise SystemExit(main())
