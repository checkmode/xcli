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


def pairs(rows):
    if tuple(r["early"] for r in rows) != (False, True, True, False, False, True):
        raise ValueError("expected three interleaved pairs")
    if len({(r["frequency"], r["edge_loss"]) for r in rows}) != 1:
        raise ValueError("inconsistent load or packet loss")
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gate", action="store_true")
    mode.add_argument("--rollover", action="store_true")
    args = parser.parse_args()
    try:
        rows = [json.loads(line) for line in args.file.read_text().splitlines()]
        if args.rollover:
            row, = rows
            result = rollover(row)
        else:
            result = pairs(rows)
        print(json.dumps(result, indent=2))
        if args.gate:
            gate(result)
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
