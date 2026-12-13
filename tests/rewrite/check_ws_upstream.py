"""Compare per-flow upload queues in paired offline guests with a fixed WS profile."""
import argparse
from pathlib import Path

from bench_ws_fixed import UPSTREAM
from check_ws_direction import rate
from check_ws_fixed import read
from check_ws_phases import report
from check_ws_reserve import attach
from check_ws_soak import percentiles, require
from check_ws_upload import attach_uploads, profile, verify_upload

QUEUES = {"fifo-on": "fifo", "flow-on": "up-long", "aqm-on": "up", "dual-on": "both"}


def verify_stock(row, policy, support):
    require(policy in QUEUES, "unknown queue")
    return verify_upload(row, "base-on", support)


def leaf_counts(pair):
    start, end = pair
    drops = end["drops"] - start["drops"]
    require(drops >= 0, "negative drop count")
    if end["kind"] == "pfifo":
        require(not drops, "unexpected FIFO drop")
        return 0, 0
    flows = end["new_flow_count"] - start["new_flow_count"]
    require(start["kind"] == end["kind"] == "fq_codel" and flows > 0
            and start["ecn_mark"] == end["ecn_mark"] == 0
            and start["drop_overlimit"] == end["drop_overlimit"] == 0, "invalid flow queue")
    return drops, flows


def check(text, rep, client):
    require(client in ("cubic", "bbr"), "unknown sender")
    arms = read(text, rep, False, attach, policies=UPSTREAM, verify=verify_stock,
                client=client, queues=QUEUES)
    for a in arms.values():
        require(all(t <= 0 for w in a["windows"] for t in w["lead"]), "early greeting")
        a["leaf_stats"] = [leaf_counts(pair) for pair in a.pop("leaves")]
    return attach_uploads(arms)


def metrics(arm, modes):
    ws = [w for w in arm["windows"] if w["mode"] in modes]
    heart = [t for w in ws for t in arm["heart"][8*w["n"]:8*w["n"]+8]]
    return [rate(ws, "D"), rate(ws, "U"),
            percentiles([t for w in ws for _, t in w["short"]])[1], percentiles(heart)[1]]


def compare(runs):
    for label, modes in (("duplex", ("DU",)), ("all", ("idle", "D", "U", "DU"))):
        for p in UPSTREAM:
            values = [metrics(r[p], modes) for r in runs]
            beats = [t for run in runs for w in run[p]["windows"] if w["mode"] in modes
                     for t in run[p]["heart"][8*w["n"]:8*w["n"]+8]]
            print(p, label, "pooled heart P50/P95/P99/max", *percentiles(beats))
            print(p, label, "download/upload/short95/heart95", values)
            if p != UPSTREAM[0]:
                diffs = [[round(100 * (y/x - 1), 2)
                          for x, y in zip(metrics(r[UPSTREAM[0]], modes), row)]
                         for r, row in zip(runs, values)]
                print(p, label, "change %", diffs)
    for p in UPSTREAM:
        for i, name in enumerate(("up", "down")):
            print(p, name, "leaf drops/activations",
                  *[sum(c) for c in zip(*(r[p]["leaf_stats"][i] for r in runs))])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=("cubic", "bbr"))
    parser.add_argument("logs", nargs=4, type=Path)
    args = parser.parse_args()
    runs = [check(p.read_text(), i, args.client) for i, p in enumerate(args.logs)]
    compare(runs)
    profile(runs, UPSTREAM)
    report(runs)
