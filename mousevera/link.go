package main

// The connection between the two computers: TLS, and only with a computer you paired (its
// certificate fingerprint was saved after both screens showed the same 6-digit code).

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"log"
	"net"
	"strconv"
	"sync"
	"time"
)

const linkPort = 24860

type Session struct {
	fp, name string
	conn     *tls.Conn
	wmu      sync.Mutex
	closed   chan struct{}
	once     sync.Once
}

func (s *Session) Send(typ byte, p []byte) error {
	s.wmu.Lock()
	defer s.wmu.Unlock()
	_ = s.conn.SetWriteDeadline(time.Now().Add(3 * time.Second))
	return writeFrame(s.conn, typ, p)
}

func (s *Session) Close() {
	s.once.Do(func() { close(s.closed); _ = s.conn.Close() })
}

type Pending struct { // someone asked to pair with this computer
	FP, Name, Code, Addr string
	answer               chan bool
}

type Links struct {
	st       *Store
	core     *Core
	mu       sync.Mutex
	sessions map[string]*Session
	pending  map[string]*Pending
	lastErr  map[string]string
	port     int
}

func newLinks(st *Store) *Links {
	return &Links{st: st, sessions: map[string]*Session{}, pending: map[string]*Pending{}, lastErr: map[string]string{}, port: linkPort}
}

func (l *Links) tlsConfig() *tls.Config {
	return &tls.Config{
		Certificates:       []tls.Certificate{l.st.Cert},
		ClientAuth:         tls.RequireAnyClientCert,
		InsecureSkipVerify: true, // no certificate authority: we check the fingerprint ourselves
		MinVersion:         tls.VersionTLS13,
		VerifyPeerCertificate: func(raw [][]byte, _ [][]*x509.Certificate) error {
			if len(raw) == 0 {
				return errors.New("no certificate")
			}
			return nil
		},
	}
}

func peerFP(c *tls.Conn) string {
	cs := c.ConnectionState()
	if len(cs.PeerCertificates) == 0 {
		return ""
	}
	return fingerprint(cs.PeerCertificates[0].Raw)
}

func (l *Links) Listen() error {
	ln, err := tls.Listen("tcp", ":"+strconv.Itoa(l.port), l.tlsConfig())
	if err != nil {
		return err
	}
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				time.Sleep(time.Second)
				continue
			}
			go l.handle(c.(*tls.Conn), false, "")
		}
	}()
	return nil
}

// Dial a paired computer (or, with pairFP set, ask an unpaired one to pair).
func (l *Links) Dial(addr string, pairing bool) (*tls.Conn, error) {
	d := &net.Dialer{Timeout: 4 * time.Second}
	c, err := tls.DialWithDialer(d, "tcp", addr, l.tlsConfig())
	if err != nil {
		return nil, err
	}
	if err := c.Handshake(); err != nil {
		c.Close()
		return nil, err
	}
	return c, nil
}

// Keep trying to reach every paired computer that isn't connected.
func (l *Links) KeepConnected(disc *Discovery) {
	backoff := map[string]time.Time{}
	for {
		time.Sleep(time.Second)
		l.st.mu.Lock()
		peers := append([]Peer(nil), l.st.C.Peers...)
		l.st.mu.Unlock()
		for _, p := range peers {
			if l.Connected(p.FP) || time.Now().Before(backoff[p.FP]) {
				continue
			}
			addr := p.Addr
			if a, ok := disc.AddrOf(p.FP); ok {
				addr = a
			}
			if addr == "" {
				continue
			}
			backoff[p.FP] = time.Now().Add(3 * time.Second)
			go func(p Peer, addr string) {
				c, err := l.Dial(addr, false)
				if err != nil {
					l.setErr(p.FP, "Can't reach it: "+err.Error())
					return
				}
				if peerFP(c) != p.FP {
					c.Close()
					l.setErr(p.FP, "A different computer answered at "+addr)
					return
				}
				l.handle(c, true, "")
			}(p, addr)
		}
	}
}

func (l *Links) setErr(fp, e string) { l.mu.Lock(); l.lastErr[fp] = e; l.mu.Unlock() }

func (l *Links) Connected(fp string) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	_, ok := l.sessions[fp]
	return ok
}

func (l *Links) Get(fp string) *Session {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.sessions[fp]
}

// Ask an unpaired computer to pair. Both screens show the code; the other one must accept.
func (l *Links) Pair(addr string) (string, error) {
	c, err := l.Dial(addr, true)
	if err != nil {
		return "", err
	}
	defer c.Close()
	fp := peerFP(c)
	name, _ := json.Marshal(map[string]string{"name": l.st.C.Name})
	if err := writeFrame(c, mPairReq, name); err != nil {
		return "", err
	}
	_ = c.SetReadDeadline(time.Now().Add(2 * time.Minute))
	typ, p, err := readFrame(c)
	if err != nil {
		return "", errors.New("no answer from the other computer")
	}
	if typ != mPairOK {
		return "", errors.New("the other computer said no")
	}
	var info struct{ Name string }
	_ = json.Unmarshal(p, &info)
	l.addPeer(Peer{Name: info.Name, FP: fp, Side: "right", Addr: addr})
	return info.Name, nil
}

