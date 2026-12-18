"""Release version parsing and ordering for Benchmark Studio."""

import re


def parse_semver(value):
    match = re.fullmatch(r"v?(\d+(?:\.\d+){1,3})(?:-([0-9A-Za-z][0-9A-Za-z.-]*))?", str(value or "").strip())
    if not match:
        return None
    parts = tuple(int(p) for p in match.group(1).split("."))
    return parts + (0,) * (4 - len(parts))


def version_key(value):
    base = parse_semver(value)
    if base is None:
        return None
    match = re.fullmatch(r"v?(\d+(?:\.\d+){1,3})(?:-([0-9A-Za-z][0-9A-Za-z.-]*))?", str(value or "").strip())
    suffix = match.group(2)
    if not suffix:
        return base + (1, ())
    pre = tuple((0, int(part), "") if part.isdigit() else (1, 0, part)
                for part in re.split(r"[.-]", suffix))
    return base + (0, pre)


def is_prerelease_version(value):
    match = re.fullmatch(r"v?(\d+(?:\.\d+){1,3})(?:-([0-9A-Za-z][0-9A-Za-z.-]*))?", str(value or "").strip())
    return bool(match and match.group(2))
