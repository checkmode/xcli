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
            or os.getenv("BENCH_CONTROL") not in ("stock", "adaptive", "flight", "rapid", "credit", "carry", "balance", "catchup", "pulse", "ledger", "bounded", "slope", "ceiling", "lift", "lift125",
                                                   "grid00", "grid01", "grid10", "grid11", "fbbase", "fbfast", "fback", "rttbase", "rttprobe", "rttloose")):
        raise RuntimeError("private pacing fixture required")
    turn_ms = int(os.getenv("BENCH_TURN_MS","0"))
    if turn_ms and (turn_ms not in (-250,250) or os.getenv("BENCH_TURN") not in ("fifo","first")
                    or os.getenv("BENCH_CONTROL")!="bounded" or os.getenv("BENCH_CORE_BUILD")!="1"
                    or os.getenv("BENCH_LOSS")!="0.25%" or os.getenv("BENCH_DROP_TEST")!="off"):
        raise ValueError("unexpected turn offset")
    restore_ms = int(os.getenv("BENCH_RESTORE_MS", "0"))
    if restore_ms and (restore_ms not in (-250,250) or os.getenv("BENCH_CONTROL") not in
                       ("rttbase","rttprobe","rttloose") or os.getenv("BENCH_STEP")!="1"
                       or os.getenv("BENCH_WAVE")!="1" or os.getenv("BENCH_CORE_BUILD")!="1"):
        raise ValueError("invalid restore shift")
    delay = int(os.environ["BENCH_ACCESS_DELAY"])
    if delay != 20 and not (delay in (10, 30) and os.getenv("BENCH_FACTOR") == "6"
                            and os.getenv("BENCH_STEP") == "1" and os.getenv("BENCH_WAVE") == "1"):
        raise ValueError("unexpected capped access delay")
    loss = os.environ["BENCH_LOSS"]
    if loss not in ("0%", "0.25%"):
        raise ValueError("unknown loss")
    timing = os.getenv("BENCH_DROP_TEST", "off")
    shifts = {"early": -250, "late": 250, "near": -31, "far": 31, "normal": 0, "sham": 0}
    trace = os.getenv("BENCH_FLIGHT_TRACE") == "1"
    margin = os.getenv("BENCH_FLIGHT_LIMIT", "off")
    if trace and (margin not in ("base", "trim", "lease", "elastic", "revoke") or timing != "normal" or loss != "0%"):
        raise ValueError("invalid queue trace")
    weak = margin in ("base", "trim", "lease", "elastic", "revoke") and timing == "normal"
    group = os.getenv("BENCH_GROUP")
    dual_history = (os.getenv("BENCH_WINDOWS") in ("4", "45") and margin == "lease" and group in ("join", "cadence", "follow", "forecast", "center"))
    if timing != "off" and (timing not in shifts or (loss != "0%" and not weak) or any(
            os.getenv("BENCH_"+key) != value for key, value in
            dict(STEP="1", WAVE="1", CONTROL="bounded", GROUP=group if dual_history else "recovery", RESERVE="warm",
                 SPLIT_EXIT="1", LIGHT_PEER="1", RESTORE="100").items())):
        raise ValueError("invalid timing control")
    command = ["setpriv", "--reuid=nobody", "--regid=nogroup", "--clear-groups",
               "python3", "-Bu", "benchmark_forward.py"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as child:
        count = int(os.getenv("BENCH_WINDOWS", "1"))
        if count not in (1, 45) and not (count == 4 and dual_history) and not (count == 3 and os.getenv("BENCH_FACTOR") == "5"):
            raise ValueError("bad duration")
        for index in range(count):
            if count in (4, 45) and os.getenv("BENCH_SHARE") == "1":
                timing = "far" if index % 2 else "normal"
            marker = child.stdout.readline()
            if not marker:
                raise RuntimeError(f"fixture stopped before window {index}")
            origin = int(marker)
            if not 0 <= time.monotonic_ns()-origin < 250_000_000:
                raise RuntimeError("bad start clock")
            changes = []
            backlog = []
            def sample(ms):
                time.sleep(max(0, (ms*1_000_000-(time.monotonic_ns()-origin))/1e9))
                begin = time.monotonic_ns()-origin
                queues = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
                q, = [q for q in queues if q["handle"] == "40:"]
                backlog.append([begin, time.monotonic_ns()-origin, q["backlog"], q["qlen"], q["drops"]])

            if os.environ["BENCH_STEP"] == "1":
                schedule = ((2, 35), (6, 100))
                if os.getenv("BENCH_WAVE") == "1":
                    restore = int(os.getenv("BENCH_RESTORE", "100"))
                    if restore not in (65, 100):
                        raise ValueError("unexpected downstream rate")
                    schedule = ((2, 35), (4+restore_ms/1000, restore), (6, 25), (8+restore_ms/1000, restore))
                    if turn_ms:
                        shift = turn_ms/1000
                        schedule = schedule[:2]+((6+shift,25),(8+shift,100))
                    if timing != "off":
                        # Translate the whole second interval, keeping its duration fixed.
                        shift = shifts[timing]/1000
                        schedule = schedule[:2]+((6+shift, 100 if timing == "sham" else 25), (8+shift, 100))
                for offset, rate in schedule:
                    if trace and rate == 25:
                        for ms in (5900, 5960, 5980):
                            sample(ms)
                    time.sleep(max(0, offset-(time.monotonic_ns()-origin)/1e9))
                    start = time.monotonic_ns()-origin
                    subprocess.run(["tc", "qdisc", "change", "dev", "lo", "parent", "1:4",
                                    "handle", "40:", "netem", "limit", "320", "delay", f"{delay}ms",
                                    "loss", loss, "rate", f"{rate}mbit"], check=True)
                    changes.append([rate, start, time.monotonic_ns()-origin])
                    if trace and rate == 25:
                        for ms in range(6010, 6301, 10):
                            sample(ms)
            row = json.loads(child.stdout.readline())
            if trace:
                row["backlog"] = backlog
            if index == 0:
                first = origin
            if count > 1:
                row.update(window=index, offset_ns=origin-first)
            if os.getenv("BENCH_FACTOR") == "6":
                row["access_rtt_ms"] = 2*delay
            if timing != "off":
                row["timing"] = timing
            row["changes"] = changes
            print(json.dumps(row), flush=True)
        if child.stdout.read() or child.wait():
            raise RuntimeError("fixture failed")


if __name__ == "__main__":
    main()
