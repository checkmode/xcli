"""Compare cold fallback to a dedicated idle-reuse WebSocket with early data."""
import argparse
import json
from pathlib import Path

from check_breaker import summarize
from check_recovery import latency


def metrics(row):
    if (
        row["policy"] != "passive" or row["secondary"] != "reuse"
        or row["adaptive"] is not True or row["replaced"] is not True
        or row["cooldown_ms"] != 31875 or type(row["early"]) is not bool
        or len(row["carriers"]) != 4
        or any(type(n) is not int or n < 0 for n in row["carriers"])
        or "delay" in row or "cycle" in row
    ):
        raise ValueError("invalid cold backup trial")
    stat = summarize(row)
    ws = [s for s in row["samples"] if not s["hy2"]]
    if len(ws) <= 3 or not all(s["ok"] for s in ws) or not max(row["carriers"]):
        raise ValueError("missing TCP evidence or failed fallback")
    stat.update(
        carriers=row["carriers"], start_seq=ws[0]["seq"],
        first_three_ms=[s["ms"] for s in ws[:3]],
        ws_ms=latency([s["ms"] for s in ws]),
        warm_ms=latency([s["ms"] for s in ws[3:]]),
    )
    return stat


def rollover(row):
    if (
        row["frequency"] not in (3, 4) or row["early"] is not True or row["mux"] != 1
        or row["edge_loss"] != "0%" or row["throttles"] != 0 or len(row["samples"]) != 390
    ):
        raise ValueError("invalid rollover workload")
    seen = set()
    events = []
    for i, sample in enumerate(row["samples"], 1):
        carriers = sample["carriers"]
        if (
            sample["seq"] != i or not 0 <= sample["lag_ms"] <= 100
            or not 0 < sample["ms"] < float("inf")
            or not carriers or any(type(n) is not int or n <= 0 for n in carriers)
        ):
            raise ValueError("invalid carrier observation")
        if not seen.issuperset(carriers):
            events.append(dict(seq=i, ms=sample["ms"]))
        seen.update(carriers)
    return dict(new_carriers=events, latency_ms=latency([s["ms"] for s in row["samples"]]))


def check_profiles(rows):
    profiles = {(r.get("spikes", 1), "bound_percentile" in r) for r in rows}
    if len(profiles) != 1:
        raise ValueError("mixed spike profiles")


def check_spike(row):
    spikes = row.get("spikes", 1)
    if spikes not in (1, 2) or ("spikes" in row) != ("bound_percentile" in row):
        raise ValueError("unknown timing profile")
    if "bound_percentile" in row:
        expected = 75 if row["jitter"] == "limited" else (90 if spikes == 2 else 0)
        if row["bound_percentile"] != expected:
            raise ValueError("incorrect bound comparison")
    if spikes == 2 and (row["warm"][18]["ms"] < 180 or row["warm"][18]["seq"] != 1018):
        raise ValueError("missing second controlled spike")
    if (row["frequency"] != 4 or row["warm_delay_ms"] != 50
            or row["warm"][11]["ms"] < 180 or row["warm"][11]["seq"] != 1011):
        raise ValueError("missing controlled warmup spike")


def jitter_pairs(rows):
    check_profiles(rows)
    order = ("normal", "limited", "limited", "normal", "normal", "limited")
    if tuple(r["jitter"] for r in rows) != order:
        raise ValueError("expected three jitter pairs")
    if len({(r["edge_loss"], r["replaced"]) for r in rows}) != 1:
        raise ValueError("different jitter loads")
    stats = []
    for row in rows:
        check_spike(row)
        if (row["early"] is not True or row["secondary"] != "reuse" or row["policy"] != "passive"
                or row["cooldown_ms"] != 31875 or row["adaptive"] is not True):
            raise ValueError("inconsistent jitter configuration")
        if row["replaced"]:
            stat = metrics(row)
        else:
            stat = summarize(row)
            if row["sentinel"] is not True or row["carriers"] != [0]*4:
                raise ValueError("lost healthy stream or unexpected carrier")
        stat["spike_ms"] = row["warm"][11]["ms"]
        stats.append(stat)
    return [dict(normal=stats[i], limited=stats[j]) for i, j in ((0, 1), (3, 2), (4, 5))]


def jitter_gate(results, replaced):
    for pair in results:
        a, b = pair["normal"], pair["limited"]
        if not a["returned"] or not b["returned"]:
            raise ValueError("missed primary recovery")
        if replaced:
            if (b["failed"] > 1 or b["failed"] >= a["failed"]
                    or b["first_reply_ms"] > a["first_reply_ms"] - 150):
                raise ValueError("expected fewer losses and at least 150 ms faster recovery")
        elif (a["ws"] or b["ws"] or a["failed"] or b["failed"]
              or b["success_ms"]["p95"] > 1.05 * a["success_ms"]["p95"]):
            raise ValueError("healthy jitter regression")


def pairs(rows):
    if tuple(r["early"] for r in rows) != (False, True, True, False, False, True):
        raise ValueError("expected three interleaved pairs")
    if len({(r["frequency"], r["edge_loss"]) for r in rows}) != 1:
        raise ValueError("inconsistent load or packet loss")
    check_profiles(rows)
    if any("jitter" in r for r in rows):
        for row in rows:
            if row.get("jitter") != "limited":
                raise ValueError("different jitter policies")
            check_spike(row)
    stats = [metrics(row) for row in rows]
    return [dict(ordinary=stats[i], early=stats[j]) for i, j in ((0, 1), (3, 2), (4, 5))]


def gate(results):
    for pair in results:
        a, b = pair["ordinary"], pair["early"]
        if (not a["returned"] or not b["returned"] or a["failed"] < b["failed"]
                or a["ws"] != b["ws"] or a["start_seq"] != b["start_seq"]):
            raise ValueError("unmatched fallback workload or recovery failure")
        if (b["first_reply_ms"] > a["first_reply_ms"] - 20
                or b["first_three_ms"][0] > a["first_three_ms"][0] - 20
                or b["warm_ms"]["p95"] > 1.05 * a["warm_ms"]["p95"]):
            raise ValueError("cold improvement below 20 ms or warm P95 regression")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--jitter", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gate", action="store_true")
    mode.add_argument("--rollover", action="store_true")
    args = parser.parse_args()
    try:
        rows = [json.loads(line) for line in args.file.read_text().splitlines()]
        if args.jitter and args.rollover:
            parser.error("incompatible experiments")
        if args.jitter:
            result = jitter_pairs(rows)
        elif args.rollover:
            row, = rows
            result = rollover(row)
        else:
            result = pairs(rows)
        print(json.dumps(result, indent=2))
        if args.gate:
            if args.jitter:
                jitter_gate(result, rows[0]["replaced"])
            else:
                gate(result)
    except (KeyError, IndexError, ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
