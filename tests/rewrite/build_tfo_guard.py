"""Build an offline-only SOCKS guard on the pinned Xray tree."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import os

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / "rewrite/core"))
from build import verify, replace


def write(path, text):
    path.parent.chmod(0o700)
    path.unlink(missing_ok=True)
    path.write_text(text)
    subprocess.run(["gofmt", "-w", path], check=True)


def prepare(src, adaptive=False):
    sock = src / "proxy/socks"
    for name in ("tfo_guard.go", "tfo_guard_test.go"):
        template = name.replace("guard", "adaptive") if adaptive else name
        write(sock / name, (ROOT / (template + ".inc")).read_text())
    client = sock / "client.go"
    body = replace(client.read_text(), "type Client struct {", "type Client struct {\n guard tfoGuard")
    body = replace(body, "var conn stat.Connection", """var conn stat.Connection
    dialCtx, notify := c.guard.prepare(ctx)""")
    body = replace(body, "dialer.Dial(ctx, dest)", "dialer.Dial(dialCtx, dest)")
    body = replace(body, 'return errors.New("failed to find an available destination")',
                   'if notify != nil { notify(false) }\nreturn errors.New("failed to find an available destination")')
    body = replace(body, "udpRequest, err := ClientHandshake(request, conn, conn)",
                   "udpRequest, err := ClientHandshake(request, conn, conn)\nif notify != nil { notify(err == nil) }")
    write(client, body)
    system = src / "transport/internet/system_dialer.go"
    body = replace(system.read_text(), 'import (', 'import (\n "google.golang.org/protobuf/proto"')
    body = replace(body, "// Chrome defaults", """if sockopt != nil && sockopt.Tfo > 0 && ctx.Value(skipTrialTFO{}) != nil {
        sockopt = proto.Clone(sockopt).(*SocketConfig)
        sockopt.Tfo = -1
    }
    // Chrome defaults""")
    write(system, body + """
    type skipTrialTFO struct{}
    func WithoutTrialTFO(ctx context.Context) context.Context {
        return context.WithValue(ctx, skipTrialTFO{}, true)
    }
    """)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adaptive", action="store_true")
    args = parser.parse_args()
    os.environ.update(GOWORK="off", GOFLAGS="", GOTOOLCHAIN="local", GOENV="off")
    if subprocess.check_output(["go","env","GOVERSION"], text=True).strip() != "go1.27.5":
        raise ValueError("expected Go 1.27.5")
    verify(args.source)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(shutil.copytree(args.source, Path(tmp)/"core"))
        verify(src)
        prepare(src, args.adaptive)
        target = Path(tmp)/"xray"
        subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-o", target, "./main"],
                       cwd=src, env=dict(os.environ, GOOS="linux", GOARCH="arm64", CGO_ENABLED="0"), check=True)
        test = subprocess.run(["go", "test", "-mod=readonly", "-race", "-count=1", "-run", "^TestTrialGuard$", "-v", "./proxy/socks"],
                              cwd=src, text=True, stdout=subprocess.PIPE, check=True)
        print(test.stdout)
        if "--- PASS: TestTrialGuard " not in test.stdout:
            raise ValueError("missing race test")
        with args.output.open("xb") as out:
            out.write(target.read_bytes())
        args.output.chmod(0o755)
