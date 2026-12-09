"""Provenance gate for the reserved OpenCode projection tool input."""

from __future__ import annotations

from slopgate._types import ObjectDict, ObjectMapping, object_dict
from slopgate.adapters.base import PlatformAdapter
from slopgate.adapters.opencode_projection.models import PROJECTION_KEY
from slopgate.constants import HOOK_EVENT_NAME_KEY, PLATFORM_OPENCODE
from slopgate.context import HookContext, build_context

__all__ = ["build_trusted_context", "without_unadopted_projection"]

_OPENCODE_PROJECTION_EVENT = "tool.execute.before"


def _strip_untreated_projection(normalized: ObjectDict) -> ObjectDict | None:
    """Remove caller-supplied projections, or return ``None`` when there are none."""
    cleaned: ObjectDict = {}
    changed = False
    for key, value in normalized.items():
        nested = object_dict(value)
        if PROJECTION_KEY in nested:
            cleaned[key] = {
                name: item for name, item in nested.items() if name != PROJECTION_KEY
            }
            changed = True
        else:
            cleaned[key] = value
    return cleaned if changed else None


def without_unadopted_projection(
    adapter_platform: str, raw: ObjectMapping, normalized: ObjectDict
) -> ObjectDict:
    """Drop a reserved projection that the OpenCode adapter did not compute.

    ``OpenCodeAdapter.normalize_payload`` recomputes the projection on
    ``tool.execute.before``. Anywhere else the key can only be caller-supplied,
    so it must never reach rules as trusted post-image evidence. The reserved
    key only ever lives inside a nested tool-input mapping, so the mapping is
    rebuilt only when one is actually present.
    """
    trusted = (
        adapter_platform == PLATFORM_OPENCODE
        and raw.get(HOOK_EVENT_NAME_KEY) == _OPENCODE_PROJECTION_EVENT
    )
    if trusted:
        return normalized
    cleaned = _strip_untreated_projection(normalized)
    return normalized if cleaned is None else cleaned


def build_trusted_context(
    adapter: PlatformAdapter, adapter_platform: str, raw: ObjectMapping
) -> HookContext:
    """Normalize ``raw`` with ``adapter`` and build a context without forged projections."""
    normalized = adapter.normalize_payload(raw)
    return build_context(
        without_unadopted_projection(adapter_platform, raw, normalized)
    )
