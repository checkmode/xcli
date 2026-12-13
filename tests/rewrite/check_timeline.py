"""Verify and align offset milestones across an isolated Hysteria2 download."""
import argparse
import json
from pathlib import Path

from check_grid import RATE, latency, check
from check_threshold import audit as threshold, MS

SECOND = 1000*MS
STAGES = ("source","selected","arrived","ready","consumed")
PROFILES = ("step","early-weak","late-weak")


def sustained(points, end):
    # Two consecutive 12 x 64 KiB ranges, each >= 95% of nominal.
    for i in range(len(points)-24):
        start = points[i]
        if end<=start and points[i+24]<=end+SECOND and all(
            (points[j+12]-points[j])*RATE*95 <= 12*65536*SECOND*100
            for j in (i,i+12)):
            return round((points[i+24]-end)/MS,3)
    return None


def align(row):
    s = row["stages"]
    check(set(s)==set(STAGES), "missing stage")
    app = row["events"][0]["streams"][0][2:-1]
    check(len(app)==256, "invalid application trace")
    for key,values in s.items():
        check(len(values)==(256 if key=="source" else 1024) and
              all(type(t) is int and 0<t<20*SECOND for t in values), "bad marks")
        if key!="arrived":
            check(all(a<=b for a,b in zip(values,values[1:])), "reversed stream")
    samples = list(zip(s["selected"],s["arrived"],s["ready"],s["consumed"]))
    check(all(a<=b<=c<=d for a,b,c,d in samples), "stage inversion")
    check(all(a<=b for a,b in zip(s["consumed"][3::4],app)), "application before QUIC")
    def delay(x,y):
        return latency([round((b-a)/MS,4) for a,b in zip(x,y)])
    stats = dict(path=delay(s["selected"],s["arrived"]),gap=delay(s["arrived"],s["ready"]),
                 read=delay(s["ready"],s["consumed"]),tail=delay(s["consumed"][3::4],app),
                 source_lead=delay(s["source"],s["selected"][3::4]))
    windows = []
    for _,_,end in row["changes"][1::2]:
        hits = [d[0] for d in row["decisions"] if end<=d[0]<end+SECOND and d[5]==RATE]
        check(hits, "no nominal decision")
        w = dict(nominal=round((hits[0]-end)/MS,3))
        for key in ("selected","ready","consumed"):
            w[key] = sustained(s[key],end)
            for ms in (250,500,1000):
                w[f"{key}_{ms}"] = 64*sum(end<t<=end+ms*MS for t in s[key])
        w["gap_10ms"] = sum(end<b<=end+SECOND and c-b>=10*MS for a,b,c,d in samples)
        w["arrivals"] = sum(end<b<=end+SECOND for a,b,c,d in samples)
        w["app_kib"] = 256*sum(end<t<=end+SECOND for t in app)
        w["source_ahead_kib"] = 256*sum(t<=end for t in s["source"])-64*sum(t<=end for t in s["selected"])
        windows.append(w)
    return dict(delays=stats, restores=windows)


def audit(rows, profile, digest):
    check(profile in PROFILES, "bad timeline profile")
    report = threshold(rows,profile,digest)
    for r,item in zip(rows,report["results"]):
        item.update(align(r))
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=PROFILES)
    parser.add_argument("path",type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile,args.digest),indent=2))
