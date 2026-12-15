//go:build !windows

package main

// On DanteVera the virtual mouse and keyboard work in every window already (they come from the
// kernel, like a real mouse), so there's no admin mode.

func adminSupported() bool        { return false }
func isElevated() bool            { return false }
func setAdmin(bool) (bool, error) { return false, nil }
func restartAsAdmin() error       { return nil }
func handOff(*Store) bool         { return false }
