package main

import (
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
)

func publishBridgeToken(authDir string) (string, func(), error) {
	if err := prepareBridgeAuthDir(authDir); err != nil {
		return "", nil, fmt.Errorf("secure bridge auth directory: %w", err)
	}

	var secret [32]byte
	if _, err := rand.Read(secret[:]); err != nil {
		return "", nil, err
	}
	token := hex.EncodeToString(secret[:])

	file, err := os.CreateTemp(authDir, "token-*")
	if err != nil {
		return "", nil, err
	}
	defer os.Remove(file.Name())
	_, writeErr := file.WriteString(token)
	closeErr := file.Close()
	if writeErr != nil {
		return "", nil, writeErr
	}
	if closeErr != nil {
		return "", nil, closeErr
	}

	path := filepath.Join(authDir, "token")
	if err := os.Rename(file.Name(), path); err != nil {
		return "", nil, err
	}
	return token, func() { _ = os.Remove(path) }, nil
}

func requireBridgeToken(host, token string, handler http.HandlerFunc) http.HandlerFunc {
	expected := []byte("Bearer " + token)
	return func(w http.ResponseWriter, r *http.Request) {
		if r.Host != host {
			http.Error(w, "Unexpected bridge host", http.StatusBadRequest)
			return
		}
		if subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), expected) != 1 {
			w.Header().Set("WWW-Authenticate", "Bearer")
			http.Error(w, "Bridge authentication required", http.StatusUnauthorized)
			return
		}
		handler(w, r)
	}
}
