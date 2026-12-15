package main

// MouseVera: run it on both computers. It stays in the background; its settings page opens in the
// web browser (only this computer can open it).
//   mousevera              start (or, if it's already running, open the settings page)
//   mousevera --background start without opening the settings page (used at sign-in)

import (
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"time"
)

const uiPort = 24862

var version = "dev"

func main() {
	bg := flag.Bool("background", false, "start without opening the settings page")
	ver := flag.Bool("version", false, "print the version")
	ifEnabled := flag.Bool("if-enabled", false, "only start if \"Start when you sign in\" is on")
	flag.Parse()
	if *ver {
		fmt.Println("MouseVera", version)
		return
	}
	url := "http://127.0.0.1:" + strconv.Itoa(uiPort) + "/"
	ln, err := net.Listen("tcp", "127.0.0.1:"+strconv.Itoa(uiPort))
	for try := 0; err != nil && *bg && try < 40; try++ { // a copy that's handing over to this one may still be closing
		time.Sleep(200 * time.Millisecond)
		ln, err = net.Listen("tcp", "127.0.0.1:"+strconv.Itoa(uiPort))
	}
	if err != nil { // already running: just show it
		if !*bg {
			openBrowser(url)
		}
		return
	}
	dir := configDir()
	if f, err := os.OpenFile(filepath.Join(dir, "mousevera.log"), os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o600); err == nil || os.MkdirAll(dir, 0o700) == nil {
		if f == nil {
			f, _ = os.OpenFile(filepath.Join(dir, "mousevera.log"), os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o600)
		}
		if f != nil {
			log.SetOutput(f)
		}
	}
	st, err := openStore(dir)
	if err != nil {
		log.Fatal(err)
	}
	if *ifEnabled && !st.C.Autostart {
		return
	}
	if !*bg && handOff(st) { // admin mode is on: the copy with admin rights takes over
		ln.Close()
		return
	}
	log.Printf("MouseVera %s, %s, fingerprint %s", version, st.C.Name, st.FP[:16])
	plat := newPlatform()
	links := newLinks(st)
	core := &Core{st: st, links: links, plat: plat}
	links.core = core
	disc := newDiscovery(st)
	if err := links.Listen(); err != nil {
		log.Printf("can't listen: %v", err)
	}
	go disc.Run()
	go links.KeepConnected(disc)
	if err := plat.Start(core.Local); err != nil {
		log.Printf("input: %v", err)
	}
	applyAutostart(st.C.Autostart && !st.C.Admin)
	ui := &UI{st: st, links: links, disc: disc, core: core, plat: plat}
	if !*bg {
		go openBrowser(url)
	}
	log.Fatal(http.Serve(ln, ui.handler()))
}
