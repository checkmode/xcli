"""Compare feedback windows while holding the queue and loss guard constant."""
from pathlib import Path
import os
import re
import sys
from hy2_mihomo_switch import exercise, emit, collect, run, require


def probes(path,early):
    rows=[]
    for line in path.read_bytes().splitlines():
        if line.startswith(b"PROBE "):
            require(re.fullmatch(rb"PROBE [12]( [0-9]+){3}",line))
            rows.append(list(map(int,line.split()[1:])))
    emit(dict(early=early,probes=rows))


def window(path,short):
    rows=[]
    for line in path.read_bytes().splitlines():
        if not line.startswith(b"WIN "):
            continue
        require(re.fullmatch(rb"WIN [12] (true|false) [0-9]+",line))
        _,serial,mode,count=line.decode().split()
        require(mode==str(short).lower())
        rows.append([int(serial),int(count)])
    emit(dict(short=short,rounds=rows))


if __name__=="__main__":
    stock,candidate,mihomo,arm,seed,mode=sys.argv[1:]
    require(arm in ("default","short","normal","early") and mode in ("fast","step","steady"))
    short=arm!="default"
    trial=arm in ("normal","early")
    os.environ["XCLI_PROBE_EARLY"]=str(int(arm=="early"))
    os.environ["XCLI_TRIAL_CONFIRM"]="1"
    os.environ["XCLI_SHORT_WINDOW"]=str(int(short))

    def trace(stack,root,binary,server):
        if trial:
            stack.callback(probes,root/"xray.log",arm=="early")
        stack.callback(window,root/"xray.log",short)
        stack.callback(collect,root/"xray.log",True)

    run(Path(stock),Path(candidate),Path(mihomo),"start","weak",int(seed),True,
        exercise if mode=="fast" else None,trace,
        schedule=mode if mode in ("step","steady") else None)
