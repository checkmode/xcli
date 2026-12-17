"""Server-side acceptance checks. Never print URLs, headers or node credentials."""
import json, sqlite3, sys, time, urllib.request, urllib.error
from contextlib import closing
import yaml
import mux

PANEL = "http://127.0.0.1:8080"
OLD = "http://127.0.0.1:18889"
NEW = "http://127.0.0.1:" + str(mux.WEB)
PUBLIC = "https://us.xdistribute.tech"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def request(base, path, head=False):
    req = urllib.request.Request(base + path, method="HEAD" if head else "GET")
    with urllib.request.urlopen(req, timeout=15) as f:
        require(f.status == 200, "fetch")
        return f.read(), f.headers


def compare(raw, body):
    a, b = map(yaml.safe_load, (raw, body))
    node = b["proxies"].pop()
    require(
        node["name"] == mux.LABEL
        and node["type"] == "vless"
        and node["network"] == "grpc"
        and "flow" not in node
        and node["port"] == mux.PORT,
        "node",
    )
    cfg = json.loads((mux.RUN / "config.json").read_text())
    [inbound] = cfg["inbounds"]
    [client] = inbound["settings"]["clients"]
    key = json.loads((mux.STATE / "identity.json").read_text())
    require(
        client["id"] == node["uuid"] == key["uid"]
        and client["email"] == mux.account()[0] + "@reality-mux",
        "owner",
    )
    require(
        node["uuid"] not in [x.get("uuid") for x in a["proxies"]], "separate identity"
    )
    require(
        inbound["streamSettings"]["realitySettings"]["shortIds"]
        == [node["reality-opts"]["short-id"]],
        "short id",
    )
    group = b["proxy-groups"].pop()
    require(
        group["name"] == mux.GROUP
        and group["type"] == "url-test"
        and group["proxies"] == [mux.LABEL]
        and not group["lazy"]
        and group["hidden"],
        "preheat",
    )
    manual = 0
    for g in b["proxy-groups"]:
        if g["type"] == "select" and "REALITY" in g.get("proxies", []):
            require(g["proxies"].pop() == mux.LABEL, "manual order")
            manual += 1
    require(manual and a == b, "other configuration")
    return manual


def verify(mode):
    row = mux.account()
    require(row, "account")
    path = mux.path_for(row)
    if mode in ("stage", "on"):
        old, headers = request(OLD, path)
        candidate, ch = request(NEW, path)
        manual = compare(old, candidate)
        require(
            all(
                ch.get(k) == headers.get(k)
                for k in (
                    "content-disposition",
                    "subscription-userinfo",
                    "profile-update-interval",
                )
            ),
            "headers",
        )
        print("candidate verified, manual groups", manual, flush=True)
    with closing(sqlite3.connect(mux.DB, uri=True)) as db:
        users = db.execute(
            "select id,token from users where enabled=1 and deleted=0"
        ).fetchall()
    other = 0
    for uid, token in users:
        ismain = uid == row[0]
        for suffix in ("/clash.yaml", "", "/shadowrocket.conf"):
            uri = "/s/" + token + suffix
            expected, _ = request(OLD if ismain else PANEL, uri)
            actual, headers = request(PUBLIC, uri)
            if ismain and suffix == "/clash.yaml" and mode == "on":
                require(actual == candidate, "public mux mismatch")
                compare(expected, actual)
                time.sleep(0.65)
                _, head = request(PUBLIC, uri, True)
                require(int(head["Content-Length"]) == len(actual), "head")
            else:
                require(
                    actual == expected and mux.LABEL.encode() not in actual,
                    "unrelated subscription changed",
                )
            if not ismain:
                other += 1
            time.sleep(0.65)
    require(any(uid == row[0] for uid, _ in users), "main missing")
    print("main public", mode, "other subscriptions byte-identical", other, flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("stage", "on", "off"):
        raise SystemExit("use stage, on or off")
    try:
        verify(sys.argv[1])
    except RuntimeError as e:
        raise SystemExit("verification failed " + str(e))
    except Exception as e:
        raise SystemExit("verification failed " + type(e).__name__)
