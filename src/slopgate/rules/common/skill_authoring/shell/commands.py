"""Recognize operator-only and plugin-activation shell commands."""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Final

from slopgate.adapters.opencode_projection.models import (
    OPERATION_ADD,
    OPERATION_UPDATE,
)
from slopgate.constants import (
    INSTALL_SCOPE_USER,
    METADATA_SLOPGATE,
    PLATFORM_CLAUDE,
)
from slopgate.util.payloads import is_safe_read_shell_command

from .tokens import SHELL_PROGRAMS, shell_segments

_OPERATOR_PROGRAMS: Final = frozenset({METADATA_SLOPGATE, "sgt", "vfc", "isx"})
_OPT_IN: Final = ("config", "allow-skill-directories")
_DYNAMIC: Final = ("$", "`")
_INLINE_CODE_PROGRAMS: Final = frozenset(
    {"awk", "gawk", "mawk", "nawk", "sed", "gsed", "perl", "ruby", "php", "lua"}
    | {"node", "nodejs", "deno", "bun", "osascript", "pwsh", "powershell"}
    | {"rscript", "tclsh"}
)
_OPT_IN_MARKERS: Final = ("allow-skill-directories", "allow_skill_directories")
_PLUGIN_TEXT: Final = re.compile(
    r"\b(?:claude|omp)\s+plugin\s+"
    r"(?:install|enable|update|marketplace\s+(?:add|update))\b"
)


def _runs_code(segment: list[str]) -> bool:
    """A shell or interpreter that may execute text the parse only saw as data.

    A shell still listed as a segment has no ``-c`` string (that is expanded),
    so it reads its program from a pipe, heredoc, here-string, or file.
    Interpreters run code from arguments or input. Proven reads run nothing.
    """
    program = Path(segment[0]).name.casefold()
    if program not in SHELL_PROGRAMS and not (
        program.startswith("python") or program in _INLINE_CODE_PROGRAMS
    ):
        return False
    return not is_safe_read_shell_command(
        shlex.join(segment), reject_find_mutation=True
    )


def _program_arguments(segment: list[str]) -> list[str] | None:
    """Arguments after the first operator program anywhere in ``segment``."""
    for index, token in enumerate(segment):
        if Path(token).name.casefold() in _OPERATOR_PROGRAMS:
            return segment[index + 1 :]
        if Path(token).name.casefold().startswith("python") and segment[
            index + 1 : index + 3
        ] == ["-m", METADATA_SLOPGATE]:
            return segment[index + 3 :]
    return None


def _could_be_opt_in(segment: list[str], arguments: list[str]) -> bool:
    """Subcommand words computed at runtime or fed by ``xargs`` may be the opt-in."""
    head = [value for value in arguments if not value.startswith("-")][:2]
    if any(marker in value for value in head for marker in _DYNAMIC):
        return all(
            value == word or any(marker in value for marker in _DYNAMIC)
            for value, word in zip(head, _OPT_IN, strict=False)
        )
    fed = any(Path(token).name.casefold() == "xargs" for token in segment)
    return fed and tuple(head) == _OPT_IN[: len(head)]


def operator_invocation(command: str) -> bool:
    """Detect an attempt to enable skill authoring in any executed command.

    Proven read-only segments (``echo``, ``grep``) only print or search text.
    Any other segment naming the opt-in, whatever program runs it, is treated
    as an invocation, as are operator programs whose subcommand is dynamic and
    shells or interpreters run while the opt-in appears anywhere in the
    command, since piped, heredoc, or inline text may become their program.
    Code that assembles the words at runtime, or a script file, is outside
    what a shell parse can see.
    """
    named = any(marker in command for marker in _OPT_IN_MARKERS)
    for segment in shell_segments(command):
        if named and _runs_code(segment):
            return True
        if is_safe_read_shell_command(shlex.join(segment), reject_find_mutation=True):
            continue
        pairs = zip(segment, segment[1:], strict=False)
        if any(pair == _OPT_IN for pair in pairs):
            return True
        arguments = _program_arguments(segment)
        if arguments is not None and _could_be_opt_in(segment, arguments):
            return True
    return False


def plugin_entrypoint(command: str) -> bool:
    """Detect plugin install, enable, update, or marketplace mutation commands.

    Activation text fed to a shell or interpreter counts as well as a direct
    ``claude``/``omp`` command.
    """
    named = _PLUGIN_TEXT.search(command) is not None
    for segment in shell_segments(command):
        if named and _runs_code(segment):
            return True
        if len(segment) < 3 or Path(segment[0]).name.casefold() not in {
            PLATFORM_CLAUDE,
            "omp",
        }:
            continue
        args = segment[1:]
        direct = args[0] == "plugin" and args[1] in {
            "install",
            "enable",
            OPERATION_UPDATE,
        }
        marketplace = (
            len(args) > 2
            and args[:2] == ["plugin", "marketplace"]
            and args[2] in {OPERATION_ADD, OPERATION_UPDATE}
        )
        if direct or marketplace:
            return True
    return False


def plugin_scope(command: str) -> str | None:
    """Return an explicit plugin scope when the command specifies one."""
    for segment in shell_segments(command):
        for index, token in enumerate(segment):
            if token == "--global":
                return "global"
            if token == "--scope" and index + 1 < len(segment):
                value = segment[index + 1].casefold()
                return (
                    "global" if value in {"global", INSTALL_SCOPE_USER} else "project"
                )
    return None
