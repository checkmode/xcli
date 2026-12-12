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
        check_counts(row, 5862)


def check_counts(row, total):
    for field, count in (("fast_counts", 100), ("fast_total", total)):
        stats = row[field]
        expected = count if row["fast_client"] else 0
        if (
            stats["TCPFastOpenActive"] != expected
            or stats["TCPFastOpenPassive"] != expected
            or stats["TCPFastOpenActiveFail"]
            or stats["TCPFastOpenPassiveFail"]
            or stats["TCPFastOpenListenOverflow"]
        ):
            raise ValueError("unexpected Fast Open negotiation totals")


def check_combined(rows):
    width = rows[0]["streams"]
    for row in rows:
        if (
            width not in (4, 16)
            or row["streams"] != width
            or row["fast_leg"] != "exit"
            or row["fast_client"] is not bool(row["ws_mux"])
            or row["client_ports"] != 1 + row["ws_mux"]
            or row["exit"] != "socks-auth"
            or row["early"] is not False
        ):
            raise ValueError("unexpected combined profile")
        # 100 setup probes, one echo and 12 batches in two directions,
        # each with one probe and one transfer per worker.
        check_counts(row, 101 + 48 * width)
    return width


def check_percentiles(row, key, count):
    raw = sorted(row[key + "_samples_ms"])
    if len(raw) != count or not all(math.isfinite(v) and v > 0 for v in raw):
        raise ValueError("missing or invalid " + key + " samples")
    for q in (50, 95, 99):
        value = raw[math.ceil(q * len(raw) / 100) - 1]
        if value != row[key + "_ms"][f"p{q}"]:
            raise ValueError("inconsistent " + key + " percentile")


def check_h2(results, bounded, batches, hybrid, window):
    policies = set()
    long = batches == 360
    prereads = (256,)
    if window:
        prereads = (256, 2048)
    elif hybrid and batches == 4:
        prereads = (256, 4096)
    for r in results:
        h2 = r["layer"] == "h2"
        single = r.get("h2_single", False)
        split = r.get("h2_split", False)
        bound = r.get("h2_bound", 0)
        if (
            r.get("hybrid", False) is not (h2 and hybrid)
            or (h2 and hybrid and (not split or single or bound))
            or r["ws_mux"] or r["client_ports"] != 1 + int(split)
            or r["exit"] != "socks-auth" or r.get("fast_client", False)
            or bound not in (0, 4)
            or (bound and (not split or single))
            or (split and not (single or bound or hybrid))
            or (not h2 and (single or split or bound))
            or (window and not h2)
            or (h2 and r["preread_kib"] not in prereads)
            or (bounded and not split)
            or (long and (r["edge_loss"] != "0%" or (h2 and not split)))
        ):
            raise ValueError("unexpected HTTP/2 comparison profile")
        if h2:
            policies.add((single, split, bound, None if window else r["preread_kib"]))
        if long:
            for key in ("heartbeat", "bulk_heartbeat"):
                check_percentiles(r, key, 361)
            for sample in r["samples"]:
                for proc in ("nginx", "client", "core"):
                    if not (sample[proc]["fds"] > 0 and sample[proc]["rss_kib"] > 0):
                        raise ValueError("missing process sample")
    if not bounded and len(policies) != 1:
        raise ValueError("inconsistent HTTP/2 policies")


