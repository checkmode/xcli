import unittest

from check_hy2_upload_tail import collect, delta, describe, progress, replicate, resample
from test_hy2_rebound_soak import groups


class UploadTail(unittest.TestCase):
    def test_pairing_and_block_bins(self):
        a,b = groups()[0]
        b[1]["probes"][40] = [0, 180, 16]
        a[1]["probes"][51][0] = 260
        rows = collect(a,b)
        self.assertEqual(len(rows[0]["probes"]),11)
        self.assertEqual(describe(rows)[1]["above150"],1)
        self.assertEqual(progress(rows)[0][1]["above150"],1)
        self.assertEqual(sum(x[0]["ok"] for x in progress(rows).values()),719)
        self.assertEqual(delta(rows),0)
        self.assertEqual(resample(rows,5,10),[0,0,0])

    def test_invalid_sample_or_offset(self):
        a,b = groups()[0]
        b[0]["upload_offset"] = 8
        with self.assertRaises(ValueError):
            collect(a,b)
        b[0]["upload_offset"] = 10
        b[1]["probes"][41] = [0,"EOFError",0]
        with self.assertRaises(ValueError):
            collect(a,b)

    def test_repeat_offset_and_replay(self):
        runs = []
        for offset in (8,10,12):
            for data in groups()[0]:
                for row in data[1:5]:
                    for key in ("marks","sent","received"):
                        row[key] = [x+offset/1000000 for x in row[key]]
                runs.append([dict(data[0],upload_offset=offset,windows=4), *data[1:5],
                             dict(data[-1],elapsed=120.3,replied=240)])
        h = runs[0][0]["hashes"]
        result = replicate(h,runs)["combined"]
        self.assertEqual(result["all"][0]["ok"],144)
        self.assertEqual(result["first"][1]["ok"],36)
        self.assertEqual(result["later"][0]["ok"],108)
        with self.assertRaises(ValueError):
            replicate(h,runs[:4]+runs[:2])
        runs[4][0]["upload_offset"] = 10
        with self.assertRaises(ValueError):
            replicate(h,runs)
