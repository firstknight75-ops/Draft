"""Offline source-side signer for the Brain evidence-export/v1 contract."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key


def make_export(metadata, content, signer):
    required = {"issuer", "company", "kind", "as_of", "mapping", "valid_from", "expires_at"}
    if not isinstance(metadata, dict) or metadata.keys() != required:
        raise ValueError("invalid evidence-export metadata fields")
    if not isinstance(signer, Ed25519PrivateKey):
        raise ValueError("an Ed25519 signer is required")
    manifest = {**metadata, "contract": "brain.evidence-export/v1",
                "content_sha256": sha256(content).hexdigest()}
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                           allow_nan=False).encode("utf-8")
    return {"contract": "brain.cli/v1", "operation": "ingest_signed_csv",
            "input": {"manifest": manifest, "signature": b64encode(signer.sign(canonical)).decode("ascii"),
                      "content": content.decode("utf-8")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", required=True, type=Path)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--key", required=True, type=Path)
    args = parser.parse_args()
    info = args.key.lstat()
    if args.key.is_symlink() or not args.key.is_file() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("signing key must be an owner-only regular file")
    signer = load_pem_private_key(args.key.read_bytes(), password=None)
    print(json.dumps(make_export(json.loads(args.metadata.read_text(encoding="utf-8")),
                                 args.csv.read_bytes(), signer), ensure_ascii=False))


if __name__ == "__main__":
    main()
