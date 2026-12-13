"""Compare per-flow upload queues in paired offline guests with a fixed WS profile."""
import argparse
from pathlib import Path

from bench_ws_fixed import DOWNSTREAM, UPSTREAM
from check_ws_direction import rate
from check_ws_fixed import read
from check_ws_phases import report
from check_ws_reserve import attach
from check_ws_soak import percentiles, require
from check_ws_upload import attach_uploads, profile, verify_upload

QUEUES = {"fifo-on": "fifo", "flow-on": "up-long", "aqm-on": "up", "dual-on": "both"}


DOWN_QUEUES = {"fq-on": "fq", "fifo-on": "fifo", "downflow-on": "down-long", "downaqm-on": "down"}
LIMITS = {"hostfq-on": "hostfq", "fq-on": "fq"}


def verify_stock(row, policy, support):
    require(policy in QUEUES or policy in DOWN_QUEUES or policy in LIMITS, "unknown queue")
    return verify_upload(row, "base-on", support)


def leaf_counts(pair):
    start, end = pair
    drops = end["drops"] - start["drops"]
    require(drops >= 0, "negative drop count")
    if end["kind"] == "pfifo":
        require(not drops, "unexpected FIFO drop")
        return 0, 0
    if end["kind"] == "fq":
        require(start["kind"] == "fq" and end["flows"] > 0, "inactive fq")
        return drops, None
    flows = end["new_flow_count"] - start["new_flow_count"]
    require(start["kind"] == end["kind"] == "fq_codel" and flows > 0
            and start["ecn_mark"] == end["ecn_mark"] == 0
            and start["drop_overlimit"] == end["drop_overlimit"] == 0, "invalid flow queue")
    return drops, flows


def flow_limit_count(pair):
    start, end = pair
    if end["kind"] != "fq":
        return None
    n = end.get("flows_plimit", 0) - start.get("flows_plimit", 0)
    require(type(n) is int and 0 <= n <= end["drops"] - start["drops"], "bad flow limit count")
    return n


def check(text, rep, client, policies=UPSTREAM, queues=QUEUES):
    require(client in ("cubic", "bbr"), "unknown sender")
    arms = read(text, rep, False, attach, policies=policies, verify=verify_stock,
                client=client, queues=queues)
    for a in arms.values():
        require(all(t <= 0 for w in a["windows"] for t in w["lead"]), "early greeting")
        a["limit_drops"] = flow_limit_count(a["leaves"][1])
        a["leaf_stats"] = [leaf_counts(pair) for pair in a.pop("leaves")]
    return attach_uploads(arms)


def metrics(arm, modes):
    ws = [w for w in arm["windows"] if w["mode"] in modes]
    heart = [t for w in ws for t in arm["heart"][8*w["n"]:8*w["n"]+8]]
    return [rate(ws, "D"), rate(ws, "U"),
            percentiles([t for w in ws for _, t in w["short"]])[1], percentiles(heart)[1]]


def compare(runs, policies=UPSTREAM):
    for label, modes in (("duplex", ("DU",)), ("all", ("idle", "D", "U", "DU"))):
        for p in policies:
            values = [metrics(r[p], modes) for r in runs]
            beats = [t for run in runs for w in run[p]["windows"] if w["mode"] in modes
                     for t in run[p]["heart"][8*w["n"]:8*w["n"]+8]]
            print(p, label, "pooled heart P50/P95/P99/max", *percentiles(beats))
            print(p, label, "download/upload/short95/heart95", values)
            if p != policies[0]:
                diffs = [[round(100 * (y/x - 1), 2)
                          for x, y in zip(metrics(r[policies[0]], modes), row)]
                         for r, row in zip(runs, values)]
                print(p, label, "change %", diffs)
    for p in policies:
        if runs[0][p]["limit_drops"] is not None:
            print(p, "down per-flow drops by guest", [r[p]["limit_drops"] for r in runs])
        for i, name in enumerate(("up", "down")):
            print(p, name, "leaf drops/activations",
                  *[sum(c) if None not in c else "n/a" for c in zip(*(r[p]["leaf_stats"][i] for r in runs))])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=("cubic", "bbr"))
    parser.add_argument("logs", nargs=4, type=Path)
    parser.add_argument("--experiment", choices=("upstream", "downstream", "limits"), default="upstream")
    args = parser.parse_args()
    policies, queues = {"upstream": (UPSTREAM, QUEUES), "downstream": (DOWNSTREAM, DOWN_QUEUES),
                        "limits": (tuple(LIMITS), LIMITS)}[args.experiment]
    runs = [check(p.read_text(), i, args.client, policies, queues) for i, p in enumerate(args.logs)]
    compare(runs, policies)
    profile(runs, policies)
    report(runs)
