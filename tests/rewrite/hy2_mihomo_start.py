"""Drive isolated binaries with the same force-brutal listener configuration."""
from pathlib import Path
import sys
from hy2_mihomo_fast import exercise
from hy2_mihomo_idle import run, require

if __name__=="__main__":
    stock,candidate,mihomo,arm,seed,mode=sys.argv[1:]
    require(arm in ("stock","start") and mode in ("weak","fast"))
    run(Path(stock),Path(candidate),Path(mihomo),arm,"weak",int(seed),True,
        exercise if mode=="fast" else None)
