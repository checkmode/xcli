import unittest
from check_hy2_recovery_pair import check, summary, plan
from test_hy2_fair import fixture


def data():
    rows = []
    for n, (profile, bulk, variant) in enumerate(plan()):
        r = fixture(n % 12, n >= 12)
        r.update(
            profile=profile,
            bulk=bulk,
            variant=variant,
            steps=variant,
            hashes=[digit * 64 for digit in "abc"],
            wait=False,
            mode="both",
        )
        r["marks"][bulk] = r["marks"][0]
        r["marks"][1 - bulk] = []
        rows.append(r)
    return rows


class Recovery(unittest.TestCase):
    def test_series(self):
        rows = data()
        check(rows)
        for k, v in (
            ("steps", 1),
            ("mode", "off"),
            ("bulk", 1),
            ("variant", 1),
            ("profile", "late"),
            ("hashes", ["a" * 64] * 3),
        ):
            with self.assertRaises(ValueError):
                check([dict(rows[0], **{k: v}), *rows[1:]])
        with self.assertRaises(ValueError):
            check(rows[:-2])

    def test_same_clock_and_role(self):
        r = data()[0]
        r["probes"][1][0] = [0, "TimeoutError", 0]
        r["probes"][1][1] = [1, 120, 16]
        result = summary([r])
        self.assertEqual(result["mib_at_restore"], 3.75)
        self.assertEqual(result["next_250ms_mib"], 0.375)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["echoes"][0][-1], 40)
        self.assertEqual(result["echoes"][1][-1], 121)


if __name__ == "__main__":
    unittest.main()
