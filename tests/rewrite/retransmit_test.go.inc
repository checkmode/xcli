
func TestRetryTrace(t *testing.T) {
    old:=markSide
    defer func(){markSide=old}()
    markSide="server"
    var l retryLog
    for i:=protocol.ByteCount(0);i<4500;i++ {
        l.selectRange(markStride+i,markStride+i+1,false)
    }
    l.lost(markStride+4499,markStride+4500,1)
    l.selectRange(markStride+4499,markStride+4500,true)
    l.lost(markStride+4499,markStride+4500,0)
    l.lost(markStride,markStride+1,0)
    if len(l.events)!=4 || l.events[0][4]==0 || l.events[0][5]!=1 ||
       l.events[2][4]!=l.events[1][3] || l.events[3][4]!=0 {t.Fatal(l.events)}
    markSide="client"
    var r retryLog
    r.arrival(0,100)
    r.arrival(200,300)
    r.arrival(100,200)
    if len(r.events)!=2 || r.events[0][0]!=3 || r.events[1][0]!=4 ||
       r.events[0][1]!=100 || r.events[0][2]!=200 {t.Fatal(r.events)}
}
