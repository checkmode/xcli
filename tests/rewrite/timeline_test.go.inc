package quic

import (
    "encoding/json"
    "os"
    "testing"
    "github.com/apernet/quic-go/internal/protocol"
)

func TestMarkReordering(t *testing.T) {
    t.Chdir(t.TempDir())
    var m *offsetMarks
    markRange(&m,0,markStride-1,"test")
    if m!=nil { t.Fatal("partial") }
    markRange(&m,markStride,2*markStride,"test")
    first:=m.times[1]
    markRange(&m,markStride,2*markStride,"test")
    if m.count!=1 || m.times[1]!=first || first==0 { t.Fatal("duplicate") }
    markRange(&m,0,markStride,"test")
    markRange(&m,2*markStride,protocol.ByteCount(markCount+1)*markStride,"test")
    data,err:=os.ReadFile("test.marks")
    if err!=nil { t.Fatal(err) }
    var values []int64
    if json.Unmarshal(data,&values)!=nil || len(values)!=markCount || values[1]!=first || values[0]<first || values[markCount-1]==0 {
        t.Fatal("incorrect offset trace")
    }
}
