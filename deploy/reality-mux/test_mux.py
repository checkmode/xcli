import json, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import mux, control

ROW = ("a" * 32, "v", "s" * 43)
KEY = dict(uid="test", sid="a" * 16)
NODE = dict(
    name="REALITY",
    type="vless",
    tls=True,
    port=443,
    network="tcp",
    flow="xtls-rprx-vision",
    uuid="old",
)
NODE["reality-opts"] = {"public-key": "public", "short-id": "old"}
GROUPS = [
    dict(name=n, type=n, proxies=["REALITY"])
    for n in ("select", "url-test", "fallback")
]


def entry(item):
    return "  - " + mux.dump(item) + "\n"


RAW = (
    '"proxies":\n'
    + entry(NODE)
    + '"proxy-groups":\n'
    + "".join(map(entry, GROUPS))
    + '"rules": []\n'
).encode()
INC = "".join(
    "location = /s/" + ROW[2] + suffix + " {\n" + control.OLD + "\n}\n"
    for suffix in ("", "/clash.yaml", "/shadowrocket.conf")
)


class TestMux(unittest.TestCase):
    def test_groups(self):
        out = mux.transform(RAW, KEY)
        p, q, g, auto, fallback, warm = [
            json.loads(x[4:]) for x in out.splitlines() if x.startswith(b"  - ")
        ]
        self.assertEqual(p, NODE)
        self.assertEqual(q["uuid"], KEY["uid"])
        self.assertNotIn("flow", q)
        self.assertEqual(q["grpc-opts"]["grpc-service-name"], mux.SERVICE)
        self.assertEqual(g["proxies"], ["REALITY", mux.LABEL])
        self.assertEqual([auto, fallback], GROUPS[1:])
        self.assertEqual(warm["proxies"], [mux.LABEL])
        self.assertFalse(warm["lazy"])
        self.assertTrue(warm["hidden"])
        self.assertTrue(out.endswith(b'"rules": []\n'))
        with self.assertRaises(ValueError):
            mux.transform(out, KEY)
        with self.assertRaises(ValueError):
            mux.transform(RAW.replace(b"REALITY", b"disabled"), KEY)

    def test_only_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            pin = p / "pin"
            pin.write_text(ROW[0])
            db = sqlite3.connect(p / "db")
            db.executescript(
                "CREATE TABLE users (id,uuid,token,name,enabled,deleted,quota,expires);CREATE TABLE metadata(key);"
            )
            db.execute("INSERT INTO users VALUES (?,?,?,'main',1,0,0,0)", ROW)
            db.commit()
            with patch.object(mux, "PIN", pin), patch.object(
                mux, "DB", "file:" + str(p / "db") + "?mode=ro"
            ):
                self.assertEqual(mux.account(), ROW)
                for field, value in [
                    ("name", "test"),
                    ("enabled", 0),
                    ("deleted", 1),
                    ("quota", 1),
                    ("expires", 1),
                    ("token", "wrong"),
                ]:
                    db.execute(f"UPDATE users SET {field}=?", (value,))
                    db.commit()
                    self.assertIsNone(mux.account())
                    db.execute(
                        f"UPDATE users SET {field}=?",
                        (
                            {"name": "main", "enabled": 1, "token": ROW[2]}.get(
                                field, 0
                            ),
                        ),
                    )
                    db.commit()
                pin.write_text("b" * 32)
                self.assertIsNone(mux.account())
                pin.write_text(ROW[0])
                db.execute(
                    "INSERT INTO metadata VALUES (?)",
                    ("external_proxy_only:" + ROW[0],),
                )
                db.commit()
                self.assertIsNone(mux.account())
            db.close()

    def test_core_and_blocks(self):
        r = dict(
            protocol="vless",
            tag="reality",
            settings=dict(clients=[{"id": "another"}]),
            streamSettings=dict(
                security="reality", realitySettings=dict(shortIds=["other"])
            ),
        )
        deny = dict(outboundTag="blocked", ip=["10.0.0.0/8"])
        src = dict(
            inbounds=[r],
            outbounds=[
                dict(tag="direct", protocol="freedom"),
                dict(tag="blocked", protocol="blackhole"),
            ],
            routing=dict(rules=[deny]),
        )
        out = mux.core_config(src, ROW, KEY)
        self.assertEqual(out["routing"]["rules"], [deny])
        [inbound] = out["inbounds"]
        [c] = inbound["settings"]["clients"]
        self.assertEqual(c["id"], KEY["uid"])
        self.assertNotIn("flow", c)
        self.assertEqual(
            inbound["streamSettings"]["realitySettings"]["shortIds"], [KEY["sid"]]
        )
        self.assertNotIn("another", str(out))
        src["routing"]["rules"] = []
        with self.assertRaises(ValueError):
            mux.core_config(src, ROW, KEY)

    def test_rotation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            mux, "STATE", Path(tmp)
        ):
            first = mux.credentials(ROW)
            self.assertEqual(mux.credentials(ROW), first)
            self.assertNotEqual(
                mux.credentials((*ROW[:2], "p" * 43))["uid"], first["uid"]
            )

    def test_route(self):
        new = control.edit(INC, True, ROW)
        self.assertEqual(new.count(control.NEW), 1)
        self.assertEqual(control.edit(new, True, ROW), new)
        self.assertEqual(control.edit(new, False, None), INC)
        self.assertEqual(control.edit(INC, False, None), INC)
        for raw in (
            INC + INC,
            INC.replace("clash.yaml", "missing"),
            new.replace(control.BACKUP, ""),
        ):
            with self.assertRaises(ValueError):
                control.edit(raw, True, ROW)

    def test_rollback(self):
        with patch.object(control, "replace") as replace, patch.object(
            control, "checked", side_effect=[None, None, RuntimeError(), None, None]
        ):
            with self.assertRaises(RuntimeError):
                control.publish("old", "new")
            self.assertEqual(
                [x.args for x in replace.call_args_list],
                [("old", "new"), ("new", "old")],
            )


if __name__ == "__main__":
    unittest.main()