def complete(rows, order, batches, *, early_pair=False, fast_pair=False,
             combined=False, h2_pair=False, bounded=False, hybrid=False, window=False):
    results = [r for r in rows if "phase" not in r]
    if window:
        if batches != 4:
            raise ValueError("window comparison requires large transfers")
        hybrid = True
    if hybrid:
        if bounded:
            raise ValueError("conflicting pool policies")
        h2_pair = True
    if bounded:
        h2_pair = True
        # Original split-soak reports predate h2_bound. check_h2 also
        # requires explicit single-stream mode on an unbounded split arm.
        arms = [int(r.get("h2_bound", 0) == 4) for r in results]
    elif window:
        arms = [int(r["preread_kib"] == 2048) for r in results]
    elif h2_pair:
        arms = [int(r["layer"] == "h2") for r in results]
    else:
        arms = [r["ws_mux"] for r in results]
    if arms != order:
        raise ValueError("missing, extra or out-of-order trial")
    width = 4
    if combined or h2_pair:
        large = hybrid and batches == 4
        short = (batches == 12 or large) and order == [0, 1, 1, 0, 0, 1]
        if large:
            streams = results[0]["bulk_streams"]
            if streams not in (1, 4) or any(
                r["bulk_streams"] != streams or r["bulk_bytes"] != 32 * 1024**2
                or r["edge_loss"] != "0%" for r in results
            ):
                raise ValueError("inconsistent 32 MiB transfer")
        elif any("bulk_streams" in r or "bulk_bytes" in r for r in results):
            raise ValueError("unexpected large transfer")
        soak = h2_pair and batches == 360 and order == [0, 1]
        if (combined and h2_pair) or early_pair or fast_pair or not (short or soak):
            raise ValueError("expected three matched comparisons or one soak pair")
    if combined:
        width = check_combined(results)
    elif fast_pair:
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
    if h2_pair:
        check_h2(results, bounded, batches, hybrid, window)
    conditions = set()
    for r in results:
        conditions.add((r["exit_backlog"], r["edge_loss"], r["exit"]))
        if not (
            (r["layer"] == "websocket" or (h2_pair and r["layer"] == "h2"))
            and r["client"] == "xray"
            and r["exit"] in ("socks-auth", "http-auth")
            and r["streams"] == width
            and r["exit_edge"] is True
            and r["throttles"] == 0
            and r["mixed_count"] == 2 * width * batches
            and len(r["samples"]) == batches + 1
            and 50 < r["reuse_ms"]["p50"] < 100
        ):
            raise ValueError("inconsistent workload, edge delays or throttling")
        if batches == 60 or combined or h2_pair:
            check_percentiles(r, "mixed", r["mixed_count"])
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
            results[i : i + 2], key=lambda r: (
                r["ws_mux"], r.get("early", False), r.get("layer") == "h2", r.get("h2_bound", 0),
                r.get("preread_kib", 0),
            )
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
    mode.add_argument("--combined", action="store_true")
    mode.add_argument("--h2", action="store_true")
    mode.add_argument("--h2-long", action="store_true")
    mode.add_argument("--bound", action="store_true")
    mode.add_argument("--bound-long", action="store_true")
    mode.add_argument("--hybrid", action="store_true")
    mode.add_argument("--hybrid-long", action="store_true")
    mode.add_argument("--hybrid-large", action="store_true")
    mode.add_argument("--hybrid-window", action="store_true")
    args = parser.parse_args()
    try:
        rows = [
            json.loads(line)
            for path in args.files
            for line in path.read_text().splitlines()
        ]
        if args.hybrid_large or args.hybrid_window:
            trials = complete(rows, [0, 1, 1, 0, 0, 1], 4, hybrid=True, window=args.hybrid_window)
        elif args.h2_long or args.bound_long or args.hybrid_long:
            trials = complete(rows, [0, 1], 360, h2_pair=True, bounded=args.bound_long,
                              hybrid=args.hybrid_long)
        elif args.fast_long:
            trials = complete(rows, [1, 1], 360, fast_pair=True)
        elif args.early_long:
            trials = complete(rows, [1, 1], 360, early_pair=True)
        elif args.long:
            trials = complete(rows, [0, 1], 360)
        elif args.tail:
            trials = complete(rows, [0, 1], 60)
        else:
            trials = complete(rows, [0, 1, 1, 0, 0, 1], 12, combined=args.combined,
                              h2_pair=args.h2, bounded=args.bound, hybrid=args.hybrid)
        print(json.dumps(list(compare(trials)), indent=2))
    except (OSError, TypeError, KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
