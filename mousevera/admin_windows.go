//go:build windows

package main

// "Work in admin windows too": Windows doesn't let a normal program move the mouse or type into a
// program running as administrator (Task Manager, installers, settings that show a shield). Like
// Mouse without Borders, MouseVera can run with admin rights instead: Windows asks once, then a
// scheduled task starts it with those rights at every sign-in, without asking again.

import (
	"encoding/xml"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"unicode/utf16"
	"unsafe"
)

const taskName = "MouseVera"

var (
	pIsUserAnAdmin    = shell32.NewProc("IsUserAnAdmin")
	pShellExecuteEx   = shell32.NewProc("ShellExecuteExW")
	pWaitForSingleObj = kernel32.NewProc("WaitForSingleObject")
	pGetExitCodeProc  = kernel32.NewProc("GetExitCodeProcess")
	pCloseHandle      = kernel32.NewProc("CloseHandle")
)

func adminSupported() bool { return true }

func isElevated() bool {
	r, _, _ := pIsUserAnAdmin.Call()
	return r != 0
}

func hidden(name string, args ...string) *exec.Cmd {
	c := exec.Command(name, args...)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // no console window
	return c
}

func taskExists() bool { return hidden("schtasks.exe", "/Query", "/TN", taskName).Run() == nil }

// runElevated runs a program with admin rights (Windows shows its "allow changes?" box) and waits.
func runElevated(file, params string) error {
	if isElevated() {
		return hidden(file, strings.Fields(params)...).Run()
	}
	var info [112]byte // SHELLEXECUTEINFOW on 64-bit Windows
	*(*uint32)(unsafe.Pointer(&info[0])) = 112
	*(*uint32)(unsafe.Pointer(&info[4])) = 0x40 // SEE_MASK_NOCLOSEPROCESS
	*(*uintptr)(unsafe.Pointer(&info[16])) = uintptr(unsafe.Pointer(utf16p("runas")))
	*(*uintptr)(unsafe.Pointer(&info[24])) = uintptr(unsafe.Pointer(utf16p(file)))
	*(*uintptr)(unsafe.Pointer(&info[32])) = uintptr(unsafe.Pointer(utf16p(params)))
	*(*int32)(unsafe.Pointer(&info[48])) = 0 // SW_HIDE
	if r, _, err := pShellExecuteEx.Call(uintptr(unsafe.Pointer(&info[0]))); r == 0 {
		if errno, ok := err.(syscall.Errno); ok && errno == 1223 {
			return errors.New("Windows didn't get permission (the box was closed or No was clicked)")
		}
		return fmt.Errorf("couldn't ask Windows for permission: %v", err)
	}
	h := *(*uintptr)(unsafe.Pointer(&info[104]))
	if h == 0 {
		return nil
	}
	defer pCloseHandle.Call(h)
	pWaitForSingleObj.Call(h, 0xFFFFFFFF)
	var code uint32
	pGetExitCodeProc.Call(h, uintptr(unsafe.Pointer(&code)))
	if code != 0 {
		return fmt.Errorf("Windows couldn't set it up (error %d)", code)
	}
	return nil
}

func x(s string) string {
	var b strings.Builder
	_ = xml.EscapeText(&b, []byte(s))
	return b.String()
}

func taskXML(exe string) []byte {
	user := os.Getenv("USERNAME")
	if d := os.Getenv("USERDOMAIN"); d != "" {
		user = d + `\` + user
	}
	s := `<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>MouseVera: one mouse and keyboard for two computers (with admin rights, so it also works in admin windows)</Description></RegistrationInfo>
  <Triggers><LogonTrigger><Enabled>true</Enabled><UserId>` + x(user) + `</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>` + x(user) + `</UserId><LogonType>InteractiveToken</LogonType><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <Priority>4</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>` + x(exe) + `</Command><Arguments>--background</Arguments></Exec></Actions>
</Task>
`
	u := utf16.Encode([]rune(s))
	out := []byte{0xFF, 0xFE}
	for _, c := range u {
		out = append(out, byte(c), byte(c>>8))
	}
	return out
}

// setAdmin turns admin mode on or off. On: MouseVera restarts itself with admin rights right away.
func setAdmin(on bool) (restarting bool, err error) {
	if !on {
		if taskExists() {
			if err := runElevated("schtasks.exe", "/Delete /F /TN "+taskName); err != nil {
				return false, err
			}
		}
		return false, nil
	}
	exe, err := os.Executable()
	if err != nil {
		return false, err
	}
	f := filepath.Join(os.TempDir(), "mousevera-task.xml")
	if err := os.WriteFile(f, taskXML(exe), 0o600); err != nil {
		return false, err
	}
	defer os.Remove(f)
	if err := runElevated("schtasks.exe", `/Create /F /TN `+taskName+` /XML "`+f+`"`); err != nil {
		return false, err
	}
	return !isElevated(), nil
}

// restartAsAdmin: start the admin copy (it waits for this one to let go of the settings page).
func restartAsAdmin() error { return hidden("schtasks.exe", "/Run", "/TN", taskName).Run() }

// handOff: started without admin rights while admin mode is on (e.g. from the Start menu)?
// Then start the admin copy instead.
func handOff(st *Store) bool {
	return st.C.Admin && !isElevated() && taskExists() && restartAsAdmin() == nil
}
