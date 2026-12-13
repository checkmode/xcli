"""Compare interleaved senders with a common prepared SOCKS exit."""
import argparse
import json
from pathlib import Path
from statistics import median

from check_factor import continuous, difference, measure_arm
from check_flow import LONG_VOLUME, check, latency, summarize

PROFILES = ("step", "weak", "narrow", "fixed", "steady")
ARMS = ("stock", "rapid", "ledger")
SUSTAIN = tuple("sustain-"+a for a in (*ARMS, "bounded", "join", "cadence"))
JOIN = {f"join-{ms}": ms for ms in (20, 40, 60)}
ARRIVALS = {f"arrival-{rtt}-{offset}": (rtt, offset)
            for rtt, offset in ((20, 30000), (20, 62500), (40, 30000), (40, 62500), (40, 95000))}
JOIN_ORDER = ("recovery", "join", "join", "recovery", "recovery", "join")
RTTS = {"bounded-rtt20": 20, "bounded-rtt60": 60}
PAIRED = ("paired-step", "paired-steady", "paired-weak")
PAIR_ORDER = (("stock", "bounded"), ("bounded", "stock"), ("stock", "bounded"))
BOUNDED = tuple("bounded-"+p for p in PROFILES if p != "fixed") + tuple(RTTS)


def rotations(arms):
    return tuple(arms[-i:] + arms[:-i] for i in range(3))


ORDERS = rotations(ARMS)
NOMINAL = 60*2**20//8


def telemetry(row, profile):
    samples = row["trace"]
    drift = row["clock_drift_ns"]
    check(type(drift) is int and abs(drift) < 5_000_000, "clock drift")
    check(len(samples) >= 80 and -10**9 < samples[0][0] < 0 and
          15*10**9 < samples[-1][0] < 17*10**9, "incomplete send trace")
    ledger = row["control"] in ("ledger", "bounded") and profile != "fixed"
    limit = NOMINAL if profile == "fixed" or row["control"] == "rapid" else NOMINAL*5//4
    stamp, total, premium, peak, saved = -2*10**9, 0, 0, 0, 0
    for sample in samples:
        check(len(sample) == 6 and all(type(x) is int for x in sample), "bad sample")
        now, size, boosted, high, current, bank = sample
        check(now > stamp and size > total and 0 <= boosted-premium <= size-total, "bad counters")
        check(0 < current <= high <= limit and 0 <= bank <= (10**9 if ledger else 0), "bad bounds")
        check((boosted > premium) == (high > NOMINAL), "bad premium")
        stamp, total, premium = now, size, boosted
        peak, saved = max(peak, high), max(bank, saved)
    check(total >= LONG_VOLUME, "missing download")
    return dict(quic_bytes=total, premium_bytes=premium, peak_Bps=peak, bank_peak_ms=saved/1e6)


def verify_delay(row, result, delay):
    check(row["access_rtt_ms"] == delay, "unexpected access RTT")
    expected = delay + row["exit_rtt_ms"]
    for op in "du":
        check(expected-2 <= result[op]["idle_ms"]["p50"] <= expected+10,
              "idle echo does not confirm simulated path delay")


def join_comparison(rows, profile, digest):
    check((profile in JOIN or profile in ARRIVALS) and len(rows) == len(JOIN_ORDER), "incomplete pending comparison")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    exit_rtt, first_us = ARRIVALS.get(profile, (40, 62500))
    runs, pairs = [], []
    for row, policy in zip(rows, JOIN_ORDER):
        r = measure_arm(row, "step", 6, "bounded-warm", digest, group=policy,
                        exit_rtt=exit_rtt, first_us=first_us)
        verify_delay(row, r, JOIN.get(profile, 40))
        if profile in ARRIVALS:
            check(row.get("first_probe_us") == first_us and row["fresh"][0][0] < (first_us+5000)*1000,
                  "missed arrival window")
        r.update(policy=policy, sender=telemetry(row, "step"), probe_ms=r["windows"]["initial"]["first"][0])
        runs.append(r)
        if len(runs) % 2 == 0:
            pair = {p["policy"]: p for p in runs[-2:]}
            a, b = pair["recovery"], pair["join"]
            pairs.append(dict(**difference(a, b), saved_ms=round(a["probe_ms"]-b["probe_ms"], 3),
                              accepts_delta=b["exit"]["accepts"]-a["exit"]["accepts"]))
    arms = {}
    for policy in JOIN_ORDER[:2]:
        group = [r for r in runs if r["policy"] == policy]
        times = [t for r in group for w in r["windows"].values() for t in w["first"]]
        arms[policy] = dict(**summarize(group), first_ms=latency(times),
                            probes=[r["probe_ms"] for r in group],
                            hits=sum(r["exit"]["stats"]["hit"] for r in group),
                            stale=sum(r["exit"]["stats"]["stale"] for r in group),
                            accepts=sum(r["exit"]["accepts"] for r in group))
    return dict(profile=profile, digest=digest, arms=arms, pairs=pairs, runs=runs)


