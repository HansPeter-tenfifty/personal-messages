package main

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
)

func mediaCacheName(chatJID, messageID, filename string) string {
	key := sha256.Sum256(fmt.Appendf(nil, "%q:%q", chatJID, messageID))
	extension := strings.ToLower(filepath.Ext(filename))
	if len(extension) > 11 || strings.ContainsFunc(strings.TrimPrefix(extension, "."), func(char rune) bool {
		return (char < 'a' || char > 'z') && (char < '0' || char > '9')
	}) {
		extension = ""
	}
	return hex.EncodeToString(key[:]) + extension
}

// cacheDownloadedMedia only publishes completed files and never uses an
// incoming filename or chat identifier as a directory or basename.
func cacheDownloadedMedia(store *os.Root, name string, fetch func() ([]byte, error)) (string, error) {
	if err := store.Mkdir("downloads", 0700); err != nil && !errors.Is(err, fs.ErrExist) {
		return "", err
	}
	downloads, err := store.OpenRoot("downloads")
	if err != nil {
		return "", err
	}
	defer downloads.Close()

	path := filepath.Join(downloads.Name(), name)
	if info, err := downloads.Lstat(name); err == nil {
		if !info.Mode().IsRegular() {
			return "", fmt.Errorf("cached attachment is not a regular file")
		}
		return filepath.Abs(path)
	} else if !errors.Is(err, fs.ErrNotExist) {
		return "", err
	}

	data, err := fetch()
	if err != nil {
		return "", err
	}
	temporary := ".download-" + rand.Text()
	file, err := downloads.OpenFile(temporary, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return "", err
	}
	defer downloads.Remove(temporary)
	_, writeErr := file.Write(data)
	closeErr := file.Close()
	if writeErr != nil {
		return "", writeErr
	}
	if closeErr != nil {
		return "", closeErr
	}

	if err := downloads.Rename(temporary, name); err != nil {
		return "", err
	}
	return filepath.Abs(path)
}
