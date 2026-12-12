"""Check alternating WebSocket reuse / Hysteria2 probe trials."""
import argparse
import json
import math
from pathlib import Path
from statistics import median

from check_mixed import check_percentiles, complete

ORDER = ["ws", "hy2", "hy2", "ws", "ws", "hy2"]


def check_idle(row):
    tuned = row.get("quic_idle", "off") != "off"
    gaps = [35, 50] if tuned else [2, 18, 35]
    if "fast_leg" in row:
        gaps = [35]
    if (
        row["width"] != 4 or row["verified"] != 8 * len(gaps) or row["gate"]
        or row["edge_loss"] != "0%"
        or [t["gap"] for t in row["rounds"]] != gaps
    ):
        raise ValueError("invalid idle waves")
    for trial in row["rounds"]:
        for name in ("spike", "resume"):
            p = trial[name]
            check_percentiles(dict(wave_samples_ms=p["samples"], wave_ms=p), "wave", 4)
            if (trial["udp_" + name] > 0) != (row["dual"] == "hy2"):
                raise ValueError("unexpected UDP traffic during wave")
        if trial["udp_idle"] < 0 or (row["dual"] == "ws" and trial["udp_idle"]):
            raise ValueError("unexpected idle traffic")
        if tuned:
            packets = [item["udp"] for item in trial["idle"]]
            if packets != sorted(packets) or any(
                not 0 <= count <= trial["udp_idle"] for count in packets
            ):
                raise ValueError("inconsistent UDP counters")
        offsets = [t for t in (1, 8, 15, 17, 24, 31, 34, 44, 47, 49) if t < trial["gap"]]
        if [s["seconds"] for s in trial["idle"]] != offsets:
            raise ValueError("incomplete idle counters")


def check_fast(row, counters, count):
    expected = count if row["fast_client"] else 0
    if (
        counters["TCPFastOpenActive"] != expected
        or counters["TCPFastOpenPassive"] != expected
        or counters["TCPFastOpenActiveFail"] or counters["TCPFastOpenPassiveFail"]
        or counters["TCPFastOpenListenOverflow"]
    ):
        raise ValueError("unexpected post-idle Fast Open counters")


def check_recovery(rows):
    if len(rows) != 2 or rows[0]["quic_idle"] != "default":
        raise ValueError("expected recovery control and candidate")
    if any("fast_client" in row for row in rows):
        for index, row in enumerate(rows):
            if row["fast_client"] is not bool(index) or row["quic_idle"] != "default":
                raise ValueError("unexpected recovery Fast Open policy")
            check_fast(row, row["fast_resume"], 17)
    elif rows[1]["quic_idle"] not in ("keepalive", "short"):
        raise ValueError("unexpected recovery candidate")
    for name, row in zip(("control", "candidate"), rows):
        times = row["new_ms"]
        if len(times) != 16 or row["failures"] != times.count(None):
            raise ValueError("inconsistent recovery samples")
        if row["failures"]:
            raise ValueError(f"{name} failed {row['failures']} of 16 new operations")
        for ms in [row["cold_ms"], row["ws_control_ms"], *times]:
            if not math.isfinite(ms) or ms <= 0:
                raise ValueError("invalid recovery timing")
    return [r["new_ms"][0] for r in rows]


def validate(rows, idle=False, timeout=False, keepalive=False, short=False, fast=False):
    results = [r for r in rows if "phase" not in r]
    if fast:
        idle = True
        if len(results) != len(ORDER):
            raise ValueError("missing Fast Open comparisons")
        for row, arm in zip(results, ORDER):
            if (
                row["dual"] != "hy2" or row["fast_client"] is not (arm == "hy2")
                or row["fast_leg"] != "exit" or row["quic_idle"] != "default"
                or len(row["rounds"]) != 1
            ):
                raise ValueError("invalid idle Fast Open profile")
            check_fast(row, row["rounds"][0]["fast_resume"], 4)
    elif any("fast_leg" in row for row in results):
        raise ValueError("unexpected Fast Open profile")
    elif timeout or keepalive or short:
        idle = True
        treatment = "short" if short else "keepalive" if keepalive else "both"
        policies = ["default" if name == "ws" else treatment for name in ORDER]
        if [r["quic_idle"] for r in results] != policies or any(
            r["dual"] != "hy2" for r in results
        ):
            raise ValueError("unexpected QUIC timeout comparison")
    elif [r["dual"] for r in results] != ORDER or any(
        r.get("quic_idle", "off") != "off" for r in results
    ):
        raise ValueError("expected three alternating dual comparisons")
    for r in results:
        if (
            r["brutal_mbps"] != 60 or r["ws_mux"] != int(r["dual"] == "ws")
            or not r["exit_edge"] or r["exit_backlog"] != 128
            or r["early"] or r["throttles"]
        ):
            raise ValueError("unexpected dual profile")
        if idle:
            check_idle(r)
        elif (
            r["client_ports"] != 2 or r["exit"] != "socks-auth"
            or r["edge_loss"] not in ("0%", "0.25%")
            or (r["udp_packets"] > 0) != (r["dual"] == "hy2")
        ):
            raise ValueError("unexpected mixed transport")
        else:
            check_percentiles(r, "mixed", 96)
    if not idle:
        complete(results, [int(name == "ws") for name in ORDER], 12)
    return results


def comparisons(results, idle=False):
    for i in range(0, len(results), 2):
        base, candidate = sorted(
            results[i:i + 2],
            key=lambda r: (
                r["dual"] == "hy2", r.get("quic_idle") in ("both", "keepalive", "short"),
                r.get("fast_client", False),
            ),
        )
        if idle:
            yield {
                "cold_max_ms": [r["rounds"][0]["spike"]["p99"] for r in (base, candidate)],
                "resume_max_ms": {
                    str(t["gap"]): [t["resume"]["p99"], u["resume"]["p99"]]
                    for t, u in zip(base["rounds"], candidate["rounds"])
                },
                "idle_udp": [t["udp_idle"] for t in candidate["rounds"]],
            }
        else:
            yield {
                "p95_ms": [r["mixed_ms"]["p95"] for r in (base, candidate)],
                "bulk_ratio": {
                    k: round(median(candidate["mbps"][k]) / median(base["mbps"][k]), 4)
                    for k in ("d", "u")
                },
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--idle", action="store_true")
    mode.add_argument("--timeout", action="store_true")
    mode.add_argument("--keepalive", action="store_true")
    mode.add_argument("--short", action="store_true")
    mode.add_argument("--fast", action="store_true")
    mode.add_argument("--recovery", action="store_true")
    args = parser.parse_args()
    try:
        rows = [json.loads(line) for line in args.file.read_text().splitlines()]
        if args.recovery:
            print(json.dumps({"first_after_replacement_ms": check_recovery(rows)}))
            raise SystemExit(0)
        checked = validate(rows, args.idle, args.timeout, args.keepalive, args.short, args.fast)
        idle = args.idle or args.timeout or args.keepalive or args.short or args.fast
        print(json.dumps(list(comparisons(checked, idle)), indent=2))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
