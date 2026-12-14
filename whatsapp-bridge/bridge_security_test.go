package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"mime/multipart"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow"
)

func TestLocalBridgeAuthentication(t *testing.T) {
	t.Chdir(t.TempDir())
	messages, err := NewMessageStore()
	if err != nil {
		t.Fatal(err)
	}
	defer messages.Close()
	store, err := os.OpenRoot("store")
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()

	// Exercise the real listener and SQLite lookup without linking a phone.
	host, stop, err := startRESTServer(store, &whatsmeow.Client{}, messages, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer stop()
	tokenPath := filepath.Join("store", "bridge-auth", "token")
	token, err := os.ReadFile(tokenPath)
	if err != nil || len(token) != 64 {
		t.Fatalf("bridge did not publish a 256-bit token: %v", err)
	}
	if runtime.GOOS != "windows" {
		info, err := os.Stat(tokenPath)
		if err != nil {
			t.Fatal(err)
		}
		if info.Mode().Perm() != 0600 {
			t.Fatalf("token permissions = %o, want 0600", info.Mode().Perm())
		}
	}

	client := &http.Client{Timeout: 5 * time.Second}
	post := func(route, contentType, authorization, body string, status int) []byte {
		t.Helper()
		req, err := http.NewRequest(http.MethodPost, "http://"+host+"/api/"+route, strings.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("Content-Type", contentType)
		if authorization != "" {
			req.Header.Set("Authorization", "Bearer "+authorization)
		}
		response, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		data, err := io.ReadAll(response.Body)
		if err != nil {
			t.Fatal(err)
		}
		if response.StatusCode != status {
			t.Fatalf("%s returned HTTP %d, want %d", route, response.StatusCode, status)
		}
		return data
	}

	for _, route := range []string{"send", "download"} {
		post(route, "application/json", "", "{}", http.StatusUnauthorized)
		post(route, "application/json", "invalid", "{}", http.StatusUnauthorized)
	}

	post("send", "application/json", string(token), `{"recipient":"test","media_path":"local.txt"}`, http.StatusBadRequest)
	body := post("send", "application/json", string(token), `{"recipient":"test","message":"hello"}`, http.StatusInternalServerError)
	if !bytes.Contains(body, []byte("Not connected to WhatsApp")) {
		t.Fatal("an authenticated text send did not reach the WhatsApp handler")
	}

	var attachmentBody bytes.Buffer
	upload := multipart.NewWriter(&attachmentBody)
	if err := upload.WriteField("recipient", "test"); err != nil {
		t.Fatal(err)
	}
	part, err := upload.CreateFormFile("attachment", "sample.txt")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.WriteString(part, "sample"); err != nil {
		t.Fatal(err)
	}
	if err := upload.Close(); err != nil {
		t.Fatal(err)
	}
	body = post("send", upload.FormDataContentType(), string(token), attachmentBody.String(), http.StatusInternalServerError)
	if !bytes.Contains(body, []byte("Not connected to WhatsApp")) {
		t.Fatal("an authenticated attachment did not reach the WhatsApp handler")
	}

	const chatJID, messageID, senderFilename = "chat", "sample", "../document.pdf"
	now := time.Now()
	if err := messages.StoreChat(chatJID, "Test chat", now); err != nil {
		t.Fatal(err)
	}
	if err := messages.StoreMessage(messageID, chatJID, "sender", "", now, false, "document", senderFilename, "", nil, nil, nil, 0); err != nil {
		t.Fatal(err)
	}
	cachedPath, err := cacheDownloadedMedia(store, mediaCacheName(chatJID, messageID, senderFilename), func() ([]byte, error) {
		return []byte("sample attachment"), nil
	})
	if err != nil {
		t.Fatal(err)
	}
	body = post("download", "application/json", string(token), `{"chat_jid":"chat","message_id":"sample"}`, http.StatusOK)
	var result DownloadMediaResponse
	if err := json.Unmarshal(body, &result); err != nil {
		t.Fatal(err)
	}
	if !result.Success || result.Path != cachedPath || result.Filename != senderFilename {
		t.Fatalf("download did not return the cached file and original display name: %+v", result)
	}
	if filepath.Base(result.Path) == "document.pdf" || filepath.Ext(result.Path) != ".pdf" {
		t.Fatalf("attachment path did not use a generated name and safe extension: %s", result.Path)
	}
}

func TestDownloadCacheRejectsLinksAndRetriesFailedDownloads(t *testing.T) {
	store, err := os.OpenRoot(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	name := mediaCacheName("chat", "message", "example.pdf")
	fetchError := errors.New("attachment unavailable")
	_, err = cacheDownloadedMedia(store, name, func() ([]byte, error) {
		return []byte("incomplete"), fetchError
	})
	if !errors.Is(err, fetchError) {
		t.Fatalf("expected download to fail: %v", err)
	}
	path, err := cacheDownloadedMedia(store, name, func() ([]byte, error) {
		return []byte("complete"), nil
	})
	if err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(path)
	if err != nil || string(data) != "complete" {
		t.Fatalf("cache did not contain the completed retry: %v", err)
	}

	if runtime.GOOS == "windows" {
		return
	}
	outside := filepath.Join(t.TempDir(), "outside.pdf")
	if err := os.WriteFile(outside, []byte("outside"), 0600); err != nil {
		t.Fatal(err)
	}
	link := mediaCacheName("chat", "link", "example.pdf")
	if err := os.Symlink(outside, filepath.Join(store.Name(), "downloads", link)); err != nil {
		t.Fatal(err)
	}
	if path, err := cacheDownloadedMedia(store, link, func() ([]byte, error) {
		t.Error("attempted to fetch a cached media path pointing outside")
		return nil, nil
	}); err == nil || path != "" {
		t.Fatal("download cache accepted an external symlink")
	}
}
