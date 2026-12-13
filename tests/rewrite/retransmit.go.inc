
// Synthetic download only. Events are [kind, offset, end, wall ns,
// prior selection ns or zero, queue depth]. No packet contents.
type retryLog struct {
    history [][3]int64
    next int
    high protocol.ByteCount
    events [][6]int64
    finished bool
}

func (l *retryLog) flush(name string) {
    if l.finished {return}
    l.finished=true
    data,err:=json.Marshal(l.events)
    if err!=nil {panic(err)}
    f,err:=os.OpenFile(name+".retry",os.O_CREATE|os.O_EXCL|os.O_WRONLY,0600)
    if err!=nil {panic(err)}
    if _,err=f.Write(data);err!=nil {panic(err)}
    if err=f.Close();err!=nil {panic(err)}
}

func (l *retryLog) selectRange(start,end protocol.ByteCount,retry bool) {
    if markSide!="server" || l.finished || end<=markStride || end<=start {return}
    if l.history==nil {l.history=make([][3]int64,4096)}
    now:=time.Now().UnixNano()
    l.history[l.next%len(l.history)]=[3]int64{int64(start),int64(end),now}
    l.next++
    if retry {l.events=append(l.events,[6]int64{2,int64(start),int64(end),now})}
    if end>=markStride*markCount {l.flush("server")}
}

func (l *retryLog) lost(start,end protocol.ByteCount,depth int) {
    if markSide!="server" || l.finished || end<=markStride || end<=start {return}
    now:=time.Now().UnixNano()
    var selected int64
    for i:=l.next-1;i>=max(0,l.next-len(l.history));i-- {
        record:=l.history[i%len(l.history)]
        if record[0]==int64(start) && record[1]==int64(end) {selected=record[2];break}
    }
    l.events=append(l.events,[6]int64{1,int64(start),int64(end),now,selected,int64(depth)})
}

func (l *retryLog) arrival(start,end protocol.ByteCount) {
    if markSide!="client" || l.finished || end<=start {return}
    if start>l.high {
        l.events=append(l.events,[6]int64{3,int64(l.high),int64(start),time.Now().UnixNano()})
    } else if start<l.high {
        l.events=append(l.events,[6]int64{4,int64(start),int64(end),time.Now().UnixNano()})
    }
    l.high=max(l.high,end)
    if end>=markStride*markCount {l.flush("client")}
}
