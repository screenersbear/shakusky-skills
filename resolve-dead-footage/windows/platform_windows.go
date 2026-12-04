//go:build windows

package main

import (
	"os"
	"os/exec"
	"syscall"
	"unsafe"
)

const isWindows = true

var (
	kernel32         = syscall.NewLazyDLL("kernel32.dll")
	user32           = syscall.NewLazyDLL("user32.dll")
	procAllocConsole = kernel32.NewProc("AllocConsole")
	procSetTitle     = kernel32.NewProc("SetConsoleTitleW")
	procMessageBox   = user32.NewProc("MessageBoxW")
)

// The program is built as a windowed app (no console flashes up for the summary box), so the
// progress run opens its own console window. Closing that window cancels the run.
func openConsole(title string) {
	procAllocConsole.Call()
	if out, err := os.OpenFile("CONOUT$", os.O_RDWR, 0); err == nil {
		os.Stdout, os.Stderr = out, out
	}
	if t, err := syscall.UTF16PtrFromString(title); err == nil {
		procSetTitle.Call(uintptr(unsafe.Pointer(t)))
	}
}

// FFmpeg runs without a window of its own.
func hideWindow(cmd *exec.Cmd) {
	const createNoWindow = 0x08000000
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: createNoWindow}
}

func alert(title, message string) {
	const mbOK, mbIconInformation, mbSetForeground, mbTopmost = 0x0, 0x40, 0x10000, 0x40000
	t, _ := syscall.UTF16PtrFromString(title)
	m, _ := syscall.UTF16PtrFromString(message)
	procMessageBox.Call(0, uintptr(unsafe.Pointer(m)), uintptr(unsafe.Pointer(t)),
		mbOK|mbIconInformation|mbSetForeground|mbTopmost)
}

// Returns "yes", "no" or "cancel" (also when the box is closed).
func ask(title, message string, yesFirst bool) string {
	const mbYesNoCancel, mbIconQuestion, mbDefButton2, mbSetForeground, mbTopmost = 0x3, 0x20, 0x100, 0x10000, 0x40000
	const idYes, idNo = 6, 7
	t, _ := syscall.UTF16PtrFromString(title)
	m, _ := syscall.UTF16PtrFromString(message)
	flags := uintptr(mbYesNoCancel | mbIconQuestion | mbSetForeground | mbTopmost)
	if !yesFirst {
		flags |= mbDefButton2
	}
	switch r, _, _ := procMessageBox.Call(0, uintptr(unsafe.Pointer(m)), uintptr(unsafe.Pointer(t)), flags); r {
	case idYes:
		return "yes"
	case idNo:
		return "no"
	}
	return "cancel"
}
