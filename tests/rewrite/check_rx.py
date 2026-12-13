"""Audit stream credit changes and link them to paired interactive requests."""
import argparse
import json
from pathlib import Path

from check_dualrun import audit
from check_matched_upload import matched, samples
from check_share import check, latency

ORDER = "base fixed adaptive fixed adaptive base adaptive base fixed".split()
EARLY_ORDER = "base adaptive early adaptive early base early base adaptive".split()
DETAIL = ("updates", "early", "startup_low")
FIELDS = "initial advances low minimum late deep largest trigger promoted final".split()
KIB = 1024
MIB = KIB*KIB


def observation(row, mode, *, detail=False):
    kib = 8192 if mode in ("base", "glide", "restore", "step") else 704
    raw = row["credit"]
    check(row["rx_mode"] == mode and row["stream_kib"] == kib, "wrong credit arm")
    fields = FIELDS+list(DETAIL) if detail else FIELDS
    check(len(raw) == len(fields) and all(type(n) is int and n >= 0 for n in raw), "invalid credit counters")
    initial, advances, low, minimum, late, deep, largest, trigger, promoted, final = raw[:len(FIELDS)]
    check(initial == kib*KIB and 0 < advances <= 65*MIB and low <= advances and minimum <= initial
          and bool(low) == (minimum < 64*KIB), "credit accounting")
    check(deep <= late and bool(late) == bool(largest) and bool(deep) == (largest >= 128*KIB)
          and bool(deep) == bool(trigger) and max(largest, trigger) < 64*MIB, "late offset accounting")
    check(not trigger or trigger >= 128*KIB, "impossible trigger")
    check(not promoted or (mode in ("adaptive", "early", "glide", "restore", "step") and 0 < trigger <= promoted < 64*MIB), "invalid promotion")
    if mode in ("glide", "restore", "step"):
        if mode == "restore":
            check(promoted == trigger, "restore must follow the first deep frame immediately")
        else:
            check(not promoted or promoted >= initial-528*KIB, "premature large refill")
        target = 896*KIB if mode == "step" else initial
        check(final == (target if promoted else 704*KIB), "wrong refill target")
    else:
        check(final == (2048*KIB if promoted else initial), "unexplained receive window")
    if detail:
        updates, early, startup_low = raw[len(FIELDS):]
        check(0 < updates <= advances and early <= updates and startup_low <= low, "update counts")
        check(early <= 187 and (not early or mode == "early"), "unexpected early credit")
        if mode == "early" and (not promoted or promoted > initial):
            check(early > 0, "missing early updates")
    return dict(zip(fields, raw))


def compare(rows, profile, digest, partial=False, *, verify_build=False, early=False, glide=False, restore=False):
    check(sum((early, glide, restore, verify_build)) <= 1, "conflicting comparisons")
    detail = early or glide or restore
    if restore:
        candidate, reference = "restore", "glide"
        order = "base glide restore glide restore base restore base glide".split()
    elif detail:
        candidate, reference = ("glide" if glide else "early"), "adaptive"
        order = [candidate if arm == "early" else arm for arm in EARLY_ORDER]
    else:
        candidate, reference, order = "adaptive", "fixed", ORDER
    expected = 12 if verify_build else 36
    check(profile in ("clean", "weak"), "unknown profile")
    check(len(rows) == expected or (partial and 0 < len(rows) < expected), "incomplete rotations")
    runs, rotations, seen = [], [], set()
    for i, mode in enumerate(order):
        block = rows[i*4:i*4+4]
        if not block:
            break
        traces = [observation(row, mode, detail=detail) for row in block]
        for row in block:
            for peer in row["peers"]:
                for field in ("fresh", "upload_fresh"):
                    if peer.get(field):
                        key = tuple(map(tuple, peer[field]))
                        check(key not in seen, "duplicate request series")
                        seen.add(key)
        run = audit(block, "cadence", digest, partial, repeat_us=30000, weak=profile == "weak")
        rates = {}
        for j, op in enumerate("du"):
            total = sum(row["peers"][0]["events"][j]["streams"][0][-1] for row in block)
            rates[op] = round(len(block)*64*MIB*8000/total, 4)
        beats = [(b-a)/1e6 for row in block for a,b in row["peers"][1]["events"][1]["beats"][:20]]
        run.update(mode=mode, traces=traces, rates=rates, prefix_echo=latency(beats))
        if detail:
            # Include launch through the first chunk, then use disjoint
            # chunk ranges and report the final application ack separately.
            run["segments_ms"] = []
            for row in block:
                stream = row["peers"][0]["events"][1]["streams"][0]
                points = [0]+[stream[1+j] for j in (8, 16, 32, 64, 256)]+[stream[-1]]
                run["segments_ms"].append([round((b-a)/1e6, 4) for a,b in zip(points, points[1:])])
        runs.append(run)
        if i % 3 == 2 and run["complete"]:
            positions = {order[j]: samples(rows[4*j:4*j+4]) for j in range(i-2, i+1)}
            by_mode = {r["mode"]: r for r in runs[-3:]}
            triplet = {}
            for ref in ("base", reference):
                pair = matched(positions[ref], positions[candidate])
                for side, name in (("reference", ref), ("candidate", candidate)):
                    original = by_mode[name]["summary"]["latency"]["upload_active"]
                    check(all(original[q] == pair["active"][side][q] for q in ("n","p50","p95","p99")),
                          "active distribution mismatch")
                pair["rate_change_pct"] = {op: round(100*(by_mode[candidate]["rates"][op] /
                                                         by_mode[ref]["rates"][op]-1), 3) for op in "du"}
                triplet[ref] = pair
            rotations.append(triplet)
    return dict(profile=profile, digest=digest, complete=len(rotations) == 3,
                build_verified=verify_build and len(rows) == 12, runs=runs, rotations=rotations)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--verify-build", action="store_true", help="check one separate build rotation only")
    parser.add_argument("--early", action="store_true", help="compare startup update thresholds")
    parser.add_argument("--glide", action="store_true", help="compare initial and refill credit")
    parser.add_argument("--restore", action="store_true", help="restore normal refill on deep reordering")
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(s) for s in args.path.read_text().splitlines()],
                             args.profile, args.digest, args.partial, verify_build=args.verify_build, early=args.early, glide=args.glide, restore=args.restore), indent=2))
