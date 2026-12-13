import random
import unittest

from check_hy2_threeway import matched, validate
from hy2_threeway import ARMS, GATE, LIMITED, PROFILES, RAMP, order
from test_hy2_fair import fixture


def sample(arms=ARMS):
    rows = []
    for rep in range(3):
        for p, (rtt, restore, loss) in PROFILES.items():
            for arm in order(rep, p, arms):
                row = fixture(0, False)
                row["marks"][0][0] += len(rows) / 10000
                row.update(rep=rep, profile=p, arm=arm, rtt=rtt, restore=restore, loss=loss,
                           seed=20261214 + rep, mode="off" if arm == "stock" else "both",
                           hashes={a: str(i) * 64 for i, a in enumerate(arms)})
                if loss:
                    row.update(admitted=[1000, 2000], injected=[])
                    for d, n in enumerate(row["admitted"]):
                        rng = random.Random(row["seed"] * 2 + d)
                        row["injected"].append(sum(rng.random() < loss for _ in range(n)))
                if arms in (RAMP, LIMITED):
                    row["sustained_steps"] = int(arm == "sustained")
                if arms == GATE:
                    row["gate_steps"] = row["refused"] = int(arm == "gate")
                if arms in (LIMITED, GATE):
                    row["hashes"]["stock"] = "3" * 64
                    row["limited_steps"] = int(arm == "limited")
                rows.append(row)
    return rows


class Check(unittest.TestCase):
    def test_gate_counters(self):
        rows = sample(GATE)
        result = validate(rows, GATE)
        self.assertEqual(result["far", "gate"][0]["refused"], 1)
        for field, value in (("refused", 1), ("gate_steps", 1), ("refused", False)):
            with self.assertRaises(ValueError):
                validate([dict(rows[0], **{field: value}), *rows[1:]], GATE)

    def test_limited(self):
        rows = sample(LIMITED)
        self.assertEqual(validate(rows, LIMITED)["step", "limited"][0]["steps"], 1)
        for key, value in (("limited_steps", 1), ("sustained_steps", 1), ("mode", "off")):
            with self.assertRaises(ValueError):
                validate([dict(rows[0], **{key: value}), *rows[1:]], LIMITED)
        for r in rows:
            del r["hashes"]["stock"]
        with self.assertRaises(ValueError):
            validate(rows, LIMITED)

    def test_ramp(self):
        rows = sample(RAMP)
        self.assertEqual(validate(rows, RAMP)["step", "sustained"][0]["steps"], 1)
        rows[0]["sustained_steps"] = 1
        with self.assertRaises(ValueError):
            validate(rows, RAMP)

    def test_timing_replacement_needs_whole_triplet(self):
        rows = sample(RAMP)
        rows[1]["lag99_ms"] = 5.1
        retry = sample(RAMP)[:3]
        for r in retry:
            r["marks"][0][0] += 0.01
        for groups in ([], [retry[1:]], [rows[:3]], [retry, retry]):
            with self.assertRaises(ValueError):
                matched(rows, groups, RAMP)
        self.assertEqual(len(matched(rows, [retry], RAMP)), 12)
        retry[0]["hashes"]["stock"] = "4" * 64
        with self.assertRaises(ValueError):
            matched(rows, [retry], RAMP)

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
