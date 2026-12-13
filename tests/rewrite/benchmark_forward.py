"""Linux loopback benchmark for XCLI's TLS WebSocket to SOCKS path.

Run as an unprivileged user on a test host with Xray, nginx stream and openssl.
Set XRAY to the binary path and BENCH_STREAMS to 1 or 4. No production
configuration is read. The in-process exit fixture terminates all traffic.
BENCH_HTTP_EXIT=1 selects an authenticated HTTP CONNECT fixture in fixed profiles.
Set BENCH_LAYER=reality for a loopback Reality client with an ephemeral TLS target.
Set BENCH_COLD=target-first or core-first with reality to compare staggered
first requests with the local TLS endpoint started before or after Xray.
Offsets are from fixture readiness, not from process creation.
Set BENCH_PROFILE=1 for a single JSON report using direct Reality or
authenticated SOCKS via WebSocket/Hysteria2 (BENCH_LAYER=hysteria).
BENCH_BRUTAL_MBPS defaults to 60 for profile Hysteria2, 0 selects BBR.
BENCH_MIHOMO selects a Mihomo binary for WebSocket/Hysteria profiles.
BENCH_EARLY=1 tests WebSocket early data with Mihomo or Xray.
BENCH_WS_MUX limits Xray streams per WebSocket carrier to 1, 2 or 4.
The benchmark baseline is 0 (no multiplexing). BENCH_CARRIER_LOSS=1
closes one test carrier and checks isolation and recovery.
BENCH_BURST=1 measures two-port spikes and idle periods with optional BENCH_GATE.
BENCH_SOAK_SECONDS adds a persistent echo and recurring short connections.
Profile mode uses four 4 MiB batches per direction and an isolated fixture.
In a private network namespace BENCH_EDGE=1 pins the client-facing port
to 19443 for tc filters. Apply delay to this port only.
Set BENCH_LAYER=stream to vary the outer TCP buffer while holding the
WebSocket buffer at 16 KiB. The default varies the WebSocket buffer.
0 KiB means nginx defaults. Speeds are decimal Mbit/s, CPU time is per
256 MiB trial outside profile mode. Profile mode records process peak RSS
and cgroup v2 throttle events where available.
"""
from concurrent.futures import ThreadPoolExecutor
import contextlib, json, os, socket, socketserver, statistics, subprocess, tempfile, threading, time, uuid
from pathlib import Path

HOST = "127.0.0.1"
XRAY = os.getenv("XRAY", "/usr/local/lib/xray-gateway/xray")
CHUNK = bytes(range(256)) * 256
LAYER = os.getenv("BENCH_LAYER", "websocket")
PROFILE = os.getenv("BENCH_PROFILE") == "1"
MUX = int(os.getenv("BENCH_WS_MUX", "0"))
if MUX not in (0, 1, 2, 4) or MUX and not (PROFILE and LAYER == "websocket"):
    raise ValueError("BENCH_WS_MUX must be 0 or a WebSocket profile limit of 1, 2 or 4")
MIHOMO = os.getenv("BENCH_MIHOMO")
EARLY = os.getenv("BENCH_EARLY") == "1"
if MIHOMO and (not PROFILE or LAYER not in ("websocket", "hysteria") or MUX):
    raise ValueError("Mihomo requires a WebSocket or Hysteria profile without Xray mux")
if EARLY and not (PROFILE and LAYER == "websocket"):
    raise ValueError("BENCH_EARLY requires a WebSocket profile")
TRIAL_SERVER = os.getenv("BENCH_TRIAL_SERVER")
SOAK = int(os.getenv("BENCH_SOAK_SECONDS", "0"))
if not 0 <= SOAK <= 3600 or SOAK and not PROFILE:
    raise ValueError("BENCH_SOAK_SECONDS requires profile mode and 0..3600 seconds")
FAULT = os.getenv("BENCH_CARRIER_LOSS") == "1"
if FAULT and (not PROFILE or LAYER not in ("websocket", "h2") or MIHOMO or SOAK):
    raise ValueError("carrier loss requires a dedicated Xray WebSocket or HTTP/2 profile")
PACED = int(os.getenv("BENCH_PACED", "0"))
LARGE = int(os.getenv("BENCH_LARGE", "0"))
if PACED not in (0, 60, 80, 300, 1800):
    raise ValueError("BENCH_PACED must be 0, 60, 80, 300 or 1800 seconds")
if PACED and (not PROFILE or SOAK or FAULT or LAYER not in ("websocket", "h2")):
    raise ValueError("paced mode needs a WebSocket or HTTP/2 profile")
GATE = os.getenv("BENCH_GATE") == "1"
BURST = os.getenv("BENCH_BURST") == "1"
MIXED = os.getenv("BENCH_MIXED") == "1"
if EARLY and MUX and (MUX != 1 or not MIXED):
    raise ValueError("Xray early data with Mux requires the idle-only split profile")
if GATE and not (BURST and MUX == 1):
    raise ValueError("gate requires a two-port reuse burst")
if BURST and (
    not MIXED or PACED or FAULT or (SOAK and not TRIAL_SERVER) or not PROFILE or LAYER != "websocket"
):
    raise ValueError("burst requires a dedicated two-port WebSocket profile")
if MIXED and (not (PACED or FAULT or BURST) or MUX not in (0, 1) or MIHOMO):
    raise ValueError("mixed mode needs a paced or fault Xray profile with mux 0 or 1")
if PACED == 1800 and not MIXED:
    raise ValueError("30-minute paced runs require mixed traffic")
DRAIN = os.getenv("BENCH_DRAIN") == "1"
if DRAIN and PACED != 60:
    raise ValueError("BENCH_DRAIN requires a one-minute paced profile")
EXIT_EDGE = os.getenv("BENCH_EXIT_EDGE") == "1"
if EXIT_EDGE and (not PROFILE or LAYER == "reality"):
    raise ValueError("BENCH_EXIT_EDGE needs a fixed exit")
FAST = os.getenv("BENCH_FAST", "off")
FAST_CLIENT = os.getenv("BENCH_FAST_CLIENT") == "1"
if FAST not in ("off", "exit", "access", "both", "fallback") or (
    FAST_CLIENT and FAST == "off"
):
    raise ValueError("invalid Fast Open mode")
FAST_FLOW = bool(MIHOMO and LAYER == "hysteria" and FAST in ("exit","fallback"))
if FAST != "off" and (
    not EXIT_EDGE
    or (MIHOMO and not FAST_FLOW)
    or os.getenv("BENCH_EDGE") != "1"
    or os.getenv("BENCH_HTTP_EXIT") == "1"
    or (LAYER != "websocket" and not FAST_FLOW and not (LAYER == "hysteria" and FAST == "exit"))
):
    raise ValueError("Fast Open tests require an isolated two-leg profile")
DIRECT = PROFILE and LAYER == "reality"
HTTP_EXIT = os.getenv("BENCH_HTTP_EXIT") == "1"
if HTTP_EXIT and (not PROFILE or DIRECT):
    raise ValueError("BENCH_HTTP_EXIT needs a fixed exit profile")
RATE = int(os.getenv("BENCH_BRUTAL_MBPS", "60"))
if not 0 <= RATE <= 1000:
    raise ValueError("invalid BENCH_BRUTAL_MBPS")
if PROFILE and LAYER not in ("websocket", "reality", "hysteria", "h2"):
    raise ValueError("invalid profile layer")
if not PROFILE and LAYER not in ("websocket", "stream", "reality"):
    raise ValueError("BENCH_LAYER must be websocket, stream, or reality")
COLD = os.getenv("BENCH_COLD", "")
if COLD not in ("", "target-first", "core-first"):
    raise ValueError("BENCH_COLD must be target-first or core-first")
if COLD and (LAYER != "reality" or PROFILE):
    raise ValueError("BENCH_COLD requires BENCH_LAYER=reality")
PARALLEL = int(os.getenv("BENCH_STREAMS", "1"))
PREREAD = int(os.getenv("BENCH_PREREAD", "64"))
if PREREAD != 64 and (PREREAD not in (256, 2048, 4096) or LAYER != "h2"):
    raise ValueError("only HTTP/2 accepts a larger preread buffer")
COMBINED = os.getenv("BENCH_COMBINED") == "1"
H2_PAIR = os.getenv("BENCH_H2_PAIR") == "1"
H2_SINGLE = os.getenv("BENCH_H2_SINGLE") == "1"
H2_SPLIT = os.getenv("BENCH_H2_SPLIT") == "1"
H2_BOUND = int(os.getenv("BENCH_H2_BOUND", "0"))
HYBRID = os.getenv("BENCH_HYBRID") == "1"
if PREREAD >= 2048 and not (HYBRID and LARGE):
    raise ValueError("multi-MiB preread requires a large hybrid comparison")
if HYBRID and (not H2_SPLIT or H2_SINGLE or H2_BOUND or MUX or EARLY):
    raise ValueError("hybrid requires a dedicated WebSocket probe path")
if H2_BOUND and (H2_BOUND != 4 or not H2_SPLIT or H2_SINGLE):
    raise ValueError("bounded HTTP/2 requires a separate four-connection pool")
if H2_SPLIT and not (
    LAYER == "h2" and (H2_SINGLE or H2_BOUND or HYBRID) and (H2_PAIR or (MIXED and FAULT))
):
    raise ValueError("invalid HTTP/2 split profile")
if H2_SINGLE and LAYER != "h2":
    raise ValueError("single-stream H2 requires the H2 transport")
DUAL = os.getenv("BENCH_DUAL", "off")
QUIC_IDLE = os.getenv("BENCH_QUIC_IDLE", "off")
REPLACE_PEER = os.getenv("BENCH_REPLACE_PEER") == "1"
BREAKER = os.getenv("BENCH_BREAKER", "off")
LEARN = os.getenv("BENCH_LEARN") == "1"
FREQ = int(os.getenv("BENCH_FREQ", "4"))
SECONDARY = os.getenv("BENCH_SECONDARY", "off")
CYCLES = int(os.getenv("BENCH_CYCLES", "1"))
DELAY = os.getenv("BENCH_DELAY", "off")
BACKUP = os.getenv("BENCH_BACKUP") == "1"
RTO = os.getenv("BENCH_RTO", "off")
FLOOR = int(os.getenv("BENCH_FLOOR", "0"))
ROLLOVER = int(os.getenv("BENCH_ROLLOVER", "0"))
NATIVE = int(os.getenv("BENCH_NATIVE", "0"))
REQUESTS = int(os.getenv("BENCH_REQUESTS", "390"))
CROSSLOAD = os.getenv("BENCH_CROSSLOAD") == "1"
AGED = os.getenv("BENCH_AGED") == "1"
if AGED and (not NATIVE or CROSSLOAD or REQUESTS != 390):
    raise ValueError("invalid aged carrier comparison")
if CROSSLOAD and not (NATIVE and REQUESTS == 390 and ROLLOVER == 4 and PARALLEL == 4):
    raise ValueError("mixed native trial needs 390 probes at 4/s")
if NATIVE and (
    NATIVE not in (128, 1024) or not os.getenv("BENCH_NATIVE_CLIENT")
    or not os.getenv("BENCH_NATIVE_DIGEST") or not MIXED or MUX != 1 or not EARLY
    or not EXIT_EDGE or not (ROLLOVER == 4 or FAULT) or MIHOMO or DUAL != "off"
):
    raise ValueError("invalid native trial")
if REQUESTS != 390 and not (NATIVE and ROLLOVER and REQUESTS == 7200):
    raise ValueError("long run requires native trial")
PLAIN_PATH = os.getenv("BENCH_PLAIN_PATH") == "1"
METER = os.getenv("BENCH_METER", "off")
DEMAND = os.getenv("BENCH_DEMAND", "off")
PATTERN = int(os.getenv("BENCH_PATTERN", "0"))
GROUP = os.getenv("BENCH_GROUP", "off")
if GROUP != "off" and (
    GROUP not in ("single", "eager", "adaptive", "observed", "recovery", "rebound", "join", "cadence", "follow", "forecast", "center", "guard") or DEMAND != "off" or METER != "mapped"
    or PATTERN not in (0, 17, 43, 77) or (SOAK and (PATTERN or GROUP == "eager"))
):
    raise ValueError("requires the grouped arrival fixture")
if GROUP == "off" and PATTERN and (PATTERN not in (17, 43, 77) or DEMAND not in ("eager", "adaptive", "predict")):
    raise ValueError("unknown arrival trial")
if DEMAND != "off" and (
    DEMAND not in ("eager", "strict", "adaptive", "predict") or METER != "mapped" or SOAK
):
    raise ValueError("invalid sparse demand profile")
if METER != "off" and (
    METER not in ("stock", "append", "mapped") or not PLAIN_PATH or LAYER != "hysteria"
    or (METER == "stock") != (os.getenv("BENCH_RESERVE") == "stock")
):
    raise ValueError("requires Hysteria2 meter comparison")
GROUP_CUT = GROUP in ("single", "adaptive", "observed", "recovery", "guard") and not PATTERN and not SOAK and os.getenv("BENCH_RESERVE") == "cut"
HTTP_CONTROL = HTTP_EXIT and LAYER == "hysteria" and os.getenv("BENCH_PATH_PAIR") == "3"
if PLAIN_PATH and (
    not TRIAL_SERVER or not PROFILE or ROLLOVER != 4 or MUX or EARLY or BURST or MIXED
    or LAYER not in ("reality", "hysteria", "websocket") or EXIT_EDGE == DIRECT
    or MIHOMO or (HTTP_EXIT and not HTTP_CONTROL) or NATIVE or FAST != "off" or (SOAK and METER == "off")
    or (not GROUP_CUT and os.getenv("BENCH_RESERVE") not in ("stock", "warm"))
):
    raise ValueError("requires plain native dialer comparison")
if ROLLOVER and not PLAIN_PATH and (
    ROLLOVER not in (3, 4) or not BURST or MUX != 1 or not EARLY
    or not EXIT_EDGE or DUAL != "off" or GATE or FAST != "off"
):
    raise ValueError("rollover needs the split early idle-reuse profile")
RESERVE = os.getenv("BENCH_RESERVE", "off")
RESERVE_BURST = os.getenv("BENCH_RESERVE_BURST") == "1"
if RESERVE_BURST and (not TRIAL_SERVER or SOAK or RESERVE not in ("stock", "warm")):
    raise ValueError("requires native burst comparison")
PATH_PAIR = os.getenv("BENCH_PATH_PAIR", "0")
if PATH_PAIR not in ("0", "1", "2", "3"):
    raise ValueError("unknown combined sender")
PATH_SENDER = {"2": "ledger", "3": "bounded"}.get(PATH_PAIR, "rapid")
PATH_PAIR = PATH_PAIR != "0"
if PATH_PAIR and not (PLAIN_PATH and RESERVE in ("stock", "warm") and METER == GROUP == "off"
                      and not SOAK and os.getenv("BENCH_FLOW") == "0" and os.getenv("BENCH_CONTROL") == "off"
                      and (LAYER == "reality") == DIRECT):
    raise ValueError("invalid combined path comparison")
CONTROL = os.getenv("BENCH_CONTROL", "off")
WAVE = os.getenv("BENCH_WAVE") == "1"
WINDOWS = int(os.getenv("BENCH_WINDOWS", "1"))
SHARE = os.getenv("BENCH_SHARE") == "1"
SPLIT_EXIT = os.getenv("BENCH_SPLIT_EXIT") == "1"
MARGIN = os.getenv("BENCH_FLIGHT_LIMIT", "off")
CROSS_WINDOW = os.getenv("BENCH_LEASE") == "2"
LEASE = os.getenv("BENCH_LEASE") in ("1", "2")
LIMITS = ("base", "elastic", "revoke", "lease") if CROSS_WINDOW else ("base", "lease" if LEASE else "trim")
DUAL_HISTORY = (WINDOWS in (4, 45) and CROSS_WINDOW and MARGIN == "lease" and SHARE and SPLIT_EXIT
                and GROUP in ("join", "cadence", "follow", "forecast", "center"))
if GROUP == "follow" and not (DUAL_HISTORY and WINDOWS == 4 and os.getenv("BENCH_PROBE_US") == "30000"):
    raise ValueError("history policy requires the early repeat comparison")
FLIGHT_TRACE = os.getenv("BENCH_FLIGHT_TRACE") == "1"
if (MARGIN != "off" or FLIGHT_TRACE or LEASE) and not (SPLIT_EXIT and MARGIN in LIMITS
        and (GROUP == "recovery" or DUAL_HISTORY) and RESERVE == "warm" and os.getenv("BENCH_LIGHT_PEER") == "1"):
    raise ValueError("invalid flight margin experiment")
ALL_CUT = os.getenv("BENCH_ALL_CUT") == "1"
if (GROUP == "guard" or ALL_CUT) and not (SPLIT_EXIT and (not ALL_CUT or RESERVE == "cut")):
    raise ValueError("guard requires split exits")
if SPLIT_EXIT and not (SHARE and PLAIN_PATH and CONTROL == "bounded" and not PATTERN
                       and os.getenv("BENCH_COMPENSATION") == "1" and os.getenv("BENCH_RESTORE") == "100"
                       and (DUAL_HISTORY or (RESERVE, GROUP, METER) in (("stock", "off", "stock"),
                           ("warm", "recovery", "mapped"), ("cut", "recovery", "mapped"),
                           ("warm", "guard", "mapped"), ("cut", "guard", "mapped")))):
    raise ValueError("invalid split exit trial")
FACTOR = int(os.getenv("BENCH_FACTOR", "0"))
PROBE_US = int(os.getenv("BENCH_PROBE_US", "62500"))
UPLOAD_MIB = int(os.getenv("BENCH_UPLOAD_MIB", "0"))
PROBE_EVENTS = os.getenv("BENCH_PROBE_EVENTS", "0") == "1"
if PROBE_EVENTS and not UPLOAD_MIB:
    raise ValueError("BBR probe events require an upload comparison")
