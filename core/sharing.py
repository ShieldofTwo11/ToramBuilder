"""Portable, offline build share codes.

A share code contains the same versioned snapshot as a JSON build export. The JSON is
compressed with zlib, encoded with URL-safe Base64, and protected against accidental
truncation or edits with a short SHA-256 checksum. It is an encoding, not encryption.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import zlib
from typing import Any

SHARE_CODE_PREFIX = "TBS1"
_MAX_COMPRESSED_BYTES = 256_000
_MAX_JSON_BYTES = 2_000_000


def _checksum(compressed: bytes) -> str:
    return hashlib.sha256(compressed).hexdigest()[:10].upper()


def encode_share_code(payload: dict[str, Any]) -> str:
    """Return a self-contained, copy/pasteable code for an exported build snapshot."""
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    if len(raw) > _MAX_JSON_BYTES:
        raise ValueError("The build is too large for a share code.")
    compressed = zlib.compress(raw, level=9)
    if len(compressed) > _MAX_COMPRESSED_BYTES:
        raise ValueError("The compressed build is too large for a share code.")
    body = base64.urlsafe_b64encode(compressed).decode("ascii").rstrip("=")
    return f"{SHARE_CODE_PREFIX}.{body}.{_checksum(compressed)}"


def decode_share_code(code: str) -> dict[str, Any]:
    """Decode and validate a share code, raising ValueError for malformed input."""
    compact = "".join((code or "").split())
    prefix, separator, remainder = compact.partition(".")
    if not separator or prefix != SHARE_CODE_PREFIX:
        raise ValueError("Not a Toram Build Studio share code (expected TBS1).")
    body, separator, supplied_checksum = remainder.rpartition(".")
    if not separator or not body or not supplied_checksum:
        raise ValueError("The share code is incomplete.")
    if len(body) > (_MAX_COMPRESSED_BYTES * 4 // 3) + 8:
        raise ValueError("The share code is too large.")
    try:
        compressed = base64.b64decode(
            body + "=" * (-len(body) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("The share code contains invalid encoded data.") from exc
    if len(compressed) > _MAX_COMPRESSED_BYTES:
        raise ValueError("The share code is too large.")
    if not hmac.compare_digest(supplied_checksum.upper(), _checksum(compressed)):
        raise ValueError("The share code checksum does not match; it may be incomplete or changed.")

    # Bound decompression so an untrusted code cannot expand without limit.
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(compressed, _MAX_JSON_BYTES + 1)
    except zlib.error as exc:
        raise ValueError("The share code contains invalid compressed data.") from exc
    if len(raw) > _MAX_JSON_BYTES or inflater.unconsumed_tail:
        raise ValueError("The decompressed build is too large.")
    if not inflater.eof:
        raise ValueError("The share code is incomplete.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("The share code does not contain a valid build.") from exc
    if not isinstance(payload, dict):
        raise ValueError("The share code does not contain a build object.")
    return payload
