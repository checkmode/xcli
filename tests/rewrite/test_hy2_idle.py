import unittest

from check_hy2_idle import long_summary, summarize


class ServerHold(unittest.TestCase):
    def test_packet_and_exit(self):
        row = dict(arm="active",keepalive=False,same_peer=True,sha256="a",server_sha="b",
                   first=311,second=104,failure=None,idle=40,closed=.2,observe=23.3,
                   packets=[[.1,0,90],[10,1,80],[10.1,0,70],[20,1,80]],
                   after_close=[[.1,0,80]],rss=[300,400],cpu=[0,.02])
        def check(**changes):
            return summarize(dict(row,**changes),"active","a","b")
        self.assertEqual(check()["bytes"],[70,160])
        self.assertEqual(check()["closed_ms"],200)
        self.assertEqual(check(after_close=[[10,1,80]])["late"],1)
        for changes in (dict(arm="stock"),dict(keepalive=True),dict(server_sha="a"),
                        dict(packets=[[41,0,40]]),dict(packets=[[5,1,40],[4,1,70]]),
                        dict(closed=float("nan")),dict(observe=10),dict(same_peer=False)):
            with self.assertRaises(ValueError):
                check(**changes)

    def test_long_sample_bounds(self):
        row = dict(first=300,second=100,idle=180,hashes=["a","b"],
                   packets=[[29.9,1,1450],[30,0,50],[179.5,1,70]],
                   samples=[[[i,1000000],[0,2000000]] for i in range(7)])
        report = long_summary(row,"a","b")
        self.assertEqual(report["bins"][0]["large"],1)
        self.assertEqual(report["bins"][1]["bytes"],[50,0])
        self.assertEqual(report["bins"][-1]["bytes"],[0,70])
        self.assertEqual(report["cpu"],[6,0])
        for update in (dict(idle=179),dict(samples=row["samples"][::-1]),dict(hashes=["b","a"])):
            with self.assertRaises(ValueError):
                long_summary(dict(row,**update),"a","b")
