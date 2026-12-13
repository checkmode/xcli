"""Verify two independent Hysteria2 users under one bottleneck."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_flow import resources, check, latency, trial, LONG_VOLUME
from check_wave import SECOND, opens, recovery

SLOPE = ("slope", "slope-step", "slope-weak")
MARGIN = ("margin-step", "margin-far", "margin-weak", "margin-trace", "margin-steady")
LEASE = tuple(m.replace("margin-", "lease-") for m in MARGIN)
CROSS = ("cross-step", "cross-far", "cross-weak", "cross-trace")
CROSS_ORDER = "base elastic lease revoke revoke lease elastic base elastic base revoke lease".split()
WINDOW_TESTS = MARGIN+LEASE+CROSS
SHIFTED = MARGIN[:-1]+LEASE[:-1]+CROSS
TIMING = ("timing-shift", "timing-phase", "timing-sham")
SCHEDULES = {"early": (5.75, 25), "late": (6.25, 25), "near": (5.969, 25),
             "far": (6.031, 25), "normal": (6, 25), "sham": (6, 100)}
TIMING_PAIRS = dict(zip(TIMING, (("early", "late"), ("near", "far"), ("normal", "sham"))))
GUARD = ("guard-cut", "guard-clean", "guard-down")
SPLIT = ("split-step", "split-weak", "split-steady", "split-cut", "split-bulk")
LIGHT = ("light", "light-step", "light-weak")
SLOPE_ORDER = ("bounded", "slope", "slope", "bounded", "bounded", "slope")
DUET = ("duet", "duet-step")
DUET_ORDER = ("rapid", "pulse", "pulse", "rapid", "rapid", "pulse")
PROFILES = ("share", "share-weak", "share-step", "share-fixed")
CATCHUP = ("catchup", "catchup-weak", "catchup-step", "catchup-late")
CATCHUP_ORDER = ("balance", "catchup", "catchup", "balance", "balance", "catchup")
BALANCE = ("balance", "balance-weak", "balance-step", "balance-fixed", "balance-late")
BALANCE_ORDER = ("rapid", "balance", "balance", "rapid", "rapid", "balance")
ORDER = ("stock", "rapid", "rapid", "stock", "stock", "rapid")


def distribution(streams, offset=0):
    # Use only complete seconds while both transfers are still active,
    # skipping setup. Count verified 256 KiB chunks by delivery time.
    end = min(s[-2] for s in streams)//SECOND
    start = 1+offset//SECOND
    check(end > start, "too little overlap")
    buckets = [[sum(i*SECOND <= t < (i+1)*SECOND for t in s[2:-1]) for s in streams]
               for i in range(start, end)]
    jain = [(x+y)**2/(2*(x*x+y*y)) if x+y else None for x, y in buckets]
    active = [j for j in jain if j is not None]
    check(active, "no shared delivery")
    gap = max(b-a for s in streams for a, b in zip(s[1:-2], s[2:-1]))
    split = min(s[-2] for s in streams)
    remaining = sum(t > split for s in streams for t in s[2:-1])
    return dict(sum_elapsed_ms=round(sum(s[-1]-s[0] for s in streams)/1e6, 3),
                peer_finish_ms=[round(s[-1]/1e6, 3) for s in streams],
                tail_chunks=remaining, first_finish_ms=round(split/1e6, 3),
                max_gap_ms=round(gap/1e6, 3), chunks=buckets, median_jain=round(median(active), 4),
                worst_jain=round(min(active), 4), idle_seconds=jain.count(None),
                stalled_seconds=sum(min(v) == 0 for v in buckets),
                total_mbps=round(2*LONG_VOLUME*8*1000/max(s[-1] for s in streams), 3),
                finish_gap_ms=round(abs(streams[0][-1]-streams[1][-1])/1e6, 3))


def pair(data, profile, digest, arm):
    offset = 2*SECOND if profile.endswith("-late") else 0
    peers = data["peers"]
    check(len(peers) == 2, "missing peer")
    first = []
    results = []
    for i, row in enumerate(peers):
        check(row["actor"] == i and row["control"] == arm and row["digest"] == digest
              and row.get("compensation", True) is (not profile.endswith("-fixed")), "wrong shared profile")
        loss = "0.25%" if profile.endswith("-weak") else "0%"
        result = trial(row, loss, "cap", 1, 60, shared=True, download_offset=i*offset)
        if i == 0:
            usage = result["usage"]
        opened = opens(dict(row, changes=data["changes"]), not profile.endswith("-step"))
        first.extend(round((b-a)/1e6, 3) for a, b in row["fresh"])
        results.append(dict(first_ms=opened["first_ms"], max_lag_ms=opened["max_lag_ms"],
                            **{op: result[op]["mbps"] for op in "du"}))
    # Both observers sample the same three processes and the same queues.
    # Take one observer only. Never add the two views together.
    queues = peers[0]["queues"]
    check(all(q["bytes"] >= 2*LONG_VOLUME for q in queues.values()), "incomplete shared queues")
    return dict(control=arm, peers=results, first=first,
                cpu=usage["total_cpu_s"], peak=usage["sampled_peak_mib"],
                first_ms=latency(first), slow=sum(t>500 for t in first),
                drops={k: v["drops"] for k, v in queues.items()},
                **{op: distribution([p["events"][i]["streams"][0] for p in peers], offset if op == "d" else 0)
                   for i, op in enumerate("du")})


def light_trial(data, profile, digest, arm, *, reused=False, first_us=62500):
    """Measure the interactive peer independently of bulk throughput."""
    check(len(data["peers"]) == 2, "missing peer")
    bulk, peer = data["peers"]
    loss = "0.25%" if profile in ("light-weak", "split-weak", "margin-weak", "lease-weak", "cross-weak") else "0%"
    for i, r in enumerate((bulk, peer)):
        check(r["actor"] == i and r["control"] == arm and r["digest"] == digest
              and r.get("compensation", True) is True and "outbound" not in r, "wrong shared sender")
    result = trial(bulk, loss, "cap", 1, 60, shared=True)
    bulk_opens = opens(dict(bulk, changes=data["changes"]), profile in ("light", "light-weak", "split-steady", "margin-steady", "lease-steady"),
                       reused=reused, first_us=first_us, timing=SCHEDULES[data["timing"]] if profile in TIMING+SHIFTED else None)
    check(peer["width"] == peer["bytes_per_stream"] == peer["throttles"] == 0
          and peer["accepts"] == 145-int(reused) and peer["loss"] == loss and peer["rate"] == 60
          and peer["layer"] == "hysteria" and peer["cap_mbps"] == 100 and peer["exit_rtt_ms"] == 40
          and 40*SECOND <= peer["elapsed_ns"] < 41*SECOND and len(peer["events"]) == 2,
          "wrong interactive profile")
    resources(peer["resources"], 14, interval=1, names=("client", "core", "peer"))
    # Both processes observe the same resources and queues. Count them once.
    out = dict(control=arm, bulk_first=bulk_opens["first_ms"], usage=result["usage"],
               drops={k: v["drops"] for k, v in result["queues"].items()})
    for i, (op, key) in enumerate((("d", "fresh"), ("u", "upload_fresh"))):
        event = peer["events"][i]
        check(event["op"] == op and event["streams"] == [] and len(event["beats"]) == 80
              and len(peer[key]) == 72, "unexpected peer traffic")
        previous = 0
        beats = []
        for j, (a, b) in enumerate(event["beats"]):
            check(type(a) is int and type(b) is int and max(previous, j*250_000_000) <= a < b < 20*SECOND,
                  "invalid persistent echo")
            previous = b
            beats.append(round((b-a)/1e6, 3))
        chunks = bulk["events"][i]["streams"][0][2:-1]
        gaps = [(a, b) for a, b in zip(chunks, chunks[1:]) if b-a > 100_000_000]
        first, scheduled, active, idle, during = [], [], [], [], []
        for j, (a, b) in enumerate(peer[key]):
            due = 62_500_000+j*125_000_000 if j else first_us*1000
            check(type(a) is int and type(b) is int and due <= a < due+50_000_000 and a < b < 20*SECOND,
                  "invalid interactive open")
            ms = round((b-a)/1e6, 3)
            first.append(ms)
            scheduled.append(round((b-due)/1e6, 3))
            (active if a < chunks[-1] else idle).append(ms)
            if any(left <= a < right for left, right in gaps):
                during.append(ms)
        check(len(active) == 72 if op == "d" else active and idle, "missing overlap")
        out[op] = dict(mbps=result[op]["mbps"], first=first, scheduled=scheduled, heartbeat=beats,
                       active=active, idle=idle, during_gap=during, gaps=len(gaps),
                       first_ms=latency(first), active_ms=latency(active))
    return out


def light_comparison(rows, profile, digest):
    runs = [light_trial(row, profile, digest, arm) for row, arm in zip(rows, SLOPE_ORDER)]
    arms, gains = [], []
    for name in SLOPE_ORDER[:2]:
        group = [r for r in runs if r["control"] == name]
        arm = dict(control=name, cpu=median(r["usage"]["total_cpu_s"] for r in group),
                   peak=max(r["usage"]["sampled_peak_mib"] for r in group),
                   drops=sum(r["drops"]["40:"] for r in group))
        for op in "du":
            arm[op] = dict(mbps=median(r[op]["mbps"] for r in group),
                           gaps=sum(r[op]["gaps"] for r in group))
            for key in ("first", "scheduled", "heartbeat", "active", "idle", "during_gap"):
                times = [t for r in group for t in r[op][key]]
                arm[op][key] = dict(n=len(times), **latency(times))
        arms.append(arm)
    for i in range(0, 6, 2):
        a, b = sorted(runs[i:i+2], key=lambda r: r["control"] != "bounded")
        gains.append({op: dict(p95_reduction=round(100*(1-b[op]["first_ms"]["p95"]/a[op]["first_ms"]["p95"]), 2),
                               throughput_change=round(100*(b[op]["mbps"]/a[op]["mbps"]-1), 2))
                      for op in "du"})
    return dict(profile=profile, digest=digest, arms=arms, gain_pct=gains, runs=runs)


def split_trial(data, profile, digest, arm, *, reused=False, history=None, first_us=62500, weak_repeat=False):
    bulk = profile == "split-bulk"
    check(not reused or profile in CROSS, "invalid persistent comparison")
    expected = [75-int(reused), (75 if bulk else 145)-int(reused)]
    listeners, unused = data["listeners"], data["unused"]
    check(len(listeners) == len(unused) == 2
          and all(type(x) is int and x >= 0 for x in listeners+unused)
          and [a-u for a, u in zip(listeners, unused)] == expected, "wrong fixed exit counts")
    out = data["outbound"]
    stats = out["stats"]
    if profile in TIMING:
        check(data.get("timing") == arm, "unexpected timing arm")
    guarded = profile in GUARD
    policy = ("warm" if profile == "guard-clean" else "cut") if guarded else arm
    if profile in WINDOW_TESTS:
        check(data.get("margin") == arm, "incorrect margin order")
        if profile in SHIFTED:
            check(data["timing"] == ("far" if profile in ("margin-far", "lease-far", "cross-far") else "normal"), "incorrect offset")
    if profile in TIMING+WINDOW_TESTS:
        policy = "warm"
    group = arm if guarded else ("recovery" if arm != "stock" else None)
    if history is not None:
        check(history in ("join", "cadence", "follow", "forecast", "center") and profile in CROSS and arm == "lease"
              and "continuity" in data, "invalid history workload")
        group = history
    check(out.get("all_cut", False) is (profile == "guard-down"), "wrong fault injection")
    check(out["digest"] == digest and out["layer"] == "hysteria" and out["direct"] is False
          and out["brutal_mbps"] == 60 and out["exit_rtt_ms"] == 40 and out["soak"] == 0
          and out["reserve"] == policy and out["meter"] == ("stock" if arm == "stock" else "mapped")
          and out.get("group") == group, "wrong preparation mode")
    if arm == "stock":
        check(stats == {} and sum(unused) == 0, "unexpected preparation")
    else:
        check(set(stats) == {"hit", "miss", "stale", "prepared", "failed", "cut"}
              and all(type(n) is int and n >= 0 for n in stats.values())
              and stats["hit"]+stats["miss"] == sum(expected) and stats["failed"] == 0
              and stats["prepared"] == stats["hit"]+stats["stale"]
              and stats["stale"] == sum(unused), "unaccounted preparation")
        # Each of the eight independent slots cuts every tenth prepared socket.
        cut = stats["cut"]
        if profile == "guard-down":
            check(0 < cut == stats["stale"] == stats["prepared"] <= 32 and stats["hit"] == 0,
                  "unbounded or missing shutdown")
        else:
            check(0 < cut <= stats["stale"] and 0 <= stats["prepared"]-10*cut <= 72
                  if policy == "cut" else cut == 0, "wrong fault count")
    samples = {f"peer{i}": [round((b-a)/1e6, 3) for a, b in r["fresh"]]
               for i, r in enumerate(data["peers"])}
    if bulk:
        run = pair(data, "slope-step", digest, "bounded")
        cpu, peak = run["cpu"], run["peak"]
        rates = {op: run[op]["total_mbps"] for op in "du"}
    else:
        check(not weak_repeat or (profile in CROSS and history and "first_us" in data), "invalid weak repeat")
        run = light_trial(data, "cross-weak" if weak_repeat else profile, digest, "bounded",
                          reused=reused, first_us=first_us)
        cpu, peak = run["usage"]["total_cpu_s"], run["usage"]["sampled_peak_mib"]
        rates = {op: run[op]["mbps"] for op in "du"}
        samples.update(upload_active=run["u"]["active"], upload_idle=run["u"]["idle"],
                       echo_down=run["d"]["heartbeat"], echo_up=run["u"]["heartbeat"])
    return dict(arm=arm, samples=samples, rates=rates, cpu=cpu, peak=peak, drops=run["drops"],
                stats=stats, listeners=listeners, unused=unused)


def transition(row):
    rate, start, end = row["changes"][2]
    target = SCHEDULES[row["timing"]][0]
    for (_, begin, finish), second in zip(row["changes"][2:], (target, target+2)):
        check(finish <= round(second*SECOND)+10_000_000, "late timing change")
    observations = []
    for peer in row["peers"]:
        probes = peer["fresh"]
        # Use a common fixed window and select by measured start, independently of latency.
        window = range(43, 53)
        index = max(i for i in window if probes[i][0] < start)
        check(index < 52 and probes[index+1][0] > end, "ambiguous timing")
        def ms(i):
            return round((probes[i][1]-probes[i][0])/1e6, 3)
        peak = max(window, key=ms)
        # The persistent echo uses no new checkout. Pick the nearest
        # scheduled send without inspecting the observed round trip.
        beats = peer["events"][0]["beats"]
        j = round(target*4)
        echo_start, echo_end = beats[j]
        check(abs(echo_start-start) < 50_000_000, "late persistent control")
        observations.append(dict(echo_index=j, echo_ms=round((echo_end-echo_start)/1e6, 3),
                                 echo_offset_ms=round((echo_start-start)/1e6, 3),
                                 index=index, lead_ms=round((start-probes[index][0])/1e6, 3),
                                 before_ms=ms(index), after_ms=ms(index+1), fixed_ms=ms(47),
                                 peak_index=peak, peak_ms=ms(peak), crossed=probes[index][1] > end,
                                 window_ms=[ms(i) for i in window]))
    return dict(rate=rate, tc_ms=round((end-start)/1e6, 3), peers=observations)


def flight_evidence(row):
    """Use kernel snapshots and ACK callbacks on a common, relative time axis."""
    points, backlog = row["flight"], row["backlog"]
    check(abs(row["drift_ns"]) < 2_000_000 and len(points) > 50, "clock drift or sparse ACKs")
    prev = total = 0
    extended = row.get("lease_trial", False)
    # Xray 1b1647c Bandwidth.Bps uses binary multiples for "mbps".
    ceiling = 60*1024**2//8
    for point in points:
        check(len(point) == (9 if extended else 7), "bad trace width")
        stamp, acked, prior, cwnd, rate, base, smooth = point[:7]
        covered = (4*SECOND <= stamp <= 6500_000_000 or 8*SECOND <= stamp <= 10*SECOND
                   if extended else 5500_000_000 <= stamp <= 6500_000_000)
        check(all(type(n) is int and n >= 0 for n in (stamp, acked, prior, cwnd, rate, base, smooth))
              and prev < stamp and total <= acked and covered
              and rate > 0 and base > 0 and smooth > 0, "invalid ACK sample")
        wide = row["margin"] in ("base", "revoke")
        if extended:
            target, bank = point[7:]
            check(type(bank) is int and 0 <= bank <= SECOND and type(target) is int
                  and 0 < rate <= ceiling and target in (rate, ceiling*5//4), "invalid recovery credit")
            if target > rate:
                check(bank > 0 and rate == ceiling, "premium without credit")
                if row["margin"] in ("revoke", "lease"):
                    check(smooth-base < max(3_000_000, base//12), "overdue lease")
                wide = True
        span = base*1.25 if wide else min(base*1.25, base+2_000_000)
        check(abs(cwnd-rate*span/SECOND) <= 1, "flight cap disagrees with trial")
        prev, total = stamp, acked
    start = row["changes"][2][1]
    expected = [5900, 5960, 5980, *range(6010, 6301, 10)]
    check(len(backlog) == len(expected), "missing queue snapshots")
    prev = 0
    for due, (begin, end, size, count, drops) in zip(expected, backlog):
        check(all(type(n) is int and n >= 0 for n in (begin, end, size, count, drops))
              and prev <= begin and due*10**6 <= begin < end < (due+20)*10**6,
              "late or invalid queue snapshot")
        prev = end
    before = [p for p in points if start-100_000_000 <= p[0] < start]
    after = [p for p in points if start <= p[0] < start+300_000_000]
    check(len(before) >= 5 and len(after) >= 5 and before[-1][1] < after[-1][1], "missing change coverage")
    peak = max(backlog[3:], key=lambda p: p[2])
    extra = {}
    if extended:
        recovery = []
        for offset in (4, 8):
            samples = [p for p in points if offset*SECOND <= p[0] < (offset+2)*SECOND]
            check(len(samples) > 50 and samples[-1][0]-samples[0][0] > 1800_000_000, "short recovery")
            premium = [p for p in samples if p[7] > p[4]]
            recovery.append(dict(samples=len(samples), boosted=len(premium),
                last_boost_ms=round((premium[-1][0]-offset*SECOND)/1e6, 2) if premium else None,
                ack_mbps=round(8000*(samples[-1][1]-samples[0][1])/(samples[-1][0]-samples[0][0]), 3)))
        extra.update(recovery=recovery, boosted_before=sum(p[7] > p[4] for p in before), before=len(before))
    return dict(**extra, prior_bytes=median(p[2] for p in before), window_bytes=median(p[3] for p in before),
                pre_queue_bytes=median(p[2] for p in backlog[:3]), peak_queue_bytes=peak[2],
                peak_at_ms=round(((peak[0]+peak[1])/2-start)/1e6, 3),
                peak_rtt_ms=round(max(p[6] for p in after)/1e6, 3),
                peak_flight_bytes=max(p[2] for p in after), drops=backlog[-1][4]-backlog[0][4])


def upload_overlap(row):
    """Classify by send time only, before looking at echo latency."""
    bulk, peer = row["peers"]
    chunks = bulk["events"][1]["streams"][0][2:66]
    gaps = [(a, b) for a, b in zip(chunks, chunks[1:]) if b-a > 100_000_000]
    result = {}
    for key, sent in (("bulk", bulk["events"][1]["beats"]),
                      ("peer", peer["events"][1]["beats"]), ("fresh", peer["upload_fresh"])):
        groups = dict(inside=[], outside=[])
        for a, b in sent:
            if 250_000_000 <= a < chunks[-1]:
                bucket = "inside" if any(left <= a < right for left, right in gaps) else "outside"
                groups[bucket].append(round((b-a)/1e6, 3))
        result[key] = groups
    return result


def matched_opens(rows):
    # Compare at the same request index and policy across replicates.
    # Average repeated observations within a cell before differencing.
    cells = {}
    for row in rows:
        bulk, peer = row["peers"]
        chunks = bulk["events"][1]["streams"][0][2:66]
        for index, (a, b) in enumerate(peer["upload_fresh"]):
            if 250_000_000 <= a < chunks[-1]:
                gap = any(x <= a < y and y-x > 100_000_000 for x, y in zip(chunks, chunks[1:]))
                cells.setdefault((row["margin"], index), ([], []))[gap].append((b-a)/1e6)
    matches = []
    for (arm, index), (outside, inside) in sorted(cells.items()):
        if inside and outside:
            diff = sum(inside)/len(inside)-sum(outside)/len(outside)
            matches.append(dict(arm=arm, index=index, inside=len(inside), outside=len(outside),
                                delta_ms=round(diff, 3)))
    return dict(eligible_cells=len(cells), matched=matches)


def cross_effects(rows, runs):
    # Only contrast runs from the same four-arm block. Positive latency
    # differences mean more delay. Rate differences are in Mbps.
    for row, run in zip(rows, runs):
        stream = row["peers"][0]["events"][1]["streams"][0]
        chunks = stream[2:-1]
        run["overlap"] = upload_overlap(row)
        run["upload"] = dict(first16_ms=round(chunks[63]/1e6, 3),
                             rest_ms=round((chunks[-1]-chunks[63])/1e6, 3),
                             early_gap_ms=round(max(b-a for a, b in zip(chunks, chunks[1:64]))/1e6, 3))
        run["metrics"] = dict(download=run["rates"]["d"], upload=run["rates"]["u"],
                              first16=run["upload"]["first16_ms"],
                              rest=run["upload"]["rest_ms"],
                              bulk95=latency(run["samples"]["peer0"])["p95"],
                              peer95=latency(run["samples"]["peer1"])["p95"],
                              peer99=latency(run["samples"]["peer1"])["p99"],
                              echo=run["transition"]["peers"][1]["echo_ms"],
                              before=run["transition"]["peers"][1]["before_ms"])
    blocks = []
    for i in range(0, 12, 4):
        block = {r["arm"]: r["metrics"] for r in runs[i:i+4]}
        check(set(block) == {"base", "elastic", "revoke", "lease"}, "incomplete factorial block")
        effects = {}
        for key in block["base"]:
            base, elastic, revoke, lease = (block[name][key] for name in ("base", "elastic", "revoke", "lease"))
            effects[key] = dict(window=round(elastic-base, 3), window_with_revoke=round(lease-revoke, 3),
                                revoke=round(revoke-base, 3), revoke_with_window=round(lease-elastic, 3),
                                both=round(lease-base, 3), interaction=round(lease-revoke-elastic+base, 3))
        blocks.append(effects)
    return blocks


def split_comparison(rows, profile, digest):
    a, b = ("warm", "cut") if profile == "split-cut" else ("stock", "warm")
    if profile in GUARD:
        a, b = "recovery", "guard"
    if profile in TIMING:
        a, b = TIMING_PAIRS[profile]
    if profile in WINDOW_TESTS:
        a, b = "base", "lease" if profile in LEASE else "trim"
    order = CROSS_ORDER if profile in CROSS else (a, b, b, a, a, b)
    runs = [split_trial(row, profile, digest, arm) for row, arm in zip(rows, order)]
    if profile in TIMING+SHIFTED:
        for row, run in zip(rows, runs):
            run["transition"] = transition(row)
            if profile in ("margin-trace", "lease-trace", "cross-trace"):
                run["evidence"] = flight_evidence(row)
    arms, gains = [], []
    for arm in dict.fromkeys(order):
        group = [r for r in runs if r["arm"] == arm]
        times = {}
        for key in group[0]["samples"]:
            values = [t for r in group for t in r["samples"][key]]
            times[key] = dict(n=len(values), **latency(values))
        arms.append(dict(arm=arm, ms=times, peak=max(r["peak"] for r in group),
                         cpu=median(r["cpu"] for r in group),
                         mbps={op: median(r["rates"][op] for r in group) for op in "du"},
                         stats={k: sum(r["stats"][k] for r in group) for k in group[0]["stats"]},
                         listeners=[sum(r["listeners"][i] for r in group) for i in range(2)],
                         drops=sum(r["drops"]["40:"] for r in group)))
    if profile in CROSS:
        return dict(profile=profile, digest=digest, arms=arms, runs=runs, blocks=cross_effects(rows, runs),
                    opens_by_index=matched_opens(rows))
    for i in range(0, 6, 2):
        left, right = sorted(runs[i:i+2], key=lambda r: r["arm"] != a)
        def p95(r, k):
            return latency(r["samples"][k])["p95"]
        gains.append(dict(p95_reduction={k: round(100*(1-p95(right, k)/p95(left, k)), 2)
                                         for k in left["samples"]},
                          throughput_change={op: round(100*(right["rates"][op]/left["rates"][op]-1), 2)
                                             for op in "du"}))
    return dict(profile=profile, digest=digest, arms=arms, gain_pct=gains, runs=runs)


def compare(rows, profile, digest):
    check(profile in PROFILES+BALANCE+CATCHUP+DUET+SLOPE+LIGHT+SPLIT+GUARD+TIMING+WINDOW_TESTS and len(rows) == (12 if profile in CROSS else 6), "expected a complete series")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    check(all(("timing" in row) == (profile in TIMING+SHIFTED) for row in rows), "unexpected timing metadata")
    for row in rows:
        check(not {"continuity", "cumulative", "window", "offset_ns"}.intersection(row), "unexpected long run")
        check(row.get("cross_window", False) is (profile in CROSS), "unexpected factorial comparison")
        check(row.get("lease_trial", False) is (profile in LEASE+CROSS), "unexpected lease trial")
        check(("margin" in row) == (profile in WINDOW_TESTS), "unexpected flight metadata")
        check(all((key in row) == (profile in ("margin-trace", "lease-trace", "cross-trace")) for key in ("flight", "drift_ns", "backlog")),
              "unexpected flight trace")
    if profile in SPLIT+GUARD+TIMING+WINDOW_TESTS:
        return split_comparison(rows, profile, digest)
    check(all(not {"listeners", "unused", "outbound"}.intersection(row) for row in rows),
          "unexpected split exits")
    if profile in LIGHT:
        result = light_comparison(rows, profile, digest)
        if profile == "light-step":
            result["before_drop"] = before_drop(rows)
        return result
    order = BALANCE_ORDER if profile in BALANCE else ORDER
    if profile in CATCHUP:
        order = CATCHUP_ORDER
    if profile in DUET:
        order = DUET_ORDER
    if profile in SLOPE:
        order = SLOPE_ORDER
    runs = [pair(row, profile, digest, arm) for row, arm in zip(rows, order)]
    if profile in DUET:
        for run, row in zip(runs, rows):
            streams = [peer["events"][0]["streams"][0] for peer in row["peers"]]
            run["recovery"] = recovery(streams, row["changes"])
    arms, gains = [], []
    for name in order[:2]:
        group = [r for r in runs if r["control"] == name]
        arm = dict(control=name, first_ms=latency([v for r in group for v in r["first"]]),
                   peer_p95=[latency([v for r in group for v in r["first"][i:i+72]])["p95"]
                             for i in (0, 72)],
                   slow=sum(r["slow"] for r in group), drops=sum(r["drops"]["40:"] for r in group),
                   cpu=median(r["cpu"] for r in group), peak=max(r["peak"] for r in group))
        for op in "du":
            arm[op] = dict(total_mbps=median(r[op]["total_mbps"] for r in group),
                           sum_elapsed_ms=median(r[op]["sum_elapsed_ms"] for r in group),
                           peer_finish_ms=[median(r[op]["peer_finish_ms"][i] for r in group)
                                           for i in (0, 1)],
                           finish_gap_ms=median(r[op]["finish_gap_ms"] for r in group),
                           tail_chunks=median(r[op]["tail_chunks"] for r in group),
                           max_gap_ms=max(r[op]["max_gap_ms"] for r in group),
                           worst_jain=min(r[op]["worst_jain"] for r in group),
                           stalled_seconds=sum(r[op]["stalled_seconds"] for r in group),
                           seconds=sum(len(r[op]["chunks"]) for r in group))
        arms.append(arm)
    for i in range(0, 6, 2):
        a, b = sorted(runs[i:i+2], key=lambda r: r["control"] != order[0])
        gains.append(dict(p95_reduction=round(100*(1-b["first_ms"]["p95"]/a["first_ms"]["p95"]), 2),
                          sum_elapsed_change_ms=round(b["d"]["sum_elapsed_ms"]-a["d"]["sum_elapsed_ms"], 3),
                          peer_finish_change_ms=[round(y-x, 3) for x, y in zip(
                              a["d"]["peer_finish_ms"], b["d"]["peer_finish_ms"])],
                          **{op: round(100*(b[op]["total_mbps"]/a[op]["total_mbps"]-1), 2)
                             for op in "du"}))
    result = dict(profile=profile, digest=digest, arms=arms, gain_pct=gains, runs=runs)
    if profile == "slope-step":
        result["before_drop"] = before_drop(rows)
    return result


def before_drop(rows):
    """Retain both users' last two starts before each measured capacity cut."""
    out = []
    for row in rows:
        cuts = {}
        for rate, start, end in row["changes"][::2]:
            per_peer = []
            for peer in row["peers"]:
                samples = [(i+1, a, b) for i, (a, b) in enumerate(peer["fresh"]) if a < start][-2:]
                check(len(samples) == 2, "missing pre-drop samples")
                per_peer.append([dict(seq=i, ms=round((b-a)/1e6, 3), crossed=b > end)
                                 for i, a, b in samples])
            cuts[str(rate)] = per_peer
        out.append(cuts)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES+BALANCE+CATCHUP+DUET+SLOPE+LIGHT+SPLIT+GUARD+TIMING+WINDOW_TESTS)
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(line) for line in args.path.read_text().splitlines()],
                             args.profile, args.digest), indent=2))
