import contextlib
import io
import unittest

from unittest.mock import Mock
from hy2_fair import read_echo, now
from check_hy2_fair import ORDER, measure, paired, comparison


def fixture(i, wait):
    a = [j / 24 + (i + int(wait) * 100) / 10000 for j in range(1, 193)]
    b = [j / 12 for j in range(1, 193)]
    return dict(
        identity={"stock": "0" * 64, "candidate": "1" * 64},
        mode=ORDER[i],
        marks=[a, b],
        probes=[[[0, 40, 16] for _ in range(40)] for _ in range(2)],
        down=[3000, 4000],
        lost=[1, 2],
        drops=[0, 3],
        lag99_ms=1,
        peak=1000,
        cpu=[1, 2, 3],
        wait=wait,
        missing=[[], []],
    )


class Check(unittest.TestCase):
    def test_share_uses_only_common_active_interval(self):
        row = fixture(0, False)
        self.assertAlmostEqual(measure(row)["share"], 2 / 3)
        self.assertAlmostEqual(measure(row)["jain"], 0.9)
        row["marks"][0] = [j / 96 for j in range(1, 193)]
        self.assertAlmostEqual(measure(row)["share"], 8 / 9)

    def test_fragment_is_not_eof(self):
        sock = Mock()
        sock.recv.side_effect = [b"a", b"bc", b"d"]
        self.assertEqual(read_echo(sock, b"abcd", now())[1], 1)
        sock.recv.side_effect = [b"a", b""]
        with self.assertRaises(EOFError):
            read_echo(sock, b"abcd", now())
        sock.recv.side_effect = [b"a", b"bce"]
        with self.assertRaises(RuntimeError):
            read_echo(sock, b"abcd", now())

    def test_failed_echo_preserved(self):
        row = fixture(0, False)
        row["probes"][0][0] = [0, "EOFError", 0]
        result = measure(row)["results"][0]
        self.assertEqual(result["errors"], {"EOFError": 1})
        self.assertEqual(len(result["ok"]), 39)

    def test_invalid_evidence(self):
        for key, value in (("lag99_ms", 6), ("cpu", [1, 2]), ("drops", [0, 4]), ("probes", [[], []])):
            row = fixture(0, False)
            row[key] = value
            with self.assertRaises(ValueError):
                measure(row)

    def test_comparison(self):
        rows = [fixture(i, bool((i + j) % 2)) for i in range(len(ORDER)) for j in (0, 1)]
        for row in rows:
            if row["wait"]:
                row["identity"]["candidate"] = "2" * 64
            row["wait"] = False
        with contextlib.redirect_stdout(io.StringIO()):
            comparison(rows)
            rows[0], rows[1] = rows[1], rows[0]
            with self.assertRaises(ValueError):
                comparison(rows)

    def test_pairing(self):
        rows = [fixture(i, bool((i + j) % 2)) for i in range(len(ORDER)) for j in (0, 1)]
        with contextlib.redirect_stdout(io.StringIO()):
            paired(rows)
            for invalid in [rows[1:], rows[::-1], rows[:1] + [rows[0]] + rows[2:]]:
                with self.assertRaises(ValueError):
                    paired(invalid)
            rows[0]["missing"][1].append(2)
            with self.assertRaises(ValueError):
                paired(rows)


if __name__ == "__main__":
    unittest.main()
