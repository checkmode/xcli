"""Audit matched probe thresholds under shifted downstream restorations."""
import argparse
import json
from pathlib import Path

from check_rttprobe import MS, replay, compare_modes, check

MODES = ("rttbase","rttprobe","rttloose")
ORDER = tuple(MODES[int(i)] for i in "012120201")
SHIFTS = {"step":0,"early":-250,"late":250,"early-weak":-250,"late-weak":250}


def audit(rows, profile, digest):
    check(profile in SHIFTS, "wrong timing")
    loss = "weak" if profile.endswith("-weak") else "step"
    report = compare_modes(rows,loss,digest,MODES,ORDER,((0,1),(0,2),(1,2)),
                           lambda _:False,lambda m:m,restore_ms=SHIFTS[profile])
    report.update(profile=profile,restore_ms=SHIFTS[profile])
    for row,r in zip(rows,report["results"]):
        check(type(row["drift_ns"]) is int and abs(row["drift_ns"])<5*MS, "clock drift")
        r["pulses"] = replay(row["decisions"],row["control"],row["changes"])
        r["decisions"] = len(row["decisions"])
        # Count actual recovery events reached, including missed opportunities.
        reaches = []
        for _,_,end in row["changes"][1::2]:
            accepted = [(t-end)/MS for t,*_,flag in row["decisions"]
                        if flag and end<=t<end+1000*MS]
            reaches.append(round(min(accepted),3) if accepted else None)
        r["first_accepted_ms"] = reaches
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=SHIFTS)
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.path.read_text().splitlines()],
                           args.profile,args.digest), indent=2))
