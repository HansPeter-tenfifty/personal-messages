//go:build !windows

package main

import (
	"fmt"
	"os"
)

func prepareBridgeAuthDir(path string) error {
	if err := os.Mkdir(path, 0700); err != nil && !os.IsExist(err) {
		return err
	}
	info, err := os.Lstat(path)
	if err != nil {
		return err
	}
	if !info.IsDir() || info.Mode().Perm() != 0700 {
		return fmt.Errorf("%s must be a private directory with mode 0700", path)
	}
	return nil
}
