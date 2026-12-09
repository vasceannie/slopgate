"""Typed shell effects shared by command and filesystem assessment."""

from __future__ import annotations

from dataclasses import dataclass

EffectKind = str


@dataclass(frozen=True, slots=True)
class ShellEffect:
    """One literal shell filesystem effect."""

    kind: EffectKind
    path: str
    source: str | None = None
    recursive: bool = False
    symbolic: bool = False
