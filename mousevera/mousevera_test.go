package main

import (
	"bytes"
	"strconv"
	"sync"
	"testing"
	"time"
)

func TestFrames(t *testing.T) {
	for _, e := range []Event{
		{Kind: mMove, DX: -5, DY: 70000},
		{Kind: mButton, Button: 5, Down: true},
		{Kind: mWheel, WV: -120, WH: 60},
		{Kind: mKey, Code: 125, Down: true},
	} {
		var b bytes.Buffer
		typ, p := encodeEvent(e)
		if err := writeFrame(&b, typ, p); err != nil {
			t.Fatal(err)
		}
		typ2, p2, err := readFrame(&b)
		if err != nil {
			t.Fatal(err)
		}
		got, ok := decodeEvent(typ2, p2)
		if e.DY == 70000 {
			e.DY = 32767
		}
		if !ok || got != e {
			t.Fatalf("%+v came back as %+v", e, got)
		}
	}
	if _, ok := decodeEvent(mButton, []byte{9, 1}); ok {
		t.Fatal("button 9 accepted")
	}
	if v := readF32(f32(2)); v != 1 {
		t.Fatalf("edge position not clamped: %v", v)
	}
}

func TestKeymap(t *testing.T) {
	for code := uint16(1); code < 0x100; code++ {
		scan, ext, ok := linuxToScan(code)
		if !ok {
			continue
		}
		if back := scanToLinux(scan, ext); back != code {
			t.Fatalf("key %d -> scan %#x ext=%v -> key %d", code, scan, ext, back)
		}
	}
	if scanToLinux(0x1E, false) != 30 || scanToLinux(0x48, true) != 103 || scanToLinux(0x48, false) != 72 {
		t.Fatal("A / Up / keypad 8 wrong")
	}
	if scanToLinux(0x2A, true) != 42 { // fake shift Windows sends around some keys: still Shift
		t.Fatal("extended shift")
	}
}

func TestEdges(t *testing.T) {
	// A 1500x1000 laptop screen with a 1920x1080 monitor on its left, tops aligned.
	rs := []rect{{0, 0, 1500, 1000}, {-1920, 0, 1920, 1080}}
	if ok, at := edgeOf(rs, "right", 1499, 500); !ok || at != 0.5 {
		t.Fatalf("right edge: %v %v", ok, at)
	}
	if ok, _ := edgeOf(rs, "left", 0, 500); ok {
		t.Fatal("the edge between the two screens counted as the outer edge")
	}
	if ok, _ := edgeOf(rs, "left", -1920, 500); !ok {
		t.Fatal("outer left edge missed")
	}
	if ok, _ := edgeOf(rs, "right", 1520, 300); !ok {
		t.Fatal("a pointer reported just past the edge should count")
	}
	if ok, _ := edgeOf(rs, "right", 800, 300); ok {
		t.Fatal("middle of the screen counted as the edge")
	}
	x, y, _ := placeOn(rs, "left", 0.5)
	if x != -1917 || y < 539 || y > 540 {
		t.Fatalf("placed at %v,%v", x, y)
	}
	if !toward("top", 0, -3) || toward("top", 0, 3) {
		t.Fatal("toward")
	}
}

func TestPairCode(t *testing.T) {
	a, b := pairCode("aa", "bb"), pairCode("bb", "aa")
	if a != b || len(a) < 6 {
		t.Fatalf("codes differ or too short: %q %q", a, b)
	}
}

// ---- two pretend computers talking over a real encrypted connection ----

type fakePlat struct {
	mu       sync.Mutex
	grabbed  bool
	edge     bool // the pointer is pushing into the edge
	placed   []string
	injected []Event
	released int
}

func (f *fakePlat) Start(func(Event)) error { return nil }
func (f *fakePlat) Grab(on bool)            { f.mu.Lock(); f.grabbed = on; f.mu.Unlock() }
func (f *fakePlat) AtEdge(side string, dx, dy int32) (bool, float64) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.edge && toward(side, dx, dy), 0.25
}
func (f *fakePlat) Place(side string, at float64) {
	f.mu.Lock()
	f.placed = append(f.placed, side)
	f.mu.Unlock()
}
func (f *fakePlat) Inject(e Event)  { f.mu.Lock(); f.injected = append(f.injected, e); f.mu.Unlock() }
func (f *fakePlat) ReleaseAll()     { f.mu.Lock(); f.released++; f.mu.Unlock() }
func (f *fakePlat) Problem() string { return "" }
func (f *fakePlat) setEdge(v bool)  { f.mu.Lock(); f.edge = v; f.mu.Unlock() }
func (f *fakePlat) isGrabbed() bool { f.mu.Lock(); defer f.mu.Unlock(); return f.grabbed }

