import json
from pathlib import Path
import tempfile
import unittest

import check_hy2_mihomo_soak as soak
import check_hy2_mihomo_fast as fast


def header(arm):
    return dict(hashes=[soak.STOCK,soak.MIHOMO],version="Mihomo Meta v1.19.33 linux arm64 test",
                mode="weak",arm=arm,sender="bbr" if arm=="bbr" else "force-brutal",cold=[310,320])


def sample(arm):
    rows=[dict(header(arm),count=60,period=30,offset=13,seed=73)]
    for i in range(60):
        phases=[dict(bulk=[[.001,5],[.001,6]],probes=[[[1,150,16] for _ in range(32)] for _ in range(2)])
                for _ in range(2)]
        rows.append(dict(index=i,elapsed=30*i+29.65,phases=phases,replied=128*(i+1),lag99=1,
                         heart=[[[1,110+i+(arm=="bbr")*.1] for _ in range(60)] for _ in range(2)],
                         peak=[100]*3,rss=[90]*3,cpu=[.1]*3,drops=[0,0],losses=[2,3]))
    return rows+[dict(final=[112,119],elapsed=1800.25,replied=7680)]


def quick(arm,seed):
    data=[dict(header(arm),seed=seed,blocks=1024,down=200,up=40)]
    for count in (1,2):
        data.append(dict(count=count,lag99=1,end=8,heart=[[100,100]]*16,drops=[0,2],
            losses=[1,60],cpu=[.1]*3,peak=[100]*3,replies=60*count,
            probes=[[[1,145,16] for _ in range(30)] for _ in range(2)],
            bulk=[dict(delay=.001,marks=[j*.1 for j in range(1,65)]) for _ in range(count)]))
    return data+[dict(final=[110,109],replied=120)]


def save(path,items):
    path.write_text("boot\n"+"".join(json.dumps(item)+"\n" for item in items)+"FINISHED\n")


