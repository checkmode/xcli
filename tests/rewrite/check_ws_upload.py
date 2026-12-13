"""Reconcile the upload critical path against every independent 4 MiB completion."""
import argparse
from pathlib import Path
from statistics import mean

from check_ws_direction import rate
from check_ws_reserve import POLICIES, check, summarize, verify
from check_ws_soak import number, percentiles, require


def verify_upload(row, policy, support):
    evidence = verify(row, policy, support)
    return dict(evidence, uploads=row["uploads"])


def duration_parts(record, lag, elapsed, warm):
    require(len(record) == 72 and all(number(t) for t in record), "incomplete upload")
    sent, flushed, end, accepted, hello, auth, connect, start, *chunks = record
    require(lag <= sent <= flushed <= end == elapsed and accepted <= hello <= auth <= connect
            and sent < auth and connect <= start <= chunks[0] <= chunks[-1] < end
            and chunks == sorted(chunks), "noncausal upload")
    require(warm or accepted >= sent, "preparation in control")
    # drain() can complete before the receiver sees any payload. Keep it out of the sum.
    phases = (start - lag, chunks[0] - start, chunks[-1] - chunks[0], end - chunks[-1])
    require(abs(sum(phases) - (elapsed - lag)) < .001, "duration mismatch")
    gaps = [b - a for a, b in zip(chunks, chunks[1:])]
    return tuple(round(x, 3) for x in (*phases, max(gaps), flushed - sent, end - lag))


def check_upload(text, rep, client):
    require(client in ("bbr", "cubic"), "unknown access algorithm")
    return attach_uploads(check(text, rep, client=client, verifier=verify_upload))


def attach_uploads(arms):
    for policy, arm in arms.items():
        records = arm["uploads"]
        expected = [w for w in arm["windows"] if "U" in w["mode"]]
        require(set(records) == {str(w["n"]) for w in expected} and len(expected) == 8, "upload IDs")
        for w in expected:
            lag, elapsed = w["bulk"][w["mode"].index("U")]
            w["duration"] = duration_parts(records[str(w["n"])], lag, elapsed, policy.startswith("warm"))
    return arms


def profile(runs, policies=POLICIES):
    print("ms: through-marker, first64, remaining, confirmation, longest block gap, drain, total")
    for p in policies:
        arms = [r[p] for r in runs]
        windows = [w for a in arms for w in a["windows"] if "duration" in w]
        for group in ("U", "DU", "both"):
            data = [w for w in windows if group == "both" or w["mode"] == group]
            rows = [w["duration"] for w in data]
            print(p, group, "Mbps", rate(data, "U"), "mean", *[round(mean(c), 3) for c in zip(*rows)])
            print(p, group, "p95", *[percentiles(c)[1] for c in zip(*rows)])
            print(p, group, "gaps>250ms", sum(r[4] > 250 for r in rows), "n", len(rows))
        print(p, "by guest", [rate(a["windows"], "U") for a in arms])
        print(p, "slowest", max((w["duration"][-1], i, w["n"], w["mode"], w["duration"])
                                  for i, a in enumerate(arms) for w in a["windows"] if "duration" in w))


def compare(cubic, bbr):
    require(len(cubic) == len(bbr) == 4, "four matched schedule indices required")
    for policy in POLICIES:
        for i, (a, b) in enumerate(zip(cubic, bbr, strict=True)):
            left, right = a[policy], b[policy]
            x, y = left["windows"], right["windows"]
            require([(w["n"], w["mode"]) for w in x] == [(w["n"], w["mode"]) for w in y],
                    "unmatched schedule")
            delta = [round(100 * (rate(y, k) / rate(x, k) - 1), 2) for k in ("U", "D")]
            p95 = [percentiles([t for w in ws for _, t in w["short"]])[1] for ws in (x, y)]
            print(policy, i, "up/down change %", *delta, "short P95", *p95,
                  "CPU", *[round(t["cpu"], 2) for t in (left, right)],
                  "peakMiB", *[round(t["rss"], 2) for t in (left, right)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=("cubic", "bbr"))
    parser.add_argument("logs", nargs=4, type=Path)
    parser.add_argument("--compare-bbr", nargs=4, type=Path)
    args = parser.parse_args()
    if args.compare_bbr and args.client != "cubic":
        parser.error("comparison requires cubic as the reference")
    runs = [check_upload(p.read_text(), i, args.client) for i, p in enumerate(args.logs)]
    profile(runs)
    summarize(runs)
    if args.compare_bbr:
        compare(runs, [check_upload(p.read_text(), i, "bbr") for i, p in enumerate(args.compare_bbr)])
