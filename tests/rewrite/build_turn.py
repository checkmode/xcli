"""Temporary QUIC activation scheduler with bounded priority and queue timing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile

from build_timeline import build

def schedule(source,tmp,spec,run_tests):
    package = Path(subprocess.check_output(
        ["go","list","-mod=readonly","-f","{{.Dir}}","github.com/apernet/quic-go"],
        cwd=source,env=dict(os.environ,GOWORK="off",GOFLAGS="",GOTOOLCHAIN="local",GOENV="off"),
        text=True).strip())
    # Go disallows overlays on the module cache. Both copies are disposable.
    package = Path(shutil.copytree(package,source.parent/"quic"))
    mod = source/"go.mod"
    mod.chmod(0o644)
    with mod.open("a") as stream:
        stream.write("\nreplace github.com/apernet/quic-go => ../quic\n")
    overlay = json.loads(spec.read_text())
    path=package/"framer.go"
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!="1d2cac7402cb5332a2ef9de10dcd953ed5b1aa331cab26137b08a059b83d01f5":
        raise ValueError("unexpected framer")
    change=build.replace
    s=change(data.decode(),'import (','import (\n "os"\n "time"\n "encoding/json"')
    s=change(s,'type framer struct {','type framer struct {\n turn turnState')
    s=change(s,'return &framer{','return &framer{\n turn:turnState{mode:os.Getenv("XCLI_TURN")},')
    s=change(s,'!f.streamQueue.Empty()', 'f.turnCount()>0')
    s=change(s,'numActiveStreams := f.streamQueue.Len()', 'numActiveStreams := f.turnCount()')
    s=change(s,'f.streamQueue.PushBack(id)\n\t\tf.activeStreams[id] = str','f.activate(id)\n f.activeStreams[id] = str')
    s=change(s,'delete(f.activeStreams, id)\n\t// We don', 'delete(f.activeStreams, id)\n delete(f.turn.activated,id)\n // We don')
    s=change(s,'id := f.streamQueue.PopFront()', 'id := f.turnPop()')
    s=change(s,'if hasMoreData {', 'f.recordTurn(id,frame.Frame)\n if hasMoreData {')
    s=change(s,'f.streamQueue.Clear()', 'f.streamQueue.Clear()\n f.turn=turnState{mode:f.turn.mode}')
    target=tmp/path.name
    target.write_text(s+Path(__file__).with_name("turn.go.inc").read_text())
    subprocess.run(["gofmt","-w",target],check=True)
    overlay["Replace"][str(path)]=str(target)
    if run_tests:
        test=tmp/"turn_test.go"
        test.write_bytes(Path(__file__).with_name("turn_test.go.inc").read_bytes())
        overlay["Replace"][str(package/test.name)] = str(test)
        for path in package.glob("*_test.go"):
            overlay["Replace"][str(path)] = ""
    spec.write_text(json.dumps(overlay))
    if run_tests:
        subprocess.run(["go","test","-race","-mod=readonly","-count=1","-overlay",spec,
                        "github.com/apernet/quic-go"],cwd=source,check=True,
                       env=dict(os.environ,GOWORK="off",GOFLAGS="",GOTOOLCHAIN="local",GOENV="off"))
    return spec


def main(source,output):
    original = build.overlay
    try:
        build.overlay = lambda src,tmp:schedule(src,tmp,original(src,tmp),output is None)
        with tempfile.TemporaryDirectory() as root:
            build.verify(source)
            local = Path(shutil.copytree(source,Path(root)/"core"))
            build.build(local,output)
    finally:
        build.overlay = original


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",nargs="?",type=Path)
    args = parser.parse_args()
    main(args.source,args.output)
