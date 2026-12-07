"""Signing a record, and checking one.

Ed25519. The record is turned into one canonical byte string (keys sorted,
no spaces, UTF-8) with its signature block left out, and that string is
signed. The public key travels in the record, so anyone can check that
the record is unchanged since it was signed and which key signed it.

What a valid signature does **not** show is whose key that is. That is
established outside the record: the key's fingerprint is printed on every
report, and the examiner publishes it (in the lab's SOP, a CV, or on a
web page) so that a reader can match the two.

The private key is kept in this machine's data folder, encrypted with a
passphrase when one is given. It is never written anywhere else, and a
record never contains it.
"""

from __future__ import annotations

import base64
import copy
import datetime as _dt
import hashlib
import json
import os

from ftv import paths

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey, Ed25519PublicKey)
    AVAILABLE = True
except ImportError:  # pragma: no cover - reported by `ftv doctor`
    AVAILABLE = False


class SigningError(Exception):
    pass


def canonical(record: dict) -> bytes:
    body = {k: v for k, v in record.items() if k != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def fingerprint(public_raw: bytes) -> str:
    """SHA-256 of the raw public key, in groups of four for reading aloud."""
    h = hashlib.sha256(public_raw).hexdigest().upper()
    return " ".join(h[i:i + 4] for i in range(0, 64, 4))


def _folder() -> str:
    return paths.sub("keys")


def key_files() -> dict:
    f = _folder()
    return {"private": os.path.join(f, "signing_key.pem"),
            "public": os.path.join(f, "public_key.pem"),
            "info": os.path.join(f, "key.json")}


def key_info() -> dict | None:
    files = key_files()
    if not os.path.isfile(files["private"]):
        return None
    info = paths.read_json(files["info"], {})
    info["public_pem_path"] = files["public"]
    return info


def generate(owner: str, passphrase: str = "", replace: bool = False) -> dict:
    if not AVAILABLE:
        raise SigningError("the cryptography package is not installed")
    files = key_files()
    if os.path.isfile(files["private"]) and not replace:
        raise SigningError("this machine already has a signing key")
    if os.path.isfile(files["private"]):
        # The old key is kept, renamed, never deleted: records it signed
        # must stay checkable, and its fingerprint stays on file.
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        for k in ("private", "public", "info"):
            if os.path.isfile(files[k]):
                os.replace(files[k], files[k] + f".retired-{stamp}")
    key = Ed25519PrivateKey.generate()
    enc = (serialization.BestAvailableEncryption(passphrase.encode("utf-8"))
           if passphrase else serialization.NoEncryption())
    pem = key.private_bytes(serialization.Encoding.PEM,
                            serialization.PrivateFormat.PKCS8, enc)
    fd = os.open(files["private"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(pem)
    pub = key.public_key()
    with open(files["public"], "wb") as fh:
        fh.write(pub.public_bytes(serialization.Encoding.PEM,
                                  serialization.PublicFormat.SubjectPublicKeyInfo))
    raw = pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    info = {"owner": owner, "created": _dt.datetime.now(_dt.timezone.utc)
            .isoformat(timespec="seconds"),
            "fingerprint": fingerprint(raw), "protected": bool(passphrase),
            "algorithm": "Ed25519"}
    paths.write_json(files["info"], info)
    return key_info()


def _private(passphrase: str = ""):
    files = key_files()
    if not os.path.isfile(files["private"]):
        raise SigningError("this machine has no signing key; make one under File > Signing key")
    with open(files["private"], "rb") as fh:
        pem = fh.read()
    try:
        return serialization.load_pem_private_key(
            pem, password=passphrase.encode("utf-8") if passphrase else None)
    except TypeError:
        raise SigningError("the signing key is protected: give its passphrase")
    except ValueError:
        raise SigningError("that passphrase does not open the signing key")


def check_passphrase(passphrase: str = "") -> None:
    _private(passphrase)


def sign(record: dict, passphrase: str = "") -> dict:
    if not AVAILABLE:
        raise SigningError("the cryptography package is not installed")
    key = _private(passphrase)
    info = key_info() or {}
    raw = key.public_key().public_bytes(serialization.Encoding.Raw,
                                        serialization.PublicFormat.Raw)
    signed = copy.deepcopy(record)
    signed.pop("signature", None)
    value = key.sign(canonical(signed))
    signed["signature"] = {
        "algorithm": "Ed25519",
        "canonicalization": "JSON, keys sorted, no whitespace, UTF-8, "
                            "this block removed",
        "public_key": base64.b64encode(raw).decode("ascii"),
        "fingerprint": fingerprint(raw),
        "owner": info.get("owner", ""),
        "signed_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "value": base64.b64encode(value).decode("ascii"),
    }
    return signed


def verify(record: dict) -> dict:
    """Whether a record is unchanged since it was signed, and by which key."""
    sig = record.get("signature")
    if not sig:
        return {"valid": False, "reason": "the record is not signed"}
    if not AVAILABLE:
        return {"valid": None, "reason": "the cryptography package is not installed here"}
    if sig.get("algorithm") != "Ed25519":
        return {"valid": False, "reason": f"unknown algorithm {sig.get('algorithm')!r}"}
    try:
        raw = base64.b64decode(sig["public_key"])
        value = base64.b64decode(sig["value"])
        Ed25519PublicKey.from_public_bytes(raw).verify(value, canonical(record))
    except InvalidSignature:
        return {"valid": False, "fingerprint": sig.get("fingerprint"),
                "reason": "the record has been changed since it was signed, "
                          "or the signature is not for it"}
    except (KeyError, ValueError) as exc:
        return {"valid": False, "reason": f"the signature block is damaged: {exc}"}
    fp = fingerprint(raw)
    mine = (key_info() or {}).get("fingerprint")
    return {"valid": True, "fingerprint": fp, "owner": sig.get("owner", ""),
            "signed_at": sig.get("signed_at"),
            "claimed_fingerprint_matches": fp == sig.get("fingerprint"),
            "this_machines_key": fp == mine,
            "reason": "unchanged since it was signed by the key with this fingerprint"}
