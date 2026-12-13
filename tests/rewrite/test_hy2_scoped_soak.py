from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest

from check_hy2_upload_phases import summarize
from check_hy2_scoped_soak import check, compare, stats, timing_ok, upload_phases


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
    def test_link_settings(self):
        from check_hy2_scoped_soak import check_pair
        a = fixture("stock")[0]
        check_pair(a, dict(a, upstream_mbps=40))
        for key, value in (("upstream_mbps", 20), ("upstream_ms", 50),
                           ("stream_kib", 384), ("credit_mode", "measured")):
            with self.assertRaises(ValueError):
                check_pair(a, dict(a, **{key:value}))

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

    def test_upload_marks(self):
        w = fixture("stock")[1]
        w.update(sent=[j / 100 for j in range(194)],
                 received=[j / 100 + (0.25 if j >= 51 else 0.02) for j in range(193)],
                 bbr=[[0.49, "PROBE_RTT"], [0.74, "PROBE_BW"]])
        result = upload_phases(w)
        self.assertEqual(result["gap_block"], 51)
        self.assertEqual(result["ms"][-1], 240)
        self.assertEqual(result["ms"][7], 830)
        for bad in (dict(sent=[]), dict(received=w["received"][:-1]),
                    dict(up=2), dict(sent=w["sent"][::-1]), dict(bbr=[[1, "invalid"]]),
                    dict(bbr=[[2, "STARTUP"], [1, "DRAIN"]])):
            with self.assertRaises(ValueError):
                upload_phases(dict(w, **bad))

    def test_short_trace_not_soak(self):
        rows = fixture("bounded")
        rows = [dict(rows[0], windows=1), rows[1], dict(rows[-1], elapsed=30.1, replied=60)]
        self.assertEqual(len(check(rows, "bounded", 1)), 1)
        with self.assertRaises(ValueError):
            check(rows, "bounded")

    def test_alternation_and_overlap(self):
        groups = [[], []]
        for i in range(6):
            mode = ("stock", "bounded", "bounded", "stock")[i % 4]
            rows = fixture(mode)
            rows[1].update(sent=[j / 100 for j in range(194)],
                           received=[j / 100 + i / 1000 + (0.25 if j >= 51 else 0.02)
                                     for j in range(193)],
                           bbr=[[0.49, "PROBE_RTT"], [0.74, "PROBE_BW"]])
            groups[i % 2].extend([dict(rows[0], windows=1), rows[1],
                                  dict(rows[-1], elapsed=30.1, replied=60)])
        result = summarize(*groups, "stock", 10)
        self.assertEqual(result[0]["observed_overlap_ms"], 220)
        for first, offset in (("bounded", 10), ("stock", 9)):
            with self.assertRaises(ValueError):
                summarize(*groups, first, offset)
        groups[1][1]["received"] = groups[0][1]["received"]
        with self.assertRaises(ValueError):
            summarize(*groups, "stock", 10)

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
