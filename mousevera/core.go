package main

// Crossing the screen edge. Exactly one computer is "at the keyboard" at a time:
//   idle         this computer's mouse and keyboard work here
//   controlling  they're grabbed here and sent to the other computer
//   controlled   the other computer is sending its mouse and keyboard here
// Push the pointer past the edge where the other computer stands -> controlling, and the other
// one places the pointer at its matching edge. Push past the edge back -> it says "back", done.

import (
	"log"
	"sync"
	"time"
)

// What each operating system provides.
type Platform interface {
	// Start reading this computer's own mouse and keyboard; every event goes to sink.
	Start(sink func(Event)) error
	// While grabbed, this computer's own mouse and keyboard reach only MouseVera.
	Grab(on bool)
	// Is the pointer against the edge on that side and being pushed into it? Also where along it (0..1).
	AtEdge(side string, dx, dy int32) (bool, float64)
	// Put the pointer just inside the edge on that side, at that point along it.
	Place(side string, at float64)
	// Act out an event from the other computer here.
	Inject(e Event)
	// Let go of every key and button that Inject pressed.
	ReleaseAll()
	// Anything stopping MouseVera from working (missing permission…), for the settings page.
	Problem() string
}

const (
	idle = iota
	controlling
	controlled
)

type Core struct {
	st         *Store
	links      *Links
	plat       Platform
	mu         sync.Mutex
	mode       int
	peer       string // fingerprint of the other computer in the current crossing
	since      time.Time
	accX, accY float64 // speed scaling remainders
}

func opposite(side string) string {
	return map[string]string{"left": "right", "right": "left", "top": "bottom", "bottom": "top"}[side]
}

func (c *Core) State() (int, string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.mode, c.peer
}

// Events from this computer's own mouse and keyboard.
func (c *Core) Local(e Event) {
	c.mu.Lock()
	mode, fp := c.mode, c.peer
	c.mu.Unlock()
	switch mode {
	case controlling:
		s := c.links.Get(fp)
		if s == nil {
			c.giveBack("the connection dropped")
			return
		}
		if e.Kind == mMove {
			e.DX, e.DY = c.scale(e.DX, e.DY)
			if e.DX == 0 && e.DY == 0 {
				return
			}
		}
		typ, p := encodeEvent(e)
		if s.Send(typ, p) != nil {
			c.giveBack("couldn't send")
		}
	case idle:
		if e.Kind != mMove {
			return
		}
		c.st.mu.Lock()
		peers := append([]Peer(nil), c.st.C.Peers...)
		c.st.mu.Unlock()
		for _, p := range peers {
			if p.Side == "" || !c.links.Connected(p.FP) {
				continue
			}
			if ok, at := c.plat.AtEdge(p.Side, e.DX, e.DY); ok {
				c.cross(p, at)
				return
			}
		}
	}
}

func (c *Core) scale(dx, dy int32) (int32, int32) {
	sp := c.st.C.Speed
	if sp <= 0 {
		sp = 1
	}
	c.accX += float64(dx) * sp
	c.accY += float64(dy) * sp
	ix, iy := int32(c.accX), int32(c.accY)
	c.accX -= float64(ix)
	c.accY -= float64(iy)
	return ix, iy
}

func (c *Core) cross(p Peer, at float64) {
	s := c.links.Get(p.FP)
	if s == nil {
		return
	}
	c.mu.Lock()
	if c.mode != idle {
		c.mu.Unlock()
		return
	}
	c.mode, c.peer, c.since = controlling, p.FP, time.Now()
	c.mu.Unlock()
	c.plat.Grab(true)
	if s.Send(mEnter, f32(at)) != nil {
		c.giveBack("couldn't reach it")
		return
	}
	log.Printf("now controlling %s", p.Name)
}

// Stop sending to the other computer and give this one its mouse and keyboard back.
func (c *Core) giveBack(why string) {
	c.mu.Lock()
	if c.mode != controlling {
		c.mu.Unlock()
		return
	}
	fp := c.peer
	c.mode, c.peer = idle, ""
	c.mu.Unlock()
	c.plat.Grab(false)
	if s := c.links.Get(fp); s != nil {
		_ = s.Send(mRelease, nil)
	}
	log.Printf("mouse back here (%s)", why)
}

// Messages from the other computer.
func (c *Core) FromPeer(s *Session, typ byte, p []byte) {
	peer, ok := c.st.Peer(s.fp)
	if !ok {
		return
	}
	switch typ {
	case mEnter: // the other computer hands us the mouse
		c.mu.Lock()
		if c.mode == controlling { // both pushed at once: the other one wins, we let go
			c.mu.Unlock()
			c.giveBack("the other computer took over")
			c.mu.Lock()
		}
		c.mode, c.peer, c.since = controlled, s.fp, time.Now()
		c.mu.Unlock()
		c.plat.Place(peer.Side, readF32(p))
	case mBack: // the pointer came back across the edge
		c.mu.Lock()
		mine := c.mode == controlling && c.peer == s.fp
		c.mu.Unlock()
		if mine {
			c.giveBack("pointer came back")
			c.plat.Place(peer.Side, readF32(p))
		}
	case mRelease:
		c.mu.Lock()
		if c.mode == controlled && c.peer == s.fp {
			c.mode, c.peer = idle, ""
		}
		c.mu.Unlock()
		c.plat.ReleaseAll()
	default:
		e, ok := decodeEvent(typ, p)
		if !ok {
			return
		}
		c.mu.Lock()
		mine := c.mode == controlled && c.peer == s.fp
		c.mu.Unlock()
		if !mine {
			return
		}
		c.plat.Inject(e)
		if e.Kind == mMove {
			if back, at := c.plat.AtEdge(peer.Side, e.DX, e.DY); back {
				c.mu.Lock()
				c.mode, c.peer = idle, ""
				c.mu.Unlock()
				c.plat.ReleaseAll()
				_ = s.Send(mBack, f32(at))
			}
		}
	}
}

func (c *Core) Disconnected(fp string) {
	c.mu.Lock()
	mode, cur := c.mode, c.peer
	c.mu.Unlock()
	if cur != fp {
		return
	}
	if mode == controlling {
		c.giveBack("the connection dropped")
	} else if mode == controlled {
		c.mu.Lock()
		c.mode, c.peer = idle, ""
		c.mu.Unlock()
		c.plat.ReleaseAll()
	}
}
