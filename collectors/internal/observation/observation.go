package observation

import (
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"time"
)

const MaxEnvelope = 1_000_000

type Envelope struct {
	SchemaVersion int    `json:"schema_version"`
	KeyID         string `json:"key_id"`
	Payload       string `json:"payload_b64"`
	Signature     string `json:"signature_b64"`
}

// Synthetic reads a local fixture, stamps it, and signs the exact bytes.
func Synthetic(fixture, keyPath, keyID, mode string) ([]byte, error) {
	if keyID == "" || (mode != "agent" && mode != "collector") {
		return nil, errors.New("a key ID and supported collection mode are required")
	}
	source, err := os.ReadFile(fixture)
	if err != nil {
		return nil, err
	}
	var payload map[string]json.RawMessage
	if err := json.Unmarshal(source, &payload); err != nil || payload == nil {
		return nil, errors.New("invalid JSON fixture")
	}

	return Sign(payload, keyPath, keyID, mode)
}

// Sign stamps a payload with a new snapshot ID, mode and time, and signs the exact bytes.
func Sign(payload map[string]json.RawMessage, keyPath, keyID, mode string) ([]byte, error) {
	if keyID == "" || (mode != "agent" && mode != "collector") {
		return nil, errors.New("a key ID and supported collection mode are required")
	}
	var random [16]byte
	if _, err := rand.Read(random[:]); err != nil {
		return nil, err
	}
	random[6] = (random[6] & 0x0f) | 0x40
	random[8] = (random[8] & 0x3f) | 0x80
	id := hex.EncodeToString(random[:])
	payload["snapshot_id"], _ = json.Marshal(id[:8] + "-" + id[8:12] + "-" + id[12:16] + "-" + id[16:20] + "-" + id[20:])
	payload["mode"], _ = json.Marshal(mode)
	payload["observed_at"], _ = json.Marshal(time.Now().UTC())
	raw, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}
	seed, err := os.ReadFile(keyPath)
	if err != nil {
		return nil, err
	}
	if len(seed) != ed25519.SeedSize {
		return nil, errors.New("invalid Ed25519 seed length")
	}
	key := ed25519.NewKeyFromSeed(seed)
	encoded, err := json.Marshal(Envelope{
		SchemaVersion: 1, KeyID: keyID,
		Payload:   base64.StdEncoding.EncodeToString(raw),
		Signature: base64.StdEncoding.EncodeToString(ed25519.Sign(key, raw)),
	})
	if len(encoded) > MaxEnvelope {
		return nil, errors.New("signed snapshot exceeds envelope limit")
	}
	return encoded, err
}

// WriteNew will not replace an existing file.
func WriteNew(path string, data []byte) error {
	file, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, writeErr := file.Write(data)
	syncErr := file.Sync()
	closeErr := file.Close()
	err = errors.Join(writeErr, syncErr, closeErr)
	if err != nil {
		_ = os.Remove(path)
	}
	return err
}
