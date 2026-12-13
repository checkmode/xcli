import socket
from concurrent.futures import ThreadPoolExecutor
import unittest

from benchmark_forward import receive, verify_live
from check_wave import audit, opens, stability
from test_pacing import row


def sample(control):
    r = row(control)
    r["accepts"] = 75
    r["fresh"] = [[t, t+250_000_000] for t in range(62_500_000, 9*10**9, 125_000_000)]
    r["changes"] = [[rate, i*10**9, i*10**9+10**6] for i, rate in
                    ((2, 35), (4, 100), (6, 25), (8, 100))]
    return r


class Wave(unittest.TestCase):
    def test_delivery(self):
        from check_delivery import delivery
        r = sample("bounded")
        stats = delivery(r)
        self.assertEqual(stats["done_mib"][1], 6.25)
        self.assertEqual(stats["milestones_ms"], [2560,5120,7680,10240])
        self.assertEqual(sum(stats["per_second_mib"]), 64)
        self.assertEqual(stats["max_gap_ms"], 40)
        r["events"][0]["streams"][0][5] = 1
        with self.assertRaises(ValueError):
            delivery(r)

    def test_fixed_exit_tfo(self):
        from check_mihomo_tfo import ORDER, audit
        def counts(n, requests=0):
            return dict(TCPFastOpenCookieReqd=requests, **{"TCPFastOpen"+k:n if k in ("Active","Passive") else 0
                    for k in ("Active","Passive","ActiveFail","PassiveFail","ListenOverflow")})
        rows=[]
        for i,enabled in enumerate(ORDER):
            r=dict(sample("bounded"), core_build=True, compensation=True,
                   client="mihomo",client_sha256="b"*64,
                   tfo=dict(listener="exit",enabled=enabled,cold_ns=320000000,
                            cold=counts(0,int(enabled)),warm=counts(74 if enabled else 0),
                            stages=[[40000000,40000000]]*75))
            r["fresh"][0][1]+=i
            rows.append(r)
        def verify():
            return audit(rows,"tfo-step","a"*64,"b"*64)
        self.assertEqual(verify()["arms"]["on"]["successes"],222)
        from check_wave import standalone
        with self.assertRaisesRegex(ValueError, "Fast Open"):
            standalone(rows, "step", "a"*64, mihomo_digest="b"*64)
        for key in counts(0):
            rows[1]["tfo"]["warm"][key]+=1
            with self.assertRaises(ValueError):
                verify()
            rows[1]["tfo"]["warm"][key]-=1
        rows[1]["tfo"]["stages"].pop()
        with self.assertRaises(ValueError):
            verify()

    def test_turns(self):
        from check_turn import ORDER, audit
        rows = []
        for i,mode in enumerate(ORDER):
            r = dict(sample("bounded"),core_build=True,compensation=True,
                     client="mihomo", client_sha256="b"*64,turn=mode,
                     waits=[[1000,1,int(mode=="first")]]*72)
            r["fresh"][0][1] += i
            rows.append(r)
        def verify(data):
            return audit(data,"turn-step","a"*64,"b"*64)
        self.assertEqual(verify(rows)["arms"]["first"]["promoted"],216)
        for v in ([1000,1,1],[-1,0,0],[0,0,1]):
            with self.assertRaises(ValueError):
                verify([dict(rows[0],waits=[v]*72)]+rows[1:])
        with self.assertRaises(ValueError):
            verify(rows[::-1])

    def test_flight_caps(self):
        from check_flightcap import ORDER, audit
        rows = [dict(sample(c), core_build=True, compensation=True, client="mihomo",
                     client_sha256="b"*64) for c in ORDER]
        for i,r in enumerate(rows):
            r["fresh"][0][1] += i
            if r["control"] != "bounded":
                r["flight_cap"] = 140 if r["control"]=="lift" else 125
        def verify(data):
            return audit(data,"cap-step","a"*64,"b"*64)
        self.assertEqual(verify(rows)["arms"]["lift125"]["marked"],3)
        for bad in (None,140,True):
            with self.assertRaises(ValueError):
                verify(rows[:2]+[dict(rows[2],flight_cap=bad)]+rows[3:])
        with self.assertRaises(ValueError):
            verify(rows[::-1])
        with self.assertRaises(ValueError):
            verify(rows[0:3]*3)

    def test_lift(self):
        from check_wave import standalone
        rows = [dict(sample(c), core_build=True, compensation=True, client="mihomo",
                     client_sha256="b"*64) for c in "bounded lift lift bounded bounded lift".split()]
        for i, r in enumerate(rows):
            r["fresh"][0][1] += i
        def audit_lift():
            return standalone(rows, "lift", "a"*64, mihomo_digest="b"*64)
        self.assertEqual(audit_lift()["arms"][1]["control"], "lift")
        rows[0]["control"] = "stock"
        with self.assertRaises(ValueError):
            audit_lift()

    def test_standalone(self):
        from check_wave import standalone
        rows = [dict(sample(c), core_build=True, compensation=True)
                for c in "stock bounded bounded stock stock bounded".split()]
        for i, r in enumerate(rows):
            r["fresh"][0][1] += i
        report = standalone(rows, "step", "a"*64)
        self.assertEqual(len(report["gain_pct"]), 3)
        for key, bad in (("core_build", False), ("compensation", False), ("control", "stock"),
                         ("fresh", rows[0]["fresh"]), ("digest", "b"*64)):
            with self.assertRaises(ValueError):
                standalone([rows[0], dict(rows[1], **{key: bad})]+rows[2:], "step", "a"*64)
        with self.assertRaises(ValueError):
            standalone(rows, "weak", "a"*64)

    def test_standalone_mihomo(self):
        from check_wave import standalone
        rows = [dict(sample(c), core_build=True, compensation=True, client="mihomo",
                     client_sha256="b"*64) for c in "stock bounded bounded stock stock bounded".split()]
        for i, r in enumerate(rows):
            r["fresh"][0][1] += i
        standalone(rows, "step", "a"*64, mihomo_digest="b"*64)
        for digest in (None, "", "c"*64):
            with self.assertRaises(ValueError):
                standalone(rows, "step", "a"*64, mihomo_digest=digest)
        rows[-1]["client"] = "xray"
        with self.assertRaises(ValueError):
            standalone(rows, "step", "a"*64, mihomo_digest="b"*64)

    def test_shifted_mihomo_upload(self):
        from check_wave import standalone
        rows = [dict(sample(c), core_build=True, compensation=True, client="mihomo",
                     loss="0.25%", client_sha256="b"*64)
                for c in "stock bounded bounded stock stock bounded".split()]
        def measure(delay):
            return standalone(rows, "weak", "a"*64, mihomo_digest="b"*64, upload_shift=delay)
        for i, r in enumerate(rows):
            r["fresh"][0][1] += i
        base = measure(0)
        for r in rows:
            r["upload_shift_s"] = 7
            t = r["events"][1]["streams"][0]
            t[:] = [v+7*10**9 for v in t]
        shifted = measure(7)
        for k in ("mbps", "middle_mbps", "first_ms", "elapsed_ms", "active"):
            self.assertEqual(base["arms"][0]["u"][k], shifted["arms"][0]["u"][k])
        for delay in (0, 3):
            with self.assertRaises(ValueError):
                measure(delay)
        t[0] -= 10**9
        with self.assertRaises(ValueError):
            measure(7)

    def test_independent_opens(self):
        rows = [sample(c) for c in "stock rapid rapid stock stock rapid".split()]
        for r in rows:
            if r["control"] == "stock":
                for a in r["fresh"][-4:]:
                    a[1] += 750_000_000
        report = audit(rows, "rapid", "a"*64)
        self.assertEqual(report["arms"][0]["first_ms"], dict(p50=250, p95=1000, p99=1000))
        self.assertEqual(report["arms"][0]["above_500"], 12)
        self.assertEqual([p["p95_reduction"] for p in report["gain_pct"]], [75]*3)
        for mode in ("rapid-weak", "flight", "rapid-fixed", "rapid-steady"):
            with self.assertRaises(ValueError):
                audit(rows, mode, "a"*64)

    def test_credit_profiles_do_not_mix(self):
        rows = [sample(c) for c in "rapid credit credit rapid rapid credit".split()]
        for r in rows:
            if r["control"] == "rapid":
                for a in r["fresh"]:
                    a[1] += 250_000_000
        report = audit(rows, "credit-pair", "a"*64)
        self.assertEqual(report["arms"][0]["control"], "rapid")
        self.assertEqual([p["p95_reduction"] for p in report["gain_pct"]], [50]*3)
        with self.assertRaises(ValueError):
            audit(rows, "credit", "a"*64)
        for r in rows:
            if r["control"] == "rapid":
                r["control"] = "stock"
            for i in (1, 3):
                r["changes"][i][0] = 65
        audit(rows, "credit-narrow", "a"*64)
        for mode in ("credit", "credit-steady", "credit-pair"):
            with self.assertRaises(ValueError):
                audit(rows, mode, "a"*64)

    def test_carry_requires_matching_control(self):
        rows = [sample(c) for c in "credit carry carry credit credit carry".split()]
        report = audit(rows, "carry-direct", "a"*64)
        self.assertEqual([a["control"] for a in report["arms"]], ["credit", "carry"])
        for mode in ("carry-pair", "credit-pair", "carry"):
            with self.assertRaises(ValueError):
                audit(rows, mode, "a"*64)

    def test_missing_or_late(self):
        for key in ("fresh", "changes"):
            r = sample("rapid")
            r[key].pop()
            with self.assertRaises(ValueError):
                opens(r, False)
        r = sample("rapid")
        r["fresh"][0][0] += 50_000_000
        with self.assertRaises(ValueError):
            opens(r, False)
        r = sample("stock")
        r["changes"][2][0] = 35
        with self.assertRaises(ValueError):
            opens(r, False)

    def test_live_operation_only_once(self):
        a, b = socket.socketpair()
        def echo():
            self.assertEqual(receive(b, 1), b"e")
            for i in range(45):
                token = receive(b, 4)
                self.assertEqual(token, i.to_bytes(4, "big") if i else b"init")
                b.sendall(token)
        with a, b, ThreadPoolExecutor(1) as worker:
            a.settimeout(2)
            b.settimeout(2)
            job = worker.submit(echo)
            for i in range(45):
                verify_live(a, i)
            job.result()

    def test_cycle(self):
        from check_wave import standalone
        rows = []
        for i, delay in enumerate([0,0,3,0,7,3,3,7,7]*5):
            r = dict(sample("stock"), window=i, offset_ns=i*40*10**9, upload_shift_s=delay,
                     client="mihomo", client_sha256="b"*64, core_build=True, loss="0.25%",
                     compensation=True, accepts=74 if i else 75)
            r["fresh"][0][1] += i
            t = r["events"][1]["streams"][0]
            t[:] = [v+delay*10**9 for v in t]
            rows.append(r)
        def audit_cycle():
            return standalone(rows, "cycle-stock", "a"*64, mihomo_digest="b"*64)
        self.assertEqual(audit_cycle()["duration_s"], 1800)
        rows[2]["upload_shift_s"] = 7
        with self.assertRaises(ValueError):
            audit_cycle()
        rows[2]["upload_shift_s"] = 3
        rows[17]["loss"] = "0%"
        with self.assertRaises(ValueError):
            audit_cycle()

    def test_continuity(self):
        rows = [dict(sample("rapid"), window=i, offset_ns=i*40*10**9,
                     compensation=False, accepts=74 if i else 75) for i in range(45)]
        result = stability(rows, "soak-rapid", "a"*64)
        self.assertEqual(result["duration_s"], 1800)
        for invalid in (rows[1:], rows[:-1], rows[::-1]):
            with self.assertRaises(ValueError):
                stability(invalid, "soak-rapid", "a"*64)
        for key, value in (("offset_ns", 0), ("window", 8), ("control", "stock"),
                           ("accepts", 75), ("compensation", True)):
            with self.assertRaises(ValueError):
                stability([rows[0], dict(rows[1], **{key: value})]+rows[2:], "soak-rapid", "a"*64)


