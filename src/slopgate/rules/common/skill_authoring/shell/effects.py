"""Parse literal file effects from supported shell commands."""

from __future__ import annotations

import shlex
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from slopgate.adapters.opencode_projection.models import OPERATION_DELETE
from slopgate.constants import WRITE_OPERATION
from slopgate.util.logger import debug
from slopgate.util.payloads import is_safe_read_shell_command

from .models import EffectKind, ShellEffect
from .tokens import (
    EXPANSION_PATTERN,
    REDIRECTION_PATTERN,
    shell_segments,
    tokenizable,
)


@dataclass(frozen=True, slots=True)
class _EffectRequest:
    program: str
    operands: tuple[str, ...]
    cwd: Path
    recursive: bool
    symbolic: bool
    invalid: bool
    parents: bool = False


_EffectResult = tuple[list[ShellEffect], bool]

_MUTATION_PROGRAMS: Final = frozenset({"cp", "mv", "rm", "rmdir", "mkdir", "ln"})
_LONG_OPTIONS: Final = {
    "cp": frozenset(
        {
            "--archive",
            "--force",
            "--interactive",
            "--no-clobber",
            "--preserve",
            "--verbose",
        }
    ),
    "mv": frozenset({"--force", "--interactive", "--no-clobber", "--verbose"}),
    "rm": frozenset({"--force", "--interactive", "--recursive", "--verbose"}),
    "rmdir": frozenset({"--parents", "--verbose"}),
    "mkdir": frozenset({"--parents", "--verbose"}),
    "ln": frozenset({"--force", "--no-dereference", "--symbolic", "--verbose"}),
}
_SHORT_OPTIONS: Final = {
    "cp": "afinpprvR",
    "mv": "finv",
    "rm": "dfirvR",
    "rmdir": "pv",
    "mkdir": "pmv",
    "ln": "finsvTn",
}


@dataclass(slots=True)
class _ArgumentState:
    operands: list[str] = field(default_factory=list)
    recursive: bool = False
    symbolic: bool = False
    invalid: bool = False
    parents: bool = False


def _known_option(program: str, token: str) -> bool:
    if token.startswith("--"):
        return token in _LONG_OPTIONS[program]
    return all(character in _SHORT_OPTIONS[program] for character in token[1:])


def _option_flags(token: str, program: str) -> tuple[bool, bool, bool]:
    short = not token.startswith("--")
    recursive = token in {"-a", "--archive", "--recursive"}
    recursive = recursive or (short and any(flag in token[1:] for flag in "rR"))
    symbolic = program == "ln" and short and "s" in token[1:]
    invalid = token in {"-t", "--target-directory", "-S", "-m"} or not _known_option(
        program, token
    )
    return recursive, symbolic, invalid


def _removes_parents(token: str, program: str) -> bool:
    """``rmdir -p`` also removes each lexical ancestor of every operand.

    The walk stops at the first nonempty ancestor, which only the run itself
    knows, so every lexical ancestor is reported: a conservative over-estimate.
    """
    if program != "rmdir":
        return False
    return token == "--parents" or (not token.startswith("--") and "p" in token[1:])


def _arguments(segment: list[str], program: str) -> _ArgumentState:
    state = _ArgumentState()
    options = True
    for token in segment[1:]:
        if options and token == "--":
            options = False
            continue
        if options and token.startswith("-"):
            recursive, symbolic, invalid = _option_flags(token, program)
            if invalid:
                state.invalid = True
                return state
            state.recursive = state.recursive or recursive
            state.symbolic = state.symbolic or symbolic
            state.parents = state.parents or _removes_parents(token, program)
            continue
        if EXPANSION_PATTERN.search(token):
            state.invalid = True
            return state
        state.operands.append(token)
    return state


def _effect_request(segment: list[str], cwd: Path) -> _EffectRequest | None:
    program = Path(segment[0]).name.casefold() if segment else ""
    if program not in _MUTATION_PROGRAMS:
        return None
    state = _arguments(segment, program)
    return _EffectRequest(
        program,
        tuple(state.operands),
        cwd,
        state.recursive,
        state.symbolic,
        state.invalid,
        state.parents,
    )


def _effective_destination(value: str, source: str, cwd: Path) -> str:
    target = Path(value)
    checked = target if target.is_absolute() else cwd / target
    return (
        str(target / Path(source).name)
        if value.endswith("/") or checked.is_dir()
        else value
    )


def _directory_effects(request: _EffectRequest) -> _EffectResult:
    if request.invalid or not request.operands:
        return [], True
    kind: EffectKind = "mkdir" if request.program == "mkdir" else OPERATION_DELETE
    targets = [
        entry
        for item in request.operands
        for entry in (
            item,
            *(
                str(parent)
                for parent in (Path(item).parents if request.parents else ())
                if parent.name
            ),
        )
    ]
    return [
        ShellEffect(kind, item, recursive=request.recursive) for item in targets
    ], False


def _link_effects(request: _EffectRequest) -> _EffectResult:
    if request.invalid or len(request.operands) != 2:
        return [], True
    source, destination = request.operands
    effective = _effective_destination(destination, source, request.cwd)
    target = Path(source)
    if not target.is_absolute():
        target = (Path(effective).parent if request.symbolic else request.cwd) / target
    link = ShellEffect(
        "link", effective, str(target.resolve(strict=False)), symbolic=request.symbolic
    )
    return [link], False


def _copy_move_effects(request: _EffectRequest) -> _EffectResult:
    if request.invalid or len(request.operands) != 2:
        return [], True
    source, destination = request.operands
    source_path = Path(source) if Path(source).is_absolute() else request.cwd / source
    if source_path.is_dir():
        return [], True
    effective = _effective_destination(destination, source, request.cwd)
    effects = [ShellEffect(WRITE_OPERATION, effective, source)]
    if request.program == "mv":
        effects.append(ShellEffect(OPERATION_DELETE, source))
    return effects, False


def _effect_dispatch(request: _EffectRequest) -> _EffectResult:
    handlers: dict[str, Callable[[_EffectRequest], _EffectResult]] = {
        "cp": _copy_move_effects,
        "mv": _copy_move_effects,
        "rm": _directory_effects,
        "rmdir": _directory_effects,
        "mkdir": _directory_effects,
        "ln": _link_effects,
    }
    debug(
        "Inspecting skill-authoring shell effects",
        program=request.program,
        operand_count=len(request.operands),
    )
    return handlers[request.program](request)


def _effects_for(segment: list[str], cwd: Path) -> _EffectResult:
    """Parse a known mutator; any other segment must be a proven read-only command.

    A segment that is neither leaves the whole command's effect unaccounted for.
    """
    request = _effect_request(segment, cwd)
    if request is not None:
        return _effect_dispatch(request)
    accounted = is_safe_read_shell_command(
        shlex.join(segment), reject_find_mutation=True
    )
    return [], not accounted


def parse_shell_effects(
    command: str, cwd: Path
) -> tuple[tuple[ShellEffect, ...], bool]:
    """Return known literal effects and whether a mutation was unresolved."""
    effects: list[ShellEffect] = []
    unresolved = REDIRECTION_PATTERN.search(command) is not None or not tokenizable(
        command
    )
    for segment in shell_segments(command):
        current, invalid = _effects_for(segment, cwd)
        effects.extend(current)
        unresolved = unresolved or invalid
    return tuple(effects), unresolved
