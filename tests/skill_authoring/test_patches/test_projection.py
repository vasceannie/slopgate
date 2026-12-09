"""Codex apply_patch post-images match native placement and line handling."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from hypothesis import given, strategies

from slopgate.rules.common.skill_authoring.patches import project_apply_patch
from tests.skill_authoring.test_patches.support import (
    NOTE,
    OLD_TEXT,
    SKILL,
    envelope,
    put,
)


def test_add_projects_content_and_missing_preimage(tmp_path: Path) -> None:
    files = project_apply_patch(
        envelope("*** Add File: " + SKILL, "+# Demo", "+Body"), tmp_path, tmp_path
    )
    assert files is not None, "a complete add envelope should project"
    assert (files[0].path, files[0].content, files[0].operation) == (
        SKILL,
        "# Demo\nBody\n",
        "add",
    ), "add projection should contain the full post-image"
    assert files[0].preimage_sha256 is None, "new files have no disk preimage"


def test_add_overwrite_records_existing_preimage(tmp_path: Path) -> None:
    original = b"prior\n"
    put(tmp_path, NOTE, original)
    patch = envelope("*** Add File: " + NOTE, "+replacement")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "an add may overwrite an existing destination"
    assert files[0].preimage_sha256 == hashlib.sha256(original).hexdigest(), (
        "overwrite must fingerprint disk content"
    )


def test_update_projects_complete_post_image(tmp_path: Path) -> None:
    put(tmp_path, SKILL, "heading\nold\nfooter\n")
    patch = envelope("*** Update File: " + SKILL, "@@", " heading", "-old", "+new")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "matching update hunks should project"
    assert files[0].content == "heading\nnew\nfooter\n", (
        "updates must include unchanged context"
    )


def test_delete_projects_entry_and_preimage(tmp_path: Path) -> None:
    original = b"remove me\n"
    put(tmp_path, NOTE, original)
    files = project_apply_patch(
        envelope("*** Delete File: " + NOTE), tmp_path, tmp_path
    )
    assert files is not None, "an existing file can be deleted"
    assert (files[0].operation, files[0].content) == ("delete", ""), (
        "delete post-image must be empty"
    )
    assert files[0].preimage_sha256 == hashlib.sha256(original).hexdigest(), (
        "delete must fingerprint its source"
    )


def test_move_emits_source_delete_and_overwritten_destination_add(
    tmp_path: Path,
) -> None:
    source = b"old source\n"
    destination = b"old destination\n"
    put(tmp_path, SKILL, source)
    put(tmp_path, NOTE, destination)
    patch = envelope(
        "*** Update File: " + SKILL,
        "*** Move to: " + NOTE,
        "@@",
        "-old source",
        "+new source",
    )
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "move updates with a matching source should project"
    assert [(item.path, item.operation) for item in files] == [
        (SKILL, "delete"),
        (NOTE, "add"),
    ], "move projection must retain ordered source and destination effects"
    assert files[1].preimage_sha256 == hashlib.sha256(destination).hexdigest(), (
        "move must fingerprint overwritten destination"
    )


def test_repeated_sections_overlay_prior_post_image(tmp_path: Path) -> None:
    patch = envelope(
        "*** Add File: " + NOTE,
        "+first",
        "*** Update File: " + NOTE,
        "@@",
        "-first",
        "+second",
    )
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "later sections should see earlier section content"
    assert [item.content for item in files] == ["first\n", "second\n"], (
        "sections must remain ordered"
    )
    assert files[1].preimage_sha256 is None, (
        "same-request content has no disk fingerprint"
    )


def test_move_then_add_overwrite_keeps_each_intermediate_effect(tmp_path: Path) -> None:
    put(tmp_path, SKILL, OLD_TEXT)
    patch = envelope(
        "*** Update File: " + SKILL,
        "*** Move to: " + NOTE,
        "@@",
        "-old",
        "+moved",
        "*** Add File: " + NOTE,
        "+overwritten",
    )
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "same-request move and overwrite should project"
    assert [item.content for item in files] == ["", "moved\n", "overwritten\n"], (
        "all effects must be retained in order"
    )


@pytest.mark.parametrize(
    ("source", "chunk", "expected"),
    [
        (
            "a\nb\na\nb\n",
            ("@@", "-a", "-b", "+tail", "*** End of File"),
            "a\nb\ntail\n",
        ),
        (
            "---\nname: demo\n---\nBody\n",
            ("@@ name: demo", "+allowed-tools: x"),
            "---\nname: demo\n---\nBody\nallowed-tools: x\n",
        ),
    ],
    ids=["eof-marker-takes-last-duplicate", "pure-addition-appends-past-context"],
)
def test_chunks_land_where_codex_places_them(
    tmp_path: Path, source: str, chunk: tuple[str, ...], expected: str
) -> None:
    put(tmp_path, SKILL, source)
    files = project_apply_patch(
        envelope("*** Update File: " + SKILL, *chunk), tmp_path, tmp_path
    )
    assert files is not None, "both chunk shapes are valid Codex updates"
    assert files[0].content == expected, (
        "EOF chunks prefer the source ending, and compute_replacements appends "
        "chunks without old lines at EOF even after a change context"
    )


def test_forward_chunks_use_later_duplicate_context(tmp_path: Path) -> None:
    put(tmp_path, NOTE, "keep\nx\nkeep\ny\n")
    patch = envelope(
        "*** Update File: " + NOTE,
        "@@",
        " keep",
        "-x",
        "+first",
        "@@",
        " keep",
        "-y",
        "+second",
    )
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "ordered chunks should use forward matching"
    assert files[0].content == "keep\nfirst\nkeep\nsecond\n", (
        "later chunks must not reuse earlier context"
    )


@pytest.mark.parametrize(
    ("source", "context", "expected"),
    [
        ("value   ", "value", "value   \nadded\n"),
        ("  value  ", "value", "  value  \nadded\n"),
        ("“quoted” – dash", '"quoted" - dash', "“quoted” – dash\nadded\n"),
    ],
    ids=("rstrip", "trim", "unicode-punctuation"),
)
def test_fuzzy_context_keeps_original_line(
    tmp_path: Path, source: str, context: str, expected: str
) -> None:
    put(tmp_path, NOTE, source + "\n")
    patch = envelope("*** Update File: " + NOTE, "@@", " " + context, "+added")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "Codex seek passes should locate fuzzy context"
    assert files[0].content == expected, (
        "context text must remain from the original file"
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("alpha\nbeta\nrest\n", "alpha\ninserted\nbeta\nrest\n"),
        ("alpha\r\nbeta\r\nrest\r\n", "alpha\r\ninserted\r\nbeta\r\nrest\r\n"),
        ("alpha\r\nbeta\nrest\r\n", "alpha\r\ninserted\r\nbeta\nrest\r\n"),
        ("alpha\rbeta\rrest\r", "alpha\rinserted\rbeta\rrest\r"),
        ("alpha\nbeta", "alpha\ninserted\nbeta\n"),
    ],
    ids=("lf", "crlf", "mixed", "cr", "unterminated"),
)
def test_context_endings_survive_and_insertions_use_first_ending(
    tmp_path: Path, source: str, expected: str
) -> None:
    put(tmp_path, NOTE, source)
    patch = envelope("*** Update File: " + NOTE, "@@", " alpha", "+inserted", " beta")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "line-ending variants should project"
    assert files[0].content == expected, (
        "context endings and preferred insertion ending must survive"
    )


def test_bom_is_preserved_once_and_fingerprinted(tmp_path: Path) -> None:
    original = b"\xef\xbb\xbfold\n"
    put(tmp_path, NOTE, original)
    patch = envelope("*** Update File: " + NOTE, "@@", "-old", "+new")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "BOM-bearing text should be editable"
    assert files[0].content == "\ufeffnew\n", "update must preserve exactly one BOM"
    assert files[0].preimage_sha256 == hashlib.sha256(original).hexdigest(), (
        "BOM belongs to the preimage fingerprint"
    )


def test_trailing_empty_line_sentinel_is_retried(tmp_path: Path) -> None:
    put(tmp_path, NOTE, "old\n")
    patch = envelope("*** Update File: " + NOTE, "@@", "-old", "+new", " ")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, (
        "a trailing empty sentinel should retry without the sentinel"
    )
    assert files[0].content == "new\n", "retry must replace the actual line sequence"


def test_heredoc_and_environment_id_are_accepted(tmp_path: Path) -> None:
    inner = envelope("*** Environment ID: remote", "*** Add File: " + NOTE, "+inside")
    wrapped = "<<'EOF'\n" + inner + "\nEOF"
    files = project_apply_patch(wrapped, tmp_path, tmp_path)
    assert files is not None, "Codex heredoc and environment metadata should parse"
    assert files[0].content == "inside\n", "wrapped patch must project its body"


def test_relative_path_resolves_from_nested_cwd(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    patch = envelope("*** Add File: ../" + NOTE, "+nested")
    files = project_apply_patch(patch, tmp_path, nested)
    assert files is not None, "relative patch paths should resolve from cwd"
    assert files[0].path == NOTE, "projected path must be relative to root"


def test_eof_marker_allows_blank_padding(tmp_path: Path) -> None:
    put(tmp_path, NOTE, "old\n")
    patch = envelope(
        "*** Update File: " + NOTE, "@@", "-old", "+new", "*** End of File", ""
    )
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is not None, "Codex EOF chunks may be followed by blank padding"
    assert files[0].content == "new\n", (
        "blank padding must not become an added context line"
    )


@given(strategies.text(alphabet="a-–", min_size=1, max_size=16))
def test_add_content_round_trips(
    tmp_path_factory: pytest.TempPathFactory, content: str
) -> None:
    root = tmp_path_factory.mktemp("add-content")
    files = project_apply_patch(
        envelope("*** Add File: generated.txt", "+" + content), root, root
    )
    assert files is not None, "generated safe add-lines should project"
    assert files[0].content == content + "\n", "generated line must be preserved"
