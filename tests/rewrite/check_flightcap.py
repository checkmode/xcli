"""Compare capped and full Lift at identical pacing with a Bounded reference."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_delivery import delivery
from check_wave import check, latency, opens, summarize, trial

MODES = ("bounded", "lift", "lift125")
ORDER = tuple(m for k in range(3) for m in MODES[k:]+MODES[:k])
PROFILES = ("cap-step", "cap-weak", "cap-steady")


def audit(rows, profile, server, client):
    check(profile in PROFILES and len(rows)==9, "incomplete rotation")
    check(all(len(v)==64 and all(c in "0123456789abcdef" for c in v)
              for v in (server, client)), "invalid binary digest")
    check(len({tuple(map(tuple,r["fresh"])) for r in rows})==9, "duplicate run")
    results = []
    for r,mode in zip(rows,ORDER):
        check(r.get("control")==mode and r.get("core_build") is True
              and r.get("compensation") is True and r.get("client")=="mihomo"
              and r.get("digest")==server and r.get("client_sha256")==client
              and not {"window","outbound","upload_shift_s"}.intersection(r), "wrong trial")
        marker = r.get("flight_cap")
        expected = {"lift":140, "lift125":125}.get(mode)
        check(marker is None or (type(marker) is int and marker==expected), "wrong flight marker")
        if profile!="cap-steady" and expected:
            check(marker==expected,"no confirmed elevated flight sample")
        item = trial(r,"0.25%" if profile=="cap-weak" else "0%","cap",1,60)
        item.update(control=mode, marker=marker, delivery=delivery(r), **opens(r,profile=="cap-steady"))
        item["cross_ms"] = [round((b-a)/1e6,3) for a,b in r["fresh"][46:48]]
        results.append(item)
    arms = {}
    for mode in MODES:
        group = [i for i in results if i["control"]==mode]
        arm = summarize(group)
        times = [v for i in group for w in i["windows"].values() for v in w["first"]]
        arm.update(first_ms=latency(times), above_500=sum(v>500 for v in times),
                   marked=sum(i["marker"] is not None for i in group),
                   cross_ms=[median(i["cross_ms"][k] for i in group) for k in (0,1)])
        arms[mode] = arm
    return dict(profile=profile,server=server,client=client,arms=arms,results=results)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=PROFILES)
    parser.add_argument("path",type=Path)
    parser.add_argument("server")
    parser.add_argument("client")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(v) for v in args.path.read_text().splitlines()],
                           args.profile,args.server,args.client),indent=2))
