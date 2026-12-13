from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest

from check_hy2_scoped_soak import check, compare, stats, timing_ok


def fixture(mode):
    rows = [dict(mode=mode, windows=60, hashes=["1" * 64, "2" * 64], cold=130)]
    for i in range(60):
        offset = (i + int(mode == "bounded") * 60) / 10000
        rows.append(
            dict(
                index=i,
                elapsed=30 * i + 29.92,
                marks=[offset + j / 40 for j in range(1, 193)],
                up=3,
                heartbeats=[[0, 40] for _ in range(60)],
                probes=[[0, 40, 16] for _ in range(60)],
                peak=[400, 500],
                rss=[300, 400],
                cpu=[1, 2],
                lag99=1,
                drops=[0, 0],
                replied=(i + 1) * 60,
            )
        )
    return rows + [dict(mode=mode, final=41, elapsed=1800.05, replied=3600)]


class Continuous(unittest.TestCase):
    def test_coverage_and_integrity(self):
        rows = fixture("stock")
        self.assertEqual(len(check(rows, "stock")), 60)
        for bad in [
            rows[:-1],
            rows[1:],
            rows[:2] + rows[1:2] + rows[3:],
            rows[:-1] + [dict(rows[-1], elapsed=1799.9)],
        ]:
            with self.assertRaises(ValueError):
                check(bad, "stock")
        for k, v in (
            ("marks", []),
            ("heartbeats", []),
            ("up", 0),
            ("replied", 1),
            ("index", 1),
            ("cpu", [0, 1]),
            ("probes", []),
            ("lag99", float("nan")),
        ):
            with self.assertRaises(ValueError):
                check([rows[0], dict(rows[1], **{k: v}), *rows[2:]], "stock")

    def test_outliers_remain_in_all(self):
        rows = fixture("stock")
        w = rows[1]
        w["lag99"] = 6
        w["probes"][0] = [100, 120, 1]
        w["probes"][40] = [0, "TimeoutError", 0]
        w["heartbeats"][1] = [200, 90]
        self.assertFalse(timing_ok(w))
        totals = stats(check(rows, "stock"))
        self.assertEqual(totals["download"]["worst"], 220)
        self.assertEqual(totals["partial"], 1)
        self.assertEqual(totals["uploads_over_2800ms"], list(range(60)))
        w["up"] = 2
        pair = stats(rows[1:3])
        self.assertEqual(pair["uploads_over_2800ms"], [1])
        self.assertEqual(pair["payload_mbps"][1], round(2 * 12 * 2**20 * 8 / 1e6 / 5, 4))
        self.assertEqual(totals["upload"]["ok"], 1199)
        self.assertEqual(totals["failures"], 1)
        self.assertEqual(totals["heartbeat"]["worst"], 290)
        self.assertEqual(totals["heartbeat_wire"]["worst"], 90)

    def test_pair(self):
        a, b = fixture("stock"), fixture("bounded")
        with redirect_stdout(StringIO()):
            compare(a, b)
            bad = deepcopy(b)
            bad[0]["hashes"][0] = "3" * 64
            with self.assertRaises(ValueError):
                compare(a, bad)
            b[1]["marks"] = a[1]["marks"]
            with self.assertRaises(ValueError):
                compare(a, b)


if __name__ == "__main__":
    unittest.main()
