"""Use a temporary module replacement for a pinned quic-go receive experiment."""
import hashlib
from pathlib import Path
import shutil
import subprocess

MODULE = "github.com/apernet/quic-go"
SHA = "cec3dbafc7e1ee95ac3c9861fcd6c83079a9fa070d639095f0a9f6978598623a"


def prepare(source, temp, race):
    origin = Path(subprocess.check_output(
        ["go", "list", "-mod=readonly", "-m", "-f", "{{.Dir}}", MODULE], cwd=source, text=True).strip())
    name = "flow_controller_stream.go"
    raw = (origin/name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("requires apernet/quic-go 184d081eef3e")
    root = temp/"quic"
    # Write new files rather than modifying permissions in the module cache.
    shutil.copytree(origin, root, ignore=shutil.ignore_patterns("*_test.go", name),
                    copy_function=shutil.copyfile)
    root.chmod(0o700)
    text = raw.decode().replace('import (', 'import (\n "os"', 1)
    text = text.replace("receiveWindowSize:    receiveWindow,", "receiveWindowSize: refillSize(receiveWindow, maxReceiveWindow),")
    text = text.replace('type streamFlowController struct {', 'type streamFlowController struct {\n rx rxObservation')
    text = text.replace('if offset == c.highestReceived {', '''if rxMode != "" && !final { c.observeCredit(offset) }
    if offset == c.highestReceived {''')
    text = text.replace('offset := c.getWindowUpdate(now)', '''c.grantCredit()
    early := c.earlyCredit()
    offset := c.getWindowUpdate(now)
    if offset > 0 && rxDetail {
        c.rx.updates++
        if early { c.rx.early++ }
    }''')
    (root/name).write_text(text + Path(__file__).with_name("credit_rx.go.inc").read_text())
    base = root/"flow_controller_base.go"
    anchor = "c.maybeAdjustWindowSize(now)"
    raw_base = base.read_text()
    if hashlib.sha256(raw_base.encode()).hexdigest() != "3475d2b69996afe6446494313c31cbb76d2ed8f7f2548cb4d2f704c8247e5f0c":
        raise ValueError("requires pinned receive controller")
    raw_base = raw_base.replace("bytesRemaining := c.receiveWindow - c.bytesRead", """
    bytesRemaining := c.receiveWindow - c.bytesRead
    if c.earlyCredit() { return bytesRemaining <= c.receiveWindowSize*15/16 }""")
    if raw_base.count(anchor) != 1:
        raise ValueError("unexpected auto tuning")
    # For the two lab stream window pairs, defer normal growth
    # until an observed deep reordering event. Other controllers are stock.
    base.write_text(raw_base.replace(anchor, '''if !c.holdRefill() {
        c.maybeAdjustWindowSize(now)
    }'''))
    if race:
        shutil.copyfile(Path(__file__).with_name("credit_rx_test.go.inc"), root/"credit_rx_test.go")
    subprocess.run(["gofmt", "-w", str(root/name), str(base)], check=True)
    mod = temp/"credit.mod"
    shutil.copyfile(source/"go.mod", mod)
    shutil.copyfile(source/"go.sum", temp/"credit.sum")
    subprocess.run(["go", "mod", "edit", "-modfile="+str(mod), "-replace="+MODULE+"=../quic"], cwd=source, check=True)
    return "-modfile="+str(mod)