if UPLOAD_MIB and not (UPLOAD_MIB in (2, 8) and FACTOR == 6 and CONTROL == "bounded"
                       and GROUP == "recovery" and PROBE_US == 62500
                       and os.getenv("BENCH_EXIT_DELAY") == os.getenv("BENCH_ACCESS_DELAY") == "20"
                       and os.getenv("BENCH_RESTORE") == "100" and os.getenv("BENCH_COMPENSATION") == "1"):
    raise ValueError("invalid upload timing profile")
ARRIVAL = FACTOR == 6 and CONTROL == "bounded" and GROUP in ("recovery", "join")
TRACE_OPEN = os.getenv("BENCH_TRACE_OPEN") == "1"
IDLE_TEST = TRACE_OPEN and WINDOWS == 45 and DUAL_HISTORY and GROUP in ("cadence", "forecast", "center") and PROBE_US == 30000
ENDURANCE = IDLE_TEST or (WINDOWS == 45 and DUAL_HISTORY and GROUP == "cadence" and PROBE_US == 30000
             and os.getenv("BENCH_RX_DETAIL") == "1" and os.getenv("BENCH_RX_MODE") in ("base", "glide")
             and os.getenv("BENCH_STREAM_KIB") == "8192")
if PROBE_US != 62500 and not ENDURANCE and not ((ARRIVAL or (DUAL_HISTORY and WINDOWS == 4)) and PROBE_US in (30000, 95000)):
    raise ValueError("unsupported first probe offset")
CADENCE_TEST = os.getenv("BENCH_JOINT") in ("rhythm", "silent", "broken")
if CADENCE_TEST and (FACTOR or RESERVE != "warm" or GROUP not in ("join", "cadence")):
    raise ValueError("invalid cadence comparison")
if GROUP == "cadence" and not CADENCE_TEST and not DUAL_HISTORY and not (FACTOR == 7 and CONTROL == "bounded" and RESERVE == "warm"):
    raise ValueError("invalid burst prediction trial")
if GROUP == "join" and not CADENCE_TEST and not DUAL_HISTORY and not (RESERVE == "warm" and (
        (FACTOR in (6, 7) and CONTROL == "bounded") or
        (FACTOR == 0 and os.getenv("BENCH_JOINT") in ("quiet", "regular", "resume", "peer")))):
    raise ValueError("invalid pending setup trial")
if GROUP == "rebound" and FACTOR != 5:
    raise ValueError("rebound requires repeated burst fixture")
if FACTOR == 5 and not (WINDOWS == 3 and CONTROL == "rapid" and RESERVE == "warm"
                        and GROUP in ("recovery", "rebound") and METER == "mapped"):
    raise ValueError("invalid repeated burst arm")
LIGHT_PEER = os.getenv("BENCH_LIGHT_PEER", "0") == "1"
if LIGHT_PEER and not (SHARE and CONTROL in ("bounded", "slope")):
    raise ValueError("invalid interactive comparison")
if CONTROL == "slope" and not SHARE:
    raise ValueError("requires shared queue")
CORE_BUILD = os.getenv("BENCH_CORE_BUILD") == "1"
RECOVERY_MODES = ("fbbase", "fbfast", "fback")
PROBE_MODES = ("rttbase", "rttprobe")
TIMELINE = os.getenv("BENCH_TIMELINE") == "1"
RETRY_TRACE = os.getenv("BENCH_RETRY_TRACE") == "1"
if RETRY_TRACE and not TIMELINE:
    raise ValueError("requires timeline")
if TIMELINE and not (CORE_BUILD and CONTROL in (*PROBE_MODES,"rttloose") and WINDOWS==1):
    raise ValueError("invalid timeline trial")
DECISION_MODES = RECOVERY_MODES + PROBE_MODES + ('rttloose',)
GRID = (*DECISION_MODES, "grid00", "grid01", "grid10", "grid11")
if CONTROL in ("ceiling", "lift", "lift125", *GRID) and (not CORE_BUILD or WINDOWS != 1):
    raise ValueError("requires standalone short trial")
if CORE_BUILD and not (CONTROL in ("stock", "bounded", "ceiling", "lift", "lift125", *GRID) and WAVE and WINDOWS in (1, 45)
        and not SHARE and not FACTOR and not PLAIN_PATH and RESERVE == "off"
        and os.getenv("BENCH_COMPENSATION") == "1" and os.getenv("BENCH_EXIT_DELAY") == "20"):
    raise ValueError("invalid standalone core trial")
if not CORE_BUILD and CONTROL in ("ledger", "bounded") and FACTOR not in (6, 7) and not (SHARE and CONTROL == "bounded"):
    raise ValueError("invalid ledger trial")
if FACTOR in (6, 7) and (WINDOWS != (1 if FACTOR == 6 else 45) or RESERVE != "warm"):
    raise ValueError("invalid trace trial")
if FACTOR and not (((FACTOR in (1, 2, 3) and WINDOWS == 1) or (FACTOR == 4 and WINDOWS == 45) or FACTOR in (5, 6, 7))
                   and PLAIN_PATH and WAVE and not SHARE
                   and not PATTERN and DEMAND == "off" and CONTROL in ("stock", "rapid", "ledger", "bounded")
                   and (FACTOR == 5 or GROUP in ("join", "cadence") or (RESERVE, GROUP, METER) in (("stock", "off", "stock"), ("warm", "recovery", "mapped")))):
    raise ValueError("invalid combined pacing and exit trial")
STAGGER = int(os.getenv("BENCH_STAGGER", "0"))
if STAGGER and not (SHARE and STAGGER == 2 and CONTROL in ("rapid", "balance", "catchup")):
    raise ValueError("invalid shared offset")
if CONTROL in ("balance", "catchup") and not SHARE:
    raise ValueError("balance requires a single shared fixture")
DUAL_REPEAT = (WINDOWS == 4 or ENDURANCE) and DUAL_HISTORY and os.getenv("BENCH_LOSS") in ("0%", "0.25%")
DUAL_RUN = ((DUAL_REPEAT or (WINDOWS == 45 and os.getenv("BENCH_LOSS") == "0%")) and SHARE and CROSS_WINDOW and SPLIT_EXIT and not FACTOR
            and not FLIGHT_TRACE and MARGIN in ("base", "elastic", "lease") and LIGHT_PEER
            and os.getenv("BENCH_DROP_TEST") == "normal")
STREAM_KIB = int(os.getenv("BENCH_STREAM_KIB", "0"))
if STREAM_KIB and not (DUAL_REPEAT and DUAL_RUN and GROUP in ("cadence", "center") and PROBE_US == 30000
                       and STREAM_KIB in (8192, 704, 1152) and not UPLOAD_MIB):
    raise ValueError("invalid shared receive window")
RX_MODE = os.getenv("BENCH_RX_MODE", "off")
RX_DETAIL = os.getenv("BENCH_RX_DETAIL") == "1"
if (RX_DETAIL and RX_MODE not in ("base", "adaptive", "early", "glide", "restore", "step")) or (RX_MODE in ("early", "glide", "restore", "step") and not RX_DETAIL):
    raise ValueError("invalid early receive comparison")
if RX_MODE != "off" and (RX_MODE, STREAM_KIB) not in (("base", 8192), ("fixed", 704), ("adaptive", 704), ("early", 704), ("glide", 8192), ("restore", 8192), ("step", 8192)):
    raise ValueError("invalid receive mode")
SHIFT = int(os.getenv("BENCH_IDLE_SHIFT", "0"))
STAGE_TRACE = bool(TRACE_OPEN and GROUP == "center" and SHIFT and STREAM_KIB == 8192
                   and RX_DETAIL and RX_MODE in ("base", "glide", "step"))
if (RX_MODE == "step" or (GROUP == "center" and STREAM_KIB)) and not STAGE_TRACE:
    raise ValueError("missing stage trace")
if SHIFT and not (TRACE_OPEN and WINDOWS == 4 and SHIFT in (1, 2, 3) and GROUP in ("forecast", "center")):
    raise ValueError("invalid idle shift")
if GROUP == "center" and not (SHIFT or (IDLE_TEST and os.getenv("BENCH_LOSS") == "0.25%")):
    raise ValueError("invalid shifted comparison")
if (TRACE_OPEN or GROUP == "forecast") and not (TRACE_OPEN and DUAL_REPEAT and DUAL_RUN
        and GROUP in ("forecast", "cadence", "center") and PROBE_US == 30000 and (not STREAM_KIB or STAGE_TRACE)):
    raise ValueError("invalid forecast comparison")
if SHARE and not (WAVE and (WINDOWS == 1 or DUAL_RUN) and CONTROL in ("stock", "rapid", "balance", "catchup", "pulse", "bounded", "slope")):
    raise ValueError("invalid shared profile")
if FACTOR == 7 or DUAL_RUN or (CORE_BUILD and WINDOWS == 45):
    if os.getenv("BENCH_COMPENSATION") != "1" or os.getenv("BENCH_STEP") != "1":
        raise ValueError("invalid compensated stability trial")
elif WINDOWS != 1 and not ((WINDOWS == 45 or FACTOR == 5) and WAVE and CONTROL in ("stock", "rapid")
                          and os.getenv("BENCH_COMPENSATION") == "0" and os.getenv("BENCH_STEP") == "1"):
    raise ValueError("invalid stability trial")
if (WAVE and CONTROL == "off") or (not WAVE and CONTROL in ("flight", "rapid", "credit", "carry", "balance", "catchup", "pulse")):
    raise ValueError("invalid wave profile")
if CONTROL != "off" and (CONTROL not in ("stock", "adaptive", "flight", "rapid", "credit", "carry", "balance", "catchup", "pulse", "ledger", "bounded", "slope", "ceiling", "lift", "lift125", *GRID) or not TRIAL_SERVER
        or (not FACTOR and not SPLIT_EXIT and (RESERVE != "off" or ROLLOVER)) or os.getenv("BENCH_FLOW") != "3" or os.getenv("BENCH_FLOW_CAP") != "100"
        or RATE != 60 or os.getenv("BENCH_STEP") not in ("0", "1")):
    raise ValueError("invalid controller profile")
if TRIAL_SERVER and CONTROL == "off" and (RESERVE == "off" or SOAK not in (0, 1800)):
    raise ValueError("requires the native exit fixture")
if RESERVE != "off" and not PLAIN_PATH and (
    RESERVE not in ("stock", "warm", "cut") or ROLLOVER != 4 or not MIXED
    or RTO != "off" or NATIVE or HTTP_EXIT or DIRECT or MIHOMO or LAYER != "websocket"
):
    raise ValueError("requires the isolated fixed SOCKS fixture")
RTO_LOAD = RTO in ("mixed", "paired")
if RTO != "off" and (
    RTO not in ("up", "down", "mixed", "paired") or FLOOR not in (0, 60000) or ROLLOVER != 4
    or not MIXED or NATIVE or MIHOMO or LAYER != "websocket"
    or os.getenv("BENCH_LOSS") != ("1%" if RTO_LOAD else "3%") or os.getenv("BENCH_SEED") not in ("17", "43", "77")
):
    raise ValueError("unexpected directional TCP profile")
JITTER = os.getenv("BENCH_JITTER", "off")
SPIKES = int(os.getenv("BENCH_SPIKES", "1"))
if SPIKES not in (1, 2) or (SPIKES == 2 and JITTER == "off"):
    raise ValueError("double spikes require a jitter trial")
if JITTER != "off" and (JITTER not in ("normal", "limited") or not BACKUP or FREQ != 4):
    raise ValueError("jitter trial requires the 4/s backup profile")
if BACKUP and (SECONDARY != "reuse" or DELAY != "off" or CYCLES != 1
               or (not REPLACE_PEER and JITTER == "off")):
    raise ValueError("cold backup requires one adaptive reuse replacement")
if DELAY == "mixed" and CYCLES != 45:
    raise ValueError("mixed recovery requires 45 windows")
if DELAY not in ("off", "mixed") and (
    DELAY not in ("strict", "grace") or CYCLES != 1 or FREQ != 4 or SECONDARY != "reuse"
):
    raise ValueError("delayed origin requires one adaptive reuse run")
if CYCLES != 1 and (CYCLES != 45 or SECONDARY == "off" or FREQ != 4):
    raise ValueError("recovery soak requires 45 secondary windows at 4/s")
if SECONDARY != "off" and (
    SECONDARY not in ("plain", "reuse") or BREAKER != "passive" or not LEARN
    or (not REPLACE_PEER and DELAY == "off" and JITTER == "off")
):
    raise ValueError("secondary comparison requires adaptive replacement")
if FREQ not in (4, 10) or (FREQ == 10 and not LEARN) or (LEARN and BREAKER == "off"):
    raise ValueError("invalid breaker load")
if BREAKER != "off" and (
    BREAKER not in ("control", "passive") or QUIC_IDLE != "default" or FAST != "off"
):
    raise ValueError("breaker needs the default dual profile")
if REPLACE_PEER and QUIC_IDLE not in ("default", "keepalive", "short"):
    raise ValueError("peer replacement requires dual-recover")
if QUIC_IDLE != "off" and (
    QUIC_IDLE not in ("default", "client", "both", "keepalive", "short") or DUAL != "hy2" or not BURST
):
    raise ValueError("QUIC idle comparison requires the HY2 interactive port")
if DUAL != "off" and FAST != "off" and not (FAST == "exit" and QUIC_IDLE == "default"):
    raise ValueError("dual Fast Open requires default QUIC timers and a fixed exit")
if DUAL != "off" and (
    DUAL not in ("ws", "hy2") or MUX != int(DUAL == "ws") or not MIXED
    or LAYER != "websocket" or not EXIT_EDGE or HTTP_EXIT
    or (EARLY and not BACKUP) or MIHOMO or GATE or H2_PAIR or COMBINED or RATE != 60
    or PARALLEL != 4 or not (BURST or PACED == 60)
):
    raise ValueError("dual comparison needs a matched fixed-exit profile")
SYNC = COMBINED or H2_PAIR or H2_SPLIT or DUAL != "off"
if LARGE not in (0, 1, 4) or bool(LARGE) != (PACED == 80) or (LARGE and not H2_PAIR):
    raise ValueError("large transfers require an 80-second HTTP/2 comparison")
if H2_PAIR and (
    not MIXED or PACED not in (60, 80, 1800) or FAST != "off" or MUX or EARLY
    or COMBINED or not EXIT_EDGE or PARALLEL != 4
):
    raise ValueError("HTTP/2 comparison requires a mixed profile")
if COMBINED:
    if (
        not MIXED or PACED != 60 or FAST != "exit" or EARLY
        or MUX != int(FAST_CLIENT) or PARALLEL not in (4, 16)
    ):
        raise ValueError("expected matched single-port or split + Fast Open profile")
elif PARALLEL not in (1, 4):
    raise ValueError("BENCH_STREAMS must be 1 or 4")
BULK_WIDTH = LARGE or PARALLEL
COUNT = (64 if PROFILE and not LARGE else 512) // BULK_WIDTH
BLOCKS = CHUNK * COUNT


CHAIN = os.getenv("BENCH_FLOW") == "2"
LONG_FLOW = os.getenv("BENCH_FLOW") == "3"
FLOW_CAP = int(os.getenv("BENCH_FLOW_CAP", "0"))
if FLOW_CAP and not (FLOW_CAP == 100 and LONG_FLOW and PARALLEL == 1):
    raise ValueError("invalid capped flow")
FLOW = CHAIN or LONG_FLOW or os.getenv("BENCH_FLOW") == "1"
if CHAIN and (not PLAIN_PATH or PARALLEL != 1 or PATTERN or DEMAND != "off"
              or (RESERVE, GROUP, METER) not in (("stock", "off", "stock"), ("warm", "recovery", "mapped"))):
    raise ValueError("invalid dependent transfer trial")
if FLOW and (not EXIT_EDGE or LAYER != "hysteria" or HTTP_EXIT
             or (RATE != 60 and not (LONG_FLOW and PARALLEL == 1
                                     and (RATE == 0 or (RATE == 85 and FLOW_CAP))))
             or (not CHAIN and CONTROL == "off" and (TRIAL_SERVER or ROLLOVER))
             or (MIHOMO and not (CORE_BUILD and CONTROL in ("stock", "bounded", "lift", "lift125"))) or SOAK or DUAL != "off"
             or os.getenv("BENCH_EXIT_DELAY") not in ("10", "20")
             or ((CHAIN or LONG_FLOW) and not ARRIVAL and os.getenv("BENCH_EXIT_DELAY") != "20")
             or os.getenv("BENCH_FIRST_WAVE") == "1"):
    raise ValueError("flow comparison requires the stock isolated Hysteria2 profile")

if FAST_FLOW and not (FLOW and WINDOWS==1 and CORE_BUILD and CONTROL=="bounded"
                      and os.getenv("BENCH_TURN","off")=="off" and os.getenv("BENCH_UPLOAD_SHIFT","0")=="0"):
    raise ValueError("expected single standalone Mihomo window")
TURN = os.getenv("BENCH_TURN","off")
if TURN != "off" and not (TURN in ("fifo","first") and FLOW and MIHOMO and CORE_BUILD
                          and WINDOWS==1 and CONTROL=="bounded"):
    raise ValueError("requires isolated Mihomo scheduler comparison")
UPLOAD_SHIFT = os.getenv("BENCH_UPLOAD_SHIFT", "0")
if UPLOAD_SHIFT != "0" and not (FLOW and MIHOMO and CORE_BUILD and os.getenv("BENCH_LOSS") == "0.25%"
        and ((UPLOAD_SHIFT in ("3", "7") and WINDOWS == 1) or (UPLOAD_SHIFT == "cycle" and WINDOWS == 45))):
    raise ValueError("invalid Mihomo upload timing")

