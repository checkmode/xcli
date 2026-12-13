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
    return measure_arm(row, profile, block, ARMS[arm], digest)


def measure_arm(row, profile, block, name, digest, *, group="recovery", exit_rtt=40, first_us=62500):
    sender, policy = name.split("-")
    check(row["block"] == block and row["control"] == sender and row["digest"] == digest
          and row.get("compensation", True) is (profile != "fixed") and "window" not in row, "wrong treatment")
    check(type(row["authenticated"]) is int and row["authenticated"] == 75, "expected 75 completed exit handshakes")
    exit_info = reserve(row, policy, digest, requests=75, group=group, exit_rtt=exit_rtt)
    # A prepared socket can expire before authentication. Count these
    # separately, while checking the number of successful application opens.
    verified = dict(row, accepts=row["authenticated"])
    check(row.get("first_probe_us", 62500) == first_us, "wrong first probe offset")
    opened = opens(verified, profile == "steady", restore=65 if profile == "narrow" else 100, first_us=first_us)
    verified.pop("outbound")
    result = trial(verified, "0.25%" if profile == "weak" else "0%", "cap", 1, 60, exit_rtt)
    return dict(**result, **opened, arm=name, block=block, exit=exit_info,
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
    return continuous(rows, profile, digest, partial=partial)


def continuous(rows, profile, digest, *, partial=False, group=None):
    pending = profile in ("sustain-join", "sustain-cadence")
    compensated = pending or profile in ("sustain-stock", "sustain-rapid", "sustain-ledger", "sustain-bounded")
    if compensated:
        check(group is None, "wrong sustained group")
        sender, policy = ("bounded" if pending else profile.split("-")[1]), "warm"
    elif group is not None:
        check(group in ("recovery", "rebound") and len(rows) == 3, "wrong burst group")
        sender, policy = "rapid", "warm"
    else:
        sender, policy = SOAK[profile]
    verified, counts = [], []
    previous = {}
    for i, row in enumerate(rows):
        total = 1+74*(i+1)
        check(row["block"] == (7 if compensated else 5 if group else 4) and row["authenticated"] == total,
              "missing cumulative handshakes")
        admission = profile.split("-")[1] if pending else group or "recovery"
        accounting = reserve(row, policy, digest, requests=total, group=admission)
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
    result = stability(verified, "soak-"+sender, digest, partial=partial or bool(group),
                       compensated=compensated)
    return dict(result, profile=profile, cumulative=previous, per_window_exit=counts)


BURST_ORDER = ("recovery", "rebound", "rebound", "recovery", "recovery", "rebound")


def bursts(rows, profile, digest):
    check(profile == "rebound" and len(rows) == 18, "expected six complete burst runs")
    runs = []
    for i, group in enumerate(BURST_ORDER):
        batch = rows[3*i:3*i+3]
        result = continuous(batch, group, digest, group=group)
        repeats = [[round((b-a)/1e6, 3) for a, b in r["fresh"]] for r in batch[1:]]
        pooled = [t for values in repeats for t in values]
        result.update(after_idle=latency(pooled), second_ms=[v[1] for v in repeats],
                      slow=sum(t > 200 for t in pooled), times=repeats)
        runs.append(result)
    arms = {}
    for name in BURST_ORDER[:2]:
        selected = [r for r in runs if r["profile"] == name]
        times = [w for r in selected for w in r["times"]]
        arms[name] = dict(after_idle=latency([t for w in times for t in w]),
                          second_ms=latency([w[1] for w in times]),
                          slow=sum(r["slow"] for r in selected),
                          accepts=sum(r["cumulative"]["accepts"] for r in selected),
                          hits=sum(r["cumulative"]["hit"] for r in selected),
                          cpu_s=median(r["usage"]["total_cpu_s"] for r in selected),
                          peak_mib=max(r["usage"]["sampled_peak_mib"] for r in selected),
                          **{op: median(r["summary"][op]["mbps"] for r in selected) for op in "du"})
    return dict(profile=profile, digest=digest, runs=runs, arms=arms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES+tuple(SOAK)+("rebound",))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    checker = endurance if args.profile in SOAK else compare
    if args.profile == "rebound":
        checker = bursts
    rows = [json.loads(line) for line in args.path.read_text().splitlines()]
    print(json.dumps(checker(rows, args.profile, args.digest), indent=2))
