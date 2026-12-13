"""Audit stream credit changes and link them to paired interactive requests."""
import argparse
import json
from pathlib import Path

from check_dualrun import audit
from check_matched_upload import matched, samples
from check_share import check, latency

ORDER = "base fixed adaptive fixed adaptive base adaptive base fixed".split()
FIELDS = "initial advances low minimum late deep largest trigger promoted final".split()
KIB = 1024
MIB = KIB*KIB


def observation(row, mode):
    kib = 8192 if mode == "base" else 704
    raw = row["credit"]
    check(row["rx_mode"] == mode and row["stream_kib"] == kib, "wrong credit arm")
    check(len(raw) == len(FIELDS) and all(type(n) is int and n >= 0 for n in raw), "invalid credit counters")
    initial, advances, low, minimum, late, deep, largest, trigger, promoted, final = raw
    check(initial == kib*KIB and 0 < advances <= 65*MIB and low <= advances and minimum <= initial
          and bool(low) == (minimum < 64*KIB), "credit accounting")
    check(deep <= late and bool(late) == bool(largest) and bool(deep) == (largest >= 128*KIB)
          and bool(deep) == bool(trigger) and max(largest, trigger) < 64*MIB, "late offset accounting")
    check(not trigger or trigger >= 128*KIB, "impossible trigger")
    check(not promoted or (mode == "adaptive" and 0 < trigger <= promoted < 64*MIB), "invalid promotion")
    check(final == (2048*KIB if promoted else initial), "unexplained receive window")
    return dict(zip(FIELDS, raw))


def compare(rows, profile, digest, partial=False, *, verify_build=False):
    expected = 12 if verify_build else 36
    check(profile in ("clean", "weak"), "unknown profile")
    check(len(rows) == expected or (partial and 0 < len(rows) < expected), "incomplete rotations")
    runs, rotations, seen = [], [], set()
    for i, mode in enumerate(ORDER):
        block = rows[i*4:i*4+4]
        if not block:
            break
        traces = [observation(row, mode) for row in block]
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
        runs.append(run)
        if i % 3 == 2 and run["complete"]:
            positions = {ORDER[j]: samples(rows[4*j:4*j+4]) for j in range(i-2, i+1)}
            by_mode = {r["mode"]: r for r in runs[-3:]}
            triplet = {}
            for ref in ("base", "fixed"):
                pair = matched(positions[ref], positions["adaptive"])
                for side, name in (("reference", ref), ("candidate", "adaptive")):
                    original = by_mode[name]["summary"]["latency"]["upload_active"]
                    check(all(original[q] == pair["active"][side][q] for q in ("n","p50","p95","p99")),
                          "active distribution mismatch")
                pair["rate_change_pct"] = {op: round(100*(by_mode["adaptive"]["rates"][op] /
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
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(s) for s in args.path.read_text().splitlines()],
                             args.profile, args.digest, args.partial, verify_build=args.verify_build), indent=2))
