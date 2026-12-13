"""Account downlink UDP payload independently of application delivery."""
import argparse
from pathlib import Path
from statistics import mean

from check_hy2_shared import BASELINE, REBOUND, SINGLE, load, report, require


def validate(row):
    bins = row["wire"]
    previous = -2
    sums = [0]*8
    for k, *fields in bins:
        require(type(k) is int and k > previous and len(fields) == 8)
        previous = k
        require(all(type(n) is int and n >= 0 for n in fields))
        require(all(n <= b <= n*65535 for b, n in zip(fields[:4], fields[4:])))
        for i, value in enumerate(fields):
            sums[i] += value
        for i in (0, 4):
            require(fields[i] >= fields[i+1]+fields[i+2])
            require(sums[i] >= sum(sums[i+1:i+4]))
    pending = row["pending"]
    require(all(type(n) is int and 0 < n <= 65535 for n in pending))
    require(sums[0] == sum(sums[1:4])+sum(pending))
    require(sums[4] == sum(sums[5:])+len(pending))
    require(sums[4] == sum(row["down"]) and sums[5] == row["drops"][1])
    require(sums[6] == row.get("injected", [0, 0])[1])
    require(sums[3] >= 12*2**20)


def phase(row, start, stop):
    # Half-open intervals for both clocks. The UDP counter is measured
    # just after sendto, not at the QUIC socket or during decryption.
    fields = [sum(b[i] for b in row["wire"] if start <= b[0] < stop)/2**20
              for i in range(1, 5)]
    app = sum(start <= t*20 < stop for t in row["marks"][0])/16
    return [*fields, app, max(0, app-fields[3]-1/16)]


def summarize(rows, arms=BASELINE):
    for row in rows:
        validate(row)
    print("scenario arm start/end s, UDP in/overflow/random/out, app, prior MiB")
    for name in SINGLE:
        for arm in arms:
            group = [r for r in rows if (r["profile"], r["arm"]) == (name, arm)]
            require(len(group) == 3)
            for start, stop in [(0,20),(20,80),(70,80),(80,90),(90,100)]:
                samples = [phase(r, start, stop) for r in group]
                print(name, arm, start/20, stop/20,
                      *[round(mean(v), 4) for v in zip(*samples)],
                      "prior by rep", [round(v[-1], 4) for v in samples])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs=3)
    parser.add_argument("--rebound", action="store_true")
    args = parser.parse_args()
    arms = REBOUND if args.rebound else BASELINE
    rows = [r for i, path in enumerate(args.logs)
            for r in load(path.read_text(), i, arms, SINGLE)]
    report(rows, arms, SINGLE)
    summarize(rows, arms)
