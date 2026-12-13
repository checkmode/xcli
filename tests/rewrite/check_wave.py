"""Matched fresh application opens during two access-capacity drops."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_flow import compare, check, latency, trial, resources, summarize

PULSE = ("pulse", "pulse-weak", "pulse-narrow", "pulse-steady")
LIFT = ("lift", "lift-weak", "lift-steady")
CORE = ("bounded", "bounded-weak", "bounded-steady") + LIFT
MODES = PULSE + CORE + ("adaptive", "flight", "rapid", "rapid-weak", "rapid-steady", "rapid-fixed",
         "credit", "credit-weak", "credit-steady", "credit-fixed", "credit-narrow", "credit-pair",
         "carry", "carry-pair", "carry-direct", "carry-weak", "carry-narrow")
SECOND = 10**9
WINDOWS = {"initial": (0, 2), "drop1": (2, 4), "restore1": (4, 6),
           "drop2": (6, 8), "restore2": (8, 9)}


def recovery(streams, changes):
    # Measure application delivery after the actual tc completion. Include
    # the first partial chunk and stop before the next change or 2 s.
    chunks = sorted(t for s in streams for t in s[2:-1])
    windows = []
    for index in range(1, len(changes), 2):
        start = changes[index][2]
        stop = start+2*SECOND
        if index+1 < len(changes):
            stop = min(stop, changes[index+1][1])
        points = [t-start for t in chunks if start < t < stop]
        windows.append(dict(half_second=sum(t <= SECOND//2 for t in points),
                            one_second=sum(t <= SECOND for t in points),
                            chunks32_ms=round(points[31]/1e6, 3) if len(points) >= 32 else None))
    return windows


def opens(row, steady, *, reused=False, restore=100, first_us=62500, timing=None, restore_ms=0):
    changes = row["changes"]
    expected = () if steady else ((2, 35), (4, restore), (6, 25), (8, restore))
    phases = WINDOWS
    if restore_ms:
        check(restore_ms in (-250,250) and not steady and timing is None and restore == 100,
              "invalid restoration timing")
        first, second = 4+restore_ms/1000, 8+restore_ms/1000
        expected = ((2,35),(first,100),(6,25),(second,100))
        phases = dict(initial=(0,2),drop1=(2,first),restore1=(first,6),
                      drop2=(6,second),restore2=(second,9))
    if timing is not None:
        check(not steady and restore == 100, "invalid timing profile")
        start, rate = timing
        expected = ((2, 35), (4, 100), (start, rate), (start+2, 100))
    check(len(changes) == len(expected), "wrong change count")
    for (rate, start, end), (offset, target) in zip(changes, expected):
        due_ns = round(offset*SECOND)
        check(rate == target and type(start) is int and type(end) is int
              and due_ns <= start < end < due_ns+50_000_000, "bad capacity change")
    check(row["accepts"] == (74 if reused else 75) and len(row["fresh"]) == 72, "missing independent opens")
    sent, times, lag = [], [], []
    for i, (a, b) in enumerate(row["fresh"]):
        due = 62_500_000+i*125_000_000 if i else first_us*1000
        check(type(a) is int and type(b) is int and due <= a < due+50_000_000
              and a < b < 20*SECOND, "invalid request timing")
        sent.append(a)
        times.append(round((b-a)/1e6, 3))
        lag.append(round((a-due)/1e6, 3))
    chunks = row["events"][0]["streams"][0][2:-1]
    check(chunks[-1] > sent[-1], "incomplete bulk overlap")
    windows = {}
    for name, (left, right) in phases.items():
        def inside(t):
            return left*SECOND <= t < right*SECOND
        values = [t for a, t in zip(sent, times) if inside(a)]
        check(len(values) == 8*(right-left), "missing window")
        count = sum(inside(t) for t in chunks)
        windows[name] = dict(first=values, mbps=round(count*256*1024*8/1e6/(right-left), 3))
    return dict(first_ms=latency(times), max_lag_ms=max(lag), windows=windows)


def stability(rows, mode, digest, partial=False, *, compensated=False, cycle=False):
    allowed = ("soak-stock", "soak-rapid") + (("soak-ledger", "soak-bounded") if compensated else ())
    check(mode in allowed, "unknown stability trial")
    check(len(rows) == 45 or (partial and 0 < len(rows) < 45), "incomplete stability run")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "invalid digest")
    control = mode.split("-")[1]
    results, samples, first = [], [], []
    end = 0
    for i, row in enumerate(rows):
        check(row["window"] == i and row["control"] == control and row["compensation"] is compensated
              and row["digest"] == digest, "wrong window or controller")
        start = row["offset_ns"]
        check(type(start) is int and (start == 0 if not i else end <= start < end+SECOND),
              "discontinuous run")
        end = start+row["elapsed_ns"]
        if cycle:
            check(compensated and row.get("upload_shift_s") == (0,0,3,0,7,3,3,7,7)[i%9],
                  "incorrect weak upload cycle")
        result = trial(row, "0.25%" if cycle else "0%", "cap", 1, 60)
        result.update(**opens(row, False, reused=i > 0))
        results.append(result)
        samples.extend(row["resources"])
        first.extend(t for w in result["windows"].values() for t in w["first"])
    usage = resources(samples, len(samples)-1, interval=1, names=("client", "core"))
    return dict(profile=mode, digest=digest, windows=len(rows), duration_s=round(end/SECOND, 3),
                summary=summarize(results), first_ms=latency(first), above_500=sum(t>500 for t in first),
                max_lag_ms=max(r["max_lag_ms"] for r in results), usage=usage,
                per_window=[dict(first_ms=r["first_ms"], down=r["d"]["mbps"], up=r["u"]["mbps"],
                                 peak_mib=r["usage"]["sampled_peak_mib"], fds=r["usage"]["final_fds"])
                            for r in results])


def standalone(rows, profile, digest, partial=False, *, mihomo_digest=None, upload_shift=0):
    check(all("tfo" not in row for row in rows), "use the fixed-exit Fast Open checker")
    cycle = profile in ("cycle-stock", "cycle-bounded")
    if cycle:
        check(mihomo_digest and upload_shift == 0, "cycle requires Mihomo without fixed shift")
    check(cycle or (type(upload_shift) is int and (upload_shift == 0 or (
        upload_shift in (3, 7) and mihomo_digest and profile == "weak"))
        and all(r.get("upload_shift_s", 0) == upload_shift for r in rows)), "wrong upload schedule")
    if mihomo_digest is None:
        check(all("client" not in r and "client_sha256" not in r for r in rows),
              "unexpected client override")
    else:
        check(len(mihomo_digest)==64 and all(c in "0123456789abcdef" for c in mihomo_digest)
              and all(r.get("client")=="mihomo" and r.get("client_sha256")==mihomo_digest for r in rows),
              "wrong Mihomo client or digest")
    check(cycle or (profile in LIFT and mihomo_digest) or profile in ("step", "steady", "weak", "stock", "bounded"), "invalid standalone profile")
    check(rows and all(row.get("core_build") is True and row.get("compensation") is True
                       and "outbound" not in row for row in rows), "expected standalone core")
    check(len({tuple(map(tuple, r["fresh"])) for r in rows}) == len(rows), "repeated request series")
    if cycle:
        report = stability(rows, "soak-"+profile[6:], digest, partial, compensated=True, cycle=True)
        report.update(profile=profile, loss="0.25%")
        return report
    if profile in ("stock", "bounded"):
        return stability(rows, "soak-"+profile, digest, partial, compensated=True)
    if profile in LIFT:
        return audit(rows, profile, digest)
    return audit(rows, "bounded" if profile == "step" else "bounded-"+profile, digest)


def audit(rows, mode, digest):
    if mode in ("soak-stock", "soak-rapid"):
        return stability(rows, mode, digest)
    check(all(row.get("core_build", False) is (mode in CORE) for row in rows), "wrong core mode")
    check(mode in MODES and all("window" not in r for r in rows), "wrong wave mode")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
          and all(r["digest"] == digest for r in rows), "wrong trial executable")
    check(all(r.get("compensation", True) is (not mode.endswith("-fixed")) for r in rows),
          "wrong compensation")
    candidate = mode.split("-")[0]
    baseline = {"pair": "rapid", "direct": "credit"}.get(mode.split("-")[-1], "stock")
    if mode in LIFT:
        baseline = "bounded"
    if mode in PULSE:
        baseline = "rapid"
    report = compare(rows, "0.25%" if mode.endswith("-weak") else "0%", mode="cap",
                     controller=candidate, baseline=baseline)
    report.update(profile=mode, digest=digest)
    for row, result in zip(rows, report["results"]):
        restore = 65 if mode.endswith("-narrow") else 100
        result.update(control=row["control"], **opens(row, mode.endswith("-steady"), restore=restore))
        if mode in PULSE:
            result["recovery"] = recovery(row["events"][0]["streams"], row["changes"])
    for name, arm in zip((baseline, candidate), report["arms"]):
        group = [r for r in report["results"] if r["control"] == name]
        arm.update(control=name, max_lag_ms=max(r["max_lag_ms"] for r in group))
        windows = {}
        all_times = []
        for key in WINDOWS:
            values = [t for r in group for t in r["windows"][key]["first"]]
            all_times.extend(values)
            windows[key] = dict(first_ms=latency(values),
                                mbps=median(r["windows"][key]["mbps"] for r in group))
        arm.update(first_ms=latency(all_times), windows=windows, above_500=sum(t > 500 for t in all_times))
    for i, pair in enumerate(report["gain_pct"]):
        arms = {r["control"]: r["first_ms"]["p95"] for r in report["results"][2*i:2*i+2]}
        pair["p95_reduction"] = round(100*(1-arms[candidate]/arms[baseline]), 2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=tuple(m for m in MODES if m not in LIFT)+("core-lift", "core-lift-weak", "core-lift-steady", "soak-stock", "soak-rapid", "core-stock", "core-bounded",
                                              "core-step", "core-weak", "core-steady", "core-cycle-stock", "core-cycle-bounded"))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--mihomo-digest", help="expected SHA-256 of uncompressed Mihomo executable")
    parser.add_argument("--upload-shift", type=int, choices=(0, 3, 7), default=0)
    args = parser.parse_args()
    if args.upload_shift and not args.mihomo_digest:
        parser.error("delayed upload requires a Mihomo digest")
    if args.mihomo_digest is not None and not args.mode.startswith("core-"):
        parser.error("Mihomo requires a standalone core comparison")
    rows = [json.loads(line) for line in args.path.read_text().splitlines()]
    if args.mode.startswith("core-"):
        report = standalone(rows, args.mode[5:], args.digest, mihomo_digest=args.mihomo_digest,
                            upload_shift=args.upload_shift)
        if args.upload_shift:
            report.update(upload_shift_s=args.upload_shift)
        if args.mihomo_digest:
            report.update(client="mihomo", client_sha256=args.mihomo_digest)
    else:
        report = audit(rows, args.mode, args.digest)
    print(json.dumps(report, indent=2))
