import unittest
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy

from check_hy2_cycles import BLOCKS, SCHEDULES, blocks, matched, summarize, main
from hy2_cycles import capacity
from test_hy2_fair import fixture


def series():
    rows = []
    for rep in range(3):
        for profile in SCHEDULES:
            bulk = (rep + int(profile == "hold")) % 2
            for variant in (bulk, 1 - bulk):
                r = fixture(0, False)
                r.update(rep=rep, profile=profile, variant=variant, hashes=[h * 64 for h in "abc"],
                         mode="both", bulk=bulk, relief=[], marks=[[], []])
                r["marks"][bulk] = [i / 48 + len(rows) / 10000 for i in range(1, BLOCKS + 1)]
                r["probes"] = [ps * 4 for ps in r["probes"]]
                rows.append(r)
    return rows


class Cycles(unittest.TestCase):
    def test_link_and_payload(self):
        rate = capacity(SCHEDULES["cycles"])
        for t, u in SCHEDULES["cycles"]:
            self.assertEqual((rate(t-0.001), rate(t), rate(u-0.001), rate(u)), (40, 16, 16, 40))
        rows = matched(series(), [])
        self.assertEqual(blocks(rows[0], 1, 3), 96)
        self.assertEqual(summarize(rows)["errors"], 0)
        rows[0]["marks"][0].pop()
        with self.assertRaises(ValueError):
            matched(rows, [])

    def test_replacement_requires_fresh_matched_pair(self):
        rows = series()
        rows[0]["lag99_ms"] = 5
        retry = deepcopy(rows[:2])
        retry[0]["lag99_ms"] = 1
        for bad in ([], [retry], [rows[2:4]]):
            with self.assertRaises(ValueError):
                matched(rows, bad)
        for r in retry:
            r["marks"][0][-1] += 0.01
        self.assertEqual(matched(rows, [retry])[0]["lag99_ms"], 1)

    def test_command(self):
        rows = series()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "rows.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            with redirect_stdout(StringIO()) as out:
                main([path])
            self.assertIn("accepted", out.getvalue())
            self.assertEqual(summarize(rows[:1])["recovery_blocks"], 192)
            self.assertEqual(summarize(rows[:1])["low_blocks"], 480)

    def test_late_token(self):
        rows = series()
        rows[1]["missing"][0] = [156]
        with self.assertRaises(ValueError):
            matched(rows, [])
        rows[1]["probes"][0][156] = [0, "TimeoutError", 0]
        self.assertEqual(summarize(matched(rows, []))["errors"], 1)


if __name__ == "__main__":
    unittest.main()
