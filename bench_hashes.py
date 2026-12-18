"""SHA-256 text helpers for Benchmark Studio."""

import re

SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def normalize_sha256(value):
    text = (value or "").strip()
    if not text:
        return ""
    if not SHA256_RE.fullmatch(text):
        raise ValueError("Expected SHA-256 must be 64 hexadecimal characters.")
    return text.upper()


def virustotal_hash_url(sha256):
    normalized = normalize_sha256(sha256)
    if not normalized:
        raise ValueError("Select an item with a computed SHA-256 first.")
    return f"https://www.virustotal.com/gui/file/{normalized.lower()}"


def parse_sha256sums(text):
    hashes = {}
    for line in (text or "").splitlines():
        match = re.match(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if match:
            hashes[match.group(2).strip()] = match.group(1).lower()
    return hashes
