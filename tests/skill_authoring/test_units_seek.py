"""Codex-native forward line search, strictest match first."""

from __future__ import annotations

import pytest

from slopgate.rules.common.skill_authoring.patches.seek import seek_sequence

_LINES = ("alpha", "beta  ", "  gamma", "delta \u2014 x", "beta")


@pytest.mark.parametrize(
    ("pattern", "start", "eof", "expected"),
    [
        (("alpha",), 0, False, 0),
        (("beta",), 0, False, 4),
        (("beta",), 2, False, 4),
        (("gamma",), 0, False, 2),
        (("delta - x",), 0, False, 3),
        (("beta",), 0, True, 4),
        (("alpha",), 0, True, None),
        (("missing",), 0, False, None),
        ((), 3, False, 3),
    ],
    ids=[
        "exact",
        "exact-beats-earlier-rstrip",
        "forward-from-start",
        "trim",
        "unicode-punctuation",
        "eof-targets-tail",
        "eof-skips-earlier",
        "absent",
        "empty-pattern",
    ],
)
def test_seek_sequence_native_vectors(
    pattern: tuple[str, ...], start: int, eof: bool, expected: int | None
) -> None:
    assert seek_sequence(_LINES, pattern, start, eof) == expected, (
        "search order matches Codex: exact, rstrip, trim, then punctuation folding"
    )
