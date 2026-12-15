package main

// Finding the other computer on the home network: each one says "I'm here" every few seconds.

import (
	"encoding/json"
	"net"
	"strconv"
	"sync"
	"time"
)

const discoveryPort = 24861

type Seen struct {
	Name, FP, Addr string
	At             time.Time
}

type Discovery struct {
	st   *Store
	mu   sync.Mutex
	seen map[string]Seen
}

func newDiscovery(st *Store) *Discovery { return &Discovery{st: st, seen: map[string]Seen{}} }

type beacon struct {
	App  string `json:"app"`
	Name string `json:"name"`
	FP   string `json:"fp"`
	Port int    `json:"port"`
}

func (d *Discovery) Run() {
	go d.listen()
	for {
		d.announce()
		time.Sleep(3 * time.Second)
	}
}

func (d *Discovery) announce() {
	b, _ := json.Marshal(beacon{App: "mousevera", Name: d.st.C.Name, FP: d.st.FP, Port: linkPort})
	targets := []net.IP{net.IPv4bcast}
	if ifs, err := net.Interfaces(); err == nil { // also each network's own broadcast address
		for _, ifc := range ifs {
			if ifc.Flags&net.FlagUp == 0 || ifc.Flags&net.FlagLoopback != 0 {
				continue
			}
			addrs, _ := ifc.Addrs()
			for _, a := range addrs {
				if n, ok := a.(*net.IPNet); ok && n.IP.To4() != nil {
					ip := n.IP.To4()
					bc := make(net.IP, 4)
					for i := range ip {
						bc[i] = ip[i] | ^n.Mask[i]
					}
					targets = append(targets, bc)
				}
			}
		}
	}
	c, err := net.ListenUDP("udp4", &net.UDPAddr{})
	if err != nil {
		return
	}
	defer c.Close()
	for _, t := range targets {
		_, _ = c.WriteToUDP(b, &net.UDPAddr{IP: t, Port: discoveryPort})
	}
}

func (d *Discovery) listen() {
	for {
		c, err := net.ListenUDP("udp4", &net.UDPAddr{Port: discoveryPort})
		if err != nil {
			time.Sleep(5 * time.Second)
			continue
		}
		buf := make([]byte, 1024)
		for {
			n, from, err := c.ReadFromUDP(buf)
			if err != nil {
				break
			}
			var b beacon
			if json.Unmarshal(buf[:n], &b) != nil || b.App != "mousevera" || b.FP == d.st.FP || len(b.FP) != 64 {
				continue
			}
			d.mu.Lock()
			d.seen[b.FP] = Seen{Name: b.Name, FP: b.FP, Addr: net.JoinHostPort(from.IP.String(), strconv.Itoa(b.Port)), At: time.Now()}
			d.mu.Unlock()
		}
		c.Close()
	}
}

func (d *Discovery) AddrOf(fp string) (string, bool) {
	d.mu.Lock()
	defer d.mu.Unlock()
	s, ok := d.seen[fp]
	if !ok || time.Since(s.At) > 15*time.Second {
		return "", false
	}
	return s.Addr, true
}

func (d *Discovery) Nearby() []Seen {
	d.mu.Lock()
	defer d.mu.Unlock()
	out := []Seen{}
	for _, s := range d.seen {
		if time.Since(s.At) < 15*time.Second {
			out = append(out, s)
		}
	}
	return out
}
