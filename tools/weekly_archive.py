"""Keep publication history in the active config, never in immutable releases."""

from __future__ import annotations

import json
import re

VERSION = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-f0-9]{12}$")
LEGACY_VERSION = "2026-11-05-legacy"


def with_archive(release: dict, before: bytes | None) -> dict:
    """Carry forward explicitly published versions in most-recent-first order."""
    if "archive" in release:
        raise ValueError("An immutable video release cannot supply publication history")
    previous = json.loads(before) if before else {}
    if not isinstance(previous, dict) or not isinstance(previous.get("archive", []), list):
        raise ValueError("Invalid weekly video archive")
    history = [previous.get("version"), *previous.get("archive", [])]
    archive = list(dict.fromkeys(
        version for version in history
        if isinstance(version, str) and version != release["version"]
        and (VERSION.fullmatch(version) or version == LEGACY_VERSION)
    ))
    return {**release, "archive": archive} if archive else release
