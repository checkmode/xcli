import random
import unittest

from check_hy2_threeway import validate
from hy2_threeway import ARMS, PROFILES, order
from test_hy2_fair import fixture


def sample():
    rows = []
    for rep in range(3):
        for p, (rtt, restore, loss) in PROFILES.items():
            for arm in order(rep, p):
                row = fixture(0, False)
                row["marks"][0][0] += len(rows) / 10000
                row.update(rep=rep, profile=p, arm=arm, rtt=rtt, restore=restore, loss=loss,
                           seed=20261214 + rep, mode="off" if arm == "stock" else "both",
                           hashes={a: str(i) * 64 for i, a in enumerate(ARMS)})
                if loss:
                    row.update(admitted=[1000, 2000], injected=[])
                    for d, n in enumerate(row["admitted"]):
                        rng = random.Random(row["seed"] * 2 + d)
                        row["injected"].append(sum(rng.random() < loss for _ in range(n)))
                rows.append(row)
    return rows


class Check(unittest.TestCase):
    def test_matrix(self):
        rows = sample()
        self.assertEqual(len(validate(rows)), 12)
        for data in (rows[:-1], rows[::-1], rows[:1] + rows[:-1]):
            with self.assertRaises(ValueError):
                validate(data)

    def test_timing_identity_and_loss(self):
        for change in (dict(seed=1), dict(mode="off"), dict(lag99_ms=5),
                       dict(injected=[0, 0]), dict(hashes={}), dict(rtt=40)):
            rows = sample()
            rows[6].update(change)
            with self.assertRaises(ValueError):
                validate(rows)

    def test_replay_and_failure(self):
        rows = sample()
        rows[0]["probes"][0][0] = [1, "EOFError", 0]
        self.assertEqual(len(validate(rows)["step", "stock"][0]["results"][0]["ok"]), 39)
        rows[1]["marks"] = rows[0]["marks"][::-1]
        with self.assertRaises(ValueError):
            validate(rows)


if __name__ == "__main__":
    unittest.main()
