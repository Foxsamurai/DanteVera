package main

// The settings page: pair with the other computer, say which side it's on, speed, start at sign-in.
// Only this computer can use it: it listens on 127.0.0.1 and every change needs a header that a
// web page from elsewhere can't send.

import (
	_ "embed"
	"encoding/json"
	"net"
	"net/http"
	"strconv"
	"strings"
	"time"
)

//go:embed ui.html
var uiHTML []byte

type UI struct {
	st    *Store
	links *Links
	disc  *Discovery
	core  *Core
	plat  Platform
}

func (u *UI) handler() http.Handler {
	m := http.NewServeMux()
	m.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if !local(r) {
			http.Error(w, "no", 403)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
		_, _ = w.Write(uiHTML)
	})
	m.HandleFunc("/api/", func(w http.ResponseWriter, r *http.Request) {
		if !local(r) || r.Header.Get("X-MouseVera") != "1" {
			http.Error(w, "no", 403)
			return
		}
		var in map[string]any
		if r.Method == http.MethodPost {
			_ = json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<16)).Decode(&in)
		}
		out, err := u.api(strings.TrimPrefix(r.URL.Path, "/api/"), in)
		w.Header().Set("Content-Type", "application/json")
		if err != nil {
			w.WriteHeader(400)
			_ = json.NewEncoder(w).Encode(map[string]string{"error": err.Error()})
			return
		}
		_ = json.NewEncoder(w).Encode(out)
	})
	return m
}

func local(r *http.Request) bool {
	host, _, _ := net.SplitHostPort(r.Host)
	return host == "127.0.0.1" || host == "localhost"
}

type errStr string

func (e errStr) Error() string { return string(e) }

func str(in map[string]any, k string) string { s, _ := in[k].(string); return s }

func (u *UI) api(path string, in map[string]any) (any, error) {
	switch path {
	case "state":
		mode, cur := u.core.State()
		peers := []map[string]any{}
		u.st.mu.Lock()
		for _, p := range u.st.C.Peers {
			u.links.mu.Lock()
			e := u.links.lastErr[p.FP]
			u.links.mu.Unlock()
			peers = append(peers, map[string]any{"name": p.Name, "fp": p.FP, "side": p.Side, "addr": p.Addr,
				"connected": u.links.Connected(p.FP), "error": e, "active": cur == p.FP && mode != idle})
		}
		cfg := u.st.C
		u.st.mu.Unlock()
		paired := map[string]bool{}
		for _, p := range peers {
			paired[p["fp"].(string)] = true
		}
		nearby := []map[string]string{}
		for _, s := range u.disc.Nearby() {
			if !paired[s.FP] {
				nearby = append(nearby, map[string]string{"name": s.Name, "fp": s.FP, "addr": s.Addr, "code": pairCode(u.st.FP, s.FP)})
			}
		}
		pend := []map[string]string{}
		for _, p := range u.links.Pendings() {
			pend = append(pend, map[string]string{"name": p.Name, "fp": p.FP, "code": p.Code})
		}
		return map[string]any{"name": cfg.Name, "version": version, "speed": cfg.Speed, "autostart": cfg.Autostart || cfg.Admin,
			"can_admin": adminSupported(), "admin": cfg.Admin, "elevated": isElevated(),
			"peers": peers, "nearby": nearby, "pending": pend, "mode": mode, "problem": u.plat.Problem(),
			"addresses": myAddresses(), "fp": u.st.FP[:12]}, nil
	case "pair":
		addr := strings.TrimSpace(str(in, "addr"))
		if addr == "" {
			return nil, errStr("No address")
		}
		if !strings.Contains(addr, ":") || strings.Count(addr, ":") > 1 && !strings.HasPrefix(addr, "[") {
			addr = net.JoinHostPort(addr, strconv.Itoa(linkPort))
		}
		name, err := u.links.Pair(addr)
		if err != nil {
			return nil, err
		}
		return map[string]string{"name": name}, nil
	case "answer":
		if !u.links.Answer(str(in, "fp"), in["yes"] == true) {
			return nil, errStr("That request is gone; ask again from the other computer")
		}
		return map[string]bool{"ok": true}, nil
	case "side":
		side, fp := str(in, "side"), str(in, "fp")
		if opposite(side) == "" {
			return nil, errStr("Pick left, right, top or bottom")
		}
		u.st.Update(func(c *Config) {
			for i := range c.Peers {
				if c.Peers[i].FP == fp {
					c.Peers[i].Side = side
				}
			}
		})
		return map[string]bool{"ok": true}, nil
	case "forget":
		fp := str(in, "fp")
		u.st.Update(func(c *Config) {
			out := c.Peers[:0]
			for _, p := range c.Peers {
				if p.FP != fp {
					out = append(out, p)
				}
			}
			c.Peers = out
		})
		if s := u.links.Get(fp); s != nil {
			s.Close()
		}
		return map[string]bool{"ok": true}, nil
	case "settings":
		u.st.Update(func(c *Config) {
			if v, ok := in["speed"].(float64); ok && v >= 0.2 && v <= 4 {
				c.Speed = v
			}
			if v, ok := in["autostart"].(bool); ok {
				c.Autostart = v
			}
			if v := strings.TrimSpace(str(in, "name")); v != "" && len(v) <= 40 {
				c.Name = v
			}
		})
		if v, ok := in["admin"].(bool); ok && adminSupported() {
			restart, err := setAdmin(v)
			if err != nil {
				return nil, err
			}
			u.st.Update(func(c *Config) {
				c.Admin = v
				if !v {
					c.Autostart = true
				}
			})
			if restart {
				go func() {
					time.Sleep(400 * time.Millisecond)
					u.plat.Grab(false)
					if restartAsAdmin() == nil {
						exitProgram()
					}
				}()
			}
		}
		applyAutostart(u.st.C.Autostart && !u.st.C.Admin)
		return map[string]bool{"ok": true}, nil
	case "stop":
		go func() { time.Sleep(300 * time.Millisecond); u.plat.Grab(false); exitProgram() }()
		return map[string]bool{"ok": true}, nil
	}
	return nil, errStr("unknown")
}

func myAddresses() []string {
	out := []string{}
	ifs, _ := net.Interfaces()
	for _, ifc := range ifs {
		if ifc.Flags&net.FlagUp == 0 || ifc.Flags&net.FlagLoopback != 0 {
			continue
		}
		addrs, _ := ifc.Addrs()
		for _, a := range addrs {
			if n, ok := a.(*net.IPNet); ok && n.IP.To4() != nil && !n.IP.IsLinkLocalUnicast() {
				out = append(out, n.IP.String())
			}
		}
	}
	return out
}
