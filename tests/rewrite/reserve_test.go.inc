package socks

import (
	"context"
	"io"
	"net"
	"sync"
	"testing"
	"time"

	xnet "github.com/xtls/xray-core/common/net"
	"github.com/xtls/xray-core/transport/internet"
	"github.com/xtls/xray-core/transport/internet/stat"
)

type reserveDialer struct {
	internet.Dialer
	address string
}

func (d reserveDialer) Dial(ctx context.Context, _ xnet.Destination) (stat.Connection, error) {
	return (&net.Dialer{}).DialContext(ctx, "tcp", d.address)
}

func TestReserveOwnership(t *testing.T) {
	t.Chdir(t.TempDir())
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	d := reserveDialer{address: ln.Addr().String()}
	var r singleReserve
	var dest xnet.Destination
	if r.take(d, dest, "warm") != nil {
		t.Fatal("unexpected hit")
	}
	greet := func() net.Conn {
		if err := ln.(*net.TCPListener).SetDeadline(time.Now().Add(6 * time.Second)); err != nil {
			t.Fatal(err)
		}
		conn, err := ln.Accept()
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { conn.Close() })
		conn.SetDeadline(time.Now().Add(6 * time.Second))
		var b [3]byte
		if _, err := io.ReadFull(conn, b[:]); err != nil || b != [3]byte{5, 1, 2} {
			t.Fatal("unexpected greeting")
		}
		if _, err := conn.Write([]byte{5, 2}); err != nil {
			t.Fatal(err)
		}
		return conn
	}
	wait := func(ready bool) {
		for deadline := time.Now().Add(6 * time.Second); time.Now().Before(deadline); {
			r.mu.Lock()
			matched := (r.spare != nil) == ready && !r.filling
			r.mu.Unlock()
			if matched {
				return
			}
			time.Sleep(time.Millisecond)
		}
		t.Fatal("timer state did not settle")
	}
	first := greet()
	wait(true)
	var wg sync.WaitGroup
	hits := make(chan stat.Connection, 16)
	for range 16 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if c := r.take(d, dest, "warm"); c != nil {
				hits <- c
			}
		}()
	}
	wg.Wait()
	if len(hits) != 1 {
		t.Fatalf("got %d owners", len(hits))
	}
	owned := <-hits
	defer owned.Close()
	owned.SetDeadline(time.Now().Add(6 * time.Second))
	second := greet()
	wait(true)
	wait(false)
	// The idle timer must close only the replacement, without sending authentication.
	var buf [1]byte
	if n, err := second.Read(buf[:]); n != 0 || err != io.EOF {
		t.Fatalf("expiry: %d %v", n, err)
	}
	if _, err := owned.Write([]byte{42}); err != nil {
		t.Fatal(err)
	}
	if _, err := io.ReadFull(first, buf[:]); err != nil || buf[0] != 42 {
		t.Fatal("owner lost")
	}
}
