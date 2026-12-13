// Lab-only. Timestamp 256 KiB boundaries, never record data or peer details.
// Flush once after the full 64 MiB transfer so filesystem latency cannot
// create a gap at startup. The runner permits just one such upload.
type uploadTrace struct {
    mu sync.Mutex
    bytes int64
    stamps []int64
}

var uploadEnabled = os.Getenv("XCLI_UPLOAD_TRACE") == "1"

func (t *uploadTrace) add(n int, name string) {
    if !uploadEnabled || n <= 0 { return }
    t.mu.Lock()
    defer t.mu.Unlock()
    if len(t.stamps) == 256 { return }
    t.bytes += int64(n)
    if t.bytes < int64(len(t.stamps)+1)<<18 { return }
    now := time.Now().UnixNano()
    for len(t.stamps) < 256 && t.bytes >= int64(len(t.stamps)+1)<<18 {
        t.stamps = append(t.stamps, now)
    }
    if len(t.stamps) == 256 {
        raw, err := json.Marshal(t.stamps)
        if err != nil { panic(err) }
        f, err := os.OpenFile(name, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
        if err != nil { panic(err) }
        if _, err := f.Write(raw); err != nil { panic(err) }
        if err := f.Close(); err != nil { panic(err) }
    }
}
