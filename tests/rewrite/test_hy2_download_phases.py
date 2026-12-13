import unittest

from check_hy2_download_phases import compare, progress
from test_hy2_scoped_soak import fixture


class TestDownload(unittest.TestCase):
    def test_exact_boundaries_and_buffered_reads(self):
        marks = [0.1] + [1] * 39 + [4] * 110 + [4.25] * 10 + [5] * 32
        self.assertEqual(progress(dict(marks=marks)), (40, 110, 10, 32))
        for bad in (marks[:-1], marks[::-1], marks[:160] + [4.25] * 32):
            with self.assertRaises(ValueError):
                progress(dict(marks=bad))

    def test_paired_windows_retain_errors(self):
        a, b = fixture("stock"), fixture("bounded")
        b[2]["lag99"] = 6
        b[2]["probes"][0] = [0, "TimeoutError", 0]
        result = compare(a, b)
        self.assertEqual(result["bounded"]["failures"], 1)
        self.assertEqual(result["stock_timing"]["n"], 59)
        self.assertEqual(result["bounded_timing"]["n"], 59)
        self.assertAlmostEqual(sum(result["bounded"]["mean_mib"]), 12, places=3)
        b[2]["marks"] = a[1]["marks"]
        with self.assertRaises(ValueError):
            compare(a, b)

    def test_incomplete_or_mismatched_runs(self):
        a, b = fixture("stock"), fixture("bounded")
        with self.assertRaises(ValueError):
            compare(a, b[:-1])
        b[0]["hashes"][0] = "3" * 64
        with self.assertRaises(ValueError):
            compare(a, b)


if __name__ == "__main__":
    unittest.main()
