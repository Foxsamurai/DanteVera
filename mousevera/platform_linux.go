//go:build linux

package main

// DanteVera (Linux + Hyprland): read the mouse and keyboard straight from the kernel (/dev/input),
// hold them ("grab") while they're used on the other computer, and act out the other computer's
// input with a virtual mouse and keyboard (/dev/uinput). Hyprland is asked only where the pointer is
// and where the screens are. Needs the input group (the DanteVera package sets that up).

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"log"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

const (
	evSyn = 0x00
	evKey = 0x01
	evRel = 0x02
	evAbs = 0x03

	relX, relY, relHWheel, relWheel, relWheelHi, relHWheelHi = 0x00, 0x01, 0x06, 0x08, 0x0b, 0x0c
	absX, absY, absMTX, absMTY                               = 0x00, 0x01, 0x35, 0x36
	btnLeft, btnTouch                                        = 0x110, 0x14a

	virtualName = "MouseVera virtual input"
)

func ioc(dir, typ, nr, size uintptr) uintptr { return dir<<30 | size<<16 | typ<<8 | nr }

var (
	eviocgrab    = ioc(1, 'E', 0x90, 4)
	uiSetEvbit   = ioc(1, 'U', 100, 4)
	uiSetKeybit  = ioc(1, 'U', 101, 4)
	uiSetRelbit  = ioc(1, 'U', 102, 4)
	uiDevCreate  = ioc(0, 'U', 1, 0)
	uiDevDestroy = ioc(0, 'U', 2, 0)
)

func eviocgname(n uintptr) uintptr    { return ioc(2, 'E', 0x06, n) }
func eviocgbit(ev, n uintptr) uintptr { return ioc(2, 'E', 0x20+ev, n) }

func ioctl(fd, req, arg uintptr) error {
	if _, _, e := syscall.Syscall(syscall.SYS_IOCTL, fd, req, arg); e != 0 {
		return e
	}
	return nil
}

type device struct {
	f       *os.File
	path    string
	name    string
	hiRes   bool
	touchX  int32
	touchY  int32
	touchOn bool
	lastTX  int32
	lastTY  int32
	haveT   bool
}

type linuxPlatform struct {
	mu       sync.Mutex
	devs     map[string]*device
	grabbed  bool
	sink     func(Event)
	ui       *os.File
	pressed  map[uint16]bool
	wheelAcc [2]int32
	problem  string
	lastAsk  time.Time
	cached   []monitor
	cachedAt time.Time
}

func newPlatform() Platform {
	return &linuxPlatform{devs: map[string]*device{}, pressed: map[uint16]bool{}}
}

func (p *linuxPlatform) Problem() string {
	p.mu.Lock()
	defer p.mu.Unlock()
	if os.Getenv("HYPRLAND_INSTANCE_SIGNATURE") == "" {
		return "MouseVera on Linux needs the DanteVera desktop (Hyprland) to know where the pointer is."
	}
	return p.problem
}

func (p *linuxPlatform) Start(sink func(Event)) error {
	p.sink = sink
	if err := p.openUinput(); err != nil {
		p.problem = "MouseVera can't act as a mouse and keyboard yet. Sign out and back in once (installing MouseVera gave you the permission), then start it again."
		log.Printf("uinput: %v", err)
	}
	go func() {
		for {
			p.scan()
			time.Sleep(3 * time.Second)
		}
	}()
	return nil
}

func bit(b []byte, n int) bool { return n/8 < len(b) && b[n/8]&(1<<(n%8)) != 0 }

