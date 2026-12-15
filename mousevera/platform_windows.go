//go:build windows

package main

// Windows: low-level mouse and keyboard hooks see every input first. While the mouse and keyboard
// are used on the other computer, the hooks hold them back from Windows and the pointer stays
// parked in the middle of the screen (how far it would have moved = the movement to send).
// Input from the other computer is acted out with SendInput.

import (
	"fmt"
	"log"
	"os"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")
	advapi32 = syscall.NewLazyDLL("advapi32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")

	pSetWindowsHookEx    = user32.NewProc("SetWindowsHookExW")
	pCallNextHookEx      = user32.NewProc("CallNextHookEx")
	pGetMessage          = user32.NewProc("GetMessageW")
	pSendInput           = user32.NewProc("SendInput")
	pGetCursorPos        = user32.NewProc("GetCursorPos")
	pSetCursorPos        = user32.NewProc("SetCursorPos")
	pEnumDisplayMonitors = user32.NewProc("EnumDisplayMonitors")
	pGetMonitorInfo      = user32.NewProc("GetMonitorInfoW")
	pSetDpiCtx           = user32.NewProc("SetProcessDpiAwarenessContext")
	pSetDPIAware         = user32.NewProc("SetProcessDPIAware")
	pGetModuleHandle     = kernel32.NewProc("GetModuleHandleW")
	pRegCreateKeyEx      = advapi32.NewProc("RegCreateKeyExW")
	pRegSetValueEx       = advapi32.NewProc("RegSetValueExW")
	pRegDeleteValue      = advapi32.NewProc("RegDeleteValueW")
	pRegCloseKey         = advapi32.NewProc("RegCloseKey")
	pShellExecute        = shell32.NewProc("ShellExecuteW")
)

const (
	whKeyboardLL = 13
	whMouseLL    = 14

	wmMouseMove   = 0x200
	wmLButtonDown = 0x201
	wmLButtonUp   = 0x202
	wmRButtonDown = 0x204
	wmRButtonUp   = 0x205
	wmMButtonDown = 0x207
	wmMButtonUp   = 0x208
	wmMouseWheel  = 0x20A
	wmXButtonDown = 0x20B
	wmXButtonUp   = 0x20C
	wmMouseHWheel = 0x20E

	llmhfInjected = 0x01
	llkhfExtended = 0x01
	llkhfInjected = 0x10
	llkhfUp       = 0x80

	inputMouse    = 0
	inputKeyboard = 1

	mouseMove       = 0x0001
	mouseLDown      = 0x0002
	mouseLUp        = 0x0004
	mouseRDown      = 0x0008
	mouseRUp        = 0x0010
	mouseMDown      = 0x0020
	mouseMUp        = 0x0040
	mouseXDown      = 0x0080
	mouseXUp        = 0x0100
	mouseWheel      = 0x0800
	mouseHWheel     = 0x1000
	keyExtended     = 0x0001
	keyUp           = 0x0002
	keyScancode     = 0x0008
	vkNumLock       = 0x90
	vkPause         = 0x13
	hkeyCurrentUser = 0x80000001
)

type point struct{ X, Y int32 }

type msllHook struct {
	Pt        point
	MouseData uint32
	Flags     uint32
	Time      uint32
	Extra     uintptr
}

type kbdllHook struct {
	VkCode   uint32
	ScanCode uint32
	Flags    uint32
	Time     uint32
	Extra    uintptr
}

type queued struct {
	e      Event
	x, y   float64
	zeroAt bool // a move report that didn't move: pushing against the edge of the screen
}

type winPlatform struct {
	mu       sync.Mutex
	sink     func(Event)
	q        chan queued
	grabbed  atomic.Bool
	center   point
	last     point
	haveLast bool
	hookPt   [2]float64
	hookZero bool
	inHook   bool
	pressed  map[uint16]bool
	buttons  map[byte]bool
	problem  string
}

func newPlatform() Platform {
	return &winPlatform{q: make(chan queued, 1024), pressed: map[uint16]bool{}, buttons: map[byte]bool{}}
}

func (p *winPlatform) Problem() string {
	p.mu.Lock()
	defer p.mu.Unlock()
	return p.problem
}

