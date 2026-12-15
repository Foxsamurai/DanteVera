package main

// Screen-edge math shared by every platform: screens are rectangles in one desktop coordinate space.

import "math"

type rect struct{ X, Y, W, H float64 }

func (r rect) has(x, y float64) bool { return x >= r.X && x < r.X+r.W && y >= r.Y && y < r.Y+r.H }

func toward(side string, dx, dy int32) bool {
	switch side {
	case "right":
		return dx > 0
	case "left":
		return dx < 0
	case "top":
		return dy < 0
	case "bottom":
		return dy > 0
	}
	return false
}

// edgeOf: is (x,y) on the outer edge of the screens on that side (not an edge between two screens)?
// Also how far along that edge (0..1). A point past the edge (some systems report the pointer
// position before it's held inside the screen) counts as on it.
func edgeOf(rs []rect, side string, x, y float64) (bool, float64) {
	for _, m := range rs {
		if x < m.X-64 || x > m.X+m.W+64 || y < m.Y-64 || y > m.Y+m.H+64 {
			continue
		}
		var at bool
		var frac float64
		switch side {
		case "right":
			at, frac = x >= m.X+m.W-2 && y >= m.Y && y < m.Y+m.H, (y-m.Y)/m.H
		case "left":
			at, frac = x <= m.X+1 && y >= m.Y && y < m.Y+m.H, (y-m.Y)/m.H
		case "top":
			at, frac = y <= m.Y+1 && x >= m.X && x < m.X+m.W, (x-m.X)/m.W
		case "bottom":
			at, frac = y >= m.Y+m.H-2 && x >= m.X && x < m.X+m.W, (x-m.X)/m.W
		}
		if !at {
			continue
		}
		// Another screen continuing past this edge at this point? Then it's not the outer edge.
		px, py := x, y
		switch side {
		case "right":
			px = m.X + m.W + 1
		case "left":
			px = m.X - 2
		case "top":
			py = m.Y - 2
		case "bottom":
			py = m.Y + m.H + 1
		}
		for _, o := range rs {
			if o != m && o.has(px, py) {
				return false, 0
			}
		}
		return true, math.Max(0, math.Min(1, frac))
	}
	return false, 0
}

// placeOn: the point just inside the outer edge on that side, at that point along it.
func placeOn(rs []rect, side string, at float64) (float64, float64, bool) {
	if len(rs) == 0 {
		return 0, 0, false
	}
	best := rs[0]
	for _, m := range rs[1:] {
		switch side {
		case "right":
			if m.X+m.W > best.X+best.W {
				best = m
			}
		case "left":
			if m.X < best.X {
				best = m
			}
		case "top":
			if m.Y < best.Y {
				best = m
			}
		case "bottom":
			if m.Y+m.H > best.Y+best.H {
				best = m
			}
		}
	}
	at = math.Max(0, math.Min(1, at))
	switch side {
	case "right":
		return best.X + best.W - 4, best.Y + at*(best.H-1), true
	case "left":
		return best.X + 3, best.Y + at*(best.H-1), true
	case "top":
		return best.X + at*(best.W-1), best.Y + 3, true
	case "bottom":
		return best.X + at*(best.W-1), best.Y + best.H - 4, true
	}
	return best.X + best.W/2, best.Y + best.H/2, true
}
