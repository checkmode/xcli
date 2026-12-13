import unittest

from check_hy2_flight_pair import match, phases, samples
from hy2_flight_pair import plan, trace
from test_hy2_fair import fixture


def run_data(start=0):
    for index, (rep, profile, bulk, variant) in enumerate(plan()):
        row = fixture(index, False)
        n = index + start
        row.update(rep=rep, profile=profile, bulk=bulk, variant=variant,
                   hashes=["0" * 64, "1" * 64], mode="both" if variant else "off",
                   bins=[[380, 100, 100, 1], [405, 100, 100, 2], [432, 100, 100, 0]],
                   flight=[[i / 100, 30000*i+n, 29000*i+n, 100, 110, 3000000, 42000000, i*10, i]
                           for i in range(501)])
        row["flight"][0][0] = -0.02
        row["marks"] = [[], []]
        row["marks"][bulk] = [j / 40 + n / 100000 for j in range(1, 193)]
        yield row


class Flight(unittest.TestCase):
    def test_connections(self):
        text = "LAB_FLIGHT 2 5000000000 6 2\nLAB_FLIGHT 3 5250000000 2000000 42"
        self.assertEqual(trace(text, 5), [[0.25, 2000000, 42]])
        with self.assertRaises(ValueError):
            trace(text + "\nLAB_FLIGHT 2 5700000000 3000000 41", 5)

    def test_phase_deltas(self):
        row = next(run_data())
        first = next(phases(row))
        self.assertEqual(first, [24.0, 23.2, 0.625, 24.0, 42, 10, 0.1, 1])
        row["flight"][400][2] = 0
        with self.assertRaises(ValueError):
            samples(row)

    def test_full_retry_and_identity(self):
        rows = list(run_data())
        self.assertEqual(match(rows, []), rows)
        rows[5]["lag99_ms"] = 5
        retry = list(run_data(12))[4:8]
        retry[2]["lag99_ms"] = 6
        valid = list(run_data(24))[4:8]
        for groups in ([], [retry[:2]], [retry], [rows[4:8], valid], [valid, retry]):
            with self.assertRaises(ValueError):
                match(rows, groups)
        self.assertEqual(match(rows, [retry, valid])[4:8], valid)
        valid[1]["hashes"][1] = "a" * 64
        with self.assertRaises(ValueError):
            match(rows, [retry, valid])


if __name__ == "__main__":
    unittest.main()
