import json
import unittest

from check_ws_nginx import HOST, PATH, PUBLIC, UPLOAD_HOST, local_copy
from check_ws_phases import verify_cc
from check_ws_upload import duration_parts


def upload():
    return [2, 700, 1000, 50, 51, 80, 200, 250] + list(range(300, 940, 10))


class UploadTests(unittest.TestCase):
    def test_drain_does_not_double_count(self):
        row = upload()
        self.assertEqual(duration_parts(row, 1, 1000, False), (249, 50, 630, 70, 10, 698, 999))
        row[1] = 40
        self.assertEqual(duration_parts(row, 1, 1000, False)[:4], (249, 50, 630, 70))

    def test_negative_greeting_only_in_warm(self):
        row = upload()
        row[3:5] = [-400, -390]
        duration_parts(row, 1, 1000, True)
        with self.assertRaises(ValueError):
            duration_parts(row, 1, 1000, False)

    def test_incomplete_or_reordered(self):
        for k, value in ((0, 0), (1, 1100), (2, 1001), (5, 0), (6, 251), (8, 401), (15, float("nan"))):
            row = upload()
            row[k] = value
            with self.assertRaises(ValueError):
                duration_parts(row, 1, 1000, True)
        with self.assertRaises(ValueError):
            duration_parts(upload()[:-1], 1, 1000, True)

    def test_endpoint_isolation(self):
        item = {"name": "lab", "uuid": "synthetic", "server": HOST, "port": PUBLIC,
                "ws-opts": {"path": PATH}}
        other = dict(item, name="other", **{"ws-opts": {"path": "/other"}})
        source = "\n".join("  - " + json.dumps(v) for v in (item, other)) + '\n"rules":\n'
        for host in (HOST, UPLOAD_HOST):
            text, uid = local_copy(source, "fixture", host)
            first, second = [json.loads(s[4:]) for s in text.splitlines()[:2]]
            self.assertEqual((first["server"], second, uid), (host, other, "synthetic"))

    def test_sender_mismatch(self):
        record = dict(server_cc="bbr", client_cc="bbr")
        verify_cc(record, "bbr", "bbr")
        with self.assertRaises(ValueError):
            verify_cc(record, "bbr")
