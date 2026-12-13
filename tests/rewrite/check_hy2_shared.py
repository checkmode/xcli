"""Validate single-listener HY2 evidence, reporting each RTT separately."""
import argparse
import json
import random
import re
from pathlib import Path
from check_hy2_fair import checked_probes, measure, pct, require
from hy2_shared import ARMS, BASELINE, CADENCE, SINGLE, CEILINGS, SCENARIOS, plan


def single_metrics(row):
    a, b = row["marks"]
    require(not b and len(a) == 192 and a == sorted(a) and 0 < a[0] < a[-1] < 60)
    results = checked_probes(row, clients=1)
    return dict(rate=192*65536*8/1e6/a[-1], results=results, cpu=sum(row["cpu"]),
                rss=row["peak"]/2**20, drops=row["drops"][1],
                stall=max(y-x for x,y in zip([0]+a, a)))


def load(log, rep, arms=ARMS, scenarios=SCENARIOS):
    lines = log.splitlines()
    require(lines.count("FINISHED") == 1 and "Traceback" not in log and "Exception" not in log)
    rows = [json.loads(line) for line in lines[:lines.index("FINISHED")] if line.startswith("{")]
    require(len(rows) == len(scenarios) * len(arms))
    for r, (scenario, arm) in zip(rows, plan(rep, arms, scenarios), strict=True):
        require((r["profile"], r["arm"], r["rep"]) == (scenario, arm, rep))
        require((tuple(r["rtt"]), r["loss"]) == scenarios[scenario])
        require(r["listeners"] == 1 and r["wait"] is False and r["seed"] == 20261214 + rep)
        require(r["mode"] == ("off" if arm == "stock" else "both"))
        if arms in (CADENCE, BASELINE):
            require(r["restore"] == (0 if scenario == "steady" else 4))
            require(r["clients"] == (1 if scenarios is SINGLE else 2))
        if r["loss"]:
            require(len(r["admitted"]) == len(r["injected"]) == 2)
            for d, n in enumerate(r["admitted"]):
                require(0 < n < 1000000)
                rng = random.Random(r["seed"]*2 + d)
                require(r["injected"][d] == sum(rng.random() < r["loss"] for _ in range(n)))
        else:
            require("admitted" not in r and "injected" not in r)
        r["metrics"] = single_metrics(r) if scenarios is SINGLE else measure(r)
    return rows


def delivery_phase(marks):
    """Count complete in-order 64 KiB blocks, including blocks at the boundary."""
    return [sum(t <= cut for t in marks) / 16 for cut in (1, 4, 4.5)] + [marks[-1]]


def active_prefix(rows):
    """Every included dispatch precedes the first completion in every trial."""
    stop = min(5, *(m[-1] for r in rows for m in r["marks"] if m))
    for i in range(40):
        if any(i / 8 + p[i][0] / 1000 >= stop for r in rows for p in r["probes"]):
            return i
    return 40


def matched(rows, scenario, index):
    subset = [r for r in rows if r["profile"] == scenario]
    n = active_prefix(subset)
    require(n > 0)
    series = {}
    for arm in BASELINE:
        selected = [r for r in subset if r["arm"] == arm]
        require([r["rep"] for r in selected] == [0, 1, 2])
        values = [r["probes"][index][:n] for r in selected]
        series[arm] = [(pct([d+t for d,t,_ in v if not isinstance(t,str)], 95),
                        sum(isinstance(t,str) for _,t,_ in v)) for v in values]
    return n, series


def report(rows, arms=ARMS, scenarios=SCENARIOS):
    hashes = rows[0]["hashes"]
    require(set(hashes) == (set(arms) | {"stock"}) and len(set(hashes.values())) == len(hashes))
    require(all(re.fullmatch("[0-9a-f]{64}", v) for v in hashes.values()))
    require(all(r["hashes"] == hashes for r in rows))
    require(len({tuple(map(tuple, r["marks"])) for r in rows}) == 36)
    print(hashes)
    print("max lag99", max(r["lag99_ms"] for r in rows),
          "max dispatch", max(t[0] for r in rows for user in r["probes"] for t in user))
    for scenario, (rtt, _) in scenarios.items():
        near = int(rtt[0] > rtt[1])
        if arms == BASELINE:
            for index in ((0,) if scenarios is SINGLE else (near, 1-near)):
                n, series = matched(rows, scenario, index)
                print(scenario, index, "active starts", n, "P95 and failures", series)
                for candidate in BASELINE[1:]:
                    paired = zip(series["stock"], series[candidate], strict=True)
                    reduction = [round(100*(1-b/a), 2) if not (x or y) else None
                                 for (a,x), (b,y) in paired]
                    print(scenario, index, candidate, "P95 reduction %", reduction)
        for arm in arms:
            group = [r for r in rows if r["profile"] == scenario and r["arm"] == arm]
            require([r["rep"] for r in group] == [0, 1, 2])
            metrics = [r["metrics"] for r in group]
            rates = [m["rate"] for m in metrics]
            print(scenario, arm, "Mbps", round(len(rates)/sum(1/v for v in rates), 3),
                  "near share %", [round(100*(1-m["share"] if near else m["share"]), 1)
                                   for m in metrics if "share" in m],
                  "stall ms", round(1000*max(m["stall"] for m in metrics), 1),
                  "cpu", round(sum(m["cpu"] for m in metrics), 2),
                  "rss", round(max(m["rss"] for m in metrics), 2), "drops", sum(m["drops"] for m in metrics))
            if arms in (CADENCE, BASELINE):
                print("rates", [round(v, 3) for v in rates])
            if arms == BASELINE and scenarios is SINGLE and scenario != "steady":
                phases = [delivery_phase(r["marks"][0]) for r in group]
                print("delivered MiB at 1/4/4.5 s and finish s", phases,
                      "mean", [round(sum(v)/3, 4) for v in zip(*phases)])
            if scenarios is SINGLE:
                # Same fixed time range across strategies. Avoid counting idle
                # probes after a fast download as loaded requests.
                common = min(5, min(r["marks"][0][-1] for r in rows if r["profile"] == scenario))
                n = int(common*8)
                loaded = [delay+t for r in group for delay,t,_ in r["probes"][0][:n]
                          if not isinstance(t, str)]
                print("common active", n, "P95", pct(loaded,95), "fail", 3*n-len(loaded))
            for i in ((0,) if scenarios is SINGLE else (near, 1-near)):
                results = [m["results"][i] for m in metrics]
                values = [x for v in results for x in v["ok"]]
                print(rtt[i], "P50/95/99", *[pct(values, p) for p in (50, 95, 99)],
                      "fail", 120-len(values), "above500", sum(t > 500 for t in values),
                      "P95 by rep", [v["p95"] for v in results])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs=3)
    kinds = parser.add_mutually_exclusive_group()
    kinds.add_argument("--ceilings", action="store_true")
    kinds.add_argument("--cadence", action="store_true")
    kinds.add_argument("--single", action="store_true")
    parser.add_argument("--baseline", action="store_true",
                        help="compare stock, bounded and ceiling, optionally with --single")
    args = parser.parse_args()
    if args.baseline and (args.cadence or args.ceilings):
        parser.error("--baseline only supports --single")
    arms = CADENCE if args.cadence or args.single else CEILINGS if args.ceilings else ARMS
    if args.baseline:
        arms = BASELINE
    scenarios = SINGLE if args.single else SCENARIOS
    report([r for i,p in enumerate(args.logs) for r in load(p.read_text(), i, arms, scenarios)], arms, scenarios)
