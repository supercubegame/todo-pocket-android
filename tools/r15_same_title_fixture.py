"""Deterministic R15 same-title contract helpers.

This module does not seed a live Android database and is not an Android result.  It
only renders the exact on-device draft slot/base bytes implemented at pinned R14
SHA 1983c1796a2facc5142ee0194fb63c01d2e425f4.  The device runner supplies the
real note/activity/block IDs and raw evidence.
"""
from __future__ import annotations

import hashlib
import io
import re
import struct
from dataclasses import dataclass
from pathlib import Path

UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
WIRE_INPUT = re.compile(r"[A-Za-z0-9]+")
MAGIC = 0x50544452
WIRE_VERSION = 1
TAG = b"pocket/ordinary-text-draft/1"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def frame_utf8(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack(">I", len(raw)) + raw


def frame_utf16_units(text: str) -> bytes:
    # Java DataOutputStream.writeInt(text.length()) + writeChars(text):
    raw = text.encode("utf-16-be", "surrogatepass")
    return struct.pack(">I", len(raw) // 2) + raw


def draft_slot(owner: int, note: str, block: str) -> bytes:
    if owner <= 0 or not UUID.fullmatch(note) or not UUID.fullmatch(block):
        raise ValueError("owner/note/block is not a real R15 identity")
    return struct.pack(">q", owner) + frame_utf8(note) + b"\x01" + frame_utf8(block)


def draft_path(owner: int, note: str, block: str) -> str:
    return "files/note-drafts/" + digest(draft_slot(owner, note, block)) + ".draft"


def ordinary_base(owner: int, title: str, note: str, block: str, text: str) -> str:
    if not title or not UUID.fullmatch(note) or not UUID.fullmatch(block):
        raise ValueError("ordinary-text anchor identity is incomplete")
    out = io.BytesIO()
    # DataOutputStream.writeUTF writes a two-byte modified-UTF length for this
    # fixed ASCII tag; this is identical to Java for the pinned tag.
    out.write(struct.pack(">H", len(TAG)))
    out.write(TAG)
    out.write(struct.pack(">q", owner))
    out.write(frame_utf16_units(note))
    out.write(frame_utf16_units(title))
    out.write(frame_utf16_units(block))
    out.write(b"\x00")  # target.privateContent == false in the ordinary fixture
    out.write(frame_utf16_units(text))
    return digest(out.getvalue())


def draft_bytes(owner: int, note: str, block: str, token: str,
                base: str | None, text: str | None) -> bytes:
    if not UUID.fullmatch(token):
        raise ValueError("draft token is not UUID-shaped")
    slot = draft_slot(owner, note, block)
    body = struct.pack(">II", MAGIC, WIRE_VERSION) + slot + frame_utf8(token)
    if text is None:
        body += b"\x00"
    else:
        if base is None or len(base) != 64:
            raise ValueError("saved draft requires a SHA-256 base")
        body += b"\x01" + frame_utf8(base) + frame_utf8(text)
    return body + hashlib.sha256(body).digest()


def verify_draft(raw: bytes, owner: int, note: str, block: str,
                 expected_base: str, expected_text: str | None) -> str:
    """Verify a raw run-as draft read and return its token.

    This is intentionally strict: a same-title note with another stable ID must
    not satisfy this check.
    """
    if len(raw) <= 32 or hashlib.sha256(raw[:-32]).digest() != raw[-32:]:
        raise AssertionError("draft checksum mismatch")
    prefix = struct.pack(">II", MAGIC, WIRE_VERSION) + draft_slot(owner, note, block)
    if not raw.startswith(prefix):
        raise AssertionError("draft slot mismatch")
    stream = io.BytesIO(raw[len(prefix):-32])
    n = struct.unpack(">I", stream.read(4))[0]
    token = stream.read(n).decode("ascii")
    if n != 36 or not UUID.fullmatch(token):
        raise AssertionError("draft token mismatch")
    expected = b"\x00" if expected_text is None else b"\x01" + frame_utf8(expected_base) + frame_utf8(expected_text)
    if stream.read() != expected:
        raise AssertionError("draft base/body/tombstone mismatch")
    return token


@dataclass(frozen=True)
class PairContract:
    """Only text/UI constants; IDs remain observations from the device."""
    # Every value passed through Wire.field or adb input text must satisfy the
    # pinned R14 fixture guard ([A-Za-z0-9]+).  Keep punctuation/space cases
    # out of the producer rather than weakening that guard.
    title_prefix: str = "Same"
    a_body: str = "Aoriginal"
    a_draft_suffix: str = "draft"
    b_body: str = "Boriginal"
    final_suffix: str = "done"

    def title(self, nonce: str) -> str:
        return self.title_prefix + nonce[:8]

    def a_draft(self) -> str:
        return self.a_body + self.a_draft_suffix

    def a_final(self) -> str:
        return self.a_draft() + self.final_suffix



@dataclass(frozen=True)
class ChangedBodyContract:
    """Text values used by the stale-draft producer and its replay.

    The Android product accepts ordinary Unicode, but the pinned host/device
    Wire.field helper deliberately accepts only alphanumeric fixture text.
    These values therefore exercise the product conflict path without changing
    the input rule or silently losing punctuation during ``input text``.
    """
    group: str = "R15Group"
    title: str = "R15Conflict"
    original: str = "R15original"
    draft_suffix: str = "olddraft"
    formal: str = "R15formalv2"

    def draft(self) -> str:
        return self.original + self.draft_suffix


def input_fixture_values(nonce: str) -> dict[str, tuple[str, ...]]:
    """Return every producer value that reaches Wire.field/input text."""
    pair = PairContract()
    changed = ChangedBodyContract()
    short = nonce[:8]
    return {
        "same_title": (
            "Group" + short, "Campaign" + short, pair.title(nonce),
            pair.a_body, pair.a_draft_suffix, pair.b_body, pair.final_suffix,
        ),
        "changed_body": (
            changed.group, changed.title, changed.original,
            changed.draft_suffix, changed.formal,
        ),
    }


def validate_input_fixture(nonce: str) -> dict[str, tuple[str, ...]]:
    """Strict host preflight; rejects colon, whitespace, hyphen and empty text."""
    values = input_fixture_values(nonce)
    for scope, items in values.items():
        for value in items:
            if WIRE_INPUT.fullmatch(value) is None:
                raise ValueError(f"unsafe Wire.field/input text fixture {scope}: {value!r}")
    return values

def write_host_contract(folder: Path, nonce: str) -> dict:
    """Write a small deterministic host fixture, never an Android DB or APK."""
    c = PairContract()
    validate_input_fixture(nonce)
    changed = ChangedBodyContract()
    result = {"scope": "host-contract-only", "nonce": nonce,
              "title": c.title(nonce), "a_body": c.a_body,
              "a_draft": c.a_draft(), "b_body": c.b_body,
              "a_final": c.a_final(), "changed_original": changed.original,
              "changed_draft": changed.draft(), "changed_formal": changed.formal}
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "contract.json").write_text(__import__("json").dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result
