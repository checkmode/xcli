package socks

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sync"
	"testing"
)

func TestUploadBoundaries(t *testing.T) {
	old := uploadEnabled
	defer func() { uploadEnabled = old }()
	var trace uploadTrace
	name := filepath.Join(t.TempDir(), "progress")
	uploadEnabled = false
	trace.add(64<<20, name)
	if trace.bytes != 0 {
		t.Fatal("inactive trace changed")
	}
	uploadEnabled = true
	trace.add((3<<18)-1, name)
	if len(trace.stamps) != 2 || trace.stamps[0] != trace.stamps[1] {
		t.Fatal("batch crossing multiple boundaries")
	}
	trace.add(1, name)
	if len(trace.stamps) != 3 {
		t.Fatal("missing boundary")
	}
	if _, err := os.Stat(name); !os.IsNotExist(err) {
		t.Fatal("unexpected early write")
	}
	var wg sync.WaitGroup
	for range 260 {
		wg.Go(func() { trace.add(1<<18, name) })
	}
	wg.Wait()
	data, err := os.ReadFile(name)
	if err != nil {
		t.Fatal(err)
	}
	var stamps []int64
	if json.Unmarshal(data, &stamps) != nil || len(stamps) != 256 || trace.bytes != 64<<20 {
		t.Fatal("expected one complete trace")
	}
}
