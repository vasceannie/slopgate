"""Bounded properties for command recognition and literal shell effects."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from hypothesis import given, settings, strategies

from slopgate.adapters.opencode_projection.models import OPERATION_UPDATE
from slopgate.constants import (
    INSTALL_SCOPE_PROJECT,
    INSTALL_SCOPE_USER,
    METADATA_SLOPGATE,
    PLATFORM_CLAUDE,
)
from slopgate.rules.common.skill_authoring.models import (
    GLOBAL_SKILL_SCOPE,
    PROJECT_SCOPE,
)
from slopgate.rules.common.skill_authoring.shell.commands import (
    operator_invocation,
    plugin_entrypoint,
    plugin_scope,
)
from slopgate.rules.common.skill_authoring.shell.effects import parse_shell_effects
from slopgate.rules.common.skill_authoring.shell.models import ShellEffect
from slopgate.rules.common.skill_authoring.shell.tokens import shell_segments

_PROGRAMS = (METADATA_SLOPGATE, "sgt", "vfc", "isx")
_WRAPPERS = ("", "uvx", "uv run", "pipx run", "env", "command", "exec")
_NAME = strategies.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=8
)


@settings(max_examples=16)
@given(
    program=strategies.sampled_from(_PROGRAMS),
    wrapper=strategies.sampled_from(_WRAPPERS),
)
def test_operator_invocation_survives_transparent_wrappers(
    program: str, wrapper: str
) -> None:
    command = f"{wrapper} {program} config allow-skill-directories".strip()
    detected = operator_invocation(command)
    expected = True
    assert detected == expected, (
        "recognized wrappers cannot hide operator configuration"
    )


@settings(max_examples=16)
@given(
    platform=strategies.sampled_from((PLATFORM_CLAUDE, "omp")),
    action=strategies.sampled_from(("install", "enable", OPERATION_UPDATE)),
)
def test_plugin_entrypoint_recognizes_supported_activation(
    platform: str, action: str
) -> None:
    command = f"{platform} plugin {action} demo"
    detected = plugin_entrypoint(command)
    expected = True
    assert detected == expected, "plugin activation commands require review"


@settings(max_examples=16)
@given(scope=strategies.sampled_from((INSTALL_SCOPE_USER, INSTALL_SCOPE_PROJECT)))
def test_plugin_scope_maps_explicit_scope(scope: str) -> None:
    command = f"{PLATFORM_CLAUDE} plugin install demo --scope {scope}"
    expected = GLOBAL_SKILL_SCOPE if scope == INSTALL_SCOPE_USER else PROJECT_SCOPE
    assert plugin_scope(command) == expected, "explicit scope is preserved"


@settings(max_examples=16)
@given(left=_NAME, right=_NAME)
def test_shell_segments_preserves_quoted_words_and_separators(
    left: str, right: str
) -> None:
    command = f"echo '{left}' && ls '{right}'"
    expected = [["echo", left], ["ls", right]]
    assert shell_segments(command) == expected, (
        "quoted words stay within command segments"
    )


@settings(max_examples=16)
@given(name=_NAME)
def test_shell_effect_parser_resolves_generated_symbolic_links(name: str) -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        target = root / f"{name}-target"
        link = root / f"{name}-link"
        effects, unresolved = parse_shell_effects(f"ln -s {target} {link}", root)
    expected_effects = (ShellEffect("link", str(link), str(target), symbolic=True),)
    expected_unresolved = False
    assert effects == expected_effects, "generated link operands retain their roles"
    assert unresolved == expected_unresolved, "literal generated effects are resolved"