FIRST_WAVE = os.getenv("BENCH_FIRST_WAVE") == "1"
JOINT = os.getenv("BENCH_JOINT", "off")
REPAIR = JOINT in ("failure", "late", "quiet", "regular", "resume", "peer")
if GROUP == "recovery" and not (REPAIR or CHAIN or FACTOR or SPLIT_EXIT):
    raise ValueError("recovery requires the matched comparison")
if REPAIR and (GROUP not in ("observed", "recovery", "join")
               or RESERVE != ("cut" if JOINT in ("failure", "late") else "warm")):
    raise ValueError("wrong fault or spacing comparison")
FEEDBACK = CADENCE_TEST or REPAIR or JOINT in ("periodic", "sparse", "double", "long", "cut")
if JOINT == "cut" and GROUP != "observed":
    raise ValueError("fault control requires observed admission")
if JOINT == "long" and (SOAK != 1800 or GROUP not in ("adaptive", "observed")):
    raise ValueError("invalid sustained burst trial")
if GROUP == "observed" and not FEEDBACK:
    raise ValueError("observed admission requires a feedback trial")
if JOINT != "off" and (
    (not FEEDBACK and JOINT not in ("pairs", "quads", "boundary")) or not FIRST_WAVE or not PLAIN_PATH
    or os.getenv("BENCH_LEAD") not in ("none", "120") or PATTERN or DEMAND != "off"
    or (RESERVE, GROUP, METER) not in (
        ("stock", "off", "stock"), ("warm", "adaptive", "mapped"), ("warm", "eager", "mapped"),
        ("warm", "observed", "mapped"), ("cut", "observed", "mapped"),
        ("warm", "recovery", "mapped"), ("cut", "recovery", "mapped"), ("warm", "join", "mapped"),
        ("warm", "cadence", "mapped"))
    or (GROUP == "eager" and JOINT != "boundary" and not FEEDBACK)
    or (RESERVE == "cut" and JOINT != "cut" and not REPAIR)
    or ((JOINT == "boundary" or FEEDBACK) and (RESERVE == "stock" or os.getenv("BENCH_LEAD") != "120"))
):
    raise ValueError("invalid joint preparation profile")
if FIRST_WAVE and (
    LAYER != "hysteria" or not EXIT_EDGE or RATE != 60 or PARALLEL != 4
    or (os.getenv("BENCH_ACCESS_DELAY"), os.getenv("BENCH_EXIT_DELAY")) not in
       (("20", "20"), ("10", "20"), ("20", "10"), ("10", "10"))
    or os.getenv("BENCH_LOSS") != "0%"
    or (SOAK and JOINT != "long") or MIHOMO or DUAL != "off"
    or (JOINT == "off" and (ROLLOVER or TRIAL_SERVER or RESERVE != "off"))
):
    raise ValueError("first wave needs Hysteria2 and an isolated fixed exit")


LEAD = os.getenv("BENCH_LEAD", "off")
if LEAD != "off" and (
    not FIRST_WAVE or LEAD not in ("none", "0", "40", "120", "fault")
    or os.getenv("BENCH_ACCESS_DELAY") != "20" or os.getenv("BENCH_EXIT_DELAY") != "20"
):
    raise ValueError("invalid ingress preparation profile")


def receive(s, size):
    data = bytearray()
    while len(data) < size:
        chunk = s.recv(min(size - len(data), 262144))
        if not chunk:
            raise EOFError(len(data))
        data.extend(chunk)
    return data


def accept_fixture_connect(s):
    import base64

    # Leave any coalesced payload in the socket for the byte checks below.
    end = s.recv(8192, socket.MSG_PEEK).find(b"\r\n\r\n")
    header = receive(s, end + 4) if end >= 0 else bytearray()
    while not header.endswith(b"\r\n\r\n"):
        if len(header) >= 8192:
            raise ValueError("oversize CONNECT fixture request")
        header.extend(receive(s, 1))
    request, *fields = bytes(header).split(b"\r\n")
    auth = [
        value.strip()
        for key, _, value in (field.partition(b":") for field in fields)
        if key.lower() == b"proxy-authorization"
    ]
    if request != b"CONNECT 192.0.2.1:443 HTTP/1.1" or auth != [
        b"Basic " + base64.b64encode(b"fixture:local")
    ]:
        raise ValueError("wrong CONNECT fixture request")
    s.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")


class ExitServer(socketserver.ThreadingTCPServer):
    def server_activate(self):
        self.phases = []
        self.accepts = []
        self.authenticated = []
        self.unused = []
        self.heads = []
        self.stages = []
        if FAST in ("exit", "both"):
            self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_FASTOPEN, 128)
        super().server_activate()

    def get_request(self):
        connection = super().get_request()
        if LEAD != "off" or CHAIN or WAVE:
            self.accepts.append(time.monotonic_ns())
        return connection

    # Eight simultaneous opens exceed Python 3.14's default queue of five.
    request_queue_size = int(os.getenv("BENCH_EXIT_BACKLOG", "128"))
    if request_queue_size not in (5, 128):
        raise ValueError("fixture backlog must be 5 or 128")


class Target(socketserver.BaseRequestHandler):
    def handle(self):
        s = self.request
        # A healthy breaker run checks one silent stream again after 40 s.
        s.settimeout(55 if BREAKER != "off" and (not REPLACE_PEER or CYCLES > 1) else 10)
        if FIRST_WAVE or TRACE_OPEN:
            accepted = time.monotonic_ns()
        if HTTP_EXIT:
            accept_fixture_connect(s)
            if FIRST_WAVE:
                connected = time.monotonic_ns()
        elif not DIRECT:
            version, n = receive(s, 2)
            methods = receive(s, n)
            method = 2 if PROFILE else 0
            assert version == 5 and method in methods
            if FAST != "off":
                method_at = time.monotonic()
            if TRACE_OPEN:
                greeting = time.monotonic_ns()
            s.sendall(bytes([5, method]))
            if PROFILE:
                if ((JOINT == "peer" and 2 <= (accepted-self.server.origin)/1e9 < 8)
                        or (JOINT == "broken" and 3.32 <= (accepted-self.server.origin)/1e9 < 3.52)):
                    # Only close idle method-selected sockets. Ordinary dials
                    # send credentials on the next round trip.
                    s.settimeout(0.12 if JOINT == "broken" else 0.25)
                    try:
                        s.recv(1, socket.MSG_PEEK)
                    except socket.timeout:
                        self.server.peer_closes.append(time.monotonic_ns()-self.server.origin)
                        return
                    finally:
                        s.settimeout(10)
                if RESERVE in ("warm", "cut") and not s.recv(1, socket.MSG_PEEK):
                    if SPLIT_EXIT:
                        self.server.unused.append(time.monotonic_ns())
                    return
                assert receive(s, 2) == bytes([1, 7])
                username = bytes(receive(s, 7))
                assert username == b"fixture" or (SHARE and username == b"second2")
                assert receive(s, 1) == bytes([5])
                assert receive(s, 5) == b"local"
                if FAST != "off":
                    auth_at = time.monotonic()
                if TRACE_OPEN:
                    auth = time.monotonic_ns()
                s.sendall(bytes([1, 0]))
            assert receive(s, 10) == bytes([5, 1, 0, 1, 192, 0, 2, 1, 1, 187])
            if FAST != "off":
                connect_at = time.monotonic()
            if TRACE_OPEN:
                command = time.monotonic_ns()
            s.sendall(bytes([5, 0, 0, 1, 127, 0, 0, 1, 0, 0]))
            if FIRST_WAVE:
                connected = time.monotonic_ns()
        if FACTOR:
            self.server.authenticated.append(time.monotonic_ns())
        target = self.server
        if SHARE:
            actor = receive(s, 1)[0]
            if actor not in (0, 1) or username != (b"fixture", b"second2")[actor]:
                raise ValueError("wrong authenticated exit for user")
            if SPLIT_EXIT and self.server.server_address[1] != (19444, 19447)[actor]:
                raise ValueError("crossed fixed exits")
            target = self.server.peers[actor]
            target.accepts.append(time.monotonic_ns())
        op = s.recv(1)
        if FAST_FLOW:
            self.server.handshakes.append([round((auth_at-method_at)*1e9),round((connect_at-auth_at)*1e9)])
        elif FAST != "off" and op == b"e" and len(self.server.phases) < 101:
            self.server.phases.append((
                (auth_at - method_at) * 1000,
                (connect_at - auth_at) * 1000,
                (time.monotonic() - connect_at) * 1000,
            ))
        if FIRST_WAVE:
            if op != b"e":
                raise ValueError("unexpected first wave payload")
            payload = receive(s, 8)
            self.server.phases.append((int.from_bytes(payload, "big"), accepted, connected, time.monotonic_ns()))
            s.sendall(payload)
            if JOINT == "long" and int.from_bytes(payload, "big") == 1:
                for _ in range(SOAK):
                    s.sendall(receive(s, 8))
            return
        if FLOW and op in (b"d", b"u"):
            stream = receive(s, 1)[0]
            if stream >= PARALLEL:
                raise ValueError("wrong flow index")
            if op == b"d":
                send_flow(s, target.blocks[stream], target.source_stamps if TIMELINE else None)
            else:
                times = read_flow(s, target.blocks[stream])
                target.phases.append((stream, times))
                s.sendall(b"K")
            return
        if op == b"d":
            s.sendall(BLOCKS)
        elif op == b"u":
            if receive(s, len(BLOCKS)) == BLOCKS:
                s.sendall(b"K")
        elif op == b"j" and JITTER != "off":
            request = receive(s, 8)
            time.sleep(0.05)
            s.sendall(request)
        elif op == b"s" and DELAY != "off":
            request = receive(s, 8)
            time.sleep(0.6)
            s.sendall(request)
        elif op == b"e":
            prefix = b""
            while True:
                data = s.recv(1024)
                if not data:
                    break
                if TRACE_OPEN and actor == 1 and len(prefix) < 8:
                    prefix += data[:8-len(prefix)]
                    if len(prefix) == 8 and (STAGE_TRACE or prefix == bytes(8)):
                        stages = (accepted, greeting, auth, command, time.monotonic_ns())
                        if prefix == bytes(8):
                            self.server.heads.append(stages)
                        # The persistent echo starts with "init", outside the fresh sequence.
                        if STAGE_TRACE and (number := int.from_bytes(prefix, "big")) < 72:
                            self.server.stages.append((number, stages))
                s.sendall(data)


def port():
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def process(cmd, env=None, *, pass_fds=()):
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, env=env, pass_fds=pass_fds)
    try:
        time.sleep(0.16)
        if p.poll() is not None:
            raise RuntimeError(cmd[0])
        yield p
    finally:
        if p.poll() is None:
            p.terminate()
        p.wait(timeout=5)