type machine struct {
	st    *Store
	links *Links
	core  *Core
	plat  *fakePlat
}

func newMachine(t *testing.T, name string, port int) *machine {
	st, err := openStore(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	st.Update(func(c *Config) { c.Name = name })
	m := &machine{st: st, links: newLinks(st), plat: &fakePlat{}}
	m.links.port = port
	m.core = &Core{st: st, links: m.links, plat: m.plat}
	m.links.core = m.core
	if err := m.links.Listen(); err != nil {
		t.Fatal(err)
	}
	return m
}

func waitFor(t *testing.T, what string, ok func() bool) {
	t.Helper()
	for end := time.Now().Add(10 * time.Second); time.Now().Before(end); time.Sleep(20 * time.Millisecond) {
		if ok() {
			return
		}
	}
	t.Fatalf("timed out waiting for: %s", what)
}

var nextPort = 34860

func TestTwoComputers(t *testing.T) {
	nextPort += 2
	pc := newMachine(t, "DanteVera PC", nextPort)
	laptop := newMachine(t, "Laptop", nextPort+1)
	laddr := "127.0.0.1:" + strconv.Itoa(nextPort+1)

	// Pairing: the PC asks, the laptop sees the same code and accepts.
	done := make(chan error, 1)
	go func() { _, err := pc.links.Pair(laddr); done <- err }()
	waitFor(t, "pair request on the laptop", func() bool { return len(laptop.links.Pendings()) == 1 })
	req := laptop.links.Pendings()[0]
	if req.Code != pairCode(pc.st.FP, laptop.st.FP) {
		t.Fatal("pairing codes differ")
	}
	laptop.links.Answer(req.FP, true)
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if p, ok := pc.st.Peer(laptop.st.FP); !ok || p.Side != "right" {
		t.Fatalf("PC's view of the laptop: %+v", p)
	}
	if p, ok := laptop.st.Peer(pc.st.FP); !ok || p.Side != "left" {
		t.Fatalf("laptop's view of the PC: %+v", p)
	}

	// Staying connected.
	go pc.links.KeepConnected(newDiscovery(pc.st))
	waitFor(t, "connection", func() bool {
		return pc.links.Connected(laptop.st.FP) && laptop.links.Connected(pc.st.FP)
	})

	// Push the pointer off the PC's right edge.
	pc.plat.setEdge(true)
	pc.core.Local(Event{Kind: mMove, DX: 4})
	if m, _ := pc.core.State(); m != controlling || !pc.plat.isGrabbed() {
		t.Fatal("PC didn't hand over the mouse")
	}
	waitFor(t, "laptop places the pointer at its left edge", func() bool {
		laptop.plat.mu.Lock()
		defer laptop.plat.mu.Unlock()
		return len(laptop.plat.placed) == 1 && laptop.plat.placed[0] == "left"
	})
	pc.plat.setEdge(false)

	// Mouse and keyboard reach the laptop.
	pc.core.Local(Event{Kind: mMove, DX: 10, DY: -3})
	pc.core.Local(Event{Kind: mKey, Code: 30, Down: true})
	pc.core.Local(Event{Kind: mButton, Button: 1, Down: true})
	waitFor(t, "input on the laptop", func() bool {
		laptop.plat.mu.Lock()
		defer laptop.plat.mu.Unlock()
		return len(laptop.plat.injected) == 3
	})

	// Back across the laptop's left edge: the PC gets its mouse back, held keys are let go.
	laptop.plat.setEdge(true)
	pc.core.Local(Event{Kind: mMove, DX: -6})
	waitFor(t, "mouse back on the PC", func() bool {
		m, _ := pc.core.State()
		return m == idle && !pc.plat.isGrabbed()
	})
	waitFor(t, "laptop let go of keys", func() bool {
		laptop.plat.mu.Lock()
		defer laptop.plat.mu.Unlock()
		return laptop.plat.released >= 1
	})
	if m, _ := laptop.core.State(); m != idle {
		t.Fatal("laptop still thinks it's controlled")
	}
}
