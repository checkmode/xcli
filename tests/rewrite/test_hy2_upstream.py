from types import SimpleNamespace
import unittest
from unittest.mock import patch

from check_hy2_upstream import compare, order, verify
from hy2_scoped_soak import queue_snapshot
from test_hy2_soak_gaps import series


def fixture():
    result = []
    for i,limit in enumerate(order()):
        data = series("bounded")
        for w in data[1:3]:
            w["queues"] = [[limit,0] for _ in range(60)]
            for key in ("marks","sent","received"):
                w[key] = [v+i/1000000 for v in w[key]]
        result.append([dict(data[0],windows=2,upstream_ms=limit,rtt_ms=100,upload_offset=10),
                       *data[1:3],dict(data[-1],elapsed=60.1,replied=120)])
    return result


class Upstream(unittest.TestCase):
    def test_stream_window_isolation(self):
        from hy2_scoped_soak import set_stream_window
        params = dict(congestion="force-brutal", brutalUp="60 mbps")
        srv = dict(inbounds=[dict(streamSettings=dict(finalmask=dict(quicParams=params)))])
        set_stream_window(srv, 640)
        self.assertEqual(params, dict(congestion="force-brutal", brutalUp="60 mbps",
                                      initStreamReceiveWindow=655360, maxStreamReceiveWindow=655360))
        with self.assertRaises(ValueError):
            set_stream_window(srv, 0)

    def test_stream_matrix(self):
        from check_hy2_upstream import STREAMS
        data = fixture()
        for run, kib in zip(data,order(STREAMS)):
            run[0].update(stream_kib=kib, upstream_ms=105)
        self.assertEqual(set(verify(data,stream_rtt=100)),set(STREAMS))
        self.assertEqual(len(compare(data, stream_rtt=100)[0][640]["by_run"]),3)
        for key,value in (("rtt_ms",160),("stream_kib",640),("upstream_ms",25)):
            old = data[0][0][key]
            data[0][0][key] = value
            with self.assertRaises(ValueError):
                verify(data,stream_rtt=100)
            data[0][0][key] = old

    def test_growth(self):
        from check_hy2_upstream import GROWTH
        from hy2_scoped_soak import set_stream_window
        params = {}
        srv = dict(inbounds=[dict(streamSettings=dict(finalmask=dict(quicParams=params)))])
        set_stream_window(srv, 640, 1024)
        self.assertEqual(params, dict(initStreamReceiveWindow=655360, maxStreamReceiveWindow=1048576))
        with self.assertRaises(ValueError):
            set_stream_window(srv, 8192, 1024)
        data = fixture()
        for run, name in zip(data,order(tuple(GROWTH))):
            initial, maximum = GROWTH[name]
            run[0].update(stream_kib=initial, max_kib=maximum, upstream_ms=105)
        self.assertEqual(set(verify(data,stream_rtt=100,growth=True)),set(GROWTH))
        data[1][0]["max_kib"] = 8192
        with self.assertRaises(ValueError):
            verify(data,stream_rtt=100,growth=True)

    def test_credit_events(self):
        from check_hy2_upstream import validate_credit
        events = []
        old = 640*1024
        for i in range(1,13):
            total = i*1024*1024
            events.append([10+i/4, 100, total, old, 750000, total+750000,
                           100000000, 105000000])
            old = 750000
        w = dict(credit=events, up=3.2)
        self.assertEqual(validate_credit(w,"adaptive")["final"],750000)
        for index, value in ((0,9), (1,101), (3,640), (4,810000), (5,0), (6,99000000)):
            row = events[0].copy()
            row[index] = value
            with self.assertRaises(ValueError):
                validate_credit(dict(w,credit=[row,*events[1:]]),"adaptive")
        with self.assertRaises(ValueError):
            validate_credit(dict(w, credit=events[:-1]),"adaptive")
        with self.assertRaises(ValueError):
            validate_credit(w,"auto")

    def test_measured_credit(self):
        from check_hy2_upstream import validate_credit
        events = []
        old = 384*1024
        for i in range(1,13):
            total = i*1024*1024
            events.append([10+i/4, 100, total, old, 701234, total+701234,
                           100000000, 105000000])
            old = 701234
        w = dict(credit=events, up=3.2)
        self.assertEqual(validate_credit(w,"measured")["final"],701234)
        with self.assertRaises(ValueError):
            validate_credit(w,"same")
        events[0][3] = 640*1024
        self.assertEqual(validate_credit(w,"same")["final"],701234)
        with self.assertRaises(ValueError):
            validate_credit(w,"adaptive")
        events[0][3] = 384*1024
        events[0][2] = 12<<20
        events[0][4] = 2*384*1024
        events[0][5] = events[0][2]+events[0][4]
        edge = dict(w,credit=events[:1])
        self.assertEqual(validate_credit(edge,"measured")["final"],786432)
        events[0][4] += 1
        events[0][5] += 1
        with self.assertRaises(ValueError):
            validate_credit(edge,"measured")

    def test_upload_intervals(self):
        from check_hy2_upstream import upload_intervals
        w = dict(received=[i/64 for i in range(193)], up=3.05)
        self.assertEqual(upload_intervals(w),[250,2750,50])

    def test_rate_matrix(self):
        from check_hy2_upstream import BURST_ARMS, RATE_ARMS, SPLIT_ARMS
        for rate, split, burst in ((20,False,False),(40,False,False),(80,False,False),
                                   (40,True,False),(80,False,True)):
            arms = BURST_ARMS if burst else SPLIT_ARMS if split else RATE_ARMS
            data = fixture()
            for run, name in zip(data,order(tuple(arms))):
                initial, maximum = arms[name]
                mode = {"adaptive":"rtt","default":"trace","burst":"burst"}.get(name,"measured")
                run[0].update(stream_kib=initial, max_kib=maximum, upstream_ms=105,
                              upstream_mbps=rate, credit_mode=mode)
                for w in run[1:3]:
                    size = initial*1024
                    w["credit"] = [[10.5,100,12<<20,size,size,(12<<20)+size,
                                    100000000,105000000]]
            args = dict(stream_rtt=100,adaptive=True,rate=rate,split=split,burst=burst)
            self.assertEqual(set(verify(data,**args)),set(arms))
            with self.assertRaises(ValueError):
                verify(data,**dict(args,burst=not burst))
            for key,value in (("upstream_mbps",30),("credit_mode","rtt"),("stream_kib",384)):
                old = data[0][0][key]
                data[0][0][key] = value
                with self.assertRaises(ValueError):
                    verify(data,**args)
                data[0][0][key] = old
            with self.assertRaises(ValueError):
                verify(data,stream_rtt=100,adaptive=True)

    def test_connection_hint(self):
        from check_hy2_upstream import validate_hint
        row = [40, 28_000_000_000, 1500000, 390000, 390000]
        w = dict(index=1,link_rate=20,credit=[[10.1,40]],hints=[row])
        validate_hint(w,"hint",20)
        for key,value in (("index",0),("link_rate",80),("hints",[]),("hints",[row,row])):
            with self.assertRaises(ValueError):
                validate_hint(dict(w,**{key:value}),"hint",20)
        for index,value in ((0,44),(1,35_000_000_001),(2,300000),(4,1500000)):
            bad = row.copy()
            bad[index] = value
            with self.assertRaises(ValueError):
                validate_hint(dict(w,hints=[bad]),"hint",20)
        with self.assertRaises(ValueError):
            validate_hint(w,"burst",20)
        for args in (dict(rate=40),dict(rate=80,burst=True),dict(rate=80,split=True)):
            with self.assertRaises(ValueError):
                verify(fixture(),adaptive=True,stream_rtt=100,next_rate=20,**args)

    def test_old_stream_outcome(self):
        from hy2_idle_echo import check_echo
        result = dict(idle=40,first=100,second=110,same_peer=True,failure=None)
        check_echo(result)
        check_echo(dict(result, second=None, failure="EOFError"))
        for key,value in (("same_peer",False),("idle",39),("second",None),("failure","EOFError")):
            with self.assertRaises(ValueError):
                check_echo(dict(result,**{key:value}))

    def test_idle_expiry(self):
        from hy2_hint_idle import check_idle
        rows = [dict(idle=pause, elapsed=2, echo_ms=100, stream=4*i+4,
                     window=1500000, grant=13<<20,
                     hints=[[4*i+4, 2500000000, 1500000, 1400000, 1400000]] if i%2 else [])
                for i,pause in enumerate((0,2,40,2))]
        check_idle(rows)
        for key,value in (("idle",34),("stream",8),("hints",[[12,41000000000,1500000,1400000,1400000]])):
            with self.assertRaises(ValueError):
                check_idle([*rows[:2],dict(rows[2],**{key:value}),rows[3]])

    def test_snapshot(self):
        with patch("hy2_scoped_soak.now",return_value=7.0):
            self.assertEqual(queue_snapshot(SimpleNamespace(tails=[7.012,6.9])),[12,0])

    def test_reject_wrong_limit_or_replay(self):
        data = fixture()
        for value in (-1,106,float("nan")):
            data[0][1]["queues"][0][0] = value
            with self.assertRaises(ValueError):
                verify(data)
        data = fixture()
        data[3][1]["received"] = data[1][1]["received"]
        with self.assertRaises(ValueError):
            verify(data)
        with self.assertRaises(ValueError):
            verify(fixture()[::-1])

    def test_match_across_runs(self):
        data = fixture()
        data[0][1]["up"] = 2.51
        data[-1][1]["probes"][50][0] = 15
        data[1][2]["probes"][43] = [1,"EOFError",0]
        result = compare(data)
        for v in result[0].values():
            self.assertEqual(v["common_count"],10)
            self.assertEqual(v["early"]["latency"]["ok"],9)
        self.assertEqual(result[1][50]["early"]["failures"],1)
