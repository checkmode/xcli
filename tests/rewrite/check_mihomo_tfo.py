"""Audit authenticated fixed-exit Fast Open under a Bounded HY2 download."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_wave import check, latency, opens, summarize, trial

PROFILES = ("tfo-step", "tfo-weak", "tfo-steady", "tfo-fallback-weak")
ORDER = (False, True, True, False, False, True)


def verify_counts(counters, successes):
    for key in ("Active", "Passive", "ActiveFail", "PassiveFail", "ListenOverflow"):
        n = counters.get("TCPFastOpen"+key)
        check(type(n) is int and n==(successes if key in ("Active","Passive") else 0),
              "wrong Fast Open counter")


def audit(rows,profile,server,client):
    check(profile in PROFILES and len(rows)==6, "incomplete comparison")
    check(all(len(v)==64 and all(c in "0123456789abcdef" for c in v)
              for v in (server,client)), "invalid digest")
    check(len({tuple(map(tuple,r["fresh"])) for r in rows})==6, "duplicate run")
    listener = "fallback" if "fallback" in profile else "exit"
    results = []
    for row,enabled in zip(rows,ORDER):
        check(row.get("control")=="bounded" and row.get("core_build") is True
              and row.get("compensation") is True and row.get("client")=="mihomo"
              and row.get("digest")==server and row.get("client_sha256")==client
              and not {"window","outbound","upload_shift_s","flight_cap","turn"}.intersection(row),
              "incorrect fixture")
        stats = trial(row,"0.25%" if profile.endswith("weak") else "0%","cap",1,60)
        stats.update(**opens(row,profile=="tfo-steady"))
        t = row["tfo"]
        check(t["listener"]==listener and t["enabled"] is enabled, "incorrect comparison order")
        check(type(t["cold_ns"]) is int and 0<t["cold_ns"]<10**10, "invalid cold time")
        for key,n in (("cold",int(enabled)),("warm",74 if enabled and listener=="fallback" else 0)):
            requests = t[key].get("TCPFastOpenCookieReqd")
            check(type(requests) is int and requests==n,"unexpected Fast Open request count")
        verify_counts(t["cold"],0)
        verify_counts(t["warm"],74 if enabled and listener=="exit" else 0)
        check(len(t["stages"])==75 and all(len(pair)==2 and all(
            type(v) is int and 0<v<10**10 for v in pair) for pair in t["stages"]),
            "incomplete SOCKS negotiation")
        stats.update(enabled=enabled,cold_ms=t["cold_ns"]/1e6,
                     successes=t["warm"]["TCPFastOpenActive"])
        results.append(stats)
    arms = {}
    for enabled in (False,True):
        group=[i for i in results if i["enabled"] is enabled]
        arm=summarize(group)
        times=[v for i in group for w in i["windows"].values() for v in w["first"]]
        stages=[v for r in rows if r["tfo"]["enabled"] is enabled for v in r["tfo"]["stages"]]
        arm.update(first_ms=latency(times),above_500=sum(v>500 for v in times),
                   cold_ms=median(i["cold_ms"] for i in group),
                   successes=sum(i["successes"] for i in group),
                   stage_ms=[latency([v[k]/1e6 for v in stages]) for k in (0,1)])
        arms["on" if enabled else "off"]=arm
    return dict(profile=profile,server=server,client=client,arms=arms,results=results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=PROFILES)
    parser.add_argument("path",type=Path)
    parser.add_argument("server")
    parser.add_argument("client")
    args=parser.parse_args()
    print(json.dumps(audit([json.loads(v) for v in args.path.read_text().splitlines()],
                           args.profile,args.server,args.client),indent=2))
