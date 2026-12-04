//go:build !windows

package main

import (
	"fmt"
	"os/exec"
)

// Builds on a Mac too, so the Windows checker can be tested against the Mac one.
const isWindows = false

func openConsole(string) {}

func hideWindow(*exec.Cmd) {}

func alert(title, message string) {
	fmt.Printf("[%s]\n%s\n", title, message)
}

// No dialog box here: it takes the answer it was told to start with.
func ask(title, message string, yesFirst bool) string {
	fmt.Printf("[%s]\n%s\n", title, message)
	if yesFirst {
		return "yes"
	}
	return "no"
}
