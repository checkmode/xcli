"""Build a private experimental Xray client without modifying the input tree."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


HANDLER = Path("app/proxyman/outbound/handler.go")
EXPECTED = "77d3085a461b30a6a4d25273ba1487c9715655e1a6cfeafe17d6df0605f2c453"


def render(raw):
    if hashlib.sha256(raw).hexdigest() != EXPECTED:
        raise ValueError("requires unmodified Xray 1b1647c outbound handler")
    text = raw.decode().replace('"math/big"', '"math/big"\n\t"os"', 1)
    anchor = "if config.Concurrency > 0 {"
    return text.replace(anchor, anchor + """
                budget := uint32(128)
                if config.Concurrency == 1 && h.tag == "interactive-out" &&
                    h.streamSettings != nil && h.streamSettings.ProtocolName == "websocket" &&
                    h.streamSettings.SecurityType == "xray.transport.internet.tls.Config" &&
                    os.Getenv("XCLI_WS_SESSIONS") == "1024" {
                    budget = 1024
                }""", 1).replace("MaxConnection:  128,", "MaxConnection:  budget,", 1)


def build(source, destination):
    source = source.resolve(strict=True)
    original = source / HANDLER
    patched = render(original.read_bytes())
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        go = work / "handler.go"
        go.write_text(patched)
        overlay = work / "overlay.json"
        overlay.write_text(json.dumps({"Replace": {str(original): str(go)}}))
        binary = work / "trial"
        subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                        "-overlay", str(overlay), "-ldflags=-s -w", "-o", str(binary),
                        "./main"], cwd=source, check=True)
        with destination.open("xb") as out:
            out.write(binary.read_bytes())
        destination.chmod(0o700)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    build(args.source, args.destination)
