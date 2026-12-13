import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from check_hy2_rebound_soak import analyze, matched, serial
from test_hy2_soak_gaps import series


def groups():
    result = []
    for i in range(4):
        pair = []
        for mode in ("stock", "bounded"):
            rows = series(mode)
            rows[0].update(rtt_ms=100, upload_offset=10)
            if i:
                rows = [dict(rows[0], windows=2), *rows[1:3],
                        dict(rows[-1], elapsed=60.2, replied=120)]
                for w in rows[1:3]:
                    for key in ("marks", "received", "sent"):
                        w[key] = [t + i/100000 for t in w[key]]
            pair.append(rows)
        result.append(pair[::-1] if i == 2 else pair)
    return result


class ReboundSoak(unittest.TestCase):
    def test_order_duration_rtt_and_duplicates(self):
        g = groups()
        result = analyze(g)
        self.assertEqual(len(result["continuous"]["timing_pass"]), 60)
        self.assertEqual(result["pairs"][1]["bounded"]["all"]["download"]["ok"], 80)
        g[0][0][1]["lag99"] = 6
        filtered = analyze(g)["continuous"]
        self.assertEqual(len(filtered["timing_pass"]), 59)
        self.assertEqual(filtered["matched_timing"]["down"][0]["ok"], 59*39)
        g[2].reverse()
        with self.assertRaises(ValueError):
            analyze(g)
        g[2].reverse()
        g[1][1][0]["rtt_ms"] = 40
        with self.assertRaises(ValueError):
            analyze(g)
        g[1][1][0]["rtt_ms"] = 100
        g[3] = g[1]
        with self.assertRaises(ValueError):
            analyze(g)

    def test_actual_dispatch_and_failed_request(self):
        a, b = [series(m)[1] for m in ("stock", "bounded")]
        a["up"] = 2.01
        b["probes"][48][0] = 15
        b["probes"][41] = [0, "TimeoutError", 0]
        x, y = matched([[a], [b]], "up")
        self.assertEqual((x["ok"], y["ok"], y["failures"]), (8, 7, 1))

    def test_serial_terminal_marker(self):
        with TemporaryDirectory() as root:
            p = Path(root)/"serial"
            p.write_text("boot\n{}\nFINISHED\n")
            self.assertEqual(serial(p), [{}])
            for text in ("{}\n", "FINISHED\n{}\n", "Traceback\nFINISHED\n",
                         "FINISHED\nFINISHED\n"):
                p.write_text(text)
                with self.assertRaises(ValueError):
                    serial(p)
