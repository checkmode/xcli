"""Capture only numeric sender events from the isolated Xray log."""
import os
from pathlib import Path
import re
import sys
from hy2_mihomo_fast import exercise, emit
from hy2_mihomo_idle import run, require


def collect(path,confirm):
    events=[]
    for line in path.read_bytes().splitlines():
        if not line.startswith(b"LAB "):
            continue
        require(re.fullmatch(rb"LAB [12] (true|false) (open|pending|switch)( [0-9]+){4}",line))
        _,serial,mode,kind,*values=line.decode().split()
        require(mode==str(confirm).lower())
        events.append([int(serial),kind,*map(int,values)])
    emit(dict(confirm=confirm,events=events))


if __name__=="__main__":
    stock,candidate,mihomo,arm,seed,mode=sys.argv[1:]
    require(arm in ("instant","confirm") and mode in ("weak","fast","step","steady"))
    confirm=arm=="confirm"
    os.environ["XCLI_TRIAL_CONFIRM"]=str(int(confirm))

    def trace(stack,root,binary,server):
        stack.callback(collect,root/"xray.log",confirm)

    run(Path(stock),Path(candidate),Path(mihomo),"start","weak",int(seed),True,
        exercise if mode=="fast" else None,trace,
        schedule=mode if mode in ("step","steady") else None)
