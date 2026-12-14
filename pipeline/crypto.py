"""Encryption shared by the cloud job and the local setup scripts.

One master key (32 random bytes, base64url) lives in the GitHub secret
CIRQA_KEY and in ~/.cirqa-key on the Mac. Two keys are derived from it:
  - the state key encrypts the Garmin tokens and the day history in the repo;
  - the data key encrypts site/data.enc and is the key the iPhone app holds.
The repo is public, so nothing leaves this module unencrypted.

Blob format (base64url text): 12-byte nonce || AES-256-GCM ciphertext+tag.
The browser opens it with WebCrypto using the same layout.
"""
import base64
import hashlib
import hmac
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_FILE = Path("~/.cirqa-key").expanduser()


def b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def b64d(s: str) -> bytes:
    s = s.strip()
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def master_key() -> bytes:
    raw = os.environ.get("CIRQA_KEY") or (KEY_FILE.read_text() if KEY_FILE.exists() else "")
    if not raw.strip():
        raise SystemExit("CIRQA_KEY is not set (GitHub secret) and ~/.cirqa-key is missing.")
    key = b64d(raw)
    if len(key) != 32:
        raise SystemExit("CIRQA_KEY must be 32 bytes, base64url.")
    return key


def derive(label: str) -> bytes:
    return hmac.new(master_key(), label.encode(), hashlib.sha256).digest()


def state_key() -> bytes:
    return derive("cirqa-state-v1")


def data_key() -> bytes:
    return derive("cirqa-data-v1")


def seal(key: bytes, plaintext: bytes) -> str:
    nonce = os.urandom(12)
    return b64e(nonce + AESGCM(key).encrypt(nonce, plaintext, None))


def open_(key: bytes, blob: str) -> bytes:
    raw = b64d(blob)
    return AESGCM(key).decrypt(raw[:12], raw[12:], None)
