package main

import (
	"crypto/ed25519"
	"flag"
	"log"
	"os"

	"unicare/collectors/internal/observation"
)

func keygen(args []string) {
	options := flag.NewFlagSet("keygen", flag.ExitOnError)
	key := options.String("key", "", "new private seed file")
	public := options.String("public", "", "new public key file")
	_ = options.Parse(args)
	if *key == "" || *public == "" || *key == *public {
		log.Fatal("distinct key and public paths are required")
	}
	pub, private, err := ed25519.GenerateKey(nil)
	if err == nil {
		err = observation.WriteNew(*key, private.Seed())
	}
	if err != nil {
		log.Fatal(err)
	}
	if err := observation.WriteNew(*public, pub); err != nil {
		_ = os.Remove(*key)
		log.Fatal(err)
	}
}

func main() {
	if len(os.Args) > 1 && os.Args[1] == "keygen" {
		keygen(os.Args[2:])
		return
	}
	if len(os.Args) > 1 && os.Args[1] == "scan" {
		scan(os.Args[2:])
		return
	}
	if len(os.Args) < 2 || os.Args[1] != "collect" {
		log.Fatal("usage: collector scan --config collector.conf [--dry-run] | keygen --key FILE --public FILE")
	}
	options := flag.NewFlagSet("collect", flag.ExitOnError)
	fixture := options.String("fixture", "", "local synthetic JSON fixture")
	key := options.String("key", "", "file containing the private Ed25519 seed")
	keyID := options.String("key-id", "", "registered collector key ID")
	out := options.String("out", "", "new signed snapshot file")
	_ = options.Parse(os.Args[2:])
	data, err := observation.Synthetic(*fixture, *key, *keyID, "collector")
	if err == nil {
		err = observation.WriteNew(*out, data)
	}
	if err != nil {
		log.Fatal(err)
	}
}