func (p *winPlatform) Start(sink func(Event)) error {
	p.sink = sink
	// Use real pixels everywhere, so the pointer and the screens agree on scaled displays.
	if pSetDpiCtx.Find() == nil {
		pSetDpiCtx.Call(^uintptr(3)) // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 (-4)
	} else if pSetDPIAware.Find() == nil {
		pSetDPIAware.Call()
	}
	// The hooks must answer Windows quickly, so the work happens here, not inside them.
	go func() {
		for it := range p.q {
			p.mu.Lock()
			p.inHook, p.hookPt, p.hookZero = true, [2]float64{it.x, it.y}, it.zeroAt
			p.mu.Unlock()
			p.sink(it.e)
			p.mu.Lock()
			p.inHook = false
			p.mu.Unlock()
		}
	}()
	ready := make(chan error, 1)
	go p.hookThread(ready)
	return <-ready
}

func (p *winPlatform) hookThread(ready chan error) {
	runtime.LockOSThread()
	mod, _, _ := pGetModuleHandle.Call(0)
	mh, _, err1 := pSetWindowsHookEx.Call(whMouseLL, syscall.NewCallback(p.mouseHook), mod, 0)
	kh, _, err2 := pSetWindowsHookEx.Call(whKeyboardLL, syscall.NewCallback(p.keyHook), mod, 0)
	if mh == 0 || kh == 0 {
		p.mu.Lock()
		p.problem = "Windows didn't let MouseVera watch the mouse and keyboard. Restart MouseVera."
		p.mu.Unlock()
		ready <- fmt.Errorf("hooks: %v %v", err1, err2)
		return
	}
	ready <- nil
	var msg [48]byte
	for {
		r, _, _ := pGetMessage.Call(uintptr(unsafe.Pointer(&msg[0])), 0, 0, 0)
		if int32(r) <= 0 {
			return
		}
	}
}

func (p *winPlatform) push(it queued) {
	select {
	case p.q <- it:
	default: // never make Windows wait
	}
}

func (p *winPlatform) mouseHook(nCode int, wParam, lParam uintptr) uintptr {
	if nCode != 0 {
		r, _, _ := pCallNextHookEx.Call(0, uintptr(nCode), wParam, lParam)
		return r
	}
	h := (*msllHook)(unsafe.Pointer(lParam))
	if h.Flags&llmhfInjected != 0 { // MouseVera's own (or another program's) made-up input
		r, _, _ := pCallNextHookEx.Call(0, uintptr(nCode), wParam, lParam)
		return r
	}
	grabbed := p.grabbed.Load()
	var e Event
	send := true
	zero := false
	switch wParam {
	case wmMouseMove:
		p.mu.Lock()
		ref := p.last
		if grabbed {
			ref = p.center
		}
		have := p.haveLast || grabbed
		if !grabbed {
			p.last, p.haveLast = h.Pt, true
		}
		p.mu.Unlock()
		if !have {
			send = false
			break
		}
		e = Event{Kind: mMove, DX: h.Pt.X - ref.X, DY: h.Pt.Y - ref.Y}
		zero = e.DX == 0 && e.DY == 0
		if zero && grabbed {
			send = false
		}
	case wmLButtonDown, wmLButtonUp:
		e = Event{Kind: mButton, Button: 1, Down: wParam == wmLButtonDown}
	case wmRButtonDown, wmRButtonUp:
		e = Event{Kind: mButton, Button: 2, Down: wParam == wmRButtonDown}
	case wmMButtonDown, wmMButtonUp:
		e = Event{Kind: mButton, Button: 3, Down: wParam == wmMButtonDown}
	case wmXButtonDown, wmXButtonUp:
		b := byte(4)
		if h.MouseData>>16 == 2 {
			b = 5
		}
		e = Event{Kind: mButton, Button: b, Down: wParam == wmXButtonDown}
	case wmMouseWheel:
		e = Event{Kind: mWheel, WV: int32(int16(h.MouseData >> 16))}
	case wmMouseHWheel:
		e = Event{Kind: mWheel, WH: int32(int16(h.MouseData >> 16))}
	default:
		send = false
	}
	if send {
		p.push(queued{e: e, x: float64(h.Pt.X), y: float64(h.Pt.Y), zeroAt: zero})
	}
	if grabbed {
		return 1 // held back from Windows
	}
	r, _, _ := pCallNextHookEx.Call(0, uintptr(nCode), wParam, lParam)
	return r
}