// Find mice, keyboards and touchpads (new ones are picked up every few seconds).
func (p *linuxPlatform) scan() {
	paths, _ := filepath.Glob("/dev/input/event*")
	denied := 0
	for _, path := range paths {
		p.mu.Lock()
		_, have := p.devs[path]
		p.mu.Unlock()
		if have {
			continue
		}
		f, err := os.Open(path)
		if err != nil {
			if os.IsPermission(err) {
				denied++
			}
			continue
		}
		fd := f.Fd()
		name := make([]byte, 256)
		_ = ioctl(fd, eviocgname(256), uintptr(unsafe.Pointer(&name[0])))
		n := strings.TrimRight(string(name), "\x00")
		evs, rels, keys, abss := make([]byte, 4), make([]byte, 2), make([]byte, 96), make([]byte, 8)
		_ = ioctl(fd, eviocgbit(0, 4), uintptr(unsafe.Pointer(&evs[0])))
		_ = ioctl(fd, eviocgbit(evRel, 2), uintptr(unsafe.Pointer(&rels[0])))
		_ = ioctl(fd, eviocgbit(evKey, 96), uintptr(unsafe.Pointer(&keys[0])))
		_ = ioctl(fd, eviocgbit(evAbs, 8), uintptr(unsafe.Pointer(&abss[0])))
		mouse := bit(evs, evRel) && bit(rels, relX) && bit(rels, relY)
		keyboard := bit(evs, evKey) && bit(keys, 30) && bit(keys, 44) // has A and Z
		touchpad := bit(evs, evAbs) && bit(abss, absX) && bit(keys, btnTouch) && bit(keys, btnLeft)
		if n == virtualName || !(mouse || keyboard || touchpad) {
			f.Close()
			continue
		}
		d := &device{f: f, path: path, name: n, hiRes: bit(rels, relWheelHi)}
		p.mu.Lock()
		p.devs[path] = d
		if p.grabbed {
			_ = ioctl(fd, eviocgrab, 1)
		}
		p.mu.Unlock()
		log.Printf("reading %s (%s)", n, path)
		go p.read(d)
	}
	p.mu.Lock()
	if denied > 0 && len(p.devs) == 0 {
		p.problem = "MouseVera can't read the mouse and keyboard yet. Sign out and back in once (installing MouseVera gave you the permission), then start it again."
	} else if p.problem != "" && strings.Contains(p.problem, "read the mouse") {
		p.problem = ""
	}
	p.mu.Unlock()
}

var btnMap = map[uint16]byte{0x110: 1, 0x111: 2, 0x112: 3, 0x113: 4, 0x114: 5, 0x116: 4, 0x115: 5}

func (p *linuxPlatform) read(d *device) {
	defer func() {
		p.mu.Lock()
		delete(p.devs, d.path)
		p.mu.Unlock()
		d.f.Close()
	}()
	buf := make([]byte, 24*64)
	var dx, dy, wv, wh int32
	for {
		n, err := d.f.Read(buf)
		if err != nil {
			return
		}
		for i := 0; i+24 <= n; i += 24 {
			typ := binary.LittleEndian.Uint16(buf[i+16:])
			code := binary.LittleEndian.Uint16(buf[i+18:])
			val := int32(binary.LittleEndian.Uint32(buf[i+20:]))
			switch typ {
			case evRel:
				switch code {
				case relX:
					dx += val
				case relY:
					dy += val
				case relWheelHi:
					wv += val
				case relHWheelHi:
					wh += val
				case relWheel:
					if !d.hiRes {
						wv += val * 120
					}
				case relHWheel:
					if !d.hiRes {
						wh += val * 120
					}
				}
			case evAbs: // touchpad: one finger moves the pointer
				switch code {
				case absX, absMTX:
					d.touchX = val
				case absY, absMTY:
					d.touchY = val
				}
			case evKey:
				if code == btnTouch {
					d.touchOn, d.haveT = val != 0, false
					continue
				}
				if b, ok := btnMap[code]; ok {
					p.sink(Event{Kind: mButton, Button: b, Down: val != 0})
				} else if code < 0x100 {
					p.sink(Event{Kind: mKey, Code: code, Down: val != 0}) // 2 = held down (repeat)
				}
			case evSyn:
				if d.touchOn {
					if d.haveT {
						dx += (d.touchX - d.lastTX) / 2
						dy += (d.touchY - d.lastTY) / 2
					}
					d.lastTX, d.lastTY, d.haveT = d.touchX, d.touchY, true
				}
				if dx != 0 || dy != 0 {
					p.sink(Event{Kind: mMove, DX: dx, DY: dy})
				}
				if wv != 0 || wh != 0 {
					p.sink(Event{Kind: mWheel, WV: wv, WH: wh})
				}
				dx, dy, wv, wh = 0, 0, 0, 0
			}
		}
	}
}

