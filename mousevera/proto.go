// MouseVera: one mouse and keyboard for two computers on the same network.
// This file: the messages the two computers send each other.
package main

import (
	"encoding/binary"
	"errors"
	"io"
	"math"
)

// Message types (one byte), each followed by a small fixed payload.
const (
	mHello   = 1  // json {name}
	mEnter   = 2  // float32 position along the edge (0..1): "you have the mouse now"
	mBack    = 3  // float32: "the mouse came back to you"
	mMove    = 4  // int16 dx, int16 dy
	mButton  = 5  // u8 button, u8 down
	mWheel   = 6  // int16 vertical, int16 horizontal (120 = one notch)
	mKey     = 7  // u16 key code (Linux evdev numbering), u8 down
	mRelease = 8  // let go of every key and button
	mPing    = 9  //
	mPong    = 10 //
	mPairReq = 11 // json {name}
	mPairOK  = 12 //
	mPairNo  = 13 //
)

// Buttons: 1 left, 2 right, 3 middle, 4 back, 5 forward.
type Event struct {
	Kind   byte // mMove, mButton, mWheel, mKey
	DX, DY int32
	Button byte
	Down   bool
	WV, WH int32
	Code   uint16
}

func writeFrame(w io.Writer, typ byte, payload []byte) error {
	b := make([]byte, 3+len(payload))
	binary.BigEndian.PutUint16(b, uint16(1+len(payload)))
	b[2] = typ
	copy(b[3:], payload)
	_, err := w.Write(b)
	return err
}

func readFrame(r io.Reader) (byte, []byte, error) {
	var h [2]byte
	if _, err := io.ReadFull(r, h[:]); err != nil {
		return 0, nil, err
	}
	n := binary.BigEndian.Uint16(h[:])
	if n == 0 || n > 4096 {
		return 0, nil, errors.New("bad frame")
	}
	b := make([]byte, n)
	if _, err := io.ReadFull(r, b); err != nil {
		return 0, nil, err
	}
	return b[0], b[1:], nil
}

func clamp16(v int32) int16 {
	if v > math.MaxInt16 {
		return math.MaxInt16
	}
	if v < math.MinInt16 {
		return math.MinInt16
	}
	return int16(v)
}

func encodeEvent(e Event) (byte, []byte) {
	switch e.Kind {
	case mMove:
		b := make([]byte, 4)
		binary.BigEndian.PutUint16(b, uint16(clamp16(e.DX)))
		binary.BigEndian.PutUint16(b[2:], uint16(clamp16(e.DY)))
		return mMove, b
	case mButton:
		return mButton, []byte{e.Button, b2u(e.Down)}
	case mWheel:
		b := make([]byte, 4)
		binary.BigEndian.PutUint16(b, uint16(clamp16(e.WV)))
		binary.BigEndian.PutUint16(b[2:], uint16(clamp16(e.WH)))
		return mWheel, b
	case mKey:
		b := make([]byte, 3)
		binary.BigEndian.PutUint16(b, e.Code)
		b[2] = b2u(e.Down)
		return mKey, b
	}
	return 0, nil
}

func decodeEvent(typ byte, p []byte) (Event, bool) {
	switch typ {
	case mMove:
		if len(p) == 4 {
			return Event{Kind: mMove, DX: int32(int16(binary.BigEndian.Uint16(p))), DY: int32(int16(binary.BigEndian.Uint16(p[2:])))}, true
		}
	case mButton:
		if len(p) == 2 && p[0] >= 1 && p[0] <= 5 {
			return Event{Kind: mButton, Button: p[0], Down: p[1] == 1}, true
		}
	case mWheel:
		if len(p) == 4 {
			return Event{Kind: mWheel, WV: int32(int16(binary.BigEndian.Uint16(p))), WH: int32(int16(binary.BigEndian.Uint16(p[2:])))}, true
		}
	case mKey:
		if len(p) == 3 {
			return Event{Kind: mKey, Code: binary.BigEndian.Uint16(p), Down: p[2] == 1}, true
		}
	}
	return Event{}, false
}

func f32(v float64) []byte {
	b := make([]byte, 4)
	binary.BigEndian.PutUint32(b, math.Float32bits(float32(v)))
	return b
}

func readF32(p []byte) float64 {
	if len(p) != 4 {
		return 0.5
	}
	v := float64(math.Float32frombits(binary.BigEndian.Uint32(p)))
	if math.IsNaN(v) || v < 0 {
		return 0
	}
	if v > 1 {
		return 1
	}
	return v
}

func b2u(b bool) byte {
	if b {
		return 1
	}
	return 0
}
