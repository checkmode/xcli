
// The framer mutex also protects this per-connection state.
type turnState struct {
    mode string
    pending, repay, done bool
    next protocol.StreamID
    activated map[protocol.StreamID]turnStamp
    waits [][3]int64
}

type turnStamp struct {
    at time.Time
    ahead int
    promoted bool
}

func (f *framer) activate(id protocol.StreamID) {
    t:=&f.turn
    ahead:=f.turnCount()
    priority:=t.mode=="first" && !t.pending && !t.repay && ahead>0
    if !t.done {
        if t.activated==nil {t.activated=make(map[protocol.StreamID]turnStamp)}
        t.activated[id]=turnStamp{time.Now(),ahead,priority}
    }
    if priority {
        t.next,t.pending=id,true
    } else {
        f.streamQueue.PushBack(id)
    }
}

func (f *framer) turnCount() int {
    n:=f.streamQueue.Len()
    if f.turn.pending {n++}
    return n
}

func (f *framer) turnPop() protocol.StreamID {
    t:=&f.turn
    if t.pending {
        t.pending,t.repay=false,true
        return t.next
    }
    t.repay=false
    return f.streamQueue.PopFront()
}

func (f *framer) recordTurn(id protocol.StreamID, frame *wire.StreamFrame) {
    t:=&f.turn
    if t.done {return}
    stamp,ok:=t.activated[id]
    if ok {
        delete(t.activated,id)
        if frame!=nil && frame.Offset<65536 && frame.DataLen()>0 {
            var promoted int64
            if stamp.promoted {promoted=1}
            t.waits=append(t.waits,[3]int64{time.Since(stamp.at).Nanoseconds(),int64(stamp.ahead),promoted})
        }
    }
    if frame==nil || frame.Offset+frame.DataLen()<64<<20 {return}
    t.done=true
    data,err:=json.Marshal(struct{Mode string; Waits [][3]int64}{t.mode,t.waits})
    if err!=nil {panic(err)}
    if err=os.WriteFile("turn.trace",data,0600); err!=nil {panic(err)}
}
