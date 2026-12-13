"""Audit paired QUIC receive credit trials with the same Cadence sender path."""
import argparse
import json
from pathlib import Path

from check_dualrun import audit
from check_matched_upload import matched, samples
from check_share import check, latency

def order(candidate):
    check(candidate in (704, 1152), "unsupported receive window")
    return (8192, candidate, candidate, 8192, 8192, candidate)


def compare(rows, profile, digest, partial=False, *, candidate=704):
    sizes = order(candidate)
    check(profile in ("clean", "weak"), "wrong link profile")
    check(len(rows) == 24 or (partial and 0 < len(rows) < 24), "incomplete credit trial")
    runs, pairs, seen = [], [], set()
    for i, kib in enumerate(sizes):
        group = rows[4*i:4*i+4]
        if not group:
            break
        for row in group:
            check(type(row["stream_kib"]) is int and row["stream_kib"] == kib, "wrong receive window")
            for peer in row["peers"]:
                for requests in (peer["fresh"], peer.get("upload_fresh") or []):
                    if requests:
                        identity = tuple(map(tuple, requests))
                        check(identity not in seen, "duplicated requests")
                        seen.add(identity)
        run = audit(group, "cadence", digest, partial, repeat_us=30000, weak=profile == "weak")
        rates = {}
        for j, key in enumerate("du"):
            total = sum(row["peers"][0]["events"][j]["streams"][0][-1] for row in group)
            rates[key] = round(len(group)*64*2**20*8000/total, 4)
        echoes = [(b-a)/1e6 for row in group for a,b in row["peers"][1]["events"][1]["beats"][:20]]
        run.update(stream_kib=kib, aggregate_mbps=rates, prefix_echo=latency(echoes))
        runs.append(run)
        if i % 2 and run["complete"]:
            by_size = {r["stream_kib"]: r for r in runs[-2:]}
            positions = {size: samples(rows[j:j+4]) for j,size in ((4*i-4, sizes[i-1]), (4*i, kib))}
            pair = matched(positions[8192], positions[candidate])
            for key, size in (("reference", 8192), ("candidate", candidate)):
                original = by_size[size]["summary"]["latency"]["upload_active"]
                check(all(original[q] == pair["active"][key][q] for q in ("n","p50","p95","p99")),
                      "active summary mismatch")
            pair["rate_change_pct"] = {k: round(100*(by_size[candidate]["aggregate_mbps"][k] /
                                                    by_size[8192]["aggregate_mbps"][k]-1), 3) for k in "du"}
            pairs.append(pair)
    return dict(profile=profile, candidate_kib=candidate, digest=digest, complete=len(pairs) == 3, runs=runs, pairs=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("clean", "weak"))
    parser.add_argument("path", type=Path)
    parser.add_argument("digest")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--candidate", type=int, choices=(704, 1152), default=704)
    args = parser.parse_args()
    print(json.dumps(compare([json.loads(s) for s in args.path.read_text().splitlines()],
                             args.profile, args.digest, args.partial, candidate=args.candidate), indent=2))
