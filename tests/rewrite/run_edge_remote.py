"""Run isolated forwarding trials on a designated Linux test host over SSH."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[2]
FILES = (
    "tests/rewrite/benchmark_edge.sh",
    "tests/rewrite/benchmark_forward.py",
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
    args = parser.parse_args()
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
    command = [
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=25",
        "--", args.host, "python3 -I -c " + shlex.quote(REMOTE),
    ]
    return subprocess.run(command, input=json.dumps(job).encode()).returncode


if __name__ == "__main__":
    raise SystemExit(main())
