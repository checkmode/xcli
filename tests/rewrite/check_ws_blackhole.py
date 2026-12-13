"""Check diskless trials that selectively lose expanded SOCKS SYNs."""
import argparse
from functools import partial
from pathlib import Path

from check_ws_fixed import paired, read, report, samples, verify_exit
from check_ws_soak import percentiles, require
from check_ws_trace import attach

POLICIES = ("base-on", "fast-on")
GUARD = ("fast-on", "fast-guard-on")


def fault(group, policy, ext):
    # Verify and remove only the fault lane before normal access validation.
    start = group[0]["before"].pop("50:")
    end = group[-1]["after"].pop("50:")
    for q in (start, end):
        require(q["kind"] == "netem" and q["handle"] == "50:" and q["parent"] == "1:5"
                and q["options"] == {"limit": 1000, "loss-random": {"loss": 1, "correlation": 0},
                                     "ecn": False, "gap": 0}
                and q["bytes"] == q["packets"] == q["backlog"] == q["qlen"] == 0,
                "invalid fault queue")
    for row in group:
        if "queue" in row:
            require(row["queue"]["backlog"].pop("50:") == 0, "unexpected fault backlog")
    drops = end["drops"]
    require(start["drops"] == 0 and type(drops) is int and 0 <= drops <= ext["TCPSynRetrans"],
            "fault loss inconsistent with SYN retransmissions")
    if policy == "fast-guard-on":
        require(0 < drops <= 177, "missing guarded loss")
    elif policy == "fast-on":
        # The guest socket cache can carry the cookie into the second arm.
        require(drops in (176, 177), "unexpected number of lost SYNs")
    else:
        require(drops == 0, "fault attribution")
    return dict(blocked=drops)


def check(text, rep, mode="blackhole"):
    blocked = mode != "guard"
    return read(text, rep, True, attach, policies=POLICIES if mode == "blackhole" else GUARD,
                verify=partial(verify_exit, blocked=blocked), fault=fault if blocked else None)


def summarize(runs):
    policies = tuple(runs[0])
    for policy in policies:
        arms = [r[policy] for r in runs]
        traces = [t for a in arms for w in a["windows"] for t in w["trace"]]
        print(policy, "blocked", [a.get("blocked") for a in arms], "syn", [a["syn"] for a in arms],
              "cold", [a["cold"] for a in arms],
              "above1s", [sum(t > 1000 for t in samples(r, policy)) for r in runs],
              "pending exit at 750ms", sum(bool(p and p[2]) for _, _, p in traces),
              "before accept", percentiles([t[1] for t, _, _ in traces]))
        total = [t for r in runs for t in samples(r, policy)] + [a["cold"] for a in arms]
        print(policy, "including initial session", len(total), "P50/95/99/max", percentiles(total),
              "over1s", sum(t > 1000 for t in total))
        for n in (0, 15):
            print(policy, "window", n, "P50/95/99/max",
                  percentiles([p[3] for a in arms for p in a["windows"][n]["parts"]]))
    print("reduction %", [paired(r, *policies) for r in runs])
    report(runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=4, type=Path)
    parser.add_argument("--mode", choices=("blackhole", "guardloss", "guard"), default="blackhole")
    args = parser.parse_args()
    summarize([check(path.read_text(), rep, args.mode) for rep, path in enumerate(args.logs)])
