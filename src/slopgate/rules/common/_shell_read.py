"""Common Slopgate runtime rules."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from typing_extensions import override
from slopgate.constants import (
    ASK,
    DENY,
    PERMISSION_REQUEST,
    PRE_TOOL_USE,
    METADATA_PATH,
)
from slopgate.models import RuleFinding, Severity
from slopgate.rules.base import Rule, is_rule_enabled
from slopgate.util.path_filters import is_third_party_or_virtualenv_path
from slopgate.util.payloads import (
    is_read_only_tool_use,
    is_shell_tool,
    sed_effects,
)

from ._shell_safe_read import is_safe_read_shell_command, shell_tokens
from .protected_match import path_matches_any
from .skill_authoring import assess_skill_authoring

if TYPE_CHECKING:
    from slopgate.context import HookContext

GIT_NO_VERIFY_SHORTCUT = "-n (shorthand for --no-verify)"
SED_EXECUTION_MESSAGE = (
    "sed runs a shell command here (`e` or the `s///e` flag), so its file effects "
    "cannot be checked against protected paths. Approve it in the host prompt if "
    "offered, or use a command whose targets are explicit."
)


MUTATION_GATED_CONTEXT_HEADINGS: tuple[str, ...] = ("## Before Stopping",)
MARKDOWN_FENCE_MARKERS: tuple[str, ...] = ("```", "~~~")


def _drop_context_sections(content: str, headings: Sequence[str]) -> str:
    """Drop level-2 markdown sections whose heading matches *headings*.

    Lines inside fenced code blocks are never headings, so shell comments
    like ``# run this`` cannot end or start a dropped section.
    """
    if not headings:
        return content
    targets = {heading.strip() for heading in headings}
    kept: list[str] = []
    dropping = False
    in_fence = False
    for line in content.splitlines():
        if line.lstrip().startswith(MARKDOWN_FENCE_MARKERS):
            in_fence = not in_fence
        elif not in_fence and line.startswith(("# ", "## ")):
            dropping = line.strip() in targets
            if dropping:
                continue
        if not dropping:
            kept.append(line)
    return "\n".join(kept).strip()


def read_context_fragment(
    root: Path, relative: str, *, drop_headings: Sequence[str] = ()
) -> str | None:
    """Read a prompt context file and return its fragment, or None to skip."""
    path = root / relative
    if not path.exists():
        return None
    try:
        content = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    content = _drop_context_sections(content, drop_headings)
    return f"## {relative}\n{content}" if content else None


class PromptContextRule(Rule):
    rule_id: str = "BUILTIN-INJECT-PROMPT"
    title: str = "Inject prompt context"
    events: tuple[str, ...] = ("UserPromptSubmit",)

    @override
    def evaluate(self, ctx: "HookContext") -> list[RuleFinding]:
        if not is_rule_enabled(ctx, self.rule_id):
            return []
        drop_headings: Sequence[str] = MUTATION_GATED_CONTEXT_HEADINGS
        if ctx.state.has_session_mutation(ctx.session_id):
            drop_headings = ()
        fragments = [
            frag
            for relative in ctx.config.prompt_context_files
            if (
                frag := read_context_fragment(
                    ctx.config.root, relative, drop_headings=drop_headings
                )
            )
            is not None
        ]
        if not fragments:
            return []
        return [
            RuleFinding(
                rule_id=self.rule_id,
                title=self.title,
                severity=Severity.LOW,
                additional_context="\n\n".join(fragments),
                metadata={"source_files": ctx.config.prompt_context_files},
            )
        ]


def find_read_target(
    paths: list[str],
    exempt: tuple[str, ...],
) -> str | None:
    """Return the candidate read path, or None if exempt."""
    target = None
    for path_value in paths:
        if any(path_value.lower().endswith(s) for s in exempt):
            return None
        target = path_value
    return target


def is_large_file(path_str: str, threshold: int) -> bool:
    try:
        return Path(path_str).stat().st_size > threshold
    except OSError:
        return False


class FullFileReadRule(Rule):
    rule_id: str = "BUILTIN-ENFORCE-FULL-READ"
    title: str = "Enforce full file read"
    events: tuple[str, ...] = (PRE_TOOL_USE, PERMISSION_REQUEST)

    EXEMPT_SUFFIXES: tuple[str, ...] = (
        ".md",
        ".json",
        ".jsonl",
        ".yaml",
        ".yml",
        ".txt",
        ".log",
        ".csv",
    )
    LARGE_FILE_BYTES: int = 40_000

    @staticmethod
    def _normalize_read_path(ctx: "HookContext", target: str) -> str:
        path = Path(target)
        if not path.is_absolute():
            path = ctx.cwd / path
        return str(path.resolve(strict=False))

    @staticmethod
    def _is_full_read(tool_input: Mapping[str, object]) -> bool:
        return "offset" not in tool_input and "limit" not in tool_input

    @override
    def evaluate(self, ctx: "HookContext") -> list[RuleFinding]:
        if not is_rule_enabled(ctx, self.rule_id):
            return []
        if ctx.tool_name != "Read":
            return []
        target = find_read_target(ctx.candidate_paths, self.EXEMPT_SUFFIXES)
        if target is None:
            return []
        if is_third_party_or_virtualenv_path(target):
            return []
        normalized_target = self._normalize_read_path(ctx, target)
        if self._is_full_read(ctx.tool_input):
            ctx.state.record_full_read(ctx.session_id, normalized_target)
            return []
        if ctx.state.has_full_read(ctx.session_id, normalized_target):
            return []
        if is_large_file(normalized_target, self.LARGE_FILE_BYTES):
            return []
        msg = (
            f"Please read `{target}` in full first "
            f"(no offset/limit). Partial reads are blocked "
            f"for initial inspection."
        )
        return [
            RuleFinding(
                rule_id=self.rule_id,
                title=self.title,
                severity=Severity.MEDIUM,
                decision=DENY,
                message=msg,
                metadata={METADATA_PATH: normalized_target, "target": "tool_input"},
            )
        ]


def is_safe_bash_read(tool_name: str | None, bash_command: str | None) -> bool:
    return (
        tool_name is not None
        and is_shell_tool(tool_name)
        and bash_command is not None
        and is_safe_read_shell_command(bash_command, reject_find_mutation=True)
    )


def _is_sed_transform(tool_name: str | None, bash_command: str | None) -> bool:
    if tool_name is None or bash_command is None or not is_shell_tool(tool_name):
        return False
    tokens = shell_tokens(bash_command)
    is_sed = bool(tokens) and Path(tokens[0].strip("\"'")).name.lower() == "sed"
    return is_sed and (not is_safe_bash_read(tool_name, bash_command))


def find_matched_protected_path(
    candidate_paths: list[str],
    patterns: list[str],
    skill_exempt: frozenset[str] = frozenset(),
) -> str | None:
    for path_value in candidate_paths:
        if path_matches_any(path_value, patterns, skill_exempt):
            return path_value
    return None


def _is_makefile_path(path_value: str) -> bool:
    normalized = path_value.replace("\\", "/").rstrip("/")
    return normalized.rsplit("/", 1)[-1] == "Makefile"


def _is_makefile_target_execution(
    tool_name: str | None, bash_command: str | None
) -> bool:
    if tool_name is None or bash_command is None or not is_shell_tool(tool_name):
        return False
    tokens = shell_tokens(bash_command)
    return bool(tokens) and Path(tokens[0]).name == "make"


def _protected_path_decision(matched_path: str) -> str:
    if _is_makefile_path(matched_path):
        return "ask"
    return DENY


def _drop_permission_request_reviews(
    ctx: "HookContext", findings: Sequence[RuleFinding]
) -> list[RuleFinding]:
    """Review findings abstain on PermissionRequest so the native prompt proceeds."""
    if ctx.event_name != PERMISSION_REQUEST:
        return list(findings)
    return [finding for finding in findings if finding.decision != ASK]


def _sed_execution_findings(ctx: "HookContext", rule: Rule) -> list[RuleFinding]:
    """Fail closed when sed runs commands whose file effects cannot be read."""
    command = ctx.shell_command
    if not command or not is_shell_tool(ctx.tool_name):
        return []
    if not sed_effects(shell_tokens(command)).executes:
        return []
    return [
        RuleFinding(
            rule_id=rule.rule_id,
            title=rule.title,
            severity=Severity.HIGH,
            decision=ASK,
            message=SED_EXECUTION_MESSAGE,
        )
    ]


class ProtectedPathsRule(Rule):
    rule_id: str = "BUILTIN-PROTECTED-PATHS"
    title: str = "Protected paths"
    events: tuple[str, ...] = (PRE_TOOL_USE, PERMISSION_REQUEST)

    @override
    def evaluate(self, ctx: "HookContext") -> list[RuleFinding]:
        if not is_rule_enabled(ctx, self.rule_id):
            return []
        if is_read_only_tool_use(ctx):
            return []
        assessment = assess_skill_authoring(ctx)
        reviews = [*assessment.findings, *_sed_execution_findings(ctx, self)]
        return [
            *_drop_permission_request_reviews(ctx, reviews),
            *self._protected_findings(ctx, assessment.exempt_paths),
        ]

    def _protected_findings(
        self, ctx: "HookContext", skill_exempt: frozenset[str]
    ) -> list[RuleFinding]:
        patterns = ctx.config.protected_paths
        if not patterns:
            return []
        if not ctx.mutating and not _is_sed_transform(
            ctx.tool_name,
            ctx.shell_command,
        ):
            return []
        matched_path = find_matched_protected_path(
            ctx.candidate_paths, patterns, skill_exempt
        )
        if matched_path is None:
            return []
        if is_safe_bash_read(ctx.tool_name, ctx.shell_command):
            return []
        if _is_makefile_path(matched_path) and _is_makefile_target_execution(
            ctx.tool_name,
            ctx.shell_command,
        ):
            return []
        return [self._finding_for(matched_path)]

    def _finding_for(self, matched_path: str) -> RuleFinding:
        decision = _protected_path_decision(matched_path)
        message = (
            f"Protected path matched: {matched_path}. "
            "Read-only inspection and `make <target>` execution are allowed for "
            "Makefiles; content changes require explicit approval."
            if decision == "ask"
            else (
                f"Protected path matched: {matched_path}. "
                f"Modify configuration only with explicit "
                f"approval or move the check into config.json."
            )
        )
        return RuleFinding(
            rule_id=self.rule_id,
            title=self.title,
            severity=Severity.HIGH,
            decision=decision,
            message=message,
            metadata={METADATA_PATH: matched_path},
        )
