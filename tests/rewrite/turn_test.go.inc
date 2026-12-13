package quic
import (
    "testing"
    "github.com/apernet/quic-go/internal/protocol"
)
func TestTurns(t *testing.T) {
    for _,mode:=range []string{"fifo","first"} {
        f:=newFramer(nil)
        f.turn.mode=mode
        for i:=range 3 { f.AddActiveStream(protocol.StreamID(i),nil) }
        f.AddActiveStream(1,nil)
        if !f.HasData() || f.turnCount()!=3 {t.Fatal(mode)}
        if mode=="first" {
            if f.turnPop()!=1 {t.Fatal("priority")}
            f.activate(3)
            if f.turnPop()!=0 || f.turnPop()!=2 || f.turnPop()!=3 {t.Fatal("repay")}
        } else if f.turnPop()!=0 || f.turnPop()!=1 || f.turnPop()!=2 {t.Fatal("fifo")}
        f.Handle0RTTRejection()
        f.AddActiveStream(4,nil)
        f.AddActiveStream(5,nil)
        f.RemoveActiveStream(5)
        if len(f.turn.activated)!=1 {t.Fatal("cancel")}
        f.Handle0RTTRejection()
        if f.turnCount()!=0 || f.turn.repay || len(f.turn.activated)!=0 {t.Fatal("reset")}
    }
}