class Pulse(unittest.TestCase):
    def test_recovery_excludes_boundaries_and_keeps_misses(self):
        from check_wave import SECOND, recovery
        stream = [0, 1, 4*SECOND, 4*SECOND+1, 4*SECOND+2, 6*SECOND, 9*SECOND, 10*SECOND]
        schedule = [(35, 0, 1), (100, 4*SECOND, 4*SECOND+1),
                    (25, 6*SECOND, 6*SECOND+1), (100, 8*SECOND, 8*SECOND+1)]
        windows = recovery([stream]*2, schedule)
        self.assertEqual(windows[0], dict(half_second=2, one_second=2, chunks32_ms=None))
        self.assertEqual(windows[1], dict(half_second=0, one_second=2, chunks32_ms=None))

    def test_pulse_is_matched_with_rapid(self):
        rows = [sample(c) for c in "rapid pulse pulse rapid rapid pulse".split()]
        x = audit(rows, "pulse", "a"*64)
        self.assertEqual(x["results"][0]["recovery"][0],
                         dict(half_second=12, one_second=25, chunks32_ms=1279))
        for profile in ("rapid", "pulse-narrow", "pulse-weak", "pulse-steady"):
            with self.assertRaises(ValueError):
                audit(rows, profile, "a"*64)
        for r in rows:
            r["changes"] = []
        self.assertEqual(audit(rows, "pulse-steady", "a"*64)["results"][0]["recovery"], [])


