"""Classify sed invocations: print-only inspection versus executing or writing.

GNU sed can run shell commands (``e``, the ``s///e`` flag) and write files
(``w``/``W``, the ``s///w`` flag). Such scripts are neither read-only nor
inert, and their targets live inside the script text, not in shell operands.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

_SED_PROGRAMS: Final = frozenset({"sed", "gsed"})
_SEPARATORS: Final = frozenset({";", "&&", "||", "|", "&", "\n"})
_LONG_AS_SHORT: Final = {
    "--quiet": "n",
    "--silent": "n",
    "--in-place": "i",
    "--file": "f",
    "--expression": "e",
    "--line-length": "l",
}
_DELIMITER = r"(?P<d>[^\\\n\s])"
_DELIMITED = r"(?:\\.|(?!(?P=d)).)*(?P=d)"
_S_COMMAND: Final = re.compile(
    rf"s{_DELIMITER}{_DELIMITED}(?P<replacement>(?:\\.|(?!(?P=d)).)*)(?P=d)"
    r"(?P<flags>[^;}\n]*)"
)
_Y_COMMAND: Final = re.compile(rf"y{_DELIMITER}{_DELIMITED}{_DELIMITED}")
_ADDRESS: Final = re.compile(
    rf"/(?:\\.|[^/\\\n])*/[IM]*|\\{_DELIMITER}{_DELIMITED}[IM]*"
)
# Labels (``:``, ``b``, ``t``, ``T``) end at ``;`` so ``:a;e cmd`` still runs
# ``e``; the other verbs here consume the rest of the line.
_TO_LINE_END: Final = re.compile(
    r"[:btT][^;\n]*|(?P<verb>[aicrRwWe#])(?P<argument>[^\n]*)"
)
_WRITE_FLAG: Final = re.compile(r"w\s*(?P<written_file>.+)$")


@dataclass(slots=True)
class _SedInvocation:
    """One sed call: its scripts and the options that change its effects."""

    scripts: list[str] = field(default_factory=list)
    operands: list[str] = field(default_factory=list)
    quiet: bool = False
    in_place: bool = False
    script_file: bool = False
    sandbox: bool = False


@dataclass(frozen=True, slots=True)
class SedEffects:
    """Files a sed script writes and shell commands it runs.

    ``executes`` is true for any ``e`` command or ``s///e`` flag, including a
    bare ``e`` whose command text comes from the input and so has no entry in
    ``commands``.
    """

    write_paths: tuple[str, ...] = ()
    commands: tuple[str, ...] = ()
    executes: bool = False


def _apply_flag(
    invocation: _SedInvocation, flag: str, tail: str, rest: list[str]
) -> bool:
    """Apply one option flag; return True when it consumes the rest of its token."""
    if flag == "n":
        invocation.quiet = True
        return False
    if flag in {"i", "I"}:
        invocation.in_place = True
        return True
    if flag == "f":
        invocation.script_file = True
        return True
    if flag not in {"e", "l"}:
        return False
    argument = tail if tail else (rest.pop(0) if rest else "")
    if flag == "e":
        invocation.scripts.append(argument)
    return True


def _apply_option(invocation: _SedInvocation, token: str, rest: list[str]) -> None:
    if token.startswith("--"):
        name, _, value = token.partition("=")
        invocation.sandbox = invocation.sandbox or name == "--sandbox"
        flag = _LONG_AS_SHORT.get(name)
        if flag is not None:
            _apply_flag(invocation, flag, value, rest)
        return
    cluster = token[1:]
    for index, flag in enumerate(cluster):
        if _apply_flag(invocation, flag, cluster[index + 1 :], rest):
            return


def _parse(arguments: list[str]) -> _SedInvocation:
    invocation = _SedInvocation()
    rest = list(arguments)
    while rest:
        token = rest.pop(0)
        if token == "--":
            invocation.operands.extend(rest)
            break
        if token.startswith("-") and token != "-":
            _apply_option(invocation, token, rest)
        else:
            invocation.operands.append(token)
    if not invocation.scripts and not invocation.script_file and invocation.operands:
        invocation.scripts.append(invocation.operands.pop(0))
    return invocation


def _invocations(tokens: list[str]) -> list[_SedInvocation]:
    """Every sed call in a tokenized command line."""
    invocations: list[_SedInvocation] = []
    for index, token in enumerate(tokens):
        if Path(token).name.casefold() not in _SED_PROGRAMS:
            continue
        end = next(
            (
                position
                for position in range(index + 1, len(tokens))
                if tokens[position] in _SEPARATORS
            ),
            len(tokens),
        )
        invocations.append(_parse(tokens[index + 1 : end]))
    return invocations


def _substitutions(script: str) -> tuple[str, SedEffects]:
    """Strip ``s`` commands, collecting their ``w`` targets and ``e`` commands."""
    paths: list[str] = []
    commands: list[str] = []
    executes = False
    for match in _S_COMMAND.finditer(script):
        flags = match.group("flags")
        written = _WRITE_FLAG.search(flags)
        if written is not None:
            paths.append(written.group("written_file").strip())
            flags = flags[: written.start()]
        if "e" not in flags:
            continue
        executes = True
        delimiter = match.group("d")
        commands.append(match.group("replacement").replace(f"\\{delimiter}", delimiter))
    remaining = _S_COMMAND.sub(";", script)
    return remaining, SedEffects(tuple(paths), tuple(commands), executes)


def _script_effects(script: str) -> SedEffects:
    """Writes and executions one sed script performs."""
    remaining, substituted = _substitutions(script)
    paths = list(substituted.write_paths)
    commands = list(substituted.commands)
    executes = substituted.executes
    remaining = _ADDRESS.sub("", _Y_COMMAND.sub(";", remaining))
    for match in _TO_LINE_END.finditer(remaining):
        verb = match.group("verb")
        if verb is None:
            continue
        argument = match.group("argument").strip()
        if verb in {"w", "W"}:
            paths.append(argument)
        elif verb == "e":
            executes = True
            commands.extend([argument] if argument else [])
    return SedEffects(tuple(paths), tuple(commands), executes)


def sed_effects(tokens: list[str]) -> SedEffects:
    """Combined effects of every unsandboxed sed script in a command line.

    A script loaded with ``-f`` is unreadable here, so it counts as executing.
    """
    invocations = [item for item in _invocations(tokens) if not item.sandbox]
    scripts = [
        _script_effects(script)
        for invocation in invocations
        for script in invocation.scripts
    ]
    return SedEffects(
        tuple(path for item in scripts for path in item.write_paths),
        tuple(command for item in scripts for command in item.commands),
        any(item.executes for item in scripts)
        or any(item.script_file for item in invocations),
    )


def sed_is_read_only(tokens: list[str]) -> bool:
    """True only when every sed call is a quiet, print-only inspection."""
    invocations = _invocations(tokens)
    if not invocations:
        return False
    if any(not item.quiet or item.in_place or item.script_file for item in invocations):
        return False
    effects = sed_effects(tokens)
    return not (effects.executes or effects.write_paths)
