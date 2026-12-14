"""Require paired isolated trials of the exact stock and bounded-start builds."""
import json
from pathlib import Path
import sys
import check_hy2_mihomo_fast as fast
import check_hy2_mihomo_idle as idle
from check_hy2_mihomo_soak import STOCK, read, require, matched_count

TRIAL="658f598dd361af3012e8374f495cdce5c1a4a186b7edc7b4346c934f143205f8"


def compare(root):
    arms=("stock","start")
    weak={arm:[] for arm in arms}
    high=[]
    for seed in range(3):
        pair={}
        for arm in arms:
            row,=read(root/f"mhstartweakr{seed}x{arm}.log")
            require(row["sender"]=="force-brutal")
            idle.check(row,"weak",arm,seed,dict(stock=STOCK,candidate=TRIAL))
            weak[arm].append(row)
            pair[arm]=fast.check(read(root/f"mhstartfastr{seed}x{arm}.log"),arm,seed,
                                 trial_hash=TRIAL if arm=="start" else None)
        for i in (0,1):
            n=matched_count([fast.phase(v[i]) for v in pair.values()],30,.1)
            require(n>0)
            high.append({a:fast.summary(v[i],n) for a,v in pair.items()})
    return dict(weak={a:idle.summarize(v,"weak") for a,v in weak.items()},fast=high)


if __name__=="__main__":
    print(json.dumps(compare(Path(sys.argv[1])),indent=2))