func (p *linuxPlatform) Grab(on bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.grabbed = on
	v := uintptr(0)
	if on {
		v = 1
	}
	for _, d := range p.devs {
		if err := ioctl(d.f.Fd(), eviocgrab, v); err != nil {
			log.Printf("grab %s: %v", d.name, err)
		}
	}
}

// ---- Hyprland: where the pointer and the screens are ----------------------------------------

type monitor struct {
	X, Y      float64
	Width     float64 `json:"width"`
	Height    float64 `json:"height"`
	Scale     float64 `json:"scale"`
	Transform int     `json:"transform"`
	Disabled  bool    `json:"disabled"`
}

func (m monitor) size() (float64, float64) {
	w, h := m.Width/m.Scale, m.Height/m.Scale
	if m.Transform%2 == 1 {
		w, h = h, w
	}
	return w, h
}

func hypr(cmd string) ([]byte, error) {
	sig := os.Getenv("HYPRLAND_INSTANCE_SIGNATURE")
	rt := os.Getenv("XDG_RUNTIME_DIR")
	c, err := net.DialTimeout("unix", filepath.Join(rt, "hypr", sig, ".socket.sock"), time.Second)
	if err != nil {
		return nil, err
	}
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(time.Second))
	if _, err := c.Write([]byte(cmd)); err != nil {
		return nil, err
	}
	var out []byte
	buf := make([]byte, 8192)
	for {
		n, err := c.Read(buf)
		out = append(out, buf[:n]...)
		if err != nil {
			break
		}
	}
	return out, nil
}

func (p *linuxPlatform) monitors() []monitor {
	p.mu.Lock()
	if time.Since(p.cachedAt) < 2*time.Second && p.cached != nil {
		m := p.cached
		p.mu.Unlock()
		return m
	}
	p.mu.Unlock()
	b, err := hypr("j/monitors")
	var ms []monitor
	if err == nil {
		var raw []struct {
			X, Y float64
			monitor
		}
		if json.Unmarshal(b, &raw) == nil {
			for _, r := range raw {
				m := r.monitor
				m.X, m.Y = r.X, r.Y
				if m.Scale <= 0 {
					m.Scale = 1
				}
				if !m.Disabled {
					ms = append(ms, m)
				}
			}
		}
	}
	p.mu.Lock()
	p.cached, p.cachedAt = ms, time.Now()
	p.mu.Unlock()
	return ms
}

func cursor() (float64, float64, bool) {
	b, err := hypr("j/cursorpos")
	if err != nil {
		return 0, 0, false
	}
	var c struct{ X, Y float64 }
	if json.Unmarshal(b, &c) != nil {
		return 0, 0, false
	}
	return c.X, c.Y, true
}

func rects(ms []monitor) []rect {
	var rs []rect
	for _, m := range ms {
		w, h := m.size()
		rs = append(rs, rect{m.X, m.Y, w, h})
	}
	return rs
}

func (p *linuxPlatform) AtEdge(side string, dx, dy int32) (bool, float64) {
	if !toward(side, dx, dy) {
		return false, 0
	}
	p.mu.Lock()
	if time.Since(p.lastAsk) < 6*time.Millisecond { // don't ask Hyprland more than needed
		p.mu.Unlock()
		return false, 0
	}
	p.lastAsk = time.Now()
	p.mu.Unlock()
	x, y, ok := cursor()
	if !ok {
		return false, 0
	}
	return edgeOf(rects(p.monitors()), side, x, y)
}

func (p *linuxPlatform) Place(side string, at float64) {
	if x, y, ok := placeOn(rects(p.monitors()), side, at); ok {
		_, _ = hypr(fmt.Sprintf("dispatch movecursor %d %d", int(x), int(y)))
	}
}

// ---- the virtual mouse and keyboard -------------------------------------------------------

