"""Read fixed wall-clock and byte milestones from a validated download."""
from bisect import bisect_right
from statistics import mean

from check_flow import check


def delivery(row):
    stream, = row["events"][0]["streams"]
    chunks = stream[2:-1]
    check(len(chunks)==256 and all(type(t) is int and 0<t<20*10**9 for t in chunks)
          and all(a<b for a,b in zip(chunks,chunks[1:])), "invalid download offsets")
    # Completed chunks only. No interpolation across stalls.
    marks = [bisect_right(chunks, i*10**9) for i in range(13)]
    waits = [b-a for a,b in zip(chunks,chunks[1:])]
    return dict(milestones_ms=[chunks[i-1]/1e6 for i in (64,128,192,256)],
                mean_completion_ms=mean(chunks)/1e6,
                max_gap_ms=max(waits)/1e6,
                stalls=sum(t>200_000_000 for t in waits),
                done_mib=[n/4 for n in marks],
                per_second_mib=[(b-a)/4 for a,b in zip(marks,marks[1:])])
