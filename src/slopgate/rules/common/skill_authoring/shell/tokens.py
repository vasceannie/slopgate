"""Shared tokenization and wrapper handling for skill-authoring commands."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from slopgate.constants import BASH_TOOL_LOWER, METADATA_COMMAND


@dataclass(frozen=True, slots=True)
class _Wrapper:
    """A program that runs its trailing arguments as another command."""

    valued: frozenset[str] = frozenset()
    positional: int = 0
    subcommand: str | None = None


_UV_VALUED: Final = frozenset(
    {
        "--with",
        "-w",
        "--with-editable",
        "--with-requirements",
        "--python",
        "-p",
        "--project",
        "--directory",
        "--package",
        "--extra",
        "--group",
        "--only-group",
        "--no-group",
        "--index",
        "--default-index",
        "--index-url",
        "--extra-index-url",
        "--find-links",
        "-f",
        "--env-file",
        "--config-file",
        "--cache-dir",
        "--from",
    }
)
_WRAPPERS: Final = {
    "env": _Wrapper(frozenset({"-u", "--unset", "-C", "--chdir"})),
    METADATA_COMMAND: _Wrapper(),
    "exec": _Wrapper(frozenset({"-a"})),
    "builtin": _Wrapper(),
    "nohup": _Wrapper(),
    "time": _Wrapper(frozenset({"-f", "--format", "-o", "--output"})),
    "sudo": _Wrapper(
        frozenset(
            {"-u", "--user", "-g", "--group", "-C", "--close-from", "-h", "--host"}
            | {"-p", "--prompt", "-r", "--role", "-t", "--type", "-U"}
            | {"--other-user", "-T", "--command-timeout", "-D", "--chdir"}
            | {"-R", "--chroot"}
        )
    ),
    "doas": _Wrapper(frozenset({"-u", "-C"})),
    "nice": _Wrapper(frozenset({"-n", "--adjustment"})),
    "ionice": _Wrapper(frozenset({"-c", "--class", "-n", "--classdata"})),
    "stdbuf": _Wrapper(frozenset({"-i", "--input", "-o", "--output", "-e", "--error"})),
    "timeout": _Wrapper(
        frozenset({"-s", "--signal", "-k", "--kill-after"}), positional=1
    ),
    "uv": _Wrapper(_UV_VALUED, subcommand="run"),
    "uvx": _Wrapper(_UV_VALUED),
    "pipx": _Wrapper(
        frozenset({"--spec", "--python", "--pip-args", "--index-url"}),
        subcommand="run",
    ),
}
_ENV_SPLIT: Final = frozenset({"-S", "--split-string"})
SHELL_PROGRAMS: Final = frozenset({"sh", BASH_TOOL_LOWER, "zsh"})
_PUNCTUATION: Final = ";&|<>()\n"
_REDIRECTIONS: Final = frozenset(
    {"<", ">", ">>", "<<", "<<<", ">&", "<&", "&>", "&>>", ">|", "<>"}
)
_LONG_OPTIONS_WITH_ARGUMENT: Final = frozenset({"--rcfile", "--init-file"})
_FALLBACK_TOKEN: Final = re.compile(r"[;&|<>()\n]+|[^\s;&|<>()]+")
_SUBSTITUTION, _HEREDOC_WORD, EXPANSION_PATTERN, REDIRECTION_PATTERN = map(
    re.compile,
    (
        r"\$\(([^()]*)\)|`([^`]*)`",
        r"-?[ \t]*(['\"]?)\\?([A-Za-z_][A-Za-z0-9_]*)\1",
        r"[*?\[\]{}$`~]",
        r"(?<![<])(?:\d?>|\d?>>|>>)(?![=])",
    ),
)


def _scan_step(
    line: str, index: int, quote: str | None
) -> tuple[int, str | None, str | None]:
    """Advance past one unit: escape, quote change, here-string, or heredoc.

    Returns the next index, the quote open afterwards, and a heredoc delimiter
    when the unit was an unquoted ``<<`` operator.
    """
    character = line[index]
    if character == "\\" and quote != "'":
        return index + 2, quote, None
    if quote is not None:
        return index + 1, None if character == quote else quote, None
    if character in "'\"":
        return index + 1, character, None
    if line.startswith("<<<", index):
        return index + len("<<<"), None, None
    match = (
        _HEREDOC_WORD.match(line, index + len("<<"))
        if line.startswith("<<", index)
        else None
    )
    if match is None:
        return index + 1, None, None
    return match.end(), None, match.group(2)


def _heredoc_delimiters(line: str, quote: str | None) -> tuple[list[str], str | None]:
    """Delimiters of unquoted ``<<`` operators, and the quote open after ``line``.

    A quoted ``<<EOF`` is literal text and a ``<<<`` here-string has no body,
    so neither may hide the lines that follow from the parse.
    """
    delimiters: list[str] = []
    index = 0
    while index < len(line):
        index, quote, delimiter = _scan_step(line, index, quote)
        if delimiter is not None:
            delimiters.append(delimiter)
    return delimiters, quote


def _without_heredoc(command: str) -> str:
    kept: list[str] = []
    pending: list[str] = []
    quote: str | None = None
    for line in command.splitlines():
        if pending:
            if line.strip() == pending[0]:
                pending.pop(0)
            continue
        kept.append(line)
        delimiters, quote = _heredoc_delimiters(line, quote)
        pending.extend(delimiters)
    return "\n".join(kept)


def _lex(command: str) -> list[str]:
    """Split words and shell operators even when operators touch words."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=_PUNCTUATION)
    lexer.whitespace_split = True
    lexer.whitespace = " \t\r"
    lexer.commenters = ""
    return list(lexer)