func (p *winPlatform) keyHook(nCode int, wParam, lParam uintptr) uintptr {
	if nCode != 0 {
		r, _, _ := pCallNextHookEx.Call(0, uintptr(nCode), wParam, lParam)
		return r
	}
	h := (*kbdllHook)(unsafe.Pointer(lParam))
	if h.Flags&llkhfInjected != 0 {
		r, _, _ := pCallNextHookEx.Call(0, uintptr(nCode), wParam, lParam)
		return r
	}
	grabbed := p.grabbed.Load()
	if grabbed {
		var code uint16
		switch h.VkCode {
		case vkNumLock:
			code = keyNumLock
		case vkPause:
			code = keyPause
		default:
			code = scanToLinux(uint16(h.ScanCode), h.Flags&llkhfExtended != 0)
		}
		if code != 0 {
			p.push(queued{e: Event{Kind: mKey, Code: code, Down: h.Flags&llkhfUp == 0}})
		}
		return 1
	}
	r, _, _ := pCallNextHookEx.Call(0, uintptr(nCode), wParam, lParam)
	return r
}

func cursorPos() (point, bool) {
	var pt point
	r, _, _ := pGetCursorPos.Call(uintptr(unsafe.Pointer(&pt)))
	return pt, r != 0
}

func (p *winPlatform) Grab(on bool) {
	if on {
		pt, _ := cursorPos()
		rs := screens()
		c := point{pt.X, pt.Y}
		for _, r := range rs { // park the pointer in the middle of its screen
			if r.has(float64(pt.X), float64(pt.Y)) || len(rs) == 1 {
				c = point{int32(r.X + r.W/2), int32(r.Y + r.H/2)}
				break
			}
		}
		p.mu.Lock()
		p.center = c
		p.mu.Unlock()
		pSetCursorPos.Call(uintptr(c.X), uintptr(c.Y))
		p.grabbed.Store(true)
		return
	}
	p.grabbed.Store(false)
	p.mu.Lock()
	p.haveLast = false
	p.mu.Unlock()
}

var monitorsMu sync.Mutex
var monitorsOut []rect
var enumCB = syscall.NewCallback(func(hmon, hdc, lprc, data uintptr) uintptr {
	var mi [40]byte
	*(*uint32)(unsafe.Pointer(&mi[0])) = 40
	if r, _, _ := pGetMonitorInfo.Call(hmon, uintptr(unsafe.Pointer(&mi[0]))); r != 0 {
		l := *(*int32)(unsafe.Pointer(&mi[4]))
		t := *(*int32)(unsafe.Pointer(&mi[8]))
		rr := *(*int32)(unsafe.Pointer(&mi[12]))
		b := *(*int32)(unsafe.Pointer(&mi[16]))
		monitorsOut = append(monitorsOut, rect{float64(l), float64(t), float64(rr - l), float64(b - t)})
	}
	return 1
})

func screens() []rect {
	monitorsMu.Lock()
	defer monitorsMu.Unlock()
	monitorsOut = nil
	pEnumDisplayMonitors.Call(0, 0, enumCB, 0)
	return append([]rect(nil), monitorsOut...)
}

func (p *winPlatform) AtEdge(side string, dx, dy int32) (bool, float64) {
	p.mu.Lock()
	inHook, hp, zero := p.inHook, p.hookPt, p.hookZero
	p.mu.Unlock()
	var x, y float64
	if inHook {
		x, y = hp[0], hp[1]
	} else {
		pt, ok := cursorPos()
		if !ok {
			return false, 0
		}
		x, y = float64(pt.X), float64(pt.Y)
	}
	if !toward(side, dx, dy) && !(zero && dx == 0 && dy == 0) {
		return false, 0
	}
	return edgeOf(screens(), side, x, y)
}

func (p *winPlatform) Place(side string, at float64) {
	if x, y, ok := placeOn(screens(), side, at); ok {
		pSetCursorPos.Call(uintptr(int32(x)), uintptr(int32(y)))
		p.mu.Lock()
		p.last, p.haveLast = point{int32(x), int32(y)}, true
		p.mu.Unlock()
	}
}

// INPUT is 40 bytes on 64-bit Windows: type, 4 bytes padding, then the mouse or keyboard part.
func sendMouse(dx, dy int32, data uint32, flags uint32) {
	var in [40]byte
	*(*uint32)(unsafe.Pointer(&in[0])) = inputMouse
	*(*int32)(unsafe.Pointer(&in[8])) = dx
	*(*int32)(unsafe.Pointer(&in[12])) = dy
	*(*uint32)(unsafe.Pointer(&in[16])) = data
	*(*uint32)(unsafe.Pointer(&in[20])) = flags
	pSendInput.Call(1, uintptr(unsafe.Pointer(&in[0])), 40)
}

func sendKey(vk, scan uint16, flags uint32) {
	var in [40]byte
	*(*uint32)(unsafe.Pointer(&in[0])) = inputKeyboard
	*(*uint16)(unsafe.Pointer(&in[8])) = vk
	*(*uint16)(unsafe.Pointer(&in[10])) = scan
	*(*uint32)(unsafe.Pointer(&in[12])) = flags
	pSendInput.Call(1, uintptr(unsafe.Pointer(&in[0])), 40)
}

