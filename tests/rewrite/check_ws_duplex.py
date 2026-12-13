"""Check directional link settings, workload and timing in full VM serial logs."""
import argparse
import json
from pathlib import Path
from statistics import median

from bench_ws_direction import sequence
from check_ws_direction import rate
from check_ws_soak import SERVICES, durations, number, percentiles, require

ORDERS = (("fifo", "down", "fair", "both"), ("down", "both", "fifo", "fair"),
          ("both", "fair", "down", "fifo"), ("fair", "fifo", "both", "down"))


TOPOLOGIES = (("shared", "separate"), ("separate", "shared")) * 2


def links(stats, policy, loss=.0025):
    if policy in TOPOLOGIES[0]:
        require(set(stats) == ({"20:"} if policy == "shared" else {"20:", "30:"}), "netem lanes")
        for handle, q in stats.items():
            opts = q["options"]
            require(q["kind"] == "netem" and q["parent"] == "1:" + handle[0] and
                    opts["delay"]["delay"] == .02 and opts["loss-random"]["loss"] == .0025
                    and opts["rate"]["rate"] == 12500000, "wrong netem link")
        return
    require(set(stats) == {"20:", "21:", "22:", "30:", "31:", "32:"}, "queue set")
    for prefix in ("2", "3"):
        delay, shaper, leaf = (stats[prefix + str(n) + ":"] for n in range(3))
        opts = delay["options"]
        require(delay["kind"] == "netem" and delay["parent"] == "1:" + prefix and
                opts["delay"]["delay"] == .02 and opts.get("loss-random", {}).get("loss", 0) == loss,
                "wrong delay or loss")
        require(shaper["kind"] == "tbf" and shaper["parent"] == prefix + "0:1" and
                shaper["options"]["rate"] == 12500000 and
                abs(shaper["options"]["burst"] - 98304) <= 16, "wrong rate")
        opts = leaf["options"]
        host_limits = policy == "hostfq" and prefix == "3"
        require(leaf["parent"] == prefix + "1:1" and opts["limit"] == (10000 if host_limits else 1000),
                "wrong leaf")
        if (policy == "fifo" or (policy in ("down", "down-long", "fq", "hostfq") and prefix == "2")
                or (policy in ("up", "up-long") and prefix == "3")):
            require(leaf["kind"] == "pfifo", "wrong FIFO")
        elif policy in ("fq", "hostfq"):
            require(leaf["kind"] == "fq" and opts["flow_limit"] == (100 if host_limits else 1000)
                    and opts["buckets"] == 1024 and opts["quantum"] == 3028
                    and opts["initial_quantum"] == 15140 and "nopacing" not in opts, "wrong fq parameters")
        else:
            interval = 10000000 if policy in ("fair", "up-long", "down-long") else 100000
            require(leaf["kind"] == "fq_codel" and opts["flows"] == 1024 and
                    abs(opts["target"] - 5000) <= 1 and abs(opts["interval"] - interval) <= 1 and
                    opts["quantum"] == 1514, "wrong FQ settings")


