"""Isolated server-only keepalive build. No congestion controller changes."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from build_hy2_fair import build
from build_credit import MODULE


def patch(src, tmp):
    origin = Path(subprocess.check_output(
        ["go","list","-mod=readonly","-m","-f","{{.Dir}}",MODULE],cwd=src,text=True).strip())
    root = tmp/"quic"
    shutil.copytree(origin,root,ignore=shutil.ignore_patterns("*_test.go"),copy_function=shutil.copyfile)
    root.chmod(0o700)
    path = root/"connection.go"
    if hashlib.sha256(path.read_bytes()).hexdigest() != "7a0c3682910b1c63d6b92046df420788782546e40117bc73549f24a12b9cd6e6":
        raise ValueError("unexpected QUIC source")
    text = build.replace(path.read_text(),"type Conn struct {","type Conn struct {\n labStreams atomic.Int64")
    text = build.replace(text,"if c.config.KeepAlivePeriod == 0 || c.keepAlivePingSent {",
                         """interval := c.keepAliveInterval
    if c.config.KeepAlivePeriod == 0 {
        if c.labStreams.Load() == 0 {return 0}
        interval = min(10*time.Second, c.idleTimeout/2)
    }
    if c.keepAlivePingSent {""")
    text = build.replace(text,"max(c.keepAliveInterval,", "max(interval,")
    text += """
// Retain the native timer, congestion checks and one outstanding PING limit.
func (c *Conn) LabHoldTCP() func() {
    if c.labStreams.Add(1)==1 {c.scheduleSending()}
    return sync.OnceFunc(func(){
        if c.labStreams.Add(-1)==0 {c.scheduleSending()}
    })
}
"""
    path.write_text(text)
    test=root/"lab_idle_test.go"
    test.write_text("""package quic
import ("testing";"sync")
func TestIdleHolds(t *testing.T){
    c:=&Conn{config:&Config{}}
    if c.nextKeepAliveTime()!=0 {t.Fatal("idle")}
    first,second:=c.LabHoldTCP(),c.LabHoldTCP()
    var wg sync.WaitGroup
    for range 32 {
        wg.Add(1)
        go func(){defer wg.Done();release:=c.LabHoldTCP();first();release();release()}()
    }
    wg.Wait()
    if c.labStreams.Load()!=1 {t.Fatal("lost live stream")}
    second()
    if c.labStreams.Load()!=0 || c.nextKeepAliveTime()!=0 {t.Fatal("leaked hold")}
}
""")
    hub=src/build.HY/"hub.go"
    conn=src/build.HY/"conn.go"
    h=build.replace(hub.read_text(),"h.addConn(&interConn{","""var release func()
        if h.quicParams.KeepAlivePeriod == 10 {
            release = h.conn.LabHoldTCP()
        }
        h.addConn(&interConn{labRelease:release,""")
    hub.write_text(h)
    body=build.replace(conn.read_text(),"type interConn struct {","type interConn struct {\n labRelease func()")
    anchor="func (c *interConn) Close() error {"
    conn.write_text(build.replace(body,anchor,anchor+"\n if c.labRelease!=nil {c.labRelease()}"))
    hub.parent.chmod(0o700)
    subprocess.run(["gofmt","-w",path,test,hub,conn],check=True)
    src.chmod(0o700)
    subprocess.run(["go","mod","edit","-replace="+MODULE+"=../quic"],cwd=src,check=True)
    subprocess.run(["go","test","-race","-mod=readonly","-count=1","-v",MODULE,
                    "./transport/internet/hysteria","-run","^TestIdleHolds$"],cwd=src,check=True)


def pair(source,out,arch):
    build.verify(source)
    out.mkdir()
    env=dict(os.environ,GOOS="linux",GOARCH=arch,GOARM64="v8.0",GOAMD64="v1",CGO_ENABLED="0")
    if subprocess.check_output(["go","env","GOVERSION"],text=True).strip()!="go1.27.5":
        raise ValueError("unexpected Go toolchain")
    with tempfile.TemporaryDirectory() as temp:
        tmp=Path(temp).resolve()
        src=Path(shutil.copytree(source,tmp/"core",copy_function=shutil.copyfile))
        build.verify(src)
        for name in ("stock","candidate"):
            if name=="candidate":
                patch(src,tmp)
            dst=(out/name).resolve()
            subprocess.run(["go","build","-mod=readonly","-trimpath","-buildvcs=false",
                            "-o",dst,"./main"],env=env,cwd=src,check=True)
            print(name,hashlib.sha256(dst.read_bytes()).hexdigest())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--arch",choices=("amd64","arm64"),required=True)
    pair(**vars(parser.parse_args()))
