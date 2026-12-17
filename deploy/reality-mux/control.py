"""Atomic, reversible nginx edit restricted to the existing main YAML location."""
import fcntl, http.client, os, re, stat, subprocess as sp, sys, tempfile, time
from pathlib import Path
import mux

INC = Path("/etc/xcli-main-preview/routes.inc")
OLD = "    proxy_pass http://xcli_main_preview;"
NEW = """    # xcli-reality-mux begin
    proxy_intercept_errors on;
    error_page 502 503 504 = @xcli_reality_original;
    proxy_read_timeout 13s;
    proxy_pass http://127.0.0.1:18890;
    # xcli-reality-mux end"""
BACKUP = """location @xcli_reality_original {
    access_log off;
    proxy_pass http://xcli_main_preview;
    proxy_next_upstream error timeout http_502 http_503 http_504;
    proxy_connect_timeout 1s;
    proxy_set_header Host us.xdistribute.tech;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto https;
}
"""
UNIT = "xcli-reality-mux.service"


def edit(raw, enabled, row):
    if raw.count(NEW) != raw.count(BACKUP) or raw.count(NEW) > 1:
        raise ValueError("partial overlay")
    if not enabled:
        if NEW not in raw and (
            "xcli_reality_original" in raw or "xcli-reality-mux" in raw
        ):
            raise ValueError("overlay modified")
        return raw.replace(NEW, OLD).replace(BACKUP, "")
    if not row:
        raise ValueError("account unavailable")
    base = edit(raw, False, row)
    header = "location = " + mux.path_for(row) + " {\n"
    if (
        base.count(header) != 1
        or not base.endswith("\n")
        or "xcli_reality_original" in base
    ):
        raise ValueError("unexpected preview route")
    start = base.index(header) + len(header)
    stop = base.index("\n}", start)
    block = base[start:stop]
    if (
        block.count(OLD) != 1
        or "error_page" in block
        or "proxy_intercept_errors" in block
    ):
        raise ValueError("unexpected preview upstream")
    return base[:start] + block.replace(OLD, NEW) + base[stop:] + BACKUP


def checked(*cmd):
    sp.run(cmd, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=25, check=True)


def replace(old, new):
    info = INC.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise ValueError("unsafe route permissions")
    with tempfile.NamedTemporaryFile(mode="w", dir=INC.parent, delete=False) as tmp:
        tmp.write(new)
        tmp.flush()
        os.fsync(tmp.fileno())
    path = Path(tmp.name)
    try:
        if INC.read_text() != old:
            raise ValueError("concurrent route update")
        path.replace(INC)
    finally:
        path.unlink(missing_ok=True)


def publish(old, new):
    if old == new:
        return
    checked("nginx", "-t")
    replace(old, new)
    try:
        checked("nginx", "-t")
        checked("systemctl", "reload", "nginx")
    except Exception:
        replace(new, old)
        checked("nginx", "-t")
        checked("systemctl", "reload", "nginx")
        raise


def ready(row):
    for _ in range(24):
        h = http.client.HTTPConnection("127.0.0.1", mux.WEB, timeout=4)
        try:
            h.request("GET", mux.path_for(row))
            r = h.getresponse()
            if r.status == 200 and mux.GROUP.encode() in r.read():
                return
        except OSError:
            pass
        finally:
            h.close()
        time.sleep(0.4)
    raise RuntimeError("mux did not become ready")


def control(cmd):
    old = INC.read_text()
    if cmd == "status":
        print("published" if NEW in old else "unpublished")
        return
    if cmd == "off":
        publish(old, edit(old, False, None))
        checked("systemctl", "disable", "--now", UNIT)
        print("mux disabled")
        return
    row = mux.account()
    new = edit(old, True, row)
    checked("systemctl", "start", UNIT)
    ready(row)
    if cmd == "stage":
        print("mux ready, routes unchanged")
        return
    checked("systemctl", "enable", UNIT)
    try:
        publish(old, new)
    except Exception:
        if NEW not in old:
            checked("systemctl", "disable", "--now", UNIT)
        raise
    print("mux published")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("on", "off", "stage", "status"):
        raise SystemExit("use stage, on, off or status")
    os.umask(0o077)
    with open("/run/xcli-reality-mux-control.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            control(sys.argv[1])
        except Exception as e:
            raise SystemExit("mux control failed " + type(e).__name__)