def arm(rows, rep, policy, *, queue_policy=None, loss=.0025):
    head, first, *body, last, tail = rows
    require(head["rep"] == rep and head["policy"] == policy, "order")
    topology = policy in TOPOLOGIES[0]
    duration = 80 if topology else 128
    require(tail["verified"] == 177 and duration <= last["elapsed"] < duration + 40, "completion")
    links(head["before"], queue_policy or policy, loss)
    links(tail["after"], queue_policy or policy, loss)

    def diff(key, field):
        return tail["after"][key][field] - head["before"][key][field]

    if topology:
        for key in head["before"]:
            require(diff(key, "bytes") >= (64 if policy == "shared" else 32) * 2**20, "netem traffic")
    for prefix in (() if topology else ("2", "3")):
        require(diff(prefix+"2:", "bytes") >= 32 * 2**20, "incomplete lane")
        require(diff(prefix+"1:", "overlimits") > 0, "inactive limiter")
    beats = [r for r in body if "beat" in r]
    require([r["beat"] for r in beats] == list(range(duration)), "heartbeat sequence")
    require(all(number(r["ms"]) and r["ms"] > 0 for r in beats), "heartbeat delay")
    windows = sorted((r for r in body if "n" in r), key=lambda w: w["n"])
    require(len(windows) == 16, "missing window")
    for i, mode in enumerate(sequence(rep)):
        w = windows[i]
        require(w["n"] == i and w["mode"] == mode, "schedule")
        durations(w["short"], 10)
        durations(w["bulk"], len(mode.replace("idle", "")))
        q = w["queue"]
        require(449 <= q["start"] <= q["end"] < 500, "late sample")
        require(set(q["backlog"]) == set(head["before"]) and min(q["backlog"].values()) >= 0,
                "backlog")
    samples = [first["usage"], *(r["sample"] for r in beats), last["usage"]]
    cpu = sum(samples[-1][k][0] - samples[0][k][0] for k in SERVICES) / first["hz"]
    rss = max(sum(s[k][1] for k in SERVICES) for s in samples) * first["page"] / 2**20
    require(cpu > 0 and rss > 0, "resources")
    return dict(windows=windows, cpu=cpu, rss=rss, heart=[r["ms"] for r in beats],
                retrans=tail["retrans"], leafdrops=sum(diff(k, "drops") for k in head["before"] if k.endswith("2:")),
                parentdrops=sum(diff(k, "drops") for k in head["before"] if k.endswith("0:")))


def read(text, rep, topology=False):
    order = (TOPOLOGIES if topology else ORDERS)[rep]
    size = 100 if topology else 148
    mtu = "mtu 65536" if topology else "mtu 1500"
    lines = text.splitlines()
    require(lines.count("FINISHED") == lines.count(mtu) == 1 and "Traceback" not in text,
            "guest exit or MTU")
    rows = [json.loads(line) for line in lines[:lines.index("FINISHED")] if line.startswith("{")]
    require(len(rows) == len(order) * size, "row count")
    return {p: arm(rows[i*size:(i+1)*size], rep, p) for i, p in enumerate(order)}


def report(runs):
    require(len(runs) == 4, "guests")
    topology = "shared" in runs[0]
    period_ms = 5000 if topology else 8000
    for policy in (TOPOLOGIES[0] if topology else ORDERS[0]):
        keys = ("22:", "32:") if not topology else (("20:",) if policy == "shared" else ("20:", "30:"))
        arms = [run[policy] for run in runs]
        all_windows = [w for a in arms for w in a["windows"]]
        print(policy, "cpu", round(sum(a["cpu"] for a in arms), 2), "peakMiB", round(max(a["rss"] for a in arms), 2),
              "heart", percentiles([v for a in arms for v in a["heart"]]),
              "retrans/leafdrops/parentdrops", *[sum(a[k] for a in arms) for k in ("retrans", "leafdrops", "parentdrops")],
              "crossed", sum(any(t >= period_ms for _, t in w["bulk"]) for w in all_windows),
              "maxLag", max(l for w in all_windows for l, _ in w["short"]+w["bulk"]))
        print("mode shortP50/95/99/max slot500Median down up Qmedian(shared or up/down)")
        for mode in ("idle", "D", "U", "DU", "all"):
            windows = [w for w in all_windows if mode == "all" or w["mode"] == mode]
            print(mode, *percentiles([t for w in windows for _, t in w["short"]]),
                  round(median(w["short"][1][1] for w in windows), 3),
                  rate(windows, "D"), rate(windows, "U"),
                  *[median(w["queue"]["backlog"][k] for w in windows) for k in keys])
        for i, a in enumerate(arms):
            ws = [w for w in a["windows"] if w["mode"] == "DU"]
            print("DU", i, *percentiles([t for w in ws for _, t in w["short"]]), rate(ws, "D"), rate(ws, "U"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs=4, type=Path)
    parser.add_argument("--topology", action="store_true")
    args = parser.parse_args()
    report([read(p.read_text(), i, args.topology) for i, p in enumerate(args.logs)])