def compare(rows, profile, digest):
    bounded = profile in BOUNDED
    arms_order = ("rapid", "ledger", "bounded") if bounded else ARMS
    case = profile.removeprefix("bounded-") if bounded else profile
    orders = rotations(arms_order)
    if profile in PAIRED:
        orders = PAIR_ORDER
        arms_order = orders[0]
        case = profile.removeprefix("paired-")
    if profile in RTTS:
        case = "step"
    check(case in PROFILES and len(rows) == 3*len(arms_order), "expected three complete blocks")
    check(len(digest) == 64 and all(c in "0123456789abcdef" for c in digest), "bad digest")
    runs, contrasts = [], []
    for block, order in enumerate(orders):
        group = {}
        for i, arm in enumerate(order):
            row = rows[len(arms_order)*block+i]
            result = measure_arm(row, case, 6, arm+"-warm", digest)
            check(row.get("access_rtt_ms", 40) == RTTS.get(profile, 40), "wrong access delay")
            if profile in RTTS or profile in PAIRED:
                verify_delay(row, result, RTTS.get(profile, 40))
            result.update(sender=telemetry(row, case), arm=arm)
            runs.append(result)
            group[arm] = result
        contrasts.append({a: difference(group[a], group[arms_order[-1]]) for a in arms_order[:-1]})
    arms = {}
    for arm in arms_order:
        group = [r for r in runs if r["arm"] == arm]
        times = [t for r in group for w in r["windows"].values() for t in w["first"]]
        arms[arm] = dict(**summarize(group), first_ms=latency(times),
                         over_500=sum(t > 500 for t in times),
                         hits=sum(r["exit"]["stats"]["hit"] for r in group),
                         sender={k: median(r["sender"][k] for r in group) for k in group[0]["sender"]})
        if bounded or profile in PAIRED:
            arms[arm]["transitions"] = transitions([r for r in rows if r["control"] == arm])
    return dict(profile=profile, digest=digest, arms=arms, contrasts=contrasts, runs=runs)


def transitions(rows):
    """Describe the last scheduled open before each measured tc change."""
    groups = {}
    for row in rows:
        positions = {}
        for rate, start, end in row["changes"]:
            prior = max(i for i, (a, _) in enumerate(row["fresh"]) if a < start)
            positions[prior] = (str(rate)+"@"+str(prior+1), end)
        for i, (a, b) in enumerate(row["fresh"]):
            name, end = positions.get(i, ("other", None))
            samples = groups.setdefault(name, [])
            samples.append((round((b-a)/1e6, 3), end is not None and b > end))
    return {k: dict(count=len(v), first_ms=latency([t for t, _ in v]),
                    across=sum(done for _, done in v), over_245=sum(t > 245 for t, _ in v))
            for k, v in groups.items()}


def sustain(rows, profile, digest):
    check(profile in SUSTAIN, "wrong compensated profile")
    result = continuous(rows, profile, digest)
    result["transitions"] = transitions(rows)
    if profile in ("sustain-bounded", "sustain-join", "sustain-cadence"):
        probes = [[round((b-a)/1e6, 3) for a, b in r["fresh"][:2]] for r in rows]
        result.update(probes=probes, after_idle=[latency([v[i] for v in probes[1:]]) for i in range(2)],
                      repeated=[latency([v[i] for v in probes[2:]]) for i in range(2)])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES+SUSTAIN+BOUNDED+PAIRED+tuple(JOIN)+tuple(ARRIVALS))
    parser.add_argument("data", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    checker = sustain if args.profile in SUSTAIN else compare
    if args.profile in JOIN or args.profile in ARRIVALS:
        checker = join_comparison
    rows = [json.loads(s) for s in args.data.read_text().splitlines()]
    print(json.dumps(checker(rows, args.profile, args.digest), indent=2))
