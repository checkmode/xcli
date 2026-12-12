"""Compare fresh-process, fixed-rate, same-exit recovery trials."""
import argparse
import json
import math
from pathlib import Path

ORDER = ("control", "passive", "passive", "control", "control", "passive")


def check_sample(item, seq):
    if (
        item["seq"] != seq or type(item["ok"]) is not bool or type(item["hy2"]) is not bool
        or not 0 <= item["lag_ms"] <= 100 or not 0 < item["ms"] < math.inf
    ):
        raise ValueError("invalid sequence, outcome, latency or dispatch lag")


def summarize(row, *, continued=False):
    freq = row.get("frequency", 4)
    adaptive = row.get("adaptive", False)
    warm = row.get("warm", [])
    samples = row["samples"]
    if (
        freq not in (4, 10) or (freq == 10 and not adaptive)
        or len(warm) != (24 if adaptive and not continued else 0) or len(samples) != 40 * freq
        or row["throttles"] != 0 or row["udp_packets"] <= 0
        or row["edge_loss"] not in ("0%", "0.25%") or row["exit_backlog"] != 128
        or row["policy"] not in ORDER or type(row["replaced"]) is not bool
        or type(adaptive) is not bool
    ):
        raise ValueError("unexpected load or counters")
    for seq, item in enumerate(warm, 1000):
        check_sample(item, seq)
        if not item["ok"] or not item["hy2"]:
            raise ValueError("invalid primary warmup")
    for seq, item in enumerate(samples, 1):
        check_sample(item, seq)
    if not samples[0]["hy2"] or (
        row["policy"] == "control" and not all(t["hy2"] for t in samples)
    ):
        raise ValueError("unexpected initial or control route")
    good = [t for t in samples if t["ok"]]
    latencies = sorted(t["ms"] for t in good)
    first = min(
        ((t["seq"]-1)*1000/freq + t["lag_ms"] + t["ms"] for t in good),
        default=None,
    )
    return dict(
        failed=len(samples)-len(good), ws=sum(not t["hy2"] for t in samples),
        first_reply_ms=round(first, 3) if first is not None else None,
        success_ms={
            f"p{q}": latencies[math.ceil(q*len(good)/100)-1] for q in (50, 95, 99)
        } if good else None,
        returned=all(t["ok"] and t["hy2"] for t in samples[-freq:]),
    )


def pairs(rows):
    if any(r.get("secondary", "off") != "off" for r in rows):
        raise ValueError("unexpected secondary comparison")
    if tuple(r["policy"] for r in rows) != ORDER:
        raise ValueError("expected three interleaved pairs")
    if len({(r["edge_loss"], r["replaced"], r.get("frequency", 4),
             r.get("adaptive", False)) for r in rows}) != 1:
        raise ValueError("different conditions across trials")
    stats = [summarize(r) for r in rows]
    return [
        {"control": stats[i], "passive": stats[j]}
        for i, j in ((0, 1), (3, 2), (4, 5))
    ]


def secondary_pairs(rows):
    order = ("plain", "reuse", "reuse", "plain", "plain", "reuse")
    if tuple(r["secondary"] for r in rows) != order:
        raise ValueError("expected three interleaved secondary pairs")
    if len({r["frequency"] for r in rows}) != 1 or any(
        r["policy"] != "passive" or not r["adaptive"] or not r["replaced"]
        or r["edge_loss"] != "0%" for r in rows
    ):
        raise ValueError("inconsistent secondary comparison")
    stats = [summarize(r) for r in rows]
    for stat, row in zip(stats, rows):
        ws = sorted(t["ms"] for t in row["samples"] if not t["hy2"] and t["ok"])
        if not ws or len(ws) != stat["ws"]:
            raise ValueError("missing or failed secondary exchange")
        stat["ws_p95_ms"] = ws[math.ceil(len(ws)*0.95)-1]
    return [{"plain": stats[i], "reuse": stats[j]} for i, j in ((0, 1), (3, 2), (4, 5))]


def delayed_pairs(rows):
    order = ("strict", "grace", "grace", "strict", "strict", "grace")
    if tuple(r["delay"] for r in rows) != order:
        raise ValueError("expected three interleaved delayed reply pairs")
    replaced = rows[0]["replaced"]
    stats = []
    for row in rows:
        if (
            row["replaced"] is not replaced or row["secondary"] != "reuse"
            or row["policy"] != "passive" or row["adaptive"] is not True
            or row["edge_loss"] != "0%" or row["frequency"] != 4
            or row["origin_delay_ms"] != (0 if replaced else 600)
            or (not replaced and (type(row["sentinel"]) is not bool or row["samples"][0]["ms"] < 600))
        ):
            raise ValueError("inconsistent delayed reply comparison")
        stat = summarize(row)
        stat["sentinel"] = row.get("sentinel")
        stat["return_ms"] = max((250*t["seq"] for t in row["samples"] if not t["hy2"]), default=0)
        stats.append(stat)
    return [{"strict": stats[i], "grace": stats[j]} for i, j in ((0, 1), (3, 2), (4, 5))]


def check_delayed(results, replaced):
    for pair in results:
        a, b = pair["strict"], pair["grace"]
        if not a["returned"] or not b["returned"] or not a["ws"] or not b["ws"]:
            raise ValueError("missing diversion or recovery")
        if replaced:
            if (b["failed"] > a["failed"] or b["failed"] > 1
                    or b["first_reply_ms"] > a["first_reply_ms"] + 50):
                raise ValueError("worse fault recovery")
        elif (not b["sentinel"] or a["failed"] or b["failed"] or b["return_ms"] >= a["return_ms"]
              or b["return_ms"] > 1000 or b["ws"] >= a["ws"]):
            raise ValueError("delayed origin still causes prolonged diversion")


def check_secondary(results):
    for pair in results:
        a, b = pair["plain"], pair["reuse"]
        if (
            not b["returned"] or not a["returned"] or b["failed"] > a["failed"]
            or b["ws"] != a["ws"] or b["ws_p95_ms"] >= a["ws_p95_ms"]
        ):
            raise ValueError("secondary did not improve P95 at matched load")


def check_gate(results, replaced):
    for pair in results:
        base, alt = pair["control"], pair["passive"]
        if not alt["returned"]:
            raise ValueError("primary failed to recover by last second")
        if replaced:
            if (
                not alt["ws"] or alt["failed"] >= base["failed"]
                or (base["first_reply_ms"] is not None
                    and alt["first_reply_ms"] >= base["first_reply_ms"])
            ):
                raise ValueError("candidate did not reduce both loss and wait")
        elif alt["failed"] or alt["ws"] or base["failed"]:
            raise ValueError("failure or unexpected switch without replacement")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--gate", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--secondary", action="store_true")
    group.add_argument("--delayed", action="store_true")
    args = parser.parse_args()
    try:
        rows = [json.loads(line) for line in args.file.read_text().splitlines()]
        compare = delayed_pairs if args.delayed else secondary_pairs if args.secondary else pairs
        result = compare(rows)
        print(json.dumps(result, indent=2))
        if args.gate:
            if args.delayed:
                check_delayed(result, rows[0]["replaced"])
            elif args.secondary:
                check_secondary(result)
            else:
                check_gate(result, rows[0]["replaced"])
    except (OSError, KeyError, ValueError, TypeError, IndexError) as exc:
        parser.error(str(exc))
