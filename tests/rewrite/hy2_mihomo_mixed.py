"""Cross-check sibling VLESS listeners in the same Xray process under HY2 load."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import sys
import uuid

from hy2_mihomo_idle import (HOST, launch, now, probe, require, resources, run,
                             sentinel, transfer, wait_until, pct)
from hy2_mihomo_soak import emit


class Siblings:
    def __init__(self):
        self.clients=[]
        self.local=[19001,19002]

    def configure(self,stack,root,binary,srv):
        cert,key=root/"cert.pem",root/"key.pem"
        config=root/"nginx.conf"
        config.write_text(f"""daemon off;
master_process off;
pid {root}/nginx.pid;
error_log stderr crit;
events {{ worker_connections 512; }}
http {{
 access_log off;
 server {{
  listen 127.0.0.1:19443 ssl http2;
  ssl_protocols TLSv1.3;
  ssl_certificate {cert};
  ssl_certificate_key {key};
  return 204;
 }}
}}
""")
        target=stack.enter_context(subprocess.Popen(
            ["/usr/sbin/nginx","-e","stderr","-p",str(root)+"/","-c",str(config)],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL))
        stack.callback(target.terminate)
        self.target=target
        keys=subprocess.check_output([binary,"x25519"],text=True)
        private,public=[s.split(":",1)[1].strip() for s in keys.splitlines() if ":" in s][:2]
        short=os.urandom(8).hex()
        for idx,port in enumerate((18443,18444)):
            uid=str(uuid.uuid4())
            user=dict(id=uid)
            if idx==0:
                user["flow"]="xtls-rprx-vision"
                inbound=dict(network="tcp",security="reality",realitySettings=dict(
                    target=f"{HOST}:19443",serverNames=["localhost"],privateKey=private,shortIds=[short]))
                outbound=dict(network="tcp",security="reality",realitySettings=dict(
                    serverName="localhost",fingerprint="chrome",publicKey=public,shortId=short))
            else:
                ws=dict(network="ws",security="tls",wsSettings=dict(path="/fixture"))
                inbound=dict(ws,tlsSettings=dict(alpn=["http/1.1"],certificates=[
                    dict(certificateFile=str(cert),keyFile=str(key))]))
                outbound=dict(ws,tlsSettings=dict(alpn=["http/1.1"],serverName="localhost",
                    certificates=[dict(usage="verify",certificateFile=str(cert))]))
            srv["inbounds"].append(dict(tag=f"sibling-{idx}",listen=HOST,port=port,protocol="vless",
                settings=dict(decryption="none",clients=[user]),streamSettings=inbound))
            remote=dict(address=HOST,port=port,users=[dict(user,encryption="none")])
            client=dict(log=dict(loglevel="error",access="none"),
                inbounds=[dict(listen=HOST,port=self.local[idx],protocol="socks",settings=dict(auth="noauth"))],
                outbounds=[dict(protocol="vless",settings=dict(vnext=[remote]),streamSettings=outbound)])
            self.clients.append(stack.enter_context(launch(binary,client,root/f"x{idx}.log")))

    def exercise(self,header,group,streams,ports,initial,link,target):
        processes=group+self.clients
        warm=[probe(port,now(),99000+i) for i,port in enumerate(self.local)]
        require(all(n==16 for d,t,n in warm))
        emit(dict(header,warm=warm,order=["reality","wss"]))
        with ThreadPoolExecutor(max_workers=32) as pool:
            for index in range(4):
                origin=now()+.25
                link.origin=origin
                link.lag=[]
                before=resources(processes)
                bulk=[pool.submit(transfer,p,origin,index%2) for p in ports]
                lines=[[],[]]
                heart=[pool.submit(pings,s,origin,index) for s in streams]
                peak=[0]*5
                for j in range(40):
                    due=origin+.1*j
                    wait_until(due-.15)
                    for i,p in enumerate(self.local):
                        lines[i].append(pool.submit(probe,p,due,1000*index+100*i+j))
                    peak=[max(a,r) for a,(_,r) in zip(peak,resources(processes))]
                probes=[[f.result(timeout=18) for f in line] for line in lines]
                beats=list(zip(*(f.result() for f in heart),strict=True))
                transferred=[f.result(timeout=20) for f in bulk]
                require(initial==link.peer and all(p.poll() is None for p in processes+[self.target]))
                after=resources(processes)
                emit(dict(index=index,probes=probes,bulk=transferred,heart=beats,peak=peak,
                    cpu=[round(b[0]-a[0],3) for a,b in zip(before,after)],lag99=pct(link.lag,99)*1000,
                    replied=len(target.replied)))
                wait_until(now()+1)
        final=[sentinel(s,99999) for s in streams]
        link.close()
        require(initial==link.peer and all(p.poll() is None for p in processes+[self.target]))
        emit(dict(final=final,replied=len(target.replied)))


def pings(stream,origin,index):
    beats=[]
    for k in range(8):
        wait_until(origin+.5*k)
        beats.append(sentinel(stream,index*1000+k))
    return beats


if __name__=="__main__":
    stock,mihomo,arm,seed=sys.argv[1:]
    require(arm in ("stock","bbr"))
    siblings=Siblings()
    run(Path(stock),None,Path(mihomo),arm,"weak",int(seed),True,siblings.exercise,siblings.configure)
