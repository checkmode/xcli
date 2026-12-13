"""Verify demand-bound single-use SOCKS preparation and per-request authentication."""
import argparse
from pathlib import Path

from check_ws_fixed import paired, read, verify_exit
from check_ws_phases import report
from check_ws_soak import number, percentiles, require

POLICIES = ("base-off", "base-on", "warm-off", "warm-on")


def verify(row, policy, support):
    require(not support and policy in POLICIES, "unsupported arm")
    meter = row["counts"]
    require(set(meter) == set("HMSPFC") and all(type(n) is int and n >= 0 for n in meter.values()),
            "invalid counts")
    unused = row["expired"]
    require(type(unused) is int and unused >= 0, "invalid unused count")
    verify_exit(row, policy, False, unused=unused)
    if policy.startswith("warm"):
        require(meter["H"] + meter["M"] == 177 and 0 < meter["H"] < 177, "missing checkout")
        require(meter["P"] == meter["H"] + unused and 0 <= unused - meter["S"] <= 1,
                "unaccounted preparation")
        require(meter["F"] == meter["C"] == 0, "unexpected failure or injected fault")
    else:
        require(not any(meter.values()) and unused == 0, "control preparation")
    return dict(counts=meter, unused=unused)


def attach(windows, phases, trace):
    require(len(trace) == len(phases) == 160, "missing SOCKS timestamps")
    for w in windows:
        w["lead"] = []
        for i, (lag, total) in enumerate(w["short"]):
            seq = 10 * w["n"] + i
            sent, arrival = phases[seq]
            accept, hello, auth, connect, syn, poll = trace[seq]
            values = [accept, hello, auth, connect, arrival, total]
            require(all(number(x) for x in values) and values == sorted(values)
                    and lag <= sent < auth and type(syn) is int and syn >= 0,
                    "invalid preparation timing")
            w["lead"].append(round(sent - hello, 3))


def check(text, rep, *, client="cubic", verifier=verify):
    result = read(text, rep, False, attach, policies=POLICIES, verify=verifier, client=client)
    for p, arm in result.items():
        early = sum(t > 0 for w in arm["windows"] for t in w["lead"])
        require(early <= arm["counts"]["H"], "unexpected early greeting")
    return result


def summarize(runs):
    for p in POLICIES:
        arms = [run[p] for run in runs]
        print(p, "hit/miss/unused", [(a["counts"]["H"], a["counts"]["M"], a["unused"]) for a in arms])
        for label, indices in (("first", (0,)), ("second", (1,)), ("later", range(2, 10))):
            rows = [(w["short"][i][1], w["lead"][i]) for a in arms for w in a["windows"] for i in indices]
            print(p, label, "P50/P95/P99/max", *percentiles([t for t, _ in rows]),
                  "greeted before send", sum(lead > 0 for _, lead in rows), "of", len(rows))
        if p.startswith("warm"):
            for label, modes in (("idle", ("idle",)), ("with-transfer", ("D", "U", "DU"))):
                selection = [w for a in arms for w in a["windows"] if w["mode"] in modes]
                print(p, label, "first greeted before send", sum(w["lead"][0] > 0 for w in selection),
                      "of", len(selection), "first P50/P95/P99/max",
                      *percentiles([w["short"][0][1] for w in selection]))
    for control, candidate in (("base-off", "warm-on"), ("base-on", "warm-on"), ("base-off", "warm-off")):
        print(control, "to", candidate, "P50/95/99 reduction % by guest",
              [paired(r, control, candidate) for r in runs])
    report(runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=4, type=Path)
    args = parser.parse_args()
    summarize([check(log.read_text(), i) for i, log in enumerate(args.logs)])
