"""Change only the private fixture's downstream netem queue at fixed offsets."""
import json
import os
import subprocess
import time


def main():
    parent = os.environ["BENCH_PARENT_NET"]
    if (not parent or parent == os.readlink("/proc/self/ns/net")
            or os.listdir("/sys/class/net") != ["lo"]
            or os.getenv("BENCH_FLOW_CAP") != "100"
            or os.getenv("BENCH_CONTROL") not in ("stock", "adaptive")):
        raise RuntimeError("private pacing fixture required")
    loss = os.environ["BENCH_LOSS"]
    if loss not in ("0%", "0.25%"):
        raise ValueError("unknown loss")
    command = ["setpriv", "--reuid=nobody", "--regid=nogroup", "--clear-groups",
               "python3", "-Bu", "benchmark_forward.py"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as child:
        origin = int(child.stdout.readline())
        if not 0 <= time.monotonic_ns()-origin < 250_000_000:
            raise RuntimeError("bad start clock")
        changes = []
        if os.environ["BENCH_STEP"] == "1":
            for offset, rate in ((2, 35), (6, 100)):
                time.sleep(max(0, offset-(time.monotonic_ns()-origin)/1e9))
                start = time.monotonic_ns()-origin
                subprocess.run(["tc", "qdisc", "change", "dev", "lo", "parent", "1:4",
                                "handle", "40:", "netem", "limit", "320", "delay", "20ms",
                                "loss", loss, "rate", f"{rate}mbit"], check=True)
                changes.append([rate, start, time.monotonic_ns()-origin])
        data = child.stdout.read()
        if child.wait():
            raise RuntimeError("fixture failed")
        row = json.loads(data)
        row["changes"] = changes
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