def cpu(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().split()
    return (int(fields[13]) + int(fields[14])) / os.sysconf("SC_CLK_TCK")


def percentiles(values):
    import math

    ordered = sorted(values)
    return {
        f"p{p}": round(ordered[math.ceil(len(values) * p / 100) - 1], 3)
        for p in (50, 95, 99)
    }


def throttles():
    try:
        group = next(
            line[3:]
            for line in Path("/proc/self/cgroup").read_text().splitlines()
            if line.startswith("0::")
        )
        counters = Path("/sys/fs/cgroup", group.lstrip("/"), "cpu.stat").read_text()
        return int(dict(line.split() for line in counters.splitlines())["nr_throttled"])
    except (OSError, StopIteration, KeyError, ValueError):
        return None


def meter_io(pid):
    io = dict(line.split() for line in Path(f"/proc/{pid}/io").read_text().splitlines())
    return dict(write_calls=int(io["syscw:"]), write_bytes=int(io["wchar:"]))


def counters(processes):
    return {
        name: dict(
            cpu=cpu(p.pid),
            **(meter_io(p.pid) if METER != "off" else {}),
            rss_kib=int(
                Path(f"/proc/{p.pid}/status").read_text().split("VmRSS:")[1].split()[0]
            ),
            fds=len(list(Path(f"/proc/{p.pid}/fd").iterdir())),
        )
        for name, p in processes.items()
    }


def soak(connect, pool, first, processes):
    """Fail on the first disconnect or byte mismatch. Never reconnect the sentinel."""

    short, echo = [], []
    with connect() as sock:
        sock.sendall(b"eX")
        assert receive(sock, 1) == b"X"
        start = time.monotonic()
        before = counters(processes)
        tick = 0
        while True:
            # Overlap new streams with the sentinel, including at the final tick.
            batch = (
                [pool.submit(first, None) for _ in range(max(PARALLEL - 1, 1))]
                if tick % 5 == 0
                else []
            )
            payload = tick.to_bytes(8, "big")
            sent = time.monotonic()
            sock.sendall(payload)
            assert receive(sock, len(payload)) == payload
            echo.append((time.monotonic() - sent) * 1000)
            short.extend(f.result() for f in batch)
            elapsed = time.monotonic() - start
            if tick % 60 == 0 or elapsed >= SOAK:
                print(
                    json.dumps(
                        dict(
                            phase="soak",
                            ws_mux=MUX,
                            seconds=round(elapsed, 2),
                            echoes=len(echo),
                            short=len(short),
                            reuse_ms=percentiles(echo),
                            new_ms=percentiles(short),
                            processes=counters(processes),
                        )
                    ),
                    flush=True,
                )
            if elapsed >= SOAK:
                return dict(
                    seconds=round(elapsed, 2),
                    echoes=len(echo),
                    short=len(short),
                    reuse_ms=percentiles(echo),
                    new_ms=percentiles(short),
                    before=before,
                    after=counters(processes),
                )
            tick += 1
            time.sleep(max(0, start + min(tick, SOAK) - time.monotonic()))


def udp_packets():
    lines = Path("/proc/net/snmp").read_text().splitlines()
    header, values = [line.split() for line in lines if line.startswith("Udp:")]
    return int(values[header.index("OutDatagrams")])


def check_fixture_child(core):
    if Path("/proc/self/ns/net").readlink().as_posix() == os.environ["BENCH_PARENT_NET"]:
        raise RuntimeError("requires private loopback")
    if core.args != [TRIAL_SERVER or XRAY, "run", "-c", "server.json"] or core.poll() is not None:
        raise RuntimeError("missing temporary server child")


def fixture_carriers():
    """Established server-side sockets for the isolated WS listener only."""
    entries = Path("/proc/net/tcp").read_text().splitlines()[1:]
    return {fields[9] for fields in map(str.split, entries)
            if fields[1] == f"0100007F:{19443:04X}" and fields[3] == "01"}


def age_carrier(connect):
    seen = set()
    changes = []
    start = time.monotonic()
    for i in range(180):
        time.sleep(max(0, start+i/4-time.monotonic()))
        payload = (1000+i).to_bytes(8, "big")
        with connect() as sock:
            sock.settimeout(3)
            sock.sendall(b"e"+payload)
            if receive(sock, len(payload)) != payload:
                raise RuntimeError("invalid precondition echo")
        live = fixture_carriers()
        if not live:
            raise RuntimeError("no carrier during warmup")
        if live - seen:
            changes.append(i+1)
        seen.update(live)
    time.sleep(max(0, start+45-time.monotonic()))
    return dict(precondition=180, opened_at=changes)


def measure_idle(connect, processes):
    before = throttles()
    evidence = age_carrier(connect)
    start = time.monotonic()
    idle = []
    for offset in (0, 8, 18, 35):
        time.sleep(max(0, start+offset-time.monotonic()))
        idle.append(dict(seconds=round(time.monotonic()-start, 3),
                         carriers=len(fixture_carriers()), resources=counters(processes)))
    elapsed = []
    for i in range(10):
        stamp = time.monotonic()
        payload = (2000+i).to_bytes(8, "big")
        with connect() as sock:
            sock.settimeout(3)
            sock.sendall(b"e"+payload)
            if receive(sock, len(payload)) != payload:
                raise RuntimeError("bad idle resume")
        elapsed.append(round((time.monotonic()-stamp)*1000, 3))
    print(json.dumps(dict(**evidence, budget=NATIVE, digest=os.environ["BENCH_NATIVE_DIGEST"],
                          idle=idle, resume_ms=elapsed, throttles=throttles()-before)), flush=True)


def reserve_metrics(bridge, start_cpu):
    import resource
    extra = dict(reserve=RESERVE, exit_rtt_ms=2*int(os.environ["BENCH_EXIT_DELAY"]),
                 fixture_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                 fixture_cpu=round(time.process_time()-start_cpu, 4),
                 stats=bridge.reserve.stats.copy() if bridge else {})
    if PLAIN_PATH:
        extra.update(layer=LAYER, direct=DIRECT, exit_rtt_ms=0 if DIRECT else extra["exit_rtt_ms"],
                     brutal_mbps=RATE if LAYER == "hysteria" else None)
    if TRIAL_SERVER:
        events = Path("reserve.events")
        data = events.read_bytes() if events.exists() else b""
        if set(data) - set(b"HMSPFC"):
            raise ValueError("invalid reserve events")
        extra.update(digest=os.environ["BENCH_NATIVE_DIGEST"], soak=SOAK)
        if METER != "off":
            extra.update(meter=METER)
        if GROUP != "off":
            extra.update(group=GROUP)
        if ALL_CUT:
            extra.update(all_cut=True)
        mapped = Path("reserve.counts")
        keys = ("hit", "miss", "stale", "prepared", "failed", "cut")
        if PATH_PAIR:
            extra.update(path_sender=PATH_SENDER if RESERVE == "warm" else "stock",
                         path_group="recovery" if RESERVE == "warm" else "off")
        if HTTP_CONTROL:
            extra.update(path_exit="http-auth", path_group="off")
        if METER == "mapped" or (PATH_PAIR and RESERVE == "warm" and not DIRECT and not HTTP_CONTROL):
            import struct
            if events.exists():
                raise ValueError("unexpected file events")
            extra["stats"] = dict(zip(keys, struct.unpack("<6Q", mapped.read_bytes())))
        elif mapped.exists():
            raise ValueError("unexpected mapped counters")
        elif RESERVE != "stock" and not DIRECT and not HTTP_CONTROL:
            extra["stats"] = {key: data.count(code) for key, code in zip(
                ("hit", "miss", "stale", "prepared", "failed", "cut"), b"HMSPFC")}
        elif data:
            raise ValueError("reserve active in control")
    return extra


def ingress_route(client, server):
    # Both control and treatment have identical routes. Restrict the extra
    # destination to one synthetic echo listener and the fixture identity.
    client["inbounds"].append(dict(client["inbounds"][0], port=19445,
                                   settings=dict(address=HOST, port=19446, network="tcp")))
    server["outbounds"].append(dict(protocol="freedom", tag="local-test",
                                    settings=dict(finalRules=[dict(action="allow", ip=[HOST+"/32"])])))
    fixed, = server["routing"]["rules"]
    server["routing"]["rules"].insert(0, dict(fixed, ip=[HOST+"/32"], port="19446",
                                             outboundTag="local-test"))
    fixed.update(ip=["192.0.2.1/32"], port="443")


def ingress_echo(listener, signal):
    with socket.create_connection((HOST, 19445), timeout=2) as app:
        start = time.monotonic_ns()
        app.sendall(b"open")
        peer, _ = listener.accept()
        with peer:
            peer.settimeout(2)
            if receive(peer, 4) != b"open":
                raise RuntimeError("bad local request")
            arrived = time.monotonic_ns()
            if LEAD == "fault":
                time.sleep(0.6)
            else:
                peer.sendall(b"okay")
        if LEAD == "fault":
            closed = time.monotonic_ns()
            # The remote FIN need not propagate to this stream immediately.
            app.settimeout(0.25)
            outcome = "eof"
            try:
                if app.recv(1):
                    raise RuntimeError("unexpected local response")
            except ConnectionResetError:
                outcome = "reset"
            except socket.timeout:
                outcome = "timeout"
            return dict(probe_ns=[t-signal for t in (start, arrived, closed)],
                        outcome=outcome, finished_ns=time.monotonic_ns()-signal)
        elif receive(app, 4) != b"okay":
            raise RuntimeError("bad local response")
        return dict(probe_ns=[t-signal for t in (start, arrived, time.monotonic_ns())])


def timed_payload(sock, expected):
    """Timestamp first byte, quarter boundaries and end at the receiver."""
    size = len(expected)
    points = []
    start = 0
    for end in (1, size//4, size//2, 3*size//4, size):
        chunk = receive(sock, end-start)
        points.append(time.monotonic_ns())
        if chunk != expected[start:end]:
            raise RuntimeError("flow payload mismatch")
        start = end
    return points


FLOW_CHUNK = 256 * 1024
FLOW_TOTAL = 64 * 1024**2


def send_flow(sock, block, stamps=None):
    if not LONG_FLOW:
        return sock.sendall(block)
    for i in range(FLOW_TOTAL // PARALLEL // FLOW_CHUNK):
        sock.sendall(block[:1] + bytes([i]) + block[2:FLOW_CHUNK])
        if stamps is not None:
            stamps.append(time.monotonic_ns())


def read_flow(sock, block):
    if not LONG_FLOW:
        return timed_payload(sock, block)
    # Bound allocations and record complete, verified chunks on one clock.
    first = receive(sock, 1)
    points = [time.monotonic_ns()]
    for i in range(FLOW_TOTAL // PARALLEL // FLOW_CHUNK):
        data = first + receive(sock, FLOW_CHUNK - len(first))
        if data != block[:1] + bytes([i]) + block[2:FLOW_CHUNK]:
            raise RuntimeError("bad flow chunk")
        points.append(time.monotonic_ns())
        first = b""
    return points


def fresh_requests(connect, origin):
    """Independent application opens, even while earlier echoes are stalled."""
    def request(i):
        token = i.to_bytes(8, "big")
        start = time.monotonic_ns()
        with connect() as sock:
            sock.sendall(b"e"+token)
            first = receive(sock, 1)
            arrival = time.monotonic_ns()
            if first+receive(sock, 7) != token:
                raise RuntimeError("bad fresh echo")
        return [start-origin, arrival-origin]

    with ThreadPoolExecutor(max_workers=40) as workers:
        tasks = []
        for i in range(72):
            due = origin + (62_500_000 + i*125_000_000 if i else PROBE_US*1000)
            time.sleep(max(0, (due-time.monotonic_ns())/1e9))
            tasks.append(workers.submit(request, i))
        return [task.result() for task in tasks]


def measure_flow(connect, target, processes):
    if WINDOWS == 1:
        return flow_window(connect, target, processes)
    with connect() as live:
        previous = {}
        for index in range(WINDOWS):
            target.phases.clear()
            if not FACTOR:
                target.accepts.clear()
            flow_window(connect, target, processes, live, index, previous)


def verify_live(live, index_window):
    # The fixture consumes the operation byte just once per connection.
    token = index_window.to_bytes(4, "big") if index_window else b"init"
    live.sendall(token if index_window else b"e"+token)
    if receive(live, 4) != token:
        raise RuntimeError("initial echo failed")


def second_client(server, client, local):
    from copy import deepcopy
    peer = deepcopy(client)
    token = str(uuid.uuid4())
    peer["inbounds"][0]["port"] = local
    peer["outbounds"][0]["streamSettings"]["hysteriaSettings"]["auth"] = token
    server["inbounds"][0]["settings"]["clients"].append(dict(auth=token, email="second2"))
    exit_config = deepcopy(server["outbounds"][1])
    exit_config["tag"] = "peer-out"
    if SPLIT_EXIT:
        exit_config["settings"]["servers"][0]["port"] = 19447
    exit_config["settings"]["servers"][0]["users"][0]["user"] = "second2"
    server["outbounds"].append(exit_config)
    rule = server["routing"]["rules"][0]
    server["routing"]["rules"].append(dict(rule, user=["second2"], outboundTag="peer-out"))
    return peer


def peer_socket(port, actor):
    sock = socket.create_connection((HOST, port), timeout=10)
    try:
        sock.sendall(bytes([actor]))
        return sock
    except OSError:
        sock.close()
        raise


def sustained_peers(ports, target, processes, gate, start_cpu):
    # Keep both sockets and the three processes alive across all windows.
    listeners = (target, target.secondary)
    queues = [{}, {}]
    last_stats = {}
    carried = [0, 0]
    with contextlib.ExitStack() as stack, ThreadPoolExecutor(max_workers=2) as pool:
        sockets = [stack.enter_context(peer_socket(port, i)) for i, port in enumerate(ports)]
        for index in range(WINDOWS):
            if IDLE_TEST or SHIFT:
                # Shift the next burst without changing any active transfer clocks.
                idle_ms = (100, 300, 480)[index % 3] if 15 <= index < 30 else 0
                if SHIFT and index:
                    idle_ms = (100, 300, 480)[(SHIFT+index-2) % 3]
                before_idle = time.monotonic_ns()
                if idle_ms:
                    time.sleep(idle_ms/1000)
                idle_ns = time.monotonic_ns()-before_idle
            def actor(i):
                def connect():
                    return peer_socket(ports[i], i)
                return flow_window(connect, target.peers[i], processes, sockets[i], index,
                                   queues[i], shared=(gate, target, i))

            peers = list(pool.map(actor, range(2)))
            # The initial echo opens one exit per actor only in window zero.
            expected = [74+int(index == 0), 144+int(index == 0)]
            # Let the final unused prediction expire before closing the ledger.
            if TRACE_OPEN and index == WINDOWS-1:
                time.sleep(1.5)
            counts = [len(s.accepts) for s in listeners]
            unused = [len(s.unused) for s in listeners]
            opening = {}
            if TRACE_OPEN:
                # Attribute a socket to the window where it is used or expires.
                raw = counts
                carried = [a+c-u-n for a,c,u,n in zip(raw, carried, unused, expected)]
                if carried not in ([0,0], [0,1]) or (index == WINDOWS-1 and any(carried)):
                    raise RuntimeError("unsettled forecast")
                counts = [n+u for n,u in zip(expected, unused)]
                heads = [[t-target.origin for t in h] for h in target.secondary.heads]
                target.secondary.heads.clear()
                if len(heads) != 2:
                    raise RuntimeError("missing peer head")
                opening.update(raw_listeners=raw, carried=carried, heads=heads)
                if STAGE_TRACE:
                    stages = [[n, *(t-target.origin for t in h)] for n, h in target.secondary.stages]
                    target.secondary.stages.clear()
                    if len(stages) != 144:
                        raise RuntimeError("incomplete peer stage trace")
                    opening["stages"] = stages
                if IDLE_TEST or SHIFT:
                    opening.update(idle_ms=idle_ms, idle_ns=idle_ns)
                    if index == WINDOWS-1:
                        opening["drained"] = counters(processes)
            if [p["accepts"] for p in peers] != expected or [a-u for a, u in zip(counts, unused)] != expected:
                raise RuntimeError("unexpected exit or persistent reconnect")
            out = reserve_metrics(None, start_cpu)
            totals = out["stats"]
            if TRACE_OPEN:
                opening["raw_prepared"] = totals["prepared"]
                totals["prepared"] -= sum(carried)
            out["stats"] = {k: v-last_stats.get(k, 0) for k, v in totals.items()}
            last_stats = totals
            for live in sockets:
                # Verify liveness at the end as well, including after minute 30.
                verify_live(live, WINDOWS+index)
            if any(p.poll() is not None for p in processes.values()):
                raise RuntimeError("fixture process exited")
            rx = {}
            if RX_MODE != "off":
                trace = Path("credit.trace").read_text().splitlines()
                if len(trace) != index+1:
                    raise RuntimeError("missing or duplicate upload credit trace")
                rx.update(rx_mode=RX_MODE, credit=list(map(int, trace[-1].split())))
            print(json.dumps(dict(peers=peers, listeners=counts, unused=unused, outbound=out,
                                  margin=MARGIN, lease_trial=True, cross_window=True,
                                  continuity=[index, WINDOWS+index], cumulative=totals,
                                  **opening, **rx, **(dict(stream_kib=STREAM_KIB) if STREAM_KIB else {}),
                                  **(dict(first_us=PROBE_US) if DUAL_REPEAT else {}))), flush=True)
            for listener, peer in zip(listeners, target.peers):
                listener.accepts.clear()
                listener.unused.clear()
                peer.accepts.clear()
                peer.phases.clear()


def shared_flow(ports, target, processes):
    from types import SimpleNamespace
    start_cpu = time.process_time()
    clock_offset = time.time_ns()-time.monotonic_ns()
    target.peers = [SimpleNamespace(accepts=[], phases=[]) for _ in ports]
    if SPLIT_EXIT:
        target.secondary.peers = target.peers

    def ready():
        target.origin = time.monotonic_ns()
        print(target.origin, flush=True)

    gate = threading.Barrier(2, action=ready, timeout=10)

    if DUAL_RUN:
        return sustained_peers(ports, target, processes, gate, start_cpu)

    def actor(i):
        def connect():
            return peer_socket(ports[i], i)
        return flow_window(connect, target.peers[i], processes, shared=(gate, target, i))

    with ThreadPoolExecutor(max_workers=2) as pool:
        peers = list(pool.map(actor, range(2)))
    expected = [75, 145 if LIGHT_PEER else 75]
    if SPLIT_EXIT:
        listeners = (target, target.secondary)
        accepts = [len(s.accepts) for s in listeners]
        unused = [len(s.unused) for s in listeners]
        if [p["accepts"] for p in peers] != expected or [a-u for a, u in zip(accepts, unused)] != expected:
            raise RuntimeError("unaccounted split exit sockets")
        extra = {}
        if MARGIN != "off":
            extra["margin"] = MARGIN
        if LEASE:
            extra["lease_trial"] = True
            if CROSS_WINDOW:
                extra["cross_window"] = True
        if FLIGHT_TRACE:
            drift = time.time_ns()-time.monotonic_ns()-clock_offset
            points = []
            for line in Path("flight.trace").read_text().splitlines():
                stamp, *values = map(int, line.split())
                ns = stamp-clock_offset-target.origin
                if LEASE:
                    if 4_000_000_000 <= ns <= 6_500_000_000 or 8_000_000_000 <= ns <= 10_000_000_000:
                        points.append([ns, *values])
                elif 5_500_000_000 <= ns <= 6_500_000_000:
                    points.append([ns, *values[:6]])
            extra.update(flight=points, drift_ns=drift)
        print(json.dumps(dict(peers=peers, listeners=accepts, unused=unused, **extra,
                              outbound=reserve_metrics(None, start_cpu))), flush=True)
        return
    if len(target.accepts) != sum(expected) or [p["accepts"] for p in peers] != expected:
        raise RuntimeError("unexpected number of shared exit opens")
    print(json.dumps(dict(peers=peers)), flush=True)


def flow_window(connect, target, processes, persistent=None, index_window=0, previous=None, shared=None):
    check_fixture_child(processes["core"])
    if TIMELINE:
        target.source_stamps = []
    target.blocks = [bytes([shared[2] if shared else i])+BLOCKS[1:] for i in range(PARALLEL)]
    before = throttles()
    records = [counters(processes)]
    packet_start = udp_packets()
    start_cpu = time.process_time()

    # Every ordered pair of start offsets occurs once per cyclic block.
    cycle = (0, 0, 3, 0, 7, 3, 3, 7, 7)
    shift = cycle[index_window % len(cycle)] if UPLOAD_SHIFT == "cycle" else int(UPLOAD_SHIFT)
    upload_sent = [] if UPLOAD_MIB else None
    light = LIGHT_PEER and shared[2] == 1

    def transfer(op, stream):
        if shift and op == b"u":
            start_at = origin + (20 + shift)*10**9
            time.sleep(max(0, (start_at-time.monotonic_ns())/1e9))
        if STAGGER and shared[2] == 1 and op == b"d":
            time.sleep(max(0, (origin+STAGGER*10**9-time.monotonic_ns())/1e9))
        steps = [time.monotonic_ns()] if CHAIN else []
        if CHAIN:
            for n in range(2):
                with connect() as request:
                    payload = op+bytes([n])
                    request.sendall(b"e"+payload)
                    if receive(request, 2) != payload:
                        raise RuntimeError("missing prerequisite")
                steps.append(time.monotonic_ns())
        start = time.monotonic_ns()
        with connect() as sock:
            sock.sendall(op + bytes([stream]))
            if op == b"d":
                points = read_flow(sock, target.blocks[stream])
            else:
                send_flow(sock, target.blocks[stream], upload_sent)
                if receive(sock, 1) != b"K":
                    raise RuntimeError("upload not acknowledged")
                points = dict(target.phases)[stream]
            return [*steps, start, *points, time.monotonic_ns()]

    events = []
    if FACTOR == 6 or CONTROL in DECISION_MODES:
        clock_offset = time.time_ns()-time.monotonic_ns()
    if FAST_FLOW:
        target.handshakes = []
        initial_fast = fast_counts()
        cold_start = time.monotonic_ns()
    session = connect() if persistent is None else contextlib.nullcontext(persistent)
    with session as live, ThreadPoolExecutor(max_workers=4) as pool:
        verify_live(live, index_window)
        if FAST_FLOW:
            cold_ns = time.monotonic_ns()-cold_start
            after_cold = fast_counts()
        if shared:
            gate, owner, _ = shared
            gate.wait()
            origin = owner.origin
        else:
            origin = time.monotonic_ns()
            if CONTROL != "off":
                print(origin, flush=True)
        if WAVE:
            probes = pool.submit(fresh_requests, connect, origin)
        for index, op in enumerate((b"d", b"u")):
            due = origin + index*20_000_000_000
            time.sleep(max(0, (due-time.monotonic_ns())/1e9))
            if light and index:
                upload_probes = pool.submit(fresh_requests, connect, due)
            jobs = [] if light else [pool.submit(transfer, op, i) for i in range(PARALLEL)]
            beats = []
            for tick in range(80):
                scheduled = due + tick*250_000_000
                time.sleep(max(0, (scheduled-time.monotonic_ns())/1e9))
                payload = (index_window*160+index*80+tick).to_bytes(8, "big")
                start = time.monotonic_ns()
                live.sendall(payload)
                if receive(live, 8) != payload:
                    raise RuntimeError("persistent echo failed")
                beats.append([start-due, time.monotonic_ns()-due])
                if tick in (0, 1, 2, 3, 7, 39, 79):
                    records.append(counters(processes))
            events.append(dict(op=op.decode(), beats=beats,
                               streams=[[t-due for t in job.result()] for job in jobs]))
        time.sleep(max(0, (origin+40_000_000_000-time.monotonic_ns())/1e9))
    if sorted(i for i, _ in target.phases) != ([] if light else list(range(PARALLEL))):
        raise RuntimeError("incomplete uploads")
    extra = {}
    if WAVE:
        extra.update(fresh=probes.result(), accepts=len(target.accepts))
        if light:
            extra.update(upload_fresh=upload_probes.result())
    if CONTROL != "off":
        if os.environ["BENCH_COMPENSATION"] == "0":
            extra.update(compensation=False)
        elif FACTOR == 7 or CORE_BUILD:
            extra.update(compensation=True)
        if CORE_BUILD:
            extra.update(core_build=True)
            if MIHOMO:
                import hashlib
                if FAST_FLOW:
                    extra.update(tfo=dict(listener=FAST, enabled=FAST_CLIENT, cold_ns=cold_ns,
                        cold={k:v-initial_fast[k] for k,v in after_cold.items()},
                        warm={k:v-after_cold[k] for k,v in fast_counts().items()},
                        stages=target.handshakes))
                if TURN != "off":
                    trace = json.loads(Path("turn.trace").read_text())
                    if trace["Mode"]!=TURN:
                        raise RuntimeError("scheduler mismatch")
                    extra.update(turn=TURN, waits=trace["Waits"])
                cap_file = Path("flight-cap.trace")
                if cap_file.exists():
                    extra["flight_cap"] = int(cap_file.read_text())
                if shift or UPLOAD_SHIFT == "cycle":
                    extra["upload_shift_s"] = shift
                extra.update(client="mihomo", client_sha256=hashlib.sha256(Path(MIHOMO).read_bytes()).hexdigest())
            if CONTROL in GRID:
                meter = []
                for line in Path("grid.trace").read_text().splitlines():
                    name, index, size, peak = line.split()
                    if name != CONTROL or int(index) != len(meter):
                        raise RuntimeError("unexpected pacing mode or sample")
                    meter.append([int(size), int(peak)])
                if len(meter) != 150:
                    raise RuntimeError("incomplete sender samples")
                extra.update(meter=meter)
                if CONTROL in DECISION_MODES:
                    drift = time.time_ns()-time.monotonic_ns()-clock_offset
                    decisions = [list(map(int, line.split()))
                                 for line in Path("decisions.trace").read_text().splitlines()]
                    for point in decisions:
                        point[0] -= clock_offset+origin
                    extra.update(decisions=decisions, drift_ns=drift)
                    if TIMELINE:
                        stages = {"source":[v-origin for v in target.source_stamps]}
                        for key in ("selected","arrived","ready","consumed"):
                            stamps = json.loads(Path(key+".marks").read_text())
                            stages[key] = [v-clock_offset-origin for v in stamps]
                        extra.update(stages=stages)
                        if RETRY_TRACE:
                            retry = {}
                            for side in ("server","client"):
                                events_log = json.loads(Path(side+".retry").read_text())
                                if events_log is None:
                                    events_log = []
                                for event in events_log:
                                    event[3] -= clock_offset+origin
                                    if event[4]:
                                        event[4] -= clock_offset+origin
                                retry[side] = events_log
                            extra.update(retry=retry)
        extra.update(control=CONTROL, digest=os.environ["BENCH_NATIVE_DIGEST"])
    if FLOW_CAP:
        queues = json.loads(subprocess.check_output(["tc", "-s", "-j", "qdisc", "show", "dev", "lo"]))
        extra.update(cap_mbps=FLOW_CAP, queues={
            q["handle"]: {k: q[k] for k in ("packets", "drops", "bytes")}
            for q in queues if q["kind"] == "netem" and q["handle"] in ("20:", "40:")})
        if previous is not None:
            totals = extra["queues"]
            if previous:
                extra["queues"] = {k: {name: n-previous[k][name] for name, n in q.items()}
                                   for k, q in totals.items()}
            previous.update(totals)
    if CHAIN or FACTOR:
        extra.update(outbound=reserve_metrics(None, start_cpu), accepts=len(target.accepts))
    if FACTOR == 6:
        drift = time.time_ns()-time.monotonic_ns()-clock_offset
        trace = [list(map(int, line.split())) for line in Path("sender.trace").read_text().splitlines()]
        for point in trace:
            point[0] -= clock_offset+origin
        extra.update(trace=trace, clock_drift_ns=drift, first_probe_us=PROBE_US)
        if UPLOAD_MIB:
            due = origin + 20_000_000_000
            extra["upload"] = dict(window_mib=UPLOAD_MIB, app=[t-due for t in upload_sent])
            if PROBE_EVENTS:
                phases = [line.split() for line in Path("probe.trace").read_text().splitlines()]
                extra["upload"]["phases"] = [[name, int(t)-clock_offset-due] for name, t in phases]
            for key in ("ingress", "egress"):
                stamps = json.loads(Path(key+".trace").read_text())
                extra["upload"][key] = [t-clock_offset-due for t in stamps]
    if FACTOR:
        extra.update(block=FACTOR, authenticated=len(target.authenticated))
    stream_size = FLOW_TOTAL//PARALLEL if LONG_FLOW else len(BLOCKS)
    result = dict(**extra, layer=LAYER, width=PARALLEL, bytes_per_stream=stream_size,
                          rate=RATE, loss=os.environ["BENCH_LOSS"], exit_rtt_ms=2*int(os.environ["BENCH_EXIT_DELAY"]),
                          elapsed_ns=time.monotonic_ns()-origin, events=events, resources=records,
                          packets=udp_packets()-packet_start, throttles=throttles()-before)
    if shared:
        if light:
            result.update(width=0, bytes_per_stream=0)
        return dict(result, actor=shared[2])
    print(json.dumps(result), flush=True)


def measure_first_wave(connect, target, processes):
    """Correlate four simultaneous echoes by ID, using one monotonic clock."""
    check_fixture_child(processes["core"])

    live = []
    beats = []

    def echo(seq, due):
        payload = seq.to_bytes(8, "big")
        start = time.monotonic_ns()
        if JOINT == "long" and seq == 1:
            live.append(stack.enter_context(connect()))
            context = contextlib.nullcontext(live[0])
        else:
            context = connect()
        with context as sock:
            opened = time.monotonic_ns()
            sock.sendall(b"e" + payload)
            first = receive(sock, 1)
            stamp = time.monotonic_ns()
            if first + receive(sock, 7) != payload:
                raise RuntimeError("wrong echo")
        return seq, due, start, opened, stamp

    before = throttles()
    start_cpu = time.process_time()
    records = [counters(processes)]
    samples = []
    extra = {}
    with ThreadPoolExecutor(max_workers=5) as pool, contextlib.ExitStack() as stack:
        probe = None
        if LEAD != "off":
            listener = stack.enter_context(socket.socket())
            listener.bind((HOST, 19446))
            listener.listen(1)
            listener.settimeout(2)
            signal = time.monotonic_ns()
            origin = signal + 120_000_000
            if LEAD != "none":
                lead_ms = 120 if LEAD == "fault" else int(LEAD)
                time.sleep(max(0, (origin-lead_ms*1_000_000-time.monotonic_ns())/1e9))
                probe = pool.submit(ingress_echo, listener, signal)
        else:
            origin = time.monotonic_ns()
        width = 2 if JOINT in ("pairs", "double") else 4
        spacing = 400_000_000 if JOINT in ("sparse", "quiet") else 250_000_000
        if JOINT in ("peer", "broken"):
            spacing = 255_000_000
            target.origin = origin
            target.peer_closes = []
        count = SOAK*4 if SOAK else (48 if JOINT in ("cut", "failure", "late", "peer") else 20)
        if CADENCE_TEST:
            from demand_schedule import cadence_offsets
            offsets = cadence_offsets(JOINT)
        for index in range(0, count, width):
            due = origin + (offsets[index]*1_000_000 if CADENCE_TEST else index * spacing)
            if JOINT == "late" and index >= 40:
                due += 20_000_000
            elif JOINT == "resume":
                due = origin + (0, 1600, 3200, 4220, 5240)[index//4]*1_000_000
            time.sleep(max(0, (due-time.monotonic_ns())/1e9))
            tasks = []
            for i in range(index, index+width):
                if CADENCE_TEST:
                    due = origin + offsets[i]*1_000_000
                    time.sleep(max(0, (due-time.monotonic_ns())/1e9))
                tasks.append(pool.submit(echo, i+1, due))
            samples.extend(task.result() for task in tasks)
            if JOINT == "long":
                payload = (index+10000).to_bytes(8, "big")
                started = time.monotonic_ns()
                live[0].sendall(payload)
                if receive(live[0], 8) != payload:
                    raise RuntimeError("persistent echo lost")
                beats.append(round((time.monotonic_ns()-started)/1e6, 3))
            if len(samples) % (20 if SOAK else 4) == 0:
                records.append(counters(processes))
        if JOINT == "long":
            time.sleep(max(0, (origin+SOAK*10**9-time.monotonic_ns())/1e9))
            extra.update(heartbeat_ms=beats, elapsed_ns=time.monotonic_ns()-origin)
        if JOINT != "off":
            time.sleep(1.3)
            if JOINT in ("peer", "broken"):
                extra.update(peer_closes_ns=sorted(target.peer_closes))
            extra.update(joint=JOINT, outbound=reserve_metrics(None, start_cpu),
                         drained=counters(processes))
        if LEAD != "off":
            extra.update(lead=LEAD, ready_ns=origin-signal, **(probe.result() if probe else dict(probe_ns=[])),
                         exit_accept_ns=[t-signal for t in target.accepts])
    phases = {seq: stamps for seq, *stamps in target.phases}
    if len(phases) != len(target.phases) or len(phases) != len(samples):
        raise RuntimeError("missing or repeated exit events")
    output = []
    for seq, due, start, opened, stamp in samples:
        points = [due, start, opened, *phases[seq], stamp]
        output.append(dict(seq=seq, offsets_ns=[t-origin for t in points]))
    print(json.dumps(dict(**extra, layer=LAYER, rate=RATE, exit="http" if HTTP_EXIT else "socks",
                          access_rtt_ms=2*int(os.environ["BENCH_ACCESS_DELAY"]),
                          loss=os.environ["BENCH_LOSS"], exit_rtt_ms=2*int(os.environ["BENCH_EXIT_DELAY"]),
                          samples=output, resources=records, throttles=throttles()-before)), flush=True)


def measure_crossload(core, connect, bulk_connect, processes, bridge=None):
    """Independent scheduled probes, alternating bulk transfers and a persistent echo."""
    check_fixture_child(core)

    def exchange(seq, scheduled, op):
        start = time.monotonic()
        payload = seq.to_bytes(8, "big")
        factory = connect if op == b"e" else bulk_connect
        with factory() as sock:
            sock.settimeout(4)
            if op == b"e":
                sock.sendall(op + payload)
                expected = payload
            elif op == b"d":
                sock.sendall(op)
                expected = BLOCKS
            else:
                sock.sendall(op + BLOCKS)
                expected = b"K"
            first = {}
            if TRIAL_SERVER and op == b"e":
                head = receive(sock, 1)
                first["ttfb_ms"] = round((time.monotonic()-start)*1000, 3)
                actual = head + receive(sock, len(expected)-1)
            else:
                actual = receive(sock, len(expected))
            if actual != expected:
                raise RuntimeError("native mixed payload mismatch")
        return dict(seq=seq, lag_ms=round((start-scheduled)*1000, 3),
                    ms=round((time.monotonic()-start)*1000, 3), op=op.decode(), **first)

    before = throttles()
    short, transfers, beats, resources = [], [], [], []
    if DEMAND != "off" or PATTERN:
        start_cpu = time.process_time()
        origin = time.monotonic()
        stages = [
            ("pairs", 8, [i*2+j for i in range(4) for j in (0, 0.5)]),
            ("sparse", 20, [8+i*1.5 for i in range(8)]),
            ("recovery", 28, [20+i*2+j for i in range(4) for j in (0, 0.5)]),
            ("dense", 39, [28+i/4 for i in range(40)]),
        ]
        if PATTERN:
            from demand_schedule import group_schedule, schedule
            stages = (group_schedule if GROUP != "off" else schedule)(PATTERN)
        resources.append(counters(processes))
        snapshots = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            for phase, end, offsets in stages:
                for offset in offsets:
                    scheduled = origin+offset
                    time.sleep(max(0, scheduled-time.monotonic()))
                    short.append(pool.submit(exchange, len(short)+1, scheduled, b"e"))
                time.sleep(max(0, origin+end-0.1-time.monotonic()))
                snapshots.append(dict(phase=phase, stats=reserve_metrics(None, start_cpu)["stats"]))
                resources.append(counters(processes))
            samples = [task.result() for task in short]
            if PATTERN:
                for item, offset in zip(samples, (t for _, _, ts in stages for t in ts), strict=True):
                    item["offset_s"] = offset
            time.sleep(max(0, origin+stages[-1][1]-time.monotonic()))
        print(json.dumps(dict(
            **reserve_metrics(None, start_cpu), samples=samples, resources=resources,
            elapsed=round(time.monotonic()-origin, 3), demand=DEMAND, snapshots=snapshots, pattern=PATTERN,
            throttles=throttles()-before, edge_loss=os.environ["BENCH_LOSS"],
        )), flush=True)
        return
    if RESERVE_BURST:
        start_cpu = time.process_time()
        with ThreadPoolExecutor(max_workers=4) as pool:
            origin = time.monotonic()
            for cycle in range(10):
                resources.append(counters(processes))
                for offset in (0, 0, 0, 0, 0.5, 1):
                    scheduled = origin + cycle*2.5 + offset
                    time.sleep(max(0, scheduled-time.monotonic()))
                    short.append(pool.submit(exchange, len(short)+1, scheduled, b"e"))
            samples = [task.result() for task in short]
            time.sleep(max(0, origin+25-time.monotonic()))
        resources.append(counters(processes))
        print(json.dumps(dict(
            **reserve_metrics(None, start_cpu), samples=samples, resources=resources,
            elapsed=round(time.monotonic()-origin, 3), burst_cycles=10,
            throttles=throttles()-before, edge_loss=os.environ["BENCH_LOSS"],
        )), flush=True)
        return
    count = 120 if RTO_LOAD or RESERVE != "off" else REQUESTS
    if TRIAL_SERVER and SOAK:
        count = SOAK*ROLLOVER
    start_cpu = time.process_time()
    timers = []
    if RTO_LOAD:
        initial = tcp_events()
    with ThreadPoolExecutor(max_workers=8) as pool, bulk_connect() as live:
        live.settimeout(4)
        live.sendall(b"einit")
        if receive(live, 4) != b"init":
            raise RuntimeError("missing initial heartbeat")

        def heartbeat(seq):
            stamp = time.monotonic()
            payload = seq.to_bytes(8, "big")
            live.sendall(payload)
            if receive(live, 8) != payload:
                raise RuntimeError("lost persistent connection")
            return round((time.monotonic()-stamp)*1000, 3)

        origin = time.monotonic()
        for i in range(count):
            scheduled = origin + i/ROLLOVER
            time.sleep(max(0, scheduled-time.monotonic()))
            short.append(pool.submit(exchange, i+1, scheduled, b"e"))
            if RTO_LOAD and i % 20 == 16:
                timers.append(socket_timers())
            if i % 20 == 0:
                op = b"u" if i % 40 else b"d"
                transfers.append(pool.submit(exchange, i+1, scheduled, op))
                resources.append(counters(processes))
            if i % 4 == 0:
                if beats and not beats[-1].done():
                    raise RuntimeError("overlapping heartbeat")
                beats.append(pool.submit(heartbeat, i+1))
        samples = [task.result() for task in short]
        bulk = [task.result() for task in transfers]
        heartbeat_ms = [task.result() for task in beats]
        time.sleep(max(0, origin + count/ROLLOVER - time.monotonic()))
        resources.append(counters(processes))
    if RESERVE != "off":
        extra = reserve_metrics(bridge, start_cpu)
    elif RTO_LOAD:
        extra = dict(profile=RTO, floor_us=FLOOR, seed=int(os.environ["BENCH_SEED"]),
                     hz=os.sysconf("SC_CLK_TCK"), timers=timers,
                     events={k: v-initial[k] for k,v in tcp_events().items()})
    else:
        extra = dict(budget=NATIVE, digest=os.environ["BENCH_NATIVE_DIGEST"])
    print(json.dumps(dict(
        **extra, resources=resources,
        elapsed=round(time.monotonic()-origin, 3), frequency=ROLLOVER, early=EARLY, mux=MUX,
        samples=samples, bulk=bulk, bytes_per_transfer=len(BLOCKS), heartbeat_ms=heartbeat_ms,
        throttles=throttles()-before, edge_loss=os.environ["BENCH_LOSS"],
    )), flush=True)


def tcp_events():
    events = {}
    for path in ("netstat", "snmp"):
        lines = Path("/proc/net", path).read_text().splitlines()
        for header, values in zip(lines[::2], lines[1::2]):
            if header.startswith(("TcpExt:", "Tcp:")):
                for key, value in zip(header.split()[1:], values.split()[1:]):
                    if key in ("TCPTimeouts", "TCPLossProbes", "TCPSpuriousRTOs",
                               "TCPLossProbeRecovery", "RetransSegs"):
                        events[key] = int(value)
    return events


def socket_timers():
    result = {}
    front = f"0100007F:{19443:04X}"
    for row in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        fields = row.split()
        if fields[3] == "01" and front in fields[1:3]:
            side = "down" if fields[1] == front else "up"
            result.setdefault(side, []).append(int(fields[12]))
    return result


@contextlib.contextmanager
def frontend(cmd):
    if RTO not in ("down", "paired"):
        with process(cmd) as child:
            yield child
        return
    # Same inherited listener for both arms. No host-wide timer changes.
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if FLOOR:
            listener.setsockopt(socket.IPPROTO_TCP, 45, FLOOR)
        listener.bind(("127.0.0.1", 19443))
        listener.listen(511)
        fd = listener.fileno()
        with process(cmd, dict(os.environ, NGINX=f"{fd};"), pass_fds=(fd,)) as child:
            listener.close()
            yield child


def measure_rollover(core, connect, processes):
    check_fixture_child(core)
    before = throttles()
    ids = {}
    samples = []
    origin = time.monotonic()
    resources = []
    diagnostic = RTO != "off"
    if diagnostic:
        resources.append(counters(processes))
        previous = tcp_events()
    for i in range(108 if diagnostic else REQUESTS):
        if NATIVE and i % 20 == 0:
            resources.append(counters(processes))
        scheduled = origin + i/ROLLOVER
        time.sleep(max(0, scheduled-time.monotonic()))
        payload = (i+1).to_bytes(8, "big")
        start = time.monotonic()
        with connect() as sock:
            sock.settimeout(2)
            sock.sendall(b"e"+payload)
            if receive(sock, len(payload)) != payload:
                raise RuntimeError("incorrect rollover response")
            duration = time.monotonic()-start
        live = fixture_carriers()
        samples.append(dict(seq=i+1, lag_ms=round((start-scheduled)*1000, 3),
                            ms=round(duration*1000, 3),
                            carriers=sorted(ids.setdefault(k, len(ids)+1) for k in live)))
        if diagnostic:
            current = tcp_events()
            samples[-1].update(timers=socket_timers(),
                               events={k: v-previous[k] for k, v in current.items()})
            previous = current
    extra = {}
    if diagnostic:
        resources.append(counters(processes))
        extra.update(direction=RTO, floor_us=FLOOR, seed=int(os.environ["BENCH_SEED"]),
                     hz=os.sysconf("SC_CLK_TCK"), resources=resources)
    if NATIVE:
        time.sleep(max(0, origin + REQUESTS/ROLLOVER - time.monotonic()))
        resources.append(counters(processes))
        extra.update(budget=NATIVE, digest=os.environ["BENCH_NATIVE_DIGEST"],
                     elapsed=round(time.monotonic()-origin, 3), resources=resources)
    print(json.dumps(dict(frequency=ROLLOVER, early=EARLY, mux=MUX, samples=samples, **extra,
                          throttles=throttles()-before, edge_loss=os.environ["BENCH_LOSS"])),
          flush=True)


def measure_breaker(core, env, connect, bulk_connect, client, nginx):
    """Fixed rate of numbered operations, with no application retry."""
    import importlib.util

    check_fixture_child(core)
    path = Path(__file__).resolve().parents[2] / "rewrite/client/transport_breaker.py"
    spec = importlib.util.spec_from_file_location("transport_breaker", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    breaker_type = module.TransportBreaker
    if SPIKES == 2 and JITTER == "normal":
        # Freeze the prior P90 cap as a fixture-only control.
        from math import ceil

        class PreviousBound(module.TransportBreaker):
            @staticmethod
            def _jitter_bound(recent):
                return 1.1 * recent[ceil(len(recent)*0.90)-1]

        breaker_type = PreviousBound
    policy = breaker_type(
        limit_jitter=JITTER == "limited" or SPIKES == 2,
        adaptive=LEARN, late_window=1 if DELAY in ("grace", "mixed") else 0,
        cooldown=31.875 if DELAY == "mixed" or BACKUP else 32,
    ) if BREAKER == "passive" else None

    def request(seq, scheduled, slow=False):
        start = time.monotonic()
        lag = start - scheduled
        if lag > 0.1:
            raise RuntimeError("missed scheduled operation")
        ticket = policy.begin() if policy else None
        primary = policy is None or ticket is not None
        factory = connect if primary else bulk_connect
        payload = seq.to_bytes(8, "big")
        ok = False
        try:
            with factory() as sock:
                sock.settimeout(2)
                op = b"s" if slow else b"e"
                if JITTER != "off" and (seq == 1011 or (SPIKES == 2 and seq == 1018)):
                    op = b"j"
                sock.sendall(op + payload)
                if receive(sock, len(payload)) != payload:
                    raise RuntimeError("incorrect numbered reply")
                ok = True
        except (ConnectionError, EOFError, TimeoutError):
            pass
        finally:
            if policy:
                policy.finish(ticket, success=ok)
        return dict(seq=seq, hy2=primary, ok=ok, lag_ms=round(lag*1000, 3),
                    ms=round((time.monotonic()-start)*1000, 3))

    initial = udp_packets()
    before = throttles()
    with contextlib.ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=max(16, 3 * FREQ)))
        warm = []
        if LEARN:
            warm = [request(1000+i, time.monotonic()) for i in range(24)]
            assert all(t["ok"] and t["hy2"] for t in warm)
        origin = time.monotonic()
        for cycle in range(CYCLES):
            replaced = REPLACE_PEER and cycle % 3 == 0
            slow_origin = cycle % 3 == 1 if DELAY == "mixed" else DELAY != "off" and not replaced
            check_fixture_child(core)
            snapshots = []
            carriers = []

            def snapshot():
                if CYCLES > 1:
                    snapshots.append(dict(
                        elapsed=round(time.monotonic()-origin, 3),
                        processes=counters(dict(client=client, nginx=nginx, core=core)),
                    ))

            with connect() as live:
                live.settimeout(2)
                live.sendall(b"eactive")
                if receive(live, 6) != b"active" or udp_packets() <= initial:
                    raise RuntimeError("missing primary echo or QUIC traffic")
                if replaced:
                    core.kill()
                    core.wait(timeout=5)
                    core = stack.enter_context(process(core.args, env))
                else:
                    time.sleep(0.16)
                start = time.monotonic()
                tasks = []
                for index in range(40 * FREQ):
                    scheduled = start + index / FREQ
                    time.sleep(max(0, scheduled - time.monotonic()))
                    tasks.append(pool.submit(request, index + 1, scheduled, slow_origin and index == 0))
                    if BACKUP and index in (2*FREQ, 5*FREQ, 20*FREQ, 30*FREQ):
                        carriers.append(len(fixture_carriers()))
                    if index % (5 * FREQ) == 0:
                        snapshot()
                samples = [task.result() for task in tasks]
                sentinel = None
                if not replaced:
                    try:
                        live.sendall(b"end")
                        sentinel = receive(live, 3) == b"end"
                    except (ConnectionError, EOFError, TimeoutError):
                        sentinel = False
                    if not sentinel and DELAY == "off":
                        raise RuntimeError("lost healthy sentinel")
                if CYCLES > 1:
                    time.sleep(max(0, start + 40 - time.monotonic()))
                    snapshot()
            extra = dict(cycle=cycle, snapshots=snapshots) if CYCLES > 1 else {}
            if JITTER != "off":
                cap = 75 if JITTER == "limited" else (90 if SPIKES == 2 else 0)
                extra.update(jitter=JITTER, warm_delay_ms=50, sentinel=sentinel,
                             spikes=SPIKES, bound_percentile=cap)
            if BACKUP:
                extra.update(early=EARLY, carriers=carriers, cooldown_ms=31875)
            if DELAY != "off":
                extra.update(delay=DELAY, origin_delay_ms=600 if slow_origin else 0, sentinel=sentinel)
            if DELAY == "mixed":
                extra.update(cooldown_ms=31875, late_window_ms=1000)
            print(json.dumps(dict(
                policy=BREAKER, replaced=replaced, samples=samples,
                frequency=FREQ, adaptive=LEARN, warm=warm, secondary=SECONDARY,
                edge_loss=os.environ["BENCH_LOSS"], exit_backlog=ExitServer.request_queue_size,
                throttles=throttles()-before, udp_packets=udp_packets()-initial, **extra,
            )), flush=True)
            warm = []
            initial = udp_packets()
            before = throttles()


def replace_fixture(core, env, connect, bulk_connect):
    """Lose the temporary QUIC peer during a gap. Never replay a write."""
    check_fixture_child(core)

    def echo(factory, number):
        sent = time.monotonic()
        token = number.to_bytes(8, "big")
        with factory() as sock:
            sock.settimeout(2)
            sock.sendall(b"e" + token)
            assert receive(sock, 8) == token
        return round((time.monotonic() - sent) * 1000, 3)

    cold = echo(connect, 0)
    if FAST != "off":
        initial = fast_counts()
    start = time.monotonic()
    time.sleep(25)
    core.kill()
    core.wait(timeout=5)
    with process(core.args, env):
        time.sleep(max(0, start + 35 - time.monotonic()))
        samples = []
        for i in range(16):
            time.sleep(max(0, start + 35 + 3 * i - time.monotonic()))
            try:
                samples.append(echo(connect, i + 1))
            except (ConnectionError, EOFError, TimeoutError):
                samples.append(None)
            if i == 0:
                bulk = echo(bulk_connect, 100)
        result = dict(quic_idle=QUIC_IDLE, cold_ms=cold, new_ms=samples,
                      ws_control_ms=bulk, failures=samples.count(None))
        if FAST != "off":
            result.update(fast_client=FAST_CLIENT, fast_resume=check_resume(initial, 17))
        print(json.dumps(result), flush=True)


def check_resume(initial, count):
    totals = {k: v - initial[k] for k, v in fast_counts().items()}
    expected = count if FAST_CLIENT else 0
    if (
        totals["TCPFastOpenActive"] != expected or totals["TCPFastOpenPassive"] != expected
        or totals["TCPFastOpenActiveFail"] or totals["TCPFastOpenPassiveFail"]
        or totals["TCPFastOpenListenOverflow"]
    ):
        raise RuntimeError("unexpected post-idle Fast Open counters")
    return totals


def burst(connect, processes):
    """Measure residual carriers after synchronized spikes using verified replies."""
    width = 4 if DUAL != "off" else 32
    before = counters(processes)
    start_throttles = throttles()
    if start_throttles is None:
        raise RuntimeError("burst mode requires cgroup v2 CPU counters")
    verified = 0

    def probe(number, gate):
        payload = number.to_bytes(8, "big")
        gate.wait(timeout=5)
        start = time.monotonic()
        with connect() as sock:
            sock.sendall(b"e" + payload)
            assert receive(sock, 8) == payload
            return (time.monotonic() - start) * 1000

    def wave(n):
        nonlocal verified
        gate = threading.Barrier(n)
        futures = [pool.submit(probe, verified + i, gate) for i in range(n)]
        times = [f.result() for f in futures]
        verified += len(times)
        result = percentiles(times)
        if DUAL != "off":
            result["samples"] = [round(ms, 3) for ms in times]
        return result

    rounds = []
    with ThreadPoolExecutor(max_workers=width) as pool:
        gaps = (35, 50) if QUIC_IDLE != "off" else (2, 18, 35)
        if FAST != "off":
            gaps = (35,)
        for gap in gaps:
            if DUAL != "off":
                udp_before = udp_packets()
            spike = wave(width)
            if DUAL != "off":
                udp_start = udp_packets()
            start = time.monotonic()
            idle = []
            for offset in (1, 8, 15, 17, 24, 31, 34, 44, 47, 49):
                if offset >= gap:
                    break
                time.sleep(max(0, start + offset - time.monotonic()))
                idle.append(dict(seconds=offset, processes=counters(processes)))
                if QUIC_IDLE != "off":
                    idle[-1]["udp"] = udp_packets() - udp_start
            time.sleep(max(0, start + gap - time.monotonic()))
            if DUAL != "off":
                udp_idle = udp_packets()
            if FAST != "off":
                initial = fast_counts()
            resume = wave(4)
            trial = dict(gap=gap, spike=spike, idle=idle, resume=resume)
            if DUAL != "off":
                trial.update(udp_spike=udp_start - udp_before, udp_idle=udp_idle - udp_start,
                             udp_resume=udp_packets() - udp_idle)
            if FAST != "off":
                trial["fast_resume"] = check_resume(initial, 4)
            rounds.append(trial)
            print(
                json.dumps(dict(phase="burst", ws_mux=MUX, gate=GATE, **rounds[-1])),
                flush=True,
            )
    end_throttles = throttles()
    if end_throttles is None:
        raise RuntimeError("lost cgroup v2 CPU counters")
    report = dict(
        ws_mux=MUX,
        gate=GATE,
        early=EARLY,
        width=width,
        before=before,
        rounds=rounds,
        exit_edge=EXIT_EDGE,
        exit_backlog=ExitServer.request_queue_size,
        edge_loss=os.getenv("BENCH_LOSS", "unspecified"),
        verified=verified,
        throttles=end_throttles - start_throttles,
    )
    if DUAL != "off":
        report.update(dual=DUAL, brutal_mbps=RATE, quic_idle=QUIC_IDLE)
        if FAST != "off":
            report.update(fast_leg=FAST, fast_client=FAST_CLIENT)
    print(json.dumps(report), flush=True)


def fast_counts():
    lines = Path("/proc/net/netstat").read_text().splitlines()
    headers, values = [line.split() for line in lines if line.startswith("TcpExt:")]
    return {
        key: int(value)
        for key, value in zip(headers, values)
        if key.startswith("TCPFastOpen")
    }


def measure(connect, core, nginx, client_proc, bulk_connect, target):
    start_throttles = throttles()
    if FAST != "off":
        initial = fast_counts()

    def first(_):
        if SYNC and barrier is not None:
            barrier.wait(timeout=5)
            if LARGE:
                time.sleep(0.35)
                if bulk_done.is_set():
                    raise RuntimeError("large transfer ended before probe")
        start = time.perf_counter()
        with connect() as s:
            s.sendall(b"eX")
            assert receive(s, 1) == b"X"
            return (time.perf_counter() - start) * 1000

    def transfer(op):
        if SYNC:
            barrier.wait(timeout=5)
        with bulk_connect() as s:
            s.sendall(op.encode())
            if op == "u":
                s.sendall(BLOCKS)
                assert receive(s, 1) == b"K"
            else:
                assert receive(s, len(BLOCKS)) == BLOCKS

    barrier = None
    report = dict(
        layer=LAYER,
        ws_mux=MUX,
        client="mihomo" if MIHOMO else "xray",
        early=EARLY,
        exit_edge=EXIT_EDGE,
        exit_backlog=ExitServer.request_queue_size,
        edge_loss=os.getenv("BENCH_LOSS", "unspecified"),
        streams=PARALLEL,
        exit="direct" if DIRECT else ("http-auth" if HTTP_EXIT else "socks-auth"),
        brutal_mbps=RATE if LAYER == "hysteria" else None,
        first_ms=round(first(None), 3),
    )
    workers = PARALLEL * 2 if MIXED else PARALLEL
    with (
        ThreadPoolExecutor(max_workers=workers) as pool,
        contextlib.ExitStack() as stack,
    ):
        mixed = []
        if LAYER == "h2":
            report["preread_kib"] = PREREAD
            report["h2_single"] = H2_SINGLE
            report["h2_split"] = H2_SPLIT
            report["h2_bound"] = H2_BOUND
            report["hybrid"] = HYBRID
        if LARGE:
            report.update(bulk_streams=BULK_WIDTH, bulk_bytes=BULK_WIDTH * len(BLOCKS))
            bulk_done = threading.Event()
        if SYNC:
            report["client_ports"] = 2 if MUX or H2_SPLIT or DUAL != "off" else 1
        if DUAL != "off":
            report.update(dual=DUAL, brutal_mbps=RATE)
            udp_start = udp_packets()
        report["new_ms"] = percentiles(list(pool.map(first, range(100))))
        if FAST != "off":
            if len(target.phases) != 101:
                raise RuntimeError("incorrect SOCKS handshake count")
            report["exit_phases_ms"] = {
                key: percentiles(values)
                for key, values in zip(
                    ("method_to_auth", "auth_to_connect", "connect_to_data"),
                    zip(*target.phases),
                )
            }
            now = fast_counts()
            report["fast_leg"] = FAST
            report["fast_client"] = FAST_CLIENT
            report["fast_counts"] = {k: now[k] - initial[k] for k in now}
            active = report["fast_counts"]["TCPFastOpenActive"]
            passive = report["fast_counts"]["TCPFastOpenPassive"]
            expected = FAST_CLIENT and FAST != "fallback"
            if active != passive or (active > 0) != expected:
                raise RuntimeError("unexpected TCP Fast Open negotiation")
        if MIHOMO or os.getenv("BENCH_FRAME_CHECK") == "1":
            # Include frames on both sides of the WebSocket early-data limit.
            for length in (512, 2048, 8192, 65536):
                with connect() as sock:
                    sock.sendall(b"e" + CHUNK[:length])
                    assert receive(sock, length) == CHUNK[:length]
        with connect() as s:
            s.sendall(b"eX")
            assert receive(s, 1) == b"X"
            lat = []
            for _ in range(100):
                t = time.perf_counter()
                s.sendall(b"Y")
                assert receive(s, 1) == b"Y"
                lat.append((time.perf_counter() - t) * 1000)
            report["reuse_ms"] = percentiles(lat)
        processes = {"core": core}
        if nginx:
            processes["nginx"] = nginx
        if PACED:
            processes["client"] = client_proc
            report["samples"] = []
        if PACED == 1800:
            sentinel = stack.enter_context(connect())
            sentinel.sendall(b"e")
            heartbeat = []
            if H2_PAIR:
                bulk_sentinel = stack.enter_context(bulk_connect())
                bulk_sentinel.sendall(b"e")
                bulk_heartbeat = []

            def check_stream(index):
                payload = index.to_bytes(8, "big")
                sent = time.monotonic()
                if H2_PAIR:
                    bulk_payload = (index + 10000).to_bytes(8, "big")
                    bulk_sent = time.monotonic()
                    bulk_sentinel.sendall(bulk_payload)
                    sent = time.monotonic()
                sentinel.sendall(payload)
                assert receive(sentinel, 8) == payload
                heartbeat.append((time.monotonic() - sent) * 1000)
                if H2_PAIR:
                    assert receive(bulk_sentinel, 8) == bulk_payload
                    bulk_heartbeat.append((time.monotonic() - bulk_sent) * 1000)

        before = {key: cpu(proc.pid) for key, proc in processes.items()}
        speeds = {"d": [], "u": []}
        begin = time.monotonic()
        interval = 20 if LARGE else 5
        for batch in range(PACED // interval if PACED else 4):
            if PACED:
                # Give both clients the same offered bytes and time to drain.
                delay = begin + interval * batch - time.monotonic()
                if delay < -0.25:
                    raise RuntimeError("paced batch missed its slot")
                time.sleep(max(0, delay))
                report["samples"].append(counters(processes))
                if PACED >= 300 and batch % 6 == 0:
                    print(
                        json.dumps(
                            dict(
                                phase="sustained",
                                ws_mux=MUX,
                                seconds=batch * 5,
                                processes=report["samples"][-1],
                            )
                        ),
                        flush=True,
                    )
            for op in speeds:
                if SYNC:
                    barrier = threading.Barrier(PARALLEL + BULK_WIDTH)
                if LARGE:
                    bulk_done.clear()
                t = time.perf_counter()
                if MIXED:
                    probes = [pool.submit(first, None) for _ in range(PARALLEL)]
                transfers = [pool.submit(transfer, op) for _ in range(BULK_WIDTH)]
                if PACED == 1800 and op == "d":
                    check_stream(batch)
                for task in transfers:
                    task.result()
                if LARGE:
                    bulk_done.set()
                speeds[op].append(
                    round(
                        BULK_WIDTH * len(BLOCKS) * 8 / (time.perf_counter() - t) / 1e6, 2
                    )
                )
                if MIXED:
                    mixed.extend(probe.result() for probe in probes)
        if MIXED:
            report["mixed_ms"] = percentiles(mixed)
            report["mixed_count"] = len(mixed)
            report["mixed_samples_ms"] = [round(ms, 3) for ms in mixed]
        if PACED:
            deadline = begin + PACED
            if time.monotonic() > deadline:
                raise RuntimeError("last batch missed its slot")
            time.sleep(max(0, deadline - time.monotonic()))
            if PACED == 1800:
                check_stream(PACED // 5)
                report["heartbeat_ms"] = percentiles(heartbeat)
                report["heartbeats"] = len(heartbeat)
                if H2_PAIR:
                    report["heartbeat_samples_ms"] = [round(t, 3) for t in heartbeat]
                    report["bulk_heartbeat_samples_ms"] = [round(t, 3) for t in bulk_heartbeat]
                    report["bulk_heartbeat_ms"] = percentiles(bulk_heartbeat)
                report["duration_s"] = round(time.monotonic() - begin, 3)
            report["samples"].append(counters(processes))
        if DUAL != "off":
            report["udp_packets"] = udp_packets() - udp_start
        report["mbps"] = speeds
        report["cpu_s"] = {
            key: round(cpu(proc.pid) - before[key], 3)
            for key, proc in processes.items()
        }
        report["peak_rss_kib"] = {
            key: int(
                Path(f"/proc/{proc.pid}/status")
                .read_text()
                .split("VmHWM:")[1]
                .split()[0]
            )
            for key, proc in processes.items()
        }
        if FAST != "off":
            report["fast_total"] = {k: v - initial[k] for k, v in fast_counts().items()}
        end_throttles = throttles()
        if start_throttles is not None and end_throttles is not None:
            report["throttles"] = end_throttles - start_throttles
        if DRAIN:
            report["idle_samples"] = []
            for offset in (30, 135, 270, 330):
                time.sleep(max(0, deadline + offset - time.monotonic()))
                sample = dict(
                    idle_s=round(time.monotonic() - deadline, 3),
                    processes=counters(processes),
                )
                report["idle_samples"].append(sample)
                print(json.dumps(dict(phase="idle", ws_mux=MUX, **sample)), flush=True)
            report["resume_ms"] = round(first(None), 3)
        if SOAK:
            report["soak"] = soak(connect, pool, first, processes)
        print(json.dumps(report), flush=True)


def mihomo_profile(local, front, ws, client_id):
    proxy = {"name": "fixture", "server": HOST, "udp": False, "skip-cert-verify": False}
    if LAYER == "websocket":
        opts = {"path": "/bench", "headers": {"Host": "localhost"}}
        if EARLY:
            opts.update(
                {
                    "max-early-data": 2048,
                    "early-data-header-name": "Sec-WebSocket-Protocol",
                }
            )
        proxy.update(
            {
                "type": "vless",
                "port": front,
                "uuid": client_id,
                "tls": True,
                "servername": "localhost",
                "client-fingerprint": "chrome",
                "network": "ws",
                "ws-opts": opts,
            }
        )
    else:
        proxy.update(
            {"type": "hysteria2", "port": ws, "password": client_id, "sni": "localhost"}
        )
    return {
        "socks-port": local,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "error",
        "proxies": [proxy],
        "rules": ["MATCH,fixture"],
    }


def mihomo_connect(sock):
    try:
        sock.sendall(bytes([5, 1, 0]))
        assert receive(sock, 2) == bytes([5, 0])
        sock.sendall(bytes([5, 1, 0, 1, 192, 0, 2, 1, 1, 187]))
        reply = receive(sock, 4)
        assert reply[:3] == bytes([5, 0, 0])
        receive(sock, {1: 4, 4: 16}[reply[3]] + 2)
        return sock
    except BaseException:
        sock.close()
        raise


class Carrier(socketserver.BaseRequestHandler):
    """Only inside the fixture, between the selected pair of local listeners."""

    def handle(self):
        import select

        with socket.create_connection(
            (HOST, self.server.backend), timeout=5
        ) as upstream:
            with self.server.lock:
                self.server.connections.append(self.request)
            try:
                while True:
                    ready, _, _ = select.select([self.request, upstream], [], [], 8)
                    if not ready:
                        return
                    for src in ready:
                        data = src.recv(65536)
                        if not data:
                            return
                        (upstream if src is self.request else self.request).sendall(
                            data
                        )
            except ConnectionError:
                pass
            finally:
                with self.server.lock:
                    self.server.connections.remove(self.request)


def interrupt_carrier(connect, bridge, bulk_connect):
    if FAST != "off":
        initial = fast_counts()

    def exchange(sock, seq, first=False):
        payload = seq.to_bytes(8, "big")
        sock.sendall((b"e" if first else b"") + payload)
        assert receive(sock, len(payload)) == payload

    evidence = age_carrier(connect) if AGED else {}
    with contextlib.ExitStack() as stack:
        sockets = []
        probes = 8 if H2_BOUND or HYBRID else 2
        total = probes + 4 if H2_SPLIT else 4
        cut_bulk = MIXED and os.getenv("BENCH_CUT_BULK") == "1"
        probe_carriers = 0
        for seq in range(total):
            if MIXED and seq == probes:
                with bridge.lock:
                    probe_carriers = len(bridge.connections)
                    if HYBRID:
                        assert probe_carriers == probes, probe_carriers
                    if H2_BOUND:
                        assert probe_carriers == H2_BOUND, probe_carriers
            factory = bulk_connect if MIXED and seq >= probes else connect
            sock = stack.enter_context(factory())
            sockets.append(sock)
            sock.settimeout(3)
            exchange(sock, seq, True)
        with bridge.lock:
            carriers = len(bridge.connections)
            if H2_SPLIT:
                assert 3 <= carriers <= total, carriers
            elif LAYER == "h2" and not H2_SINGLE:
                assert 1 <= carriers <= 4, carriers
            else:
                assert carriers == 4 // (MUX or 1), carriers
            start = time.monotonic()
            # Sequential, acknowledged opens make the carrier order deterministic.
            victim = probe_carriers if cut_bulk else 0
            bridge.connections[victim].shutdown(socket.SHUT_RDWR)

        def survived(item):
            seq, sock = item
            try:
                exchange(sock, 100 + seq)
                return True
            except (EOFError, ConnectionError):
                return False

        with ThreadPoolExecutor(max_workers=total) as pool:
            status = list(pool.map(survived, enumerate(sockets)))
            lost = status.count(False)
            if H2_SPLIT and cut_bulk:
                assert all(status[:probes]) and not status[probes], status
            elif H2_BOUND:
                assert not status[0] and all(status[probes:]), status
            elif MIXED:
                assert status == [i != victim for i in range(total)], status
        if LAYER == "h2" and (not H2_SINGLE or H2_SPLIT):
            assert 1 <= lost <= total + 1 - carriers, lost
        else:
            assert lost == (MUX or 1), lost
        # A new operation gets a unique payload. Never retry the interrupted writes.
        times = []
        for seq in range(10):
            sent = time.monotonic()
            factory = bulk_connect if cut_bulk else connect
            with factory() as sock:
                exchange(sock, 200 + seq, True)
            times.append((time.monotonic() - sent) * 1000)
            if not seq:
                recovered = (time.monotonic() - start) * 1000
        print(
            json.dumps(
                dict(
                    ws_mux=MUX,
                    layer=LAYER,
                    h2_single=H2_SINGLE,
                    **evidence,
                    **(dict(budget=NATIVE, digest=os.environ["BENCH_NATIVE_DIGEST"]) if NATIVE else {}),
                    carriers=carriers,
                    mixed=MIXED,
                    cut_bulk=cut_bulk,
                    probe_carriers=probe_carriers,
                    interrupted=lost,
                    healthy_after_loss=total - lost,
                    h2_split=H2_SPLIT,
                    h2_bound=H2_BOUND,
                    hybrid=HYBRID,
                    survivors=status,
                    early=EARLY,
                    fast_client=FAST_CLIENT,
                    fast_active=(
                        fast_counts()["TCPFastOpenActive"] - initial["TCPFastOpenActive"]
                        if FAST != "off" else None
                    ),
                    verified_new=len(times),
                    first_new_ms=round(times[0], 3),
                    fault_to_verified_ms=round(recovered, 3),
                    subsequent_ms=percentiles(times[1:]),
                )
            ),
            flush=True,
        )


def run():
    if not __debug__:
        raise RuntimeError("payload validation requires assertions")
    if not os.getuid():
        raise RuntimeError("run as unprivileged user")
    reserve_context = contextlib.nullcontext(None)
    if RESERVE != "off" and not TRIAL_SERVER:
        import exit_reserve
        reserve_context = exit_reserve.fixture(RESERVE)
    with tempfile.TemporaryDirectory() as root, ExitServer(
        # Separate destinations keep the two legs' TCP metrics independent.
        ("127.0.0.2" if FAST != "off" else HOST, 19444 if EXIT_EDGE else 0), Target
    ) as target, reserve_context as reserve_server, contextlib.ExitStack() as exits:
        if SPLIT_EXIT:
            target.secondary = exits.enter_context(ExitServer((HOST, 19447), Target))
            threading.Thread(target=target.secondary.serve_forever, daemon=True).start()
            exits.callback(target.secondary.shutdown)
        os.chdir(root)
        threading.Thread(target=target.serve_forever, daemon=True).start()
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "ec",
                "-pkeyopt",
                "ec_paramgen_curve:P-256",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=DNS:localhost",
                "-keyout",
                "key.pem",
                "-out",
                "cert.pem",
            ],
            check=True,
            stderr=subprocess.DEVNULL,
        )
        ports = set()
        while len(ports) < (6 if GATE else 5 if MIXED or SHARE else 4):
            ports.add(port())
        front, tls, ws, local, *interactive_ports = ports
        if HYBRID:
            probe_port = port()
            while probe_port in ports or probe_port == 19443:
                probe_port = port()
        if PROFILE and os.getenv("BENCH_EDGE") == "1":
            if 19443 in ports or 19443 == target.server_address[1]:
                raise RuntimeError("fixture port collision")
            if LAYER == "hysteria":
                ws = 19443
            else:
                front = 19443
        client_id = str(uuid.uuid4())
        stream = dict(network="ws", wsSettings=dict(path="/bench"))
        if LAYER == "h2":
            stream = dict(
                network="xhttp",
                xhttpSettings=dict(path="/bench/", mode="stream-one"),
            )
        server = dict(
            log=dict(loglevel="error", access="none"),
            stats={},
            policy=dict(
                levels={
                    "0": dict(
                        statsUserUplink=True,
                        statsUserDownlink=True,
                        statsUserOnline=True,
                    )
                }
            ),
            inbounds=[
                dict(
                    listen=HOST,
                    port=ws,
                    protocol="vless",
                    settings=dict(
                        decryption="none", clients=[dict(id=client_id, email="fixture")]
                    ),
                    streamSettings=stream,
                )
            ],
            outbounds=[
                dict(
                    protocol="http" if HTTP_EXIT else "socks",
                    settings=dict(
                        servers=[
                            dict(address=target.server_address[0], port=(reserve_server or target).server_address[1])
                        ]
                    ),
                )
            ],
        )
        client = dict(
            log=dict(loglevel="error", access="none"),
            inbounds=[
                dict(
                    listen=HOST,
                    port=local,
                    protocol="dokodemo-door",
                    settings=dict(address="192.0.2.1", port=443, network="tcp"),
                )
            ],
            outbounds=[
                dict(
                    protocol="vless",
                    settings=dict(
                        vnext=[
                            dict(
                                address=HOST,
                                port=front,
                                users=[dict(id=client_id, encryption="none")],
                            )
                        ]
                    ),
                    streamSettings=dict(
                        **stream,
                        security="tls",
                        tlsSettings=dict(
                            certificates=[
                                dict(usage="verify", certificateFile=root + "/cert.pem")
                            ],
                            serverName="localhost",
                            alpn=["h2" if LAYER == "h2" else "http/1.1"],
                        ),
                    ),
                )
            ],
        )
        if LAYER == "reality":
            key = subprocess.check_output([XRAY, "x25519"], text=True)
            parts = [
                line.split(":", 1)[1].strip()
                for line in key.splitlines()
                if ":" in line
            ]
            short_id = os.urandom(8).hex()
            inbound = server["inbounds"][0]
            outbound = client["outbounds"][0]
            inbound["settings"]["clients"][0]["flow"] = "xtls-rprx-vision"
            outbound["settings"]["vnext"][0]["users"][0]["flow"] = "xtls-rprx-vision"
            inbound["streamSettings"] = dict(
                network="tcp",
                security="reality",
                tcpSettings=dict(acceptProxyProtocol=True),
                realitySettings=dict(
                    target=f"{HOST}:{tls}",
                    serverNames=["localhost"],
                    privateKey=parts[0],
                    shortIds=[short_id],
                    xver=0,
                ),
            )
            outbound["streamSettings"] = dict(
                network="tcp",
                security="reality",
                realitySettings=dict(
                    serverName="localhost",
                    fingerprint="chrome",
                    publicKey=parts[1],
                    shortId=short_id,
                ),
            )
        if H2_SPLIT and not HYBRID:
            # Separate client pools terminate at the same authenticated inbound.
            import copy

            probe = copy.deepcopy(client["outbounds"][0])
            probe["tag"] = "probe-out"
            client["outbounds"].append(probe)
            client["inbounds"].append(
                dict(client["inbounds"][0], port=interactive_ports[0], tag="probe-in")
            )
            client["routing"] = dict(rules=[dict(
                type="field", inboundTag=["probe-in"], network="tcp",
                outboundTag="probe-out",
            )])
        if H2_SINGLE or H2_BOUND:
            # Keep the normal request and lifetime ranges when changing concurrency.
            settings = client["outbounds"][-1]["streamSettings"]
            settings["xhttpSettings"] = dict(
                settings["xhttpSettings"],
                xmux=dict(
                    **(dict(maxConnections=H2_BOUND) if H2_BOUND else dict(maxConcurrency=1)),
                    hMaxRequestTimes="600-900",
                    hMaxReusableSecs="1800-3000",
                ),
            )
        if MUX or HYBRID or SECONDARY == "reuse" or (EARLY and not MIHOMO):
            import importlib.util

            module = Path(__file__).resolve().parents[2] / "rewrite/client/ws_mux.py"
            spec = importlib.util.spec_from_file_location("ws_mux", module)
            ws_mux = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ws_mux)
            if HYBRID:
                # Build the probe route with the existing client helper. Keep
                # the original XHTTP outbound for all bulk and unmatched TCP.
                bulk_stream = client["outbounds"][0]["streamSettings"]
                probe_stream = dict(network="ws", wsSettings=dict(path="/bench"))
                client["outbounds"][0]["streamSettings"] = dict(
                    **probe_stream, security="tls",
                    tlsSettings=dict(bulk_stream["tlsSettings"], alpn=["http/1.1"]),
                )
                client = ws_mux.hybrid(client, interactive_ports[0], "/bench/")
                assert client["outbounds"][0]["streamSettings"] == bulk_stream
                server["inbounds"].append(dict(
                    server["inbounds"][0], port=probe_port,
                    streamSettings=probe_stream, tag="probe-in",
                ))
            elif SECONDARY == "reuse":
                client = ws_mux.idle_reuse(client, early=EARLY)
            elif MUX and MIXED:
                client = ws_mux.interactive(
                    client, interactive_ports[0], early=EARLY,
                    linux_rto=RTO in ("up", "mixed", "paired") and FLOOR == 60000,
                )
            elif MUX:
                client = ws_mux.enable(client, MUX)
            else:
                client = ws_mux.early_data(client)
        if MIXED and not MUX and not SYNC:
            # Same two application ports, both using the original outbound.
            client["inbounds"].append(
                dict(client["inbounds"][0], port=interactive_ports[0])
            )
        if DIRECT:
            client["inbounds"][0]["settings"].update(
                address=HOST, port=target.server_address[1]
            )
            server["outbounds"] = [
                dict(
                    protocol="freedom",
                    settings=dict(
                        finalRules=[dict(action="allow", ip=["127.0.0.1/32"])]
                    ),
                )
            ]
        elif PROFILE:
            server["outbounds"][0]["settings"]["servers"][0]["users"] = [
                {"user": "fixture", "pass": "local"}
            ]
        if LAYER == "hysteria" or DUAL != "off":
            hy_port = ws if DUAL == "off" else front
            params = (
                dict(congestion="force-brutal", brutalUp=f"{RATE} mbps")
                if RATE
                else dict(congestion="bbr")
            )
            if CONTROL != "off" and os.environ["BENCH_COMPENSATION"] == "0":
                params["brutalDisableLossCompensation"] = True
            if UPLOAD_MIB:
                params.update(initStreamReceiveWindow=UPLOAD_MIB << 20, maxStreamReceiveWindow=UPLOAD_MIB << 20)
            if STREAM_KIB:
                params.update(initStreamReceiveWindow=STREAM_KIB << 10, maxStreamReceiveWindow=(2048 if RX_MODE in ("adaptive", "early") else STREAM_KIB) << 10)
            hy_in = dict(
                listen=HOST, port=hy_port, protocol="hysteria",
                settings=dict(
                    version=2, clients=[dict(auth=client_id, email="fixture")]
                ),
                streamSettings=dict(
                    network="hysteria",
                    security="tls",
                    hysteriaSettings=dict(version=2),
                    tlsSettings=dict(
                        alpn=["h3"],
                        certificates=[
                            dict(
                                certificateFile=root + "/cert.pem",
                                keyFile=root + "/key.pem",
                            )
                        ],
                    ),
                    finalmask=dict(quicParams=params),
                ),
            )
            hy_out = dict(
                protocol="hysteria",
                settings=dict(version=2, address=HOST, port=hy_port),
                streamSettings=dict(
                    network="hysteria",
                    security="tls",
                    hysteriaSettings=dict(version=2, auth=client_id),
                    tlsSettings=dict(
                        serverName="localhost", alpn=["h3"], useSystemCA=True
                    ),
                    finalmask=dict(quicParams=dict(congestion="bbr")),
                ),
            )
            if QUIC_IDLE in ("both", "client"):
                hy_out["streamSettings"]["finalmask"]["quicParams"]["maxIdleTimeout"] = 45
                if QUIC_IDLE == "both":
                    params["maxIdleTimeout"] = 45
            if DUAL == "off":
                server["inbounds"][0] = hy_in
                client["outbounds"][0] = hy_out
            else:
                server["inbounds"].append(dict(hy_in, tag="probe-in"))
                if DUAL == "hy2":
                    client["inbounds"].append(dict(
                        client["inbounds"][0], port=interactive_ports[0], tag="interactive-in"
                    ))
                    client["outbounds"].append(dict(hy_out, tag="interactive-out"))
                    client["routing"] = dict(rules=[dict(
                        type="field", inboundTag=["interactive-in"], network="tcp",
                        outboundTag="interactive-out",
                    )])
        if QUIC_IDLE == "keepalive":
            client["outbounds"][-1]["streamSettings"]["finalmask"]["quicParams"]["keepAlivePeriod"] = 12
        if QUIC_IDLE == "short":
            client["outbounds"][-1]["streamSettings"]["finalmask"]["quicParams"].update(
                keepAlivePeriod=3, maxIdleTimeout=8
            )
        if FAST_CLIENT and FAST in ("access", "both"):
            client["outbounds"][-1]["streamSettings"]["sockopt"] = dict(tcpFastOpen=True)
        if PROFILE and not DIRECT:
            # Do not let the default route hide loss of inbound or user context.
            server["inbounds"][0]["tag"] = "fixed-in"
            server["outbounds"][0]["tag"] = "fixed-out"
            server["outbounds"].insert(0, dict(protocol="blackhole", tag="reject"))
            server["routing"] = dict(
                rules=[
                    dict(
                        type="field",
                        inboundTag=["fixed-in", "probe-in"] if HYBRID or DUAL != "off" else ["fixed-in"],
                        user=["fixture"],
                        network="tcp",
                        outboundTag="fixed-out",
                    )
                ]
            )
        if LEAD != "off":
            ingress_route(client, server)
        if FAST_CLIENT and FAST in ("exit", "both", "fallback"):
            import importlib.util

            module = Path(__file__).resolve().parents[2] / "rewrite/deploy/fast_open.py"
            spec = importlib.util.spec_from_file_location("fast_open", module)
            fast_open = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fast_open)
            server = fast_open.candidate(server, "fixed-out")
        if MIHOMO:
            client = mihomo_profile(local, front, ws, client_id)
        if SHARE:
            peer = second_client(server, client, interactive_ports[0])
            Path("peer.json").write_text(json.dumps(peer))
        for name, config in [("server", server), ("client", client)]:
            Path(name + ".json").write_text(json.dumps(config))
        env = dict(os.environ, SSL_CERT_FILE=root + "/cert.pem", GOMAXPROCS="2")
        server_env = env
        if TRIAL_SERVER:
            import hashlib
            digest = hashlib.sha256()
            with Path(TRIAL_SERVER).open("rb") as executable:
                for chunk in iter(lambda: executable.read(65536), b""):
                    digest.update(chunk)
            if (Path("/proc/self/ns/net").readlink().as_posix() == os.environ["BENCH_PARENT_NET"]
                    or digest.hexdigest() != os.environ["BENCH_NATIVE_DIGEST"]):
                raise RuntimeError("requires a private namespace and verified trial server")
            server_env = dict(env, XCLI_FLIGHT_LIMIT=MARGIN, XCLI_FLIGHT_TRACE="1" if FLIGHT_TRACE else "0",
                              XCLI_CUT_ALL="1" if ALL_CUT else "0", XCLI_PACING_TRACE="1" if FACTOR == 6 else "0", XCLI_PACING_FIXTURE=CONTROL, XCLI_RESERVE_FIXTURE=RESERVE, XCLI_RESERVE_METER=METER,
                              XCLI_RESERVE_DEMAND=DEMAND, XCLI_RESERVE_GROUP=GROUP)
        if CORE_BUILD:
            server_env = env.copy()
            server_env.pop("XCLI_HY2_PACING", None)
            if TURN != "off":
                server_env["XCLI_TURN"] = TURN
            if TIMELINE:
                server_env.update(XCLI_LAB_MARKS="server")
            if CONTROL in ("bounded", "ceiling", "lift", "lift125", *GRID):
                server_env["XCLI_HY2_PACING"] = CONTROL
        if RX_MODE != "off":
            server_env.update(XCLI_CREDIT_RX=RX_MODE, XCLI_RX_DETAIL="1" if RX_DETAIL else "0")
        if UPLOAD_MIB:
            server_env.update(XCLI_UPLOAD_TRACE="1")
        if PATH_PAIR:
            server_env.update(XCLI_PACING_FIXTURE=PATH_SENDER if RESERVE == "warm" else "stock",
                              XCLI_RESERVE_GROUP="recovery" if RESERVE == "warm" else "off",
                              XCLI_RESERVE_METER="mapped" if RESERVE == "warm" else "stock")
            if HTTP_CONTROL:
                server_env.update(XCLI_RESERVE_FIXTURE="stock", XCLI_RESERVE_GROUP="off",
                                  XCLI_RESERVE_METER="stock")
        with contextlib.ExitStack() as stack:

            def start_pair():
                server_proc = stack.enter_context(
                    process([TRIAL_SERVER or XRAY, "run", "-c", "server.json"], server_env)
                )
                command = (
                    [MIHOMO, "-d", root, "-f", root + "/client.json"]
                    if MIHOMO
                    else [os.environ["BENCH_NATIVE_CLIENT"] if NATIVE else XRAY,
                          "run", "-c", "client.json"]
                )
                client_env = env
                if TIMELINE:
                    check_fixture_child(server_proc)
                    command[0] = TRIAL_SERVER
                    client_env = dict(env, XCLI_LAB_MARKS="client")
                if PROBE_EVENTS:
                    check_fixture_child(server_proc)
                    command[0] = TRIAL_SERVER
                    client_env = dict(env, XCLI_UPLOAD_TRACE="client")
                if NATIVE:
                    import hashlib
                    check_fixture_child(server_proc)
                    if os.geteuid() == 0 or hashlib.sha256(Path(command[0]).read_bytes()).hexdigest() != os.environ["BENCH_NATIVE_DIGEST"]:
                        raise RuntimeError("trial requires unprivileged execution and a verified client")
                    client_env = dict(env, XCLI_WS_SESSIONS=str(NATIVE))
                client_proc = stack.enter_context(process(command, client_env))
                return server_proc, client_proc

            proxy_port = ws
            tls_port = tls
            cut_tls = os.getenv("BENCH_CUT_TLS") == "1"
            if FAULT and LAYER == "h2" and not cut_tls:
                raise ValueError("HTTP/2 faults must close the shared TLS carrier")
            if FAULT:
                bridge = stack.enter_context(
                    socketserver.ThreadingTCPServer((HOST, 0), Carrier)
                )
                bridge.backend = tls if cut_tls else ws
                bridge.lock = threading.Lock()
                bridge.connections = []
                if cut_tls:
                    tls_port = bridge.server_address[1]
                else:
                    proxy_port = bridge.server_address[1]
                threading.Thread(target=bridge.serve_forever, daemon=True).start()
                stack.callback(bridge.shutdown)
            if COLD != "target-first":
                core, client_proc = start_pair()
                if SHARE:
                    peer_proc = stack.enter_context(process([XRAY, "run", "-c", "peer.json"], env))
            trials = [0, 16, 8, 8, 16, 0, 16, 0, 8, 0, 8, 16]
            if LAYER == "stream":
                trials = [0, 32, 32, 0, 32, 0, 0, 32]
            if LAYER == "reality":
                trials = [0]
            if PROFILE:
                trials = [16]
            if GATE:
                Path("gate.conf").write_text(
                    f"""
load_module /usr/lib/nginx/modules/ngx_stream_module.so;
worker_processes 1;
daemon off;
master_process off;
pid {root}/gate.pid;
error_log stderr error;
events {{ worker_connections 512; }}
stream {{
    upstream interactive {{
        zone interactive 64k;
        server 127.0.0.1:{interactive_ports[0]} max_conns=4;
        server 127.0.0.1:{local} backup;
    }}
    server {{
        listen 127.0.0.1:{interactive_ports[1]};
        proxy_pass interactive;
        proxy_next_upstream off;
        proxy_half_close on;
        proxy_timeout 1h;
    }}
}}
"""
                )
                gate_proc = stack.enter_context(
                    process([
                        "/usr/sbin/nginx", "-e", "stderr", "-p", root + "/",
                        "-c", "gate.conf",
                    ])
                )
            for size in trials:
                ws_size = 16 if LAYER == "stream" else size
                extra = (
                    f"proxy_buffer_size {ws_size}k; proxy_buffers 4 {ws_size}k;"
                    if ws_size
                    else ""
                )
                tcp = (
                    f"proxy_buffer_size {size}k;" if LAYER == "stream" and size else ""
                )
                location = ""
                if LAYER == "h2":
                    location = f"""
  location /bench/ {{
   if ($server_protocol != "HTTP/2.0") {{ return 505; }}
   grpc_pass grpc://127.0.0.1:{proxy_port};
   grpc_buffer_size 16k;
   client_max_body_size 0;
  }}"""
                if HYBRID or LAYER != "h2":
                    location += f"""
  location = /bench {{
   proxy_pass http://127.0.0.1:{probe_port if HYBRID else proxy_port};
   proxy_http_version 1.1;
   proxy_set_header Upgrade $http_upgrade;
   proxy_set_header Connection upgrade;
   proxy_set_header Host $host;
   proxy_buffering off;
   {extra}
  }}"""
                Path("nginx.conf").write_text(
                    f"""
load_module /usr/lib/nginx/modules/ngx_stream_module.so;
worker_processes 1;
daemon off;
master_process off;
pid {root}/nginx.pid;
error_log stderr error;
events {{ worker_connections 512; }}
stream {{
 map $ssl_preread_server_name $backend {{ localhost 127.0.0.1:{ws if LAYER=="reality" else tls_port}; default 127.0.0.1:9; }}
 server {{ listen 127.0.0.1:{front}{" fastopen=128" if FAST in ("access", "both") else ""}; ssl_preread on; {tcp} proxy_pass $backend; proxy_protocol on; }}
}}
http {{
 access_log off;
 client_body_temp_path body;
 proxy_temp_path proxy;
 fastcgi_temp_path fcgi;
 uwsgi_temp_path uwsgi;
 scgi_temp_path scgi;
 server {{
  listen 127.0.0.1:{tls} ssl {"" if LAYER=="reality" else "proxy_protocol"};
  {"http2 on;" if LAYER in ("reality", "h2") else ""}
  {f"http2_body_preread_size {PREREAD}k;" if LAYER=="h2" else ""}
  ssl_protocols TLSv1.2 TLSv1.3;
  ssl_certificate cert.pem;
  ssl_certificate_key key.pem;
  ssl_session_cache shared:SSL:1m;
  ssl_session_tickets off;
{location}
 }}
}}
"""
                )
                with (
                    contextlib.nullcontext(None)
                    if LAYER == "hysteria"
                    else frontend(
                        [
                            "/usr/sbin/nginx",
                            "-e",
                            "stderr",
                            "-p",
                            root + "/",
                            "-c",
                            "nginx.conf",
                        ]
                    )
                ) as nginx:

                    def connect():
                        separate = MIXED and (not SYNC or MUX or H2_SPLIT or DUAL != "off")
                        port_number = interactive_ports[-1] if separate else local
                        sock = socket.create_connection((HOST, port_number), timeout=10)
                        return mihomo_connect(sock) if MIHOMO else sock

                    def bulk_connect():
                        return socket.create_connection((HOST, local), timeout=10)

                    if SHARE:
                        shared_flow([local, interactive_ports[0]], target,
                                    dict(client=client_proc, core=core, peer=peer_proc))
                        continue
                    if FLOW:
                        measure_flow(connect, target, dict(client=client_proc, core=core))
                        continue
                    if FIRST_WAVE:
                        measure_first_wave(connect, target, dict(client=client_proc, core=core))
                        continue
                    if ROLLOVER:
                        processes = dict(client=client_proc, core=core, nginx=nginx)
                        if nginx is None:
                            del processes["nginx"]
                        if AGED:
                            measure_idle(connect, processes)
                        elif CROSSLOAD or RTO_LOAD or RESERVE != "off":
                            measure_crossload(core, connect, bulk_connect, processes, reserve_server)
                        else:
                            measure_rollover(core, connect, processes)
                        continue
                    if BREAKER != "off":
                        measure_breaker(core, env, connect, bulk_connect, client_proc, nginx)
                        continue
                    if REPLACE_PEER:
                        replace_fixture(core, env, connect, bulk_connect)
                        continue
                    if BURST:
                        processes = dict(core=core, nginx=nginx, client=client_proc)
                        if GATE:
                            processes["gate"] = gate_proc
                        burst(connect, processes)
                        continue
                    if FAULT:
                        interrupt_carrier(connect, bridge, bulk_connect)
                        continue
                    if COLD:
                        if COLD == "target-first":
                            start_pair()
                            # Match the nginx startup interval in core-first mode.
                            time.sleep(0.16)
                        start = time.monotonic()

                        def first_byte(offset):
                            time.sleep(max(0, start + offset - time.monotonic()))
                            sent = time.monotonic()
                            with connect() as sock:
                                sock.sendall(b"eX")
                                assert receive(sock, 1) == b"X"
                                return {
                                    "offset_ms": round((sent - start) * 1000),
                                    "first_byte_ms": round(
                                        (time.monotonic() - sent) * 1000, 2
                                    ),
                                }

                        offsets = [0, 1, 2, 3, 4, 4.8, 5.3, 6]
                        with ThreadPoolExecutor(max_workers=len(offsets)) as pool:
                            print(
                                json.dumps({COLD: list(pool.map(first_byte, offsets))})
                            )
                        continue

                    if PROFILE:
                        measure(
                            connect,
                            core,
                            nginx,
                            client_proc,
                            bulk_connect if MIXED else connect,
                            target,
                        )
                        continue
                    times = []
                    for _ in range(15):
                        t = time.perf_counter()
                        with connect() as s:
                            s.sendall(b"eX")
                            assert receive(s, 1) == b"X"
                            times.append((time.perf_counter() - t) * 1000)
                    lat = []
                    with connect() as s:
                        s.sendall(b"eX")
                        assert receive(s, 1) == b"X"
                        for _ in range(150):
                            t = time.perf_counter()
                            s.sendall(b"Y")
                            assert receive(s, 1) == b"Y"
                            lat.append((time.perf_counter() - t) * 1000)
                    speeds = {"d": [], "u": []}
                    base = cpu(nginx.pid)
                    start = cpu(core.pid)

                    def transfer(op):
                        with connect() as s:
                            s.sendall(op.encode())
                            if op == "u":
                                s.sendall(BLOCKS)
                                assert receive(s, 1) == b"K"
                                return None
                            return receive(s, len(BLOCKS))

                    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
                        for _ in range(4):
                            for op in speeds:
                                t = time.perf_counter()
                                results = list(pool.map(transfer, [op] * PARALLEL))
                                elapsed = time.perf_counter() - t
                                if op == "d":
                                    assert all(data == BLOCKS for data in results)
                                speeds[op].append(
                                    round(PARALLEL * len(BLOCKS) * 8 / elapsed / 1e6)
                                )
                                del results
                    print(
                        size,
                        "KiB",
                        LAYER,
                        speeds,
                        "first/echo/p95 ms",
                        *[
                            round(x, 3)
                            for x in [
                                statistics.median(times),
                                statistics.median(lat),
                                sorted(lat)[142],
                            ]
                        ],
                        "nginx/core CPU s",
                        round(cpu(nginx.pid) - base, 3),
                        round(cpu(core.pid) - start, 3),
                    )
                time.sleep(0.25)
        target.shutdown()


if __name__ == "__main__":
    run()