func (l *Links) addPeer(p Peer) {
	l.st.Update(func(c *Config) {
		for i := range c.Peers {
			if c.Peers[i].FP == p.FP {
				c.Peers[i].Name, c.Peers[i].Addr = p.Name, p.Addr
				return
			}
		}
		c.Peers = append(c.Peers, p)
	})
}

func (l *Links) Answer(fp string, yes bool) bool {
	l.mu.Lock()
	p := l.pending[fp]
	l.mu.Unlock()
	if p == nil {
		return false
	}
	select {
	case p.answer <- yes:
	default:
	}
	return true
}

func (l *Links) Pendings() []*Pending {
	l.mu.Lock()
	defer l.mu.Unlock()
	out := []*Pending{}
	for _, p := range l.pending {
		out = append(out, p)
	}
	return out
}

func (l *Links) handle(c *tls.Conn, dialed bool, _ string) {
	if err := c.Handshake(); err != nil {
		c.Close()
		return
	}
	fp := peerFP(c)
	if fp == "" || fp == l.st.FP {
		c.Close()
		return
	}
	if !dialed {
		_ = c.SetReadDeadline(time.Now().Add(10 * time.Second))
		typ, p, err := readFrame(c)
		if err != nil {
			c.Close()
			return
		}
		if typ == mPairReq {
			l.askToPair(c, fp, p)
			return
		}
		if typ != mHello {
			c.Close()
			return
		}
	}
	peer, ok := l.st.Peer(fp)
	if !ok {
		c.Close()
		return
	}
	s := &Session{fp: fp, name: peer.Name, conn: c, closed: make(chan struct{})}
	l.mu.Lock()
	if _, dup := l.sessions[fp]; dup { // both dialed at once: keep the first
		l.mu.Unlock()
		c.Close()
		return
	}
	l.sessions[fp] = s
	delete(l.lastErr, fp)
	l.mu.Unlock()
	addr := c.RemoteAddr().(*net.TCPAddr)
	if dialed {
		l.addPeer(Peer{Name: peer.Name, FP: fp, Addr: c.RemoteAddr().String()})
		hello, _ := json.Marshal(map[string]string{"name": l.st.C.Name})
		_ = s.Send(mHello, hello)
	} else {
		l.addPeer(Peer{Name: peer.Name, FP: fp, Addr: net.JoinHostPort(addr.IP.String(), strconv.Itoa(linkPort))})
	}
	log.Printf("connected to %s", peer.Name)
	go func() { // keep-alive
		t := time.NewTicker(2 * time.Second)
		defer t.Stop()
		for {
			select {
			case <-s.closed:
				return
			case <-t.C:
				if s.Send(mPing, nil) != nil {
					s.Close()
					return
				}
			}
		}
	}()
	for {
		_ = c.SetReadDeadline(time.Now().Add(7 * time.Second))
		typ, p, err := readFrame(c)
		if err != nil {
			break
		}
		switch typ {
		case mPing:
			_ = s.Send(mPong, nil)
		case mPong, mHello:
		default:
			l.core.FromPeer(s, typ, p)
		}
	}
	s.Close()
	l.mu.Lock()
	if l.sessions[fp] == s {
		delete(l.sessions, fp)
	}
	l.mu.Unlock()
	l.core.Disconnected(fp)
	log.Printf("disconnected from %s", peer.Name)
}

func (l *Links) askToPair(c *tls.Conn, fp string, p []byte) {
	defer c.Close()
	var info struct{ Name string }
	_ = json.Unmarshal(p, &info)
	pd := &Pending{FP: fp, Name: info.Name, Code: pairCode(l.st.FP, fp), Addr: c.RemoteAddr().String(), answer: make(chan bool, 1)}
	l.mu.Lock()
	l.pending[fp] = pd
	l.mu.Unlock()
	defer func() { l.mu.Lock(); delete(l.pending, fp); l.mu.Unlock() }()
	notify("MouseVera: " + info.Name + " wants to pair. Open MouseVera and check the code: " + pd.Code)
	select {
	case yes := <-pd.answer:
		if !yes {
			_ = writeFrame(c, mPairNo, nil)
			return
		}
		host, _, _ := net.SplitHostPort(pd.Addr)
		l.addPeer(Peer{Name: info.Name, FP: fp, Side: "left", Addr: net.JoinHostPort(host, strconv.Itoa(linkPort))})
		name, _ := json.Marshal(map[string]string{"name": l.st.C.Name})
		_ = writeFrame(c, mPairOK, name)
	case <-time.After(2 * time.Minute):
		_ = writeFrame(c, mPairNo, nil)
	}
}
