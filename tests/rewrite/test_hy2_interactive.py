import unittest
from copy import deepcopy

from check_hy2_interactive import check, stats, retry
from hy2_interactive import FairQueue, plan
from test_hy2_fair import fixture


class Interactive(unittest.TestCase):
    def test_single_sender_preserves_budget_and_service_time(self):
        link, wire = FairQueue(), []
        for n in range(10):
            self.assertEqual(link.offer(1.0, 0, 0.01, (n,), wire), [])
        self.assertEqual(link.offer(1.0, 0, 0.01, (10,), wire), [0])
        link.advance(2.0, wire)
        self.assertEqual([seq for _, seq in wire], list(range(10)))
        self.assertAlmostEqual(wire[-1][0], 1.12)
        link.offer(3.0, 0, 0.01, (11,), wire)
        self.assertAlmostEqual(wire[-1][0], 3.03)

    def test_late_small_request_gets_next_slot_not_active_packet(self):
        for bulk in (0, 1):
            link, wire = FairQueue(), []
            for n in range(10):
                link.offer(1.0, bulk, 0.01, (n,), wire)
            self.assertEqual(link.offer(1.001, 1 - bulk, 0.007, (11,), wire), [bulk])
            link.advance(2.0, wire)
            self.assertEqual([n for _, n in wire], [0, 11, *range(1, 9)])
            self.assertAlmostEqual(wire[1][0], 1.037)
            self.assertAlmostEqual(wire[-1][0], 1.117)

    def test_unequal_packet_sizes_and_in_order_delivery(self):
        link, wire = FairQueue(), []
        for n in range(5):
            link.offer(1.0, 0, 0.010, (0, n), wire)
            link.offer(1.0, 1, 0.005, (1, n), wire)
        link.advance(2.0, wire)
        self.assertEqual([i for _, i, n in wire[:3]], [0, 1, 0])
        for i in (0, 1):
            self.assertEqual([n for _, j, n in wire if j == i], list(range(5)))
        self.assertAlmostEqual(wire[-1][0], 1.095)

    def test_evidence_rejects_wrong_role_or_missing_work(self):
        rows = []
        for i, (role, bulk, mode, fair) in enumerate(plan()):
            row = fixture(i % 12, i >= 12)
            row.update(wait=False, role=role, bulk=bulk, mode=mode, fair=fair)
            row["marks"][bulk] = row["marks"][0]
            row["marks"][1 - bulk] = []
            rows.append(row)
        check(rows)
        stale = deepcopy(rows)
        stale[2]["lag99_ms"] = 5
        for prev in stale[2:4]:
            prev["marks"][prev["bulk"]][0] /= 2
        self.assertEqual(retry(stale, rows[2:4]), rows)
        another = deepcopy(stale[2:4])
        for row in another:
            row["marks"][row["bulk"]][0] /= 2
        self.assertEqual(retry(stale, another, rows[2:4]), rows)
        with self.assertRaises(ValueError):
            retry(stale, rows[2:4], another)
        for wrong in (rows[:2], rows[2:3], stale[2:4]):
            with self.assertRaises(ValueError):
                retry(stale, wrong)
        with self.assertRaises(ValueError):
            retry(rows, rows[2:4])
        rows[0]["probes"][1][32] = [0, 5000, 16]
        self.assertEqual(stats(rows[:1])["interactive"]["slow"], 0)
        rows[0]["probes"][1][0] = [0, "TimeoutError", 0]
        self.assertEqual(stats(rows[:1])["interactive"]["failed"], 1)
        for key, value in (("mode", "both"), ("marks", [[], []]), ("fair", True)):
            with self.assertRaises(ValueError):
                check([dict(rows[0], **{key: value}), *rows[1:]])


if __name__ == "__main__":
    unittest.main()
