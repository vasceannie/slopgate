"""Shared envelopes and fixtures for Codex patch projection tests."""

from __future__ import annotations

from pathlib import Path

SKILL = "skills/demo/SKILL.md"
NOTE = "skills/demo/notes.txt"
OLD_TEXT = "old\n"


def envelope(*lines: str) -> str:
    """Wrap patch body lines in a Codex ``*** Begin/End Patch`` envelope."""
    body = "\n".join(lines)
    return "\n".join(("*** Begin Patch", body, "*** End Patch"))


def put(root: Path, relative: str, content: str | bytes) -> Path:
    """Write ``content`` under ``root`` as an existing preimage."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return path
