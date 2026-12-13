
// Lab-only: no authenticated connection, request context or target is cached.
type singleReserve struct {
    mu sync.Mutex
    spare stat.Connection
    expires time.Time
    filling bool
    prepared int
    timer *time.Timer
}

func markReserve(event byte) {
    f, err := os.OpenFile("reserve.events", os.O_WRONLY|os.O_CREATE|os.O_APPEND, 0600)
    if err == nil {
        _, _ = f.Write([]byte{event})
        f.Close()
    }
}

func idleSocket(conn stat.Connection, cut bool) bool {
    sc, ok := stat.TryUnwrapStatsConn(conn).(syscall.Conn)
    if !ok { return false }
    raw, err := sc.SyscallConn()
    if err != nil { return false }
    idle := false
    err = raw.Control(func(fd uintptr) {
        if cut {
            if syscall.Shutdown(int(fd), syscall.SHUT_RDWR) == nil { markReserve('C') }
        }
        var b [1]byte
        _, _, e := syscall.Recvfrom(int(fd), b[:], syscall.MSG_PEEK|syscall.MSG_DONTWAIT)
        idle = e == syscall.EAGAIN
    })
    return err == nil && idle
}

func (r *singleReserve) take(dialer internet.Dialer, dest net.Destination, mode string) stat.Connection {
    r.mu.Lock()
    defer r.mu.Unlock()
    if r.timer != nil { r.timer.Stop(); r.timer = nil }
    conn := r.spare
    r.spare = nil
    if conn != nil && (time.Now().After(r.expires) || !idleSocket(conn, false)) {
        conn.Close()
        conn = nil
        markReserve('S')
    }
    if !r.filling {
        r.filling = true
        go r.fill(dialer, dest, mode)
    }
    if conn != nil { markReserve('H') } else { markReserve('M') }
    return conn
}

func (r *singleReserve) fill(dialer internet.Dialer, dest net.Destination, mode string) {
    ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
    defer cancel()
    ctx = session.ContextWithOutbounds(ctx, []*session.Outbound{{Target: dest}})
    conn, err := dialer.Dial(ctx, dest)
    if err == nil {
        err = conn.SetDeadline(time.Now().Add(time.Second))
        if err == nil {
            b := buf.New()
            err = selectMethod(conn, conn, authPassword, b)
            b.Release()
        }
    }
    r.mu.Lock()
    defer r.mu.Unlock()
    r.filling = false
    if err != nil {
        if conn != nil { conn.Close() }
        markReserve('F')
        return
    }
    r.prepared++
    markReserve('P')
    if mode == "cut" && (r.prepared%10 == 0 || os.Getenv("XCLI_CUT_ALL") == "1") { idleSocket(conn, true) }
    r.spare = conn
    r.expires = time.Now().Add(time.Second)
    r.timer = time.AfterFunc(time.Second, func() {
        r.mu.Lock()
        defer r.mu.Unlock()
        if r.spare == conn {
            r.spare = nil
            conn.Close()
            markReserve('S')
        }
    })
}
