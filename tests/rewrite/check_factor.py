"""Cross two sender policies and two synthetic exit preparation policies."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_flow import check, latency, reserve, summarize, trial
from check_wave import opens, recovery, stability

PROFILES = ("steady", "step", "weak", "fixed")
ARMS = ("stock-stock", "stock-warm", "rapid-stock", "rapid-warm")
ORDERS = ((0, 1, 3, 2), (2, 3, 1, 0), (3, 0, 2, 1))
CONTRASTS = ((0, 1), (0, 2), (0, 3), (2, 3), (1, 3))


def measure(row, profile, block, arm, digest):
    sender, policy = ARMS[arm].split("-")
    check(row["block"] == block and row["control"] == sender and row["digest"] == digest
          and row.get("compensation", True) is (profile != "fixed") and "window" not in row, "wrong treatment")
    check(type(row["authenticated"]) is int and row["authenticated"] == 75, "expected 75 completed exit handshakes")
    exit_info = reserve(row, policy, digest, requests=75)
    # A prepared socket can expire before authentication. Count these
    # separately, while checking the number of successful application opens.
    verified = dict(row, accepts=row["authenticated"])
    opened = opens(verified, profile == "steady")
    verified.pop("outbound")
    result = trial(verified, "0.25%" if profile == "weak" else "0%", "cap", 1, 60)
    return dict(**result, **opened, arm=ARMS[arm], block=block, exit=exit_info,
                recovery=recovery(row["events"][0]["streams"], row["changes"]))


def difference(a, b):
    base, candidate = a["first_ms"]["p95"], b["first_ms"]["p95"]
    return dict(p95_saved_ms=round(base-candidate, 3),
                p95_reduction_pct=round(100*(1-candidate/base), 2),
                **{op: round(100*(b[op]["mbps"]/a[op]["mbps"]-1), 2) for op in "du"})


def compare(rows, profile, digest):
    check(profile in PROFILES and len(rows) == 12, "expected three four-arm blocks")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    runs, contrasts = [], []
    for block, order in enumerate(ORDERS, 1):
        group = {arm: measure(rows[(block-1)*4+i], profile, block, arm, digest)
                 for i, arm in enumerate(order)}
        runs.extend(group.values())
        contrasts.append({ARMS[i]+" to "+ARMS[j]: difference(group[i], group[j]) for i, j in CONTRASTS})
    arms = {}
    for name in ARMS:
        group = [r for r in runs if r["arm"] == name]
        times = [t for r in group for w in r["windows"].values() for t in w["first"]]
        arms[name] = dict(**summarize(group), first_ms=latency(times),
                          over_500=sum(t > 500 for t in times),
                          accepts=sum(r["exit"]["accepts"] for r in group),
                          hits=sum(r["exit"]["stats"].get("hit", 0) for r in group),
                          max_lag_ms=max(r["max_lag_ms"] for r in group),
                          median_download_first_ms=median(r["d"]["first_ms"] for r in group))
    return dict(profile=profile, digest=digest, arms=arms, contrasts=contrasts, runs=runs)


SOAK = {"soak-stock": ("stock", "stock"), "soak-rapid": ("rapid", "stock"),
        "soak-both": ("rapid", "warm")}


def endurance(rows, profile, digest, *, partial=False):
    check(profile in SOAK, "unknown endurance arm")
    sender, policy = SOAK[profile]
    verified, counts = [], []
    previous = {}
    for i, row in enumerate(rows):
        total = 1+74*(i+1)
        check(row["block"] == 4 and row["authenticated"] == total,
              "missing cumulative handshakes")
        accounting = reserve(row, policy, digest, requests=total)
        current = dict(accounting["stats"], accepts=accounting["accepts"])
        delta = {k: n-previous.get(k, 0) for k, n in current.items()}
        expected = 75 if not i else 74
        check(all(v >= 0 for v in delta.values()) and
              delta["accepts"] == expected+delta.get("stale", 0), "counter discontinuity")
        counts.append(delta)
        previous = current
        item = dict(row, accepts=expected)
        item.pop("outbound")
        verified.append(item)
    result = stability(verified, "soak-"+sender, digest, partial=partial)
    return dict(result, profile=profile, cumulative=previous, per_window_exit=counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES+tuple(SOAK))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    checker = endurance if args.profile in SOAK else compare
    rows = [json.loads(line) for line in args.path.read_text().splitlines()]
    print(json.dumps(checker(rows, args.profile, args.digest), indent=2))
