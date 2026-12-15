package main

// Keys travel as Linux key numbers. Windows works in PC keyboard "scan codes" (set 1): for most
// keys the two numbers are the same (Esc=1 … F12=88); the rest carry an E0 prefix on Windows.
// Scan codes name the physical key, so each computer keeps its own keyboard layout.

var extToLinux = map[uint16]uint16{
	0x1C: 96,  // keypad Enter
	0x1D: 97,  // right Ctrl
	0x35: 98,  // keypad /
	0x37: 99,  // Print Screen
	0x38: 100, // right Alt (AltGr)
	0x47: 102, // Home
	0x48: 103, // Up
	0x49: 104, // Page Up
	0x4B: 105, // Left
	0x4D: 106, // Right
	0x4F: 107, // End
	0x50: 108, // Down
	0x51: 109, // Page Down
	0x52: 110, // Insert
	0x53: 111, // Delete
	0x20: 113, // Mute
	0x2E: 114, // Volume down
	0x30: 115, // Volume up
	0x5B: 125, // left Windows key
	0x5C: 126, // right Windows key
	0x5D: 127, // Menu key
	0x19: 163, // next track
	0x22: 164, // play/pause
	0x10: 165, // previous track
	0x24: 166, // stop
}

var linuxToExt = func() map[uint16]uint16 {
	m := map[uint16]uint16{}
	for s, l := range extToLinux {
		m[l] = s
	}
	return m
}()

const (
	keyNumLock = 69
	keyPause   = 119
)

// scanToLinux: a Windows scan code (and whether it had the E0 prefix) as a Linux key number.
func scanToLinux(scan uint16, extended bool) uint16 {
	if extended {
		if l, ok := extToLinux[scan]; ok {
			return l
		}
	}
	if scan >= 1 && scan <= 88 {
		return scan
	}
	return 0
}

// linuxToScan: a Linux key number as a Windows scan code. ok=false: no scan code for it.
func linuxToScan(code uint16) (scan uint16, extended bool, ok bool) {
	if s, found := linuxToExt[code]; found {
		return s, true, true
	}
	if code >= 1 && code <= 88 && code != 84 {
		return code, false, true
	}
	return 0, false, false
}
