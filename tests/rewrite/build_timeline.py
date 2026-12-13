"""Add private QUIC offset measurements to the threshold test overlay."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile

from build_grid import build, experiment

HASHES = {
    "send_stream.go":"5b887ff109a8c801e6fe4969e6b5baae12c452faadc99685ad863aba5e556b57",
    "receive_stream.go":"f0ed6e4b41cd95122d2510680d5cd20b43b7f0772133c29211535fd4f08a6e33",
}


def add_marks(source, tmp, spec, run_tests, retry=False):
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
    for name, sha in HASHES.items():
        path = package/name
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=sha:
            raise ValueError("unexpected QUIC source")
        s = data.decode()
        change = build.replace
        if name=="send_stream.go":
            s = change(s,'import (','import (\n "os"\n "encoding/json"')
            s = change(s,'type SendStream struct {','type SendStream struct {\n marks *offsetMarks')
            s = change(s,'s.writeOffset += f.DataLen()', '''if markSide=="server" {
                markRange(&s.marks,s.writeOffset,s.writeOffset+f.DataLen(),"selected")
            }
            s.writeOffset += f.DataLen()''')
            s += Path(__file__).with_name("timeline.go.inc").read_text()
        else:
            s = change(s,'type ReceiveStream struct {','''type ReceiveStream struct {
                arrived,ready,consumed *offsetMarks
                contiguous protocol.ByteCount''')
            s = change(s,'s.readPos += protocol.ByteCount(m)', '''if markSide=="client" {
                markRange(&s.consumed,s.readPos,s.readPos+protocol.ByteCount(m),"consumed")
            }
            s.readPos += protocol.ByteCount(m)''')
            s = change(s,'if err := s.frameQueue.Push(frame.Data, frame.Offset, frame.PutBack); err != nil {', '''if markSide=="client" {
                markRange(&s.arrived,frame.Offset,maxOffset,"arrived")
            }
            if err := s.frameQueue.Push(frame.Data, frame.Offset, frame.PutBack); err != nil {''')
            anchor = 's.signalRead()\n\treturn nil\n}\n\nfunc (s *ReceiveStream) handleResetStreamFrame'
            s = change(s,anchor,'''if markSide=="client" {
                if gap:=s.frameQueue.gapTree.Head();gap!=nil && gap.Start>s.contiguous {
                    markRange(&s.ready,s.contiguous,gap.Start,"ready")
                    s.contiguous=gap.Start
                }
            }
            '''+anchor)
        if retry:
            if name=="send_stream.go":
                s = change(s,"marks *offsetMarks","marks *offsetMarks\n retry retryLog")
                s = change(s,"markRange(&s.marks,", "s.retry.selectRange(s.writeOffset,s.writeOffset+f.DataLen(),false)\n markRange(&s.marks,")
                s = change(s,"sf.DataLenPresent = true", "s.retry.lost(sf.Offset,sf.Offset+sf.DataLen(),len(s.retransmissionQueue))\n sf.DataLenPresent = true")
                anchor = "// We always claim that we have more data to send."
                s = change(s,anchor,"s.retry.selectRange(f.Offset,f.Offset+f.DataLen(),true)\n "+anchor)
                s += Path(__file__).with_name("retransmit.go.inc").read_text()
            else:
                s = change(s,"contiguous protocol.ByteCount","contiguous protocol.ByteCount\n retry retryLog")
                s = change(s,"markRange(&s.arrived,", "s.retry.arrival(frame.Offset,maxOffset)\n markRange(&s.arrived,")
        target = tmp/name
        target.write_text(s)
        subprocess.run(["gofmt","-w",target],check=True)
        overlay["Replace"][str(path)] = str(target)
    if run_tests:
        # Use the actual QUIC package with a single local test and no upstream test dependencies.
        test = tmp/"timeline_test.go"
        test.write_bytes(Path(__file__).with_name("timeline_test.go.inc").read_bytes())
        if retry:
            with test.open("a") as stream:
                stream.write(Path(__file__).with_name("retransmit_test.go.inc").read_text())
        overlay["Replace"][str(package/test.name)] = str(test)
        for path in package.glob("*_test.go"):
            overlay["Replace"][str(path)] = ""
    spec.write_text(json.dumps(overlay))
    if run_tests:
        subprocess.run(["go","test","-race","-mod=readonly","-count=1","-overlay",spec,
                        "github.com/apernet/quic-go"],cwd=source,check=True,
                       env=dict(os.environ,GOWORK="off",GOFLAGS="",GOTOOLCHAIN="local",GOENV="off"))
    return spec


def main(source,output,retry=False):
    original = build.overlay
    try:
        build.overlay = lambda src,tmp:add_marks(src,tmp,original(src,tmp),output is None,retry)
        with tempfile.TemporaryDirectory() as root:
            build.verify(source)
            local = Path(shutil.copytree(source,Path(root)/"core"))
            experiment(local,output,threshold=True)
    finally:
        build.overlay = original


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",nargs="?",type=Path)
    parser.add_argument("--retry",action="store_true")
    args = parser.parse_args()
    main(args.source,args.output,args.retry)