class Ceiling(unittest.TestCase):
    def test_compare(self):
        from check_ceiling import audit, fastest
        self.assertEqual(fastest(list(range(0, 3300000000, 100000000))), 20.972)
        rows = [dict(sample(c), core_build=True, compensation=True)
                for c in "bounded ceiling ceiling bounded bounded ceiling".split()]
        for i, r in enumerate(rows):
            r["fresh"][0][1] += i
        report = audit(rows, "step", "a"*64)
        self.assertEqual(len(report["gain_pct"]), 3)
        for key, bad in (("control","stock"), ("fresh",rows[0]["fresh"]), ("window",0),
                         ("core_build",False), ("compensation",False), ("digest","b"*64)):
            with self.assertRaises(ValueError):
                audit([rows[0],dict(rows[1],**{key:bad})]+rows[2:], "step", "a"*64)


class Grid(unittest.TestCase):
    def test_balanced_modes(self):
        from check_grid import ORDER, MODES, RATE, audit
        blocks = [ORDER[i:i+4] for i in range(0,16,4)]
        for b in [*blocks, *zip(*blocks)]:
            self.assertEqual(set(b), set(MODES))
        self.assertEqual(len({pair for b in blocks for pair in zip(b,b[1:])}),12)
        rows = [dict(sample(c), core_build=True, compensation=True,
                     meter=[[RATE//10, RATE]]*100+[[0,0]]*50) for c in ORDER]
        for i, r in enumerate(rows):
            r["fresh"][0][1] += i
        report = audit(rows, "step", "a"*64)
        self.assertEqual(report["arms"]["grid01"]["sender"]["peak_1s"],62.9146)
        self.assertEqual(len(report["pairs"]),4)
        for key, bad in (("control","grid10"), ("fresh",rows[1]["fresh"]), ("window",0),
                         ("core_build",False), ("compensation",False), ("digest","b"*64)):
            with self.assertRaises(ValueError):
                audit([dict(rows[0],**{key:bad})]+rows[1:], "step", "a"*64)

    def test_sender_bins(self):
        from check_grid import RATE, sender
        samples = [[RATE//10,RATE]]*150
        samples[5:15] = [[RATE//8,RATE*5//4]]*10
        data = sender(samples,False)
        self.assertEqual(data["excess_bytes"], RATE//4)
        self.assertEqual(data["peak_1s"], 78.6432)
        self.assertEqual(data["boost_bins"],10)
        with self.assertRaises(ValueError):
            sender(samples,True)
        for bad in (samples[1:], [[750000,7500000]]*150, [[0,0]]*150,
                    [[1,RATE]]*150, [[-1,RATE]]*150):
            with self.assertRaises(ValueError):
                sender(bad,False)


class RecoveryDecisions(unittest.TestCase):
    def test_replay(self):
        from check_feedback import replay, RATE, MS, MODES
        from benchmark_forward import RECOVERY_MODES
        self.assertEqual(RECOVERY_MODES, MODES)
        for mode in MODES:
            minimum = RATE*55//100
            probe = minimum+minimum//16
            after = probe+((RATE-probe)//2 if mode!="fbbase" else probe//4)
            decisions = [[400*MS,40*MS,10*MS,3000000,RATE,minimum,3000000,0],
                         [480*MS,40*MS,0,minimum,minimum,probe,3000000,0],
                         [560*MS,40*MS,0,probe,probe,after,3000000,int(mode!="fbbase")]]
            decisions += [[(640+i*80)*MS,40*MS,5*MS,after,after,after,3000000,0]
                          for i in range(100)]
            self.assertEqual(len(replay(decisions,mode)["jumps"]),int(mode!="fbbase"))
            for column in (4,5,6,7):
                bad = [p[:] for p in decisions]
                bad[2][column] += 1
                with self.assertRaises(ValueError):
                    replay(bad,mode)
            if mode=="fback":
                decisions[2][3] = probe*94//100
                with self.assertRaises(ValueError):
                    replay(decisions,mode)


class PulseReplay(unittest.TestCase):
    def test_probe(self):
        from check_rttprobe import replay, RATE, MS, MODES
        from benchmark_forward import PROBE_MODES
        self.assertEqual(MODES,PROBE_MODES)
        a = RATE*55//100
        b = a+a//16
        extra = 409600
        c = b+(RATE-b)//2
        points = [[400*MS,40*MS,10*MS,3000000,RATE,a,0,0,0,0,0,0,0],
                  [480*MS,40*MS,0,a,a,b,extra,0,0,0,0,0,0],
                  [560*MS,40*MS,0,b*105//100,b,c,0,40*MS,extra,200000,41*MS,80*MS,1]]
        points.extend([i*80*MS,40*MS,5*MS,c,c,c,0,0,0,0,0,0,0] for i in range(8,110))
        boundary = [v[:] for v in points]
        boundary[2][3] = b*101//100
        self.assertTrue(replay(boundary,"rttloose",[])[0]["accepted"])
        with self.assertRaises(ValueError):
            replay(boundary,"rttprobe",[])
        p, = replay(points,"rttprobe",[])
        self.assertEqual(p["budget"],16384)
        self.assertEqual(p["stop_ms"],41)
        q, = replay(points,"rttprobe",[[35,100*MS,101*MS],[100,500*MS,501*MS]])
        self.assertTrue(q["crossing"])
        self.assertFalse(q["during"] or q["after"])
        q, = replay(points,"rttprobe",[[35,100*MS,101*MS],[100,600*MS,601*MS]])
        self.assertTrue(q["during"])
        self.assertFalse(q["crossing"])
        for column,value in ((2,4*MS),(3,b),(7,0),(8,extra+1),(9,0),(10,38*MS),(11,40*MS),(12,0)):
            bad = [v[:] for v in points]
            bad[2][column] = value
            with self.assertRaises(ValueError):
                replay(bad,"rttprobe",[])
        with self.assertRaises(ValueError):
            replay(points,"rttbase",[])


class RestoreShift(unittest.TestCase):
    def test_shift(self):
        from check_threshold import SHIFTS, MODES, ORDER
        from benchmark_forward import DECISION_MODES
        self.assertTrue(set(MODES)<=set(DECISION_MODES))
        for i in range(3):
            self.assertEqual(set(ORDER[i::3]),set(MODES))
        for delta in set(SHIFTS.values()):
            row = sample("rttloose")
            for event in row["changes"][1::2]:
                event[1] += delta*10**6
                event[2] += delta*10**6
            phases = opens(row,False,restore_ms=delta)["windows"]
            self.assertEqual(len(phases["drop2"]["first"]),16+delta//125)
            self.assertEqual(len(phases["restore2"]["first"]),8-delta//125)
            with self.assertRaises(ValueError):
                opens(row,False,restore_ms=250 if delta!=250 else -250)


class Timeline(unittest.TestCase):
    def test_causal_marks(self):
        from check_timeline import align, sustained, MS, RATE, STAGES
        ts = [(100+i*9)*MS for i in range(1024)]
        stages = {key:[t+i*MS for t in ts] for i,key in enumerate(STAGES)}
        stages["source"] = stages["source"][3::4]
        stream = [0,1]+[t+5*MS for t in ts[3::4]]+[11*10**9]
        row = dict(stages=stages,events=[dict(streams=[stream])],
                   changes=[[35,0,1],[100,3999*MS,4000*MS]],
                   decisions=[[4200*MS,0,0,0,0,RATE]])
        report = align(row)
        self.assertEqual(report["delays"]["gap"]["p95"],1)
        self.assertEqual(report["restores"][0]["nominal"],200)
        self.assertIsNone(sustained(ts,4000*MS))
        self.assertEqual(sustained([t*8*MS for t in range(25)],0),192)
        for key in STAGES:
            with self.assertRaises(ValueError):
                align(dict(row,stages={**stages,key:stages[key][:-1]}))
        stages["arrived"][3] = stages["ready"][3]+1
        with self.assertRaises(ValueError):
            align(row)


class RetryAttribution(unittest.TestCase):
    def test_exact_range(self):
        from check_retransmit import join, MIB, MS
        start,end=MIB+100,MIB+1500
        loss=[1,start,end,42*MS,MS,0]
        retry=[2,start,end,43*MS,0,0]
        gap=[3,start,end,23*MS,0,0]
        fill=[4,start,end,64*MS,0,0]
        stages=dict(arrived=[MS]*16+[34*MS],ready=[MS]*16+[64*MS+100])
        events=dict(server=[loss,retry],client=[gap,fill])
        result=join(events,stages)
        self.assertEqual((result["slow"],result["linked"]),(1,1))
        self.assertEqual(result["matches"][0]["retry"],43*MS)
        for client in ([gap], [gap,fill,fill], [[3,start,end+1,23*MS,0,0],fill]):
            self.assertFalse(join(dict(events,client=client),stages)["matches"])
        for bad in ([retry,loss], [[1,start,end,42*MS,43*MS,0]], [gap]):
            with self.assertRaises(ValueError):
                join(dict(events,server=bad),stages)

    def test_merged_hole_split_retry(self):
        from check_retransmit import join, MIB, MS
        def rec(k,a,b,t,prior=0):
            return [k,MIB+a,MIB+b,t*MS,prior*MS,0]
        stages = dict(arrived=[],ready=[])
        events=dict(server=[rec(1,0,100,42,1),rec(1,100,200,43,2),
                            rec(2,0,100,44),rec(2,100,150,45),rec(2,150,200,46)],
                    client=[rec(3,0,200,24),rec(4,0,100,65),rec(4,150,200,66),rec(4,100,150,67)])
        r, = join(events,stages)["matches"]
        self.assertEqual((r["frames"],r["fragments"],r["retry"],r["fill"]),(2,3,45*MS,67*MS))
        for side in events:
            self.assertFalse(join({**events,side:events[side][:-1]},stages)["matches"])