class Evidence(unittest.TestCase):
    def test_pair_and_late(self):
        a,b=sample("stock"),sample("bbr")
        a[1]["lag99"]=6
        b[2]["phases"][0]["probes"][1][0]=[1,"EOFError",0]
        a[2]["phases"][0]["bulk"][0]=[.001,3]
        r=soak.compare(a,b)
        self.assertEqual(r["bbr"]["all"]["down"]["samples"],60*64-16-1)
        self.assertEqual(r["stock"]["all"]["down"]["samples"],60*64-16)
        self.assertEqual(r["bbr"]["sensitivity"]["windows"],59)
        self.assertEqual(r["bbr"]["all"]["down"]["matched_errors"],1)
        self.assertEqual(r["stock"]["all"]["up"]["active"],[151]*3)

    def test_invalid_soak(self):
        for index,key,bad in [(0,"seed",1),(0,"sender","bbr"),(1,"index",4),(2,"heart",[]),
                              (3,"replied",0),(-1,"elapsed",1799),(-1,"final",[0,1])]:
            data=sample("stock")
            data[index][key]=bad
            with self.subTest(key=key),self.assertRaises(ValueError):
                soak.validate(data,"stock")
        p=sample("stock")[1]["phases"][0]
        p["probes"][0][0]=[1,"unknown",0]
        with self.assertRaises(ValueError):
            soak.check_phase(p)

    def test_fast_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for seed in range(3):
                for arm in ("stock","bbr"):
                    path=root/f"mhfastr{seed}x{arm}.log"
                    rows=quick(arm,seed)
                    save(path,rows)
            result=fast.compare(root)
            self.assertEqual(len(result),6)
            self.assertEqual(result[1]["stock"]["mbps"],round(2*fast.BITS/6.401,3))
            self.assertEqual(result[0]["bbr"]["prefix"],30)
            rows[1]["bulk"][0]["marks"][1]=0
            save(path,rows)
            with self.assertRaises(ValueError):
                fast.compare(root)
            path.write_text("Traceback\nFINISHED\n")
            with self.assertRaises(ValueError):
                soak.read(path)

    def test_siblings_require_two_active_queues(self):
        import check_hy2_mihomo_mixed as mixed
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"sample.log"
            items=[dict(header("bbr"),seed=2,order=["reality","wss"],warm=[[0,150,16]]*2)]
            for i in range(4):
                items.append(dict(index=i,lag99=.4,probes=[[[1,149,16]]*40]*2,bulk=[[.001,5]]*2,
                                  heart=[[100,100]]*8,cpu=[1]*5,peak=[100]*5,replied=82+80*i))
            items.append(dict(final=[110,120],replied=322))
            save(path,items)
            log=path.read_text()
            queues="".join(f"qdisc netem {n}: delay 20ms\n Sent 123456 bytes 900 pkt (dropped 0, overlimits 0)\n"
                           for n in (20,30))
            path.write_text(queues+log)
            rows=mixed.check(path,"bbr",2)
            self.assertEqual(mixed.summary(rows,[40]*4)["reality"]["active"],[150]*3)
            path.write_text(queues.replace("30:","20:")+log)
            with self.assertRaises(ValueError):
                mixed.check(path,"bbr",2)

    def test_profile_arms_must_be_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for seed in range(3):
                for profile in ("standard","conservative"):
                    path=root/f"mhprofiler{seed}x{profile}.log"
                    rows=quick("bbr",seed)
                    rows[0]["profile"]=profile
                    save(path,rows)
            self.assertEqual(len(fast.compare(root,True)),6)
            rows[0]["profile"]="standard"
            save(path,rows)
            with self.assertRaises(ValueError):
                fast.compare(root,True)

    def test_trial_identity(self):
        from check_hy2_mihomo_start import TRIAL
        data=quick("stock",0)
        data[0]["arm"]="start"
        with self.assertRaises(ValueError):
            fast.check(data,"start",0,trial_hash=TRIAL)
        data[0]["hashes"][0]=TRIAL
        fast.check(data,"start",0,trial_hash=TRIAL)
        with self.assertRaises(ValueError):
            fast.check(data,"start",0)

    def test_server_event_sequence(self):
        from check_hy2_mihomo_switch import trace
        base=[[i,"open",0,0,0,0] for i in (1,2)]
        pending=[1,"pending",100000,100000,130000,0]
        switch=[1,"switch",120000,100000,130000,0]
        loss=[2,"switch",1000,0,0,4]
        events=base+[pending,switch,loss]
        self.assertEqual(trace(dict(confirm=True,events=events),True)[1],[loss[1:]])
        for invalid in (base[:1],base+[switch],events+[switch],base+[pending,pending],
                        base+[[2,"switch",200,100000,101000,3]]):
            with self.assertRaises(ValueError):
                trace(dict(confirm=True,events=invalid),True)
        with self.assertRaises(ValueError):
            trace(dict(confirm=True,events=events),False)

    def test_guard_timing(self):
        from check_hy2_mihomo_guard import events,overflow
        data=dict(confirm=True,events=[[1,"open",1000000,0,0,0],[2,"open",1300000,0,0,0],
            [1,"pending",950000,100000,120000,5],[1,"switch",1000000,100000,120000,6]])
        r=events(data,True,1700000)
        self.assertEqual(r["switches"][0]["from_start_ms"],300)
        self.assertIsNone(r["switches"][1])
        data["events"].pop(2)
        with self.assertRaises(ValueError):
            events(data,True,1700000)
        row=dict(bins=[[62,50000,104500,3],[110,22000,105000,10],[301,1024,3000,0]],drops=[0,13])
        self.assertEqual(overflow(row),dict(first_ms=620,discarded=13,first_500ms=3))
        row["drops"][1]=12
        with self.assertRaises(ValueError):
            overflow(row)

    def test_switch_bin_excludes_partial_overlap(self):
        from check_hy2_mihomo_guard import after_switch
        bins=[[75,50000,104500,4],[76,50000,104500,8],[300,50000,104500,1]]
        a,b=dict(from_start_ms=745),dict(from_start_ms=755)
        self.assertIsNone(after_switch(bins,[a,None]))
        self.assertEqual(after_switch(bins,[b,a]),dict(last_bin_ms=3000,packets=9,after_restore=1))

    def test_window_rounds_cover_only_switched_senders(self):
        from check_hy2_mihomo_guard import check_window
        t=dict(switches=[None,dict(age_ms=700)])
        check_window(dict(short=True,rounds=[[2,5]]),"short",t)
        for rounds in ([],[[1,5]],[[2,-1]],[[2,2],[2,3]]):
            with self.assertRaises(ValueError):
                check_window(dict(short=True,rounds=rounds),"short",t)
        with self.assertRaises(ValueError):
            check_window(dict(short=False,rounds=[[2,5]]),"short",t)

    def test_step_interval_assigns_by_planned_dispatch(self):
        from check_hy2_mihomo_guard import intervals
        phase=sample("stock")[1]["phases"][0]
        phase["probes"][0][4]=[110,1000,16]
        phase["probes"][1][24]=[0,"EOFError",0]
        groups=intervals([phase],[26])
        self.assertEqual([g["samples"] for g in groups],[10,16,22,3])
        self.assertEqual(groups[0]["ttfb"][1],1110)
        self.assertEqual(groups[-1]["errors"],1)

    def test_probe_budget_and_times(self):
        from check_hy2_mihomo_guard import check_probes,offered
        trace=dict(rounds=[[1,7]],switches=[dict(from_start_ms=700),None])
        check_probes(dict(early=True,probes=[[1,1,15,2900000]]),"early",trace,1000000)
        self.assertEqual(trace["probes"],[[1,1,15,1900]])
        for invalid in ([[1,1,14,2900000]],[[2,1,15,2900000]],[[1,1,39,2900000]],
                        [[1,1,16,1200000]],[[1,k,16+k,2900000+k] for k in range(1,8)]):
            with self.assertRaises(ValueError):
                check_probes(dict(early=True,probes=invalid),"early",trace,1000000)
        self.assertEqual(offered([[299,99999,0,0],[300,1250000,0,0],[350,2500000,0,0]]),
                         [20,40,0,0])

    def test_affected_requires_both_senders(self):
        from check_hy2_mihomo_guard import affected
        phase=sample("stock")[1]["phases"][0]
        groups={a:[phase,phase] for a in ("normal","early")}
        t=[dict(probes=[[1,1,10,3000],[2,1,10,3376]]),dict(probes=[[1,1,10,3000]])]
        result=affected(groups,t,[32,32])
        self.assertEqual(result["first_indices"],[28,32])
        self.assertEqual(result["normal"]["samples"],8)
        self.assertEqual(result["normal"],result["early"])