func (p *linuxPlatform) openUinput() error {
	f, err := os.OpenFile("/dev/uinput", os.O_WRONLY|syscall.O_NONBLOCK, 0)
	if err != nil {
		return err
	}
	fd := f.Fd()
	for _, ev := range []uintptr{evKey, evRel, evSyn} {
		if err := ioctl(fd, uiSetEvbit, ev); err != nil {
			f.Close()
			return err
		}
	}
	for k := uintptr(1); k < 0x100; k++ {
		_ = ioctl(fd, uiSetKeybit, k)
	}
	for k := uintptr(0x110); k <= 0x117; k++ {
		_ = ioctl(fd, uiSetKeybit, k)
	}
	for _, r := range []uintptr{relX, relY, relWheel, relHWheel, relWheelHi, relHWheelHi} {
		_ = ioctl(fd, uiSetRelbit, r)
	}
	dev := make([]byte, 1116) // struct uinput_user_dev
	copy(dev, virtualName)
	binary.LittleEndian.PutUint16(dev[80:], 0x03)   // BUS_USB
	binary.LittleEndian.PutUint16(dev[82:], 0x1209) // vendor
	binary.LittleEndian.PutUint16(dev[84:], 0x4d56) // product "MV"
	binary.LittleEndian.PutUint16(dev[86:], 1)
	if _, err := f.Write(dev); err != nil {
		f.Close()
		return err
	}
	if err := ioctl(fd, uiDevCreate, 0); err != nil {
		f.Close()
		return err
	}
	p.ui = f
	return nil
}

func (p *linuxPlatform) emit(typ, code uint16, val int32) {
	if p.ui == nil {
		return
	}
	b := make([]byte, 24)
	binary.LittleEndian.PutUint16(b[16:], typ)
	binary.LittleEndian.PutUint16(b[18:], code)
	binary.LittleEndian.PutUint32(b[20:], uint32(val))
	_, _ = p.ui.Write(b)
}

var btnCode = map[byte]uint16{1: 0x110, 2: 0x111, 3: 0x112, 4: 0x113, 5: 0x114}

func (p *linuxPlatform) Inject(e Event) {
	p.mu.Lock()
	defer p.mu.Unlock()
	switch e.Kind {
	case mMove:
		p.emit(evRel, relX, e.DX)
		p.emit(evRel, relY, e.DY)
	case mButton:
		c := btnCode[e.Button]
		if c == 0 {
			return
		}
		p.pressed[c] = e.Down
		p.emit(evKey, c, map[bool]int32{true: 1, false: 0}[e.Down])
	case mWheel:
		if e.WV != 0 {
			p.emit(evRel, relWheelHi, e.WV)
			p.wheelAcc[0] += e.WV
			for p.wheelAcc[0] >= 120 || p.wheelAcc[0] <= -120 {
				s := int32(1)
				if p.wheelAcc[0] < 0 {
					s = -1
				}
				p.emit(evRel, relWheel, s)
				p.wheelAcc[0] -= s * 120
			}
		}
		if e.WH != 0 {
			p.emit(evRel, relHWheelHi, e.WH)
			p.wheelAcc[1] += e.WH
			for p.wheelAcc[1] >= 120 || p.wheelAcc[1] <= -120 {
				s := int32(1)
				if p.wheelAcc[1] < 0 {
					s = -1
				}
				p.emit(evRel, relHWheel, s)
				p.wheelAcc[1] -= s * 120
			}
		}
	case mKey:
		if e.Code == 0 || e.Code >= 0x100 {
			return
		}
		if e.Down && p.pressed[e.Code] { // already held: Linux repeats keys by itself
			return
		}
		p.pressed[e.Code] = e.Down
		p.emit(evKey, e.Code, map[bool]int32{true: 1, false: 0}[e.Down])
	}
	p.emit(evSyn, 0, 0)
}

func (p *linuxPlatform) ReleaseAll() {
	p.mu.Lock()
	defer p.mu.Unlock()
	for c, down := range p.pressed {
		if down {
			p.emit(evKey, c, 0)
		}
	}
	p.pressed = map[uint16]bool{}
	p.emit(evSyn, 0, 0)
}

func notify(msg string) {
	_ = exec.Command("notify-send", "-a", "MouseVera", "-i", "input-mouse", "MouseVera", msg).Start()
}

func openBrowser(url string) {
	if _, err := exec.LookPath("dantevera-webview"); err == nil {
		_ = exec.Command("dantevera-webview", "--title", "MouseVera", url).Start()
		return
	}
	_ = exec.Command("xdg-open", url).Start()
}

// On DanteVera, MouseVera starts with the desktop (its package does that); the switch is kept in
// the settings and honored by --if-enabled.
func applyAutostart(bool) {}

func exitProgram() {
	os.Exit(0)
}

var _ = uiDevDestroy
