
// Fixture only. Keep traces in memory until the last 64 KiB milestone.
// Only one stream per trial reaches 64 MiB in the download direction.
const markStride protocol.ByteCount = 64*1024
const markCount = 1024
var markSide = os.Getenv("XCLI_LAB_MARKS")

type offsetMarks struct {
    times [markCount]int64
    count int
}

func markRange(slot **offsetMarks, start,end protocol.ByteCount, name string) {
    if start/markStride==end/markStride || start>=markCount*markStride { return }
    if *slot==nil { *slot=new(offsetMarks) }
    marks:=*slot
    stamp:=time.Now().UnixNano()
    for i:=start/markStride; i<min(end/markStride,markCount); i++ {
        if marks.times[i]!=0 { continue }
        marks.times[i]=stamp
        marks.count++
        if marks.count==markCount {
            data,err:=json.Marshal(marks.times)
            if err!=nil {panic(err)}
            f,err:=os.OpenFile(name+".marks",os.O_WRONLY|os.O_CREATE|os.O_EXCL,0600)
            if err!=nil {panic(err)}
            if _,err=f.Write(data);err!=nil {panic(err)}
            if err=f.Close();err!=nil {panic(err)}
        }
    }
}