def tokenizable(command: str) -> bool:
    """Whether ``command`` has balanced quoting and escapes."""
    try:
        _lex(command)
    except ValueError:
        return False
    return True


def _tokens(command: str) -> list[str]:
    try:
        return _lex(command)
    except ValueError:
        return [token.strip("\"'") for token in _FALLBACK_TOKEN.findall(command)]


def _is_separator(token: str) -> bool:
    return (
        bool(token)
        and all(character in _PUNCTUATION for character in token)
        and token not in _REDIRECTIONS
    )


def _without_redirections(tokens: list[str]) -> list[str]:
    """Drop redirection operators, their targets, and an attached fd number."""
    kept: list[str] = []
    target_pending = False
    for token in tokens:
        if target_pending:
            target_pending = False
            continue
        target_pending = token in _REDIRECTIONS
        if not target_pending:
            kept.append(token)
        elif kept and kept[-1].isdigit():
            kept.pop()
    return kept


def _split(tokens: list[str]) -> list[list[str]]:
    segments: list[list[str]] = []
    current: list[str] = []
    for token in _without_redirections(tokens):
        if _is_separator(token):
            if current:
                segments.append(current)
            current = []
        else:
            current.append(token)
    if current:
        segments.append(current)
    return segments


def _strip_assignments(tokens: list[str]) -> list[str]:
    while tokens and "=" in tokens[0] and not tokens[0].startswith("-"):
        tokens.pop(0)
    return tokens


def _split_string_value(option: str) -> str | None:
    """Inline value of an attached ``env -S``/``--split-string=`` option."""
    if option.startswith("--split-string="):
        return option.removeprefix("--split-string=")
    if option.startswith("-S") and len(option) > len("-S"):
        return option[len("-S") :]
    return None


def _drop_options(tokens: list[str], wrapper: _Wrapper) -> list[str]:
    """Drop a wrapper's options and their values; ``env -S`` re-splits its value."""
    while tokens and tokens[0].startswith("-") and tokens[0] != "-":
        option = tokens.pop(0)
        if option == "--":
            break
        inline = _split_string_value(option)
        if inline is not None:
            tokens = [*_tokens(inline), *tokens]
        elif option in _ENV_SPLIT and tokens:
            tokens = [*_tokens(tokens.pop(0)), *tokens]
        elif option in wrapper.valued and tokens:
            tokens.pop(0)
    return tokens


def _unwrap_once(tokens: list[str]) -> list[str] | None:
    wrapper = _WRAPPERS.get(Path(tokens[0]).name.casefold()) if tokens else None
    if wrapper is None:
        return None
    rest = tokens[1:]
    if wrapper.subcommand is not None:
        if not rest or rest[0] != wrapper.subcommand:
            return None
        rest = rest[1:]
    rest = _drop_options(rest, wrapper)
    return _strip_assignments(rest[wrapper.positional :])


def _unwrap(tokens: list[str]) -> list[str]:
    tokens = _strip_assignments(tokens)
    while (unwrapped := _unwrap_once(tokens)) is not None:
        tokens = unwrapped
    return tokens


def _option_width(value: str) -> int:
    """Tokens consumed by one shell option; ``-o``/``-O`` clusters take a value."""
    if value in _LONG_OPTIONS_WITH_ARGUMENT:
        return 2
    if not value.startswith("--") and value[-1] in "oO":
        return 2
    return 1


def _command_string(tokens: list[str]) -> str | None:
    """Return the string a shell runs via ``-c``, including clusters like ``-ec``."""
    has_command_flag = False
    index = 1
    while index < len(tokens):
        value = tokens[index]
        if value == "--":
            index += 1
            break
        if len(value) < 2 or value[0] not in "-+":
            break
        short = value[0] == "-" and not value.startswith("--")
        has_command_flag = has_command_flag or (short and "c" in value[1:])
        index += _option_width(value)
    if has_command_flag and index < len(tokens):
        return tokens[index]
    return None


def _nested_command(tokens: list[str]) -> str | None:
    """Command text a shell ``-c`` or ``eval`` re-parses, if any."""
    program = Path(tokens[0]).name.casefold()
    if program == "eval":
        return " ".join(tokens[1:])
    if program in SHELL_PROGRAMS:
        return _command_string(tokens)
    return None


def shell_segments(command: str) -> list[list[str]]:
    """Simple commands in ``command``, unwrapped, with nested shells expanded."""
    segments = _split(_tokens(_without_heredoc(command)))
    expanded: list[list[str]] = []
    for match in _SUBSTITUTION.finditer(command):
        expanded.extend(shell_segments(match.group(1) or match.group(2) or ""))
    for segment in segments:
        tokens = _unwrap(list(segment))
        if not tokens:
            continue
        nested = _nested_command(tokens)
        if nested is None:
            expanded.append(tokens)
        else:
            expanded.extend(shell_segments(nested))
    return expanded
