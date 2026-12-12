
// A single synthetic server writes a fixed-size snapshot for the driver.
// No file descriptors or request payloads are retained after initialization.
var meter struct {
    sync.Mutex
    data []byte
    initialized bool
}

func markReserve(event byte) {
    if !mappedMeter {
        appendReserve(event)
        return
    }
    meter.Lock()
    defer meter.Unlock()
    if !meter.initialized {
        meter.initialized = true
        f, err := os.OpenFile("reserve.counts", os.O_RDWR|os.O_CREATE|os.O_EXCL, 0600)
        if err != nil { return }
        defer f.Close()
        if f.Truncate(48) != nil { return }
        meter.data, _ = syscall.Mmap(int(f.Fd()), 0, 48, syscall.PROT_READ|syscall.PROT_WRITE, syscall.MAP_SHARED)
    }
    if len(meter.data) != 48 { return }
    i := strings.IndexByte("HMSPFC", event)
    if i < 0 { panic("invalid fixture event") }
    slot := meter.data[8*i:8*i+8]
    binary.LittleEndian.PutUint64(slot, binary.LittleEndian.Uint64(slot)+1)
}

var mappedMeter = os.Getenv("XCLI_RESERVE_METER") == "mapped"
