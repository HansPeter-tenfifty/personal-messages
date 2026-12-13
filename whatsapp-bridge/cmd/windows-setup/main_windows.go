package main

import (
	_ "embed"
	"encoding/base64"
	"encoding/binary"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unicode/utf16"
)

//go:embed setup.ps1
var setupScript string

func main() {
	executable, err := os.Executable()
	if err != nil {
		os.Exit(1)
	}
	shell := filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	script := utf16.Encode([]rune(setupScript))
	var encoded []byte
	for _, value := range script {
		encoded = binary.LittleEndian.AppendUint16(encoded, value)
	}
	cmd := exec.Command(shell, "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand", base64.StdEncoding.EncodeToString(encoded))
	cmd.Dir = filepath.Dir(executable)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if err := cmd.Run(); err != nil {
		os.Exit(1)
	}
}