func (p *winPlatform) Inject(e Event) {
	switch e.Kind {
	case mMove:
		sendMouse(e.DX, e.DY, 0, mouseMove)
	case mButton:
		p.mu.Lock()
		p.buttons[e.Button] = e.Down
		p.mu.Unlock()
		pressButton(e.Button, e.Down)
	case mWheel:
		if e.WV != 0 {
			sendMouse(0, 0, uint32(e.WV), mouseWheel)
		}
		if e.WH != 0 {
			sendMouse(0, 0, uint32(e.WH), mouseHWheel)
		}
	case mKey:
		p.mu.Lock()
		p.pressed[e.Code] = e.Down
		p.mu.Unlock()
		pressKey(e.Code, e.Down)
	}
}

func pressButton(b byte, down bool) {
	f := map[byte][2]uint32{1: {mouseLDown, mouseLUp}, 2: {mouseRDown, mouseRUp}, 3: {mouseMDown, mouseMUp}, 4: {mouseXDown, mouseXUp}, 5: {mouseXDown, mouseXUp}}[b]
	if f[0] == 0 {
		return
	}
	var data uint32
	if b == 4 {
		data = 1
	} else if b == 5 {
		data = 2
	}
	if down {
		sendMouse(0, 0, data, f[0])
	} else {
		sendMouse(0, 0, data, f[1])
	}
}

func pressKey(code uint16, down bool) {
	var up uint32
	if !down {
		up = keyUp
	}
	switch code {
	case keyNumLock:
		sendKey(vkNumLock, 0x45, up|keyExtended)
		return
	case keyPause:
		sendKey(vkPause, 0, up)
		return
	}
	scan, ext, ok := linuxToScan(code)
	if !ok {
		return
	}
	f := keyScancode | up
	if ext {
		f |= keyExtended
	}
	sendKey(0, scan, f)
}

func (p *winPlatform) ReleaseAll() {
	p.mu.Lock()
	keys, buttons := p.pressed, p.buttons
	p.pressed, p.buttons = map[uint16]bool{}, map[byte]bool{}
	p.mu.Unlock()
	for c, d := range keys {
		if d {
			pressKey(c, false)
		}
	}
	for b, d := range buttons {
		if d {
			pressButton(b, false)
		}
	}
}

func utf16p(s string) *uint16 {
	p, _ := syscall.UTF16PtrFromString(s)
	return p
}

func openBrowser(url string) {
	if isElevated() { // never give the web browser admin rights: let Windows' own shell open it
		_ = hidden("explorer.exe", url).Start()
		return
	}
	pShellExecute.Call(0, uintptr(unsafe.Pointer(utf16p("open"))), uintptr(unsafe.Pointer(utf16p(url))), 0, 0, 1)
}

// Windows has no simple notification without a tray icon, so a pairing request opens the
// settings page, where the code and Accept are.
var lastNotify time.Time

func notify(msg string) {
	log.Print(msg)
	if time.Since(lastNotify) > 10*time.Second {
		lastNotify = time.Now()
		openBrowser(fmt.Sprintf("http://127.0.0.1:%d/", uiPort))
	}
}

func applyAutostart(on bool) {
	var key syscall.Handle
	if r, _, _ := pRegCreateKeyEx.Call(hkeyCurrentUser, uintptr(unsafe.Pointer(utf16p(`Software\Microsoft\Windows\CurrentVersion\Run`))),
		0, 0, 0, 0x20006 /* KEY_WRITE */, 0, uintptr(unsafe.Pointer(&key)), 0); r != 0 {
		log.Printf("autostart: can't open the Run key (%d)", r)
		return
	}
	defer pRegCloseKey.Call(uintptr(key))
	name := utf16p("MouseVera")
	if !on {
		pRegDeleteValue.Call(uintptr(key), uintptr(unsafe.Pointer(name)))
		return
	}
	exe, err := os.Executable()
	if err != nil {
		return
	}
	val, _ := syscall.UTF16FromString(`"` + strings.ReplaceAll(exe, `"`, "") + `" --background`)
	pRegSetValueEx.Call(uintptr(key), uintptr(unsafe.Pointer(name)), 0, 1 /* REG_SZ */, uintptr(unsafe.Pointer(&val[0])), uintptr(len(val)*2))
}

func exitProgram() {
	os.Exit(0)
}
