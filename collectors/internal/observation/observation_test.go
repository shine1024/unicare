package observation

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestSyntheticSignsExactPayload(t *testing.T) {
	dir := t.TempDir()
	keyFile, fixture := filepath.Join(dir, "key"), filepath.Join(dir, "fixture.json")
	public, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	if err := WriteNew(keyFile, private.Seed()); err != nil {
		t.Fatal(err)
	}
	if err := WriteNew(keyFile, private.Seed()); !os.IsExist(err) {
		t.Fatalf("expected existing key to be preserved: %v", err)
	}
	if err := WriteNew(fixture, []byte(`{"mode":"agent","observations":[]}`)); err != nil {
		t.Fatal(err)
	}
	signed, err := Synthetic(fixture, keyFile, "fixture", "collector")
	if err != nil {
		t.Fatal(err)
	}
	var envelope Envelope
	if err := json.Unmarshal(signed, &envelope); err != nil {
		t.Fatal(err)
	}
	payload, err := base64.StdEncoding.DecodeString(envelope.Payload)
	if err != nil {
		t.Fatal(err)
	}
	signature, err := base64.StdEncoding.DecodeString(envelope.Signature)
	if err != nil || !ed25519.Verify(public, payload, signature) {
		t.Fatal("signature verification failed")
	}
	var observed map[string]any
	if err := json.Unmarshal(payload, &observed); err != nil {
		t.Fatal(err)
	}
	if observed["mode"] != "collector" || observed["snapshot_id"] == nil || observed["observed_at"] == nil {
		t.Fatal("synthetic collection metadata missing")
	}
}
