package main

// Settings and this computer's identity (a certificate made on first start; its fingerprint is how
// the other computer recognizes it).

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"math/big"
	"os"
	"path/filepath"
	"sync"
	"time"
)

type Peer struct {
	Name string `json:"name"`
	FP   string `json:"fp"`   // the other computer's certificate fingerprint
	Side string `json:"side"` // where it stands next to this one: left, right, top, bottom
	Addr string `json:"addr"` // last address it was reached at
}

type Config struct {
	Name      string  `json:"name"`
	Peers     []Peer  `json:"peers"`
	Speed     float64 `json:"speed"` // how fast the pointer moves on the other computer (1 = as is)
	Autostart bool    `json:"autostart"`
	Admin     bool    `json:"admin"` // Windows: run with admin rights so admin windows work too
}

type Store struct {
	mu   sync.Mutex
	dir  string
	C    Config
	Cert tls.Certificate
	FP   string
}

func configDir() string {
	if d := os.Getenv("MOUSEVERA_DIR"); d != "" {
		return d
	}
	d, err := os.UserConfigDir()
	if err != nil {
		d = "."
	}
	return filepath.Join(d, "MouseVera")
}

func openStore(dir string) (*Store, error) {
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	s := &Store{dir: dir}
	if b, err := os.ReadFile(filepath.Join(dir, "settings.json")); err == nil {
		_ = json.Unmarshal(b, &s.C)
	}
	if s.C.Name == "" {
		s.C.Name, _ = os.Hostname()
		s.C.Autostart = true
	}
	if s.C.Speed <= 0 {
		s.C.Speed = 1
	}
	cert, err := loadOrMakeCert(dir)
	if err != nil {
		return nil, err
	}
	s.Cert = cert
	s.FP = fingerprint(cert.Certificate[0])
	return s, s.Save()
}

func (s *Store) Save() error {
	b, _ := json.MarshalIndent(s.C, "", "  ")
	tmp := filepath.Join(s.dir, "settings.json.tmp")
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, filepath.Join(s.dir, "settings.json"))
}

func (s *Store) Peer(fp string) (Peer, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, p := range s.C.Peers {
		if p.FP == fp {
			return p, true
		}
	}
	return Peer{}, false
}

func (s *Store) Update(fn func(c *Config)) {
	s.mu.Lock()
	fn(&s.C)
	s.mu.Unlock()
	_ = s.Save()
}

func fingerprint(der []byte) string {
	h := sha256.Sum256(der)
	return hex.EncodeToString(h[:])
}

// The 6-digit code both screens show while pairing: the same on both only if nobody is in between.
func pairCode(a, b string) string {
	if a > b {
		a, b = b, a
	}
	h := sha256.Sum256([]byte(a + "|" + b))
	n := (uint32(h[0])<<24 | uint32(h[1])<<16 | uint32(h[2])<<8 | uint32(h[3])) % 1000000
	s := []byte("000000")
	for i := 5; i >= 0; i-- {
		s[i] = byte('0' + n%10)
		n /= 10
	}
	return string(s[:3]) + " " + string(s[3:])
}

func loadOrMakeCert(dir string) (tls.Certificate, error) {
	cp, kp := filepath.Join(dir, "identity.crt"), filepath.Join(dir, "identity.key")
	if c, err := tls.LoadX509KeyPair(cp, kp); err == nil {
		return c, nil
	}
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return tls.Certificate{}, err
	}
	serial, _ := rand.Int(rand.Reader, big.NewInt(1<<62))
	tpl := &x509.Certificate{SerialNumber: serial, Subject: pkix.Name{CommonName: "MouseVera"},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().AddDate(30, 0, 0),
		KeyUsage: x509.KeyUsageDigitalSignature, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth, x509.ExtKeyUsageClientAuth}}
	der, err := x509.CreateCertificate(rand.Reader, tpl, tpl, &key.PublicKey, key)
	if err != nil {
		return tls.Certificate{}, err
	}
	kb, _ := x509.MarshalECPrivateKey(key)
	if err := os.WriteFile(cp, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}), 0o600); err != nil {
		return tls.Certificate{}, err
	}
	if err := os.WriteFile(kp, pem.EncodeToMemory(&pem.Block{Type: "EC PRIVATE KEY", Bytes: kb}), 0o600); err != nil {
		return tls.Certificate{}, err
	}
	return tls.LoadX509KeyPair(cp, kp)
}
