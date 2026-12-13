"""Build a reproducible, standalone Linux amd64 evaluation archive."""
import argparse
import hashlib
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from build import ROOT, REVISION, TREE, HY, BRUTAL, build, overlay


def package(source, output):
    source = source.resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        build(source, tmp/"xray")
        overlay(source, tmp)
        items = {name: (ROOT/name).read_bytes() for name in
                 ("build.py", "package.py", "check_hy2_scope.py", "bounded.go.inc", "bounded_test.go.inc", "README.md")}
        items.update({"xray": (tmp/"xray").read_bytes(), "LICENSE": (source/"LICENSE").read_bytes(),
                      "SOURCE": f"Xray-core {REVISION}\nTree SHA256 {TREE}\nGo 1.27.5 linux/amd64 v1 CGO_ENABLED=0\n".encode()})
        for path in (HY/"hub.go", BRUTAL/"brutal.go", BRUTAL/"bounded_test.go"):
            items["overlay/"+path.as_posix()] = (tmp/path.name).read_bytes()
        items["SHA256SUMS"] = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                                      for name, data in sorted(items.items())).encode()
        with ZipFile(output, "x") as archive:
            for name, data in sorted(items.items()):
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = (0o100755 if name == "xray" else 0o100644) << 16
                archive.writestr(info, data, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(args.source, args.output)
