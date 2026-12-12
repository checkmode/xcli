"""Validate complete isolated benchmark runs before summarizing paired results."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def check_fast_open(results):
    for index, row in enumerate(results):
        if (
            row["fast_leg"] != "exit"
            or row["fast_client"] is not bool(index)
            or row["exit"] != "socks-auth"
            or row["early"] is not False
            or row["edge_loss"] != "0%"
        ):
            raise ValueError("expected isolated SOCKS Fast Open off then on")
        # The first request primes the cookie. Then 100 setup probes, one
        # echo, one sentinel and 360 batches of eight probes + eight transfers.
        for field, count in (("fast_counts", 100), ("fast_total", 5862)):
            stats = row[field]
            expected = count if index else 0
            if (
                stats["TCPFastOpenActive"] != expected
                or stats["TCPFastOpenPassive"] != expected
                or stats["TCPFastOpenActiveFail"]
                or stats["TCPFastOpenPassiveFail"]
                or stats["TCPFastOpenListenOverflow"]
            ):
                raise ValueError("unexpected Fast Open negotiation totals")


def complete(rows, order, batches, *, early_pair=False, fast_pair=False):
    results = [r for r in rows if "phase" not in r]
    if [r["ws_mux"] for r in results] != order:
        raise ValueError("missing, extra or out-of-order trial")
    if fast_pair:
        if early_pair or order != [1, 1] or batches != 360:
            raise ValueError("Fast Open requires a matched idle-reuse soak pair")
        check_fast_open(results)
    elif any(r.get("fast_leg", "off") != "off" for r in results):
        raise ValueError("unexpected Fast Open test")
    if early_pair:
        if (
            order != [1, 1]
            or batches != 360
            or results[0]["early"] is not False
            or results[1]["early"] is not True
        ):
            raise ValueError("expected two idle-reuse trials with early data off then on")
    elif any(r.get("early", False) is not False for r in results):
        raise ValueError("unexpected early data in a Mux comparison")
    conditions = set()
    for r in results:
        conditions.add((r["exit_backlog"], r["edge_loss"], r["exit"]))
        if not (
            r["layer"] == "websocket"
            and r["client"] == "xray"
            and r["exit"] in ("socks-auth", "http-auth")
            and r["streams"] == 4
            and r["exit_edge"] is True
            and r["throttles"] == 0
            and r["mixed_count"] == 8 * batches
            and len(r["samples"]) == batches + 1
            and 50 < r["reuse_ms"]["p50"] < 100
        ):
            raise ValueError("inconsistent workload, edge delays or throttling")
        if batches == 60:
            raw = sorted(r["mixed_samples_ms"])
            if len(raw) != r["mixed_count"] or not all(
                math.isfinite(v) and v > 0 for v in raw
            ):
                raise ValueError("missing or invalid tail samples")
            for q in (50, 95, 99):
                value = raw[math.ceil(q * len(raw) / 100) - 1]
                if value != r["mixed_ms"][f"p{q}"]:
                    raise ValueError("inconsistent tail percentile")
        if batches == 360 and not (
            r["duration_s"] >= 1800 and r["heartbeats"] == 361
        ):
            raise ValueError("incomplete persistent stream")
        for direction in ("d", "u"):
            samples = r["mbps"][direction]
            if len(samples) != batches or not all(
                0 < v and math.isfinite(v) for v in samples
            ):
                raise ValueError("invalid bulk measurements")
        for process in ("core", "nginx", "client"):
            if not (
                0 < r["peak_rss_kib"][process]
                and 0 <= r["cpu_s"][process] < math.inf
            ):
                raise ValueError("invalid resource counters")
        p50, p95, p99 = (r["mixed_ms"][key] for key in ("p50", "p95", "p99"))
        if not 0 < p50 <= p95 <= p99 < math.inf:
            raise ValueError("invalid latency percentiles")
    if len(conditions) != 1:
        raise ValueError("trials differ in loss, backlog or exit")
    return results


def compare(results):
    for i in range(0, len(results), 2):
        base, split = sorted(
            results[i : i + 2], key=lambda r: (r["ws_mux"], r.get("early", False))
        )
        yield {
            "pair": i // 2 + 1,
            "p95_reduction_pct": round(
                100 * (1 - split["mixed_ms"]["p95"] / base["mixed_ms"]["p95"]), 2
            ),
            "bulk_ratio": {
                key: round(median(split["mbps"][key]) / median(base["mbps"][key]), 4)
                for key in ("d", "u")
            },
            "peak_change_kib": {
                key: split["peak_rss_kib"][key] - base["peak_rss_kib"][key]
                for key in ("core", "nginx", "client")
            },
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--long", action="store_true")
    mode.add_argument("--tail", action="store_true")
    mode.add_argument("--early-long", action="store_true")
    mode.add_argument("--fast-long", action="store_true")
    args = parser.parse_args()
    try:
        rows = [
            json.loads(line)
            for path in args.files
            for line in path.read_text().splitlines()
        ]
        if args.fast_long:
            trials = complete(rows, [1, 1], 360, fast_pair=True)
        elif args.early_long:
            trials = complete(rows, [1, 1], 360, early_pair=True)
        elif args.long:
            trials = complete(rows, [0, 1], 360)
        elif args.tail:
            trials = complete(rows, [0, 1], 60)
        else:
            trials = complete(rows, [0, 1, 1, 0, 0, 1], 12)
        print(json.dumps(list(compare(trials)), indent=2))
    except (OSError, TypeError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
