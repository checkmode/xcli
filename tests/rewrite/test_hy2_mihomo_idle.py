from copy import deepcopy
import unittest

from check_hy2_mihomo_idle import check, summarize, MIHOMO


class MihomoHold(unittest.TestCase):
    def setUp(self):
        self.hashes=dict(stock="a",candidate="b")
        phase=dict(bulk=[[.001,6],[.002,7]],probes=[[[2,150,16] for _ in range(32)] for _ in range(2)],
                   heart=[[100,101] for _ in range(10)])
        self.row=dict(mode="weak",arm="bbr",seed=1,cold=[300,320],
                      version="Mihomo Meta v1.19.33 linux arm64 fixture",hashes=["a",MIHOMO],
                      cpu=[1,2,3],rss=[100,200,300],sender="bbr",phases=[phase,deepcopy(phase)],
                      lag99=.8,drops=[0,4],injected=[5,6],replies=128)

    def test_integrity(self):
        check(self.row,"weak","bbr",1,self.hashes)
        for changes in (dict(seed=0),dict(hashes=["b",MIHOMO]),dict(sender="reno"),
                        dict(injected=[0,0]),dict(replies=127),dict(lag99=float("nan"))):
            with self.assertRaises(ValueError):
                check(dict(self.row,**changes),"weak","bbr",1,self.hashes)
        self.row["phases"][0]["probes"][1].pop()
        with self.assertRaises(ValueError):
            check(self.row,"weak","bbr",1,self.hashes)

    def test_failures_and_overlaps(self):
        rows=[deepcopy(self.row) for _ in range(3)]
        rows[1]["phases"][0]["probes"][1][2]=[3,"EOFError",0]
        result=summarize(rows,"weak")
        self.assertEqual(result["down"]["errors"],1)
        self.assertEqual(result["up"]["errors"],0)
        self.assertEqual(result["down"]["ttfb"],[152]*3)
        self.assertAlmostEqual(result["down"]["overlap"],6.001-3.877)
        self.assertAlmostEqual(result["down"]["effective"],28.753,places=2)

    def test_idle(self):
        row=dict(self.row,mode="idle",idle=45,echo=[103,"EOFError"],packets=[[10,1,70]])
        check(row,"idle","bbr",1,self.hashes)
        self.assertEqual(summarize([row],"idle")["bytes"],[[0,70]])
        with self.assertRaises(ValueError):
            check(dict(row,echo=[100]),"idle","bbr",1,self.hashes)
