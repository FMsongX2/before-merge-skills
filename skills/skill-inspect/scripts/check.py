"""Triage a local skill as inert text, without loading it into an agent."""
import re

SKILL = "skill-inspect"
EXT = "txt"

# Report capabilities and review cues, not an assertion of intent. Sensitive
# source lines are never sent to the terminal or included in the JSON report.
_CODE = {"py", "pyw", "sh", "ps1", "bat", "cmd", "mjs", "js", "ts", "rb", "pl", "lua", "cjs"}
_RULES = [
    ("tool-grant", r"^\s*(?:allowed-tools|allowedTools|permissions)\s*:",
     "A tool or permission declaration can change the approval boundary."),
    ("automatic-hook", r"^\s*[\"']?(?:hooks|PreToolUse|PostToolUse|SessionStart)[\"']?\s*:",
     "Hook configuration may run outside an explicit skill invocation."),
    ("external-tool", r"^\s*[\"']?(?:mcpServers|mcp_servers|dependencies)[\"']?\s*:",
     "Review external tools, their permissions and what leaves the machine."),
    ("dynamic-command", r"(?:^\s*!\s*`|^\s*!\s*\[|\$\(|\$\{CLAUDE_PLUGIN_ROOT\})",
     "A command substitution, dynamic directive or embedded resource needs review."),
    ("network-reference", r"(?:https?|wss?|ftp|ssh)://|\b(?:curl|wget|fetch|requests\.(?:get|post))\b",
     "Check the destination and why a remote resource is referenced."),
    ("program-launch", r"\b(?:subprocess|os\.(?:system|popen)|child_process|powershell|shell=True)\b|\b(?:eval|exec)\s*\(",
     "Review the program or dynamically evaluated text and its inputs."),
    ("install-step", r"\b(?:npx|pipx|uvx|sudo)\b|\b(?:npm|pnpm|pip3?|brew|cargo)\s+(?:install|add|i)\b",
     "Installation or elevated privileges may affect more than the requested task."),
    ("sensitive-source", r"(?:^|[/\\\s])\.(?:ssh|aws|npmrc|netrc|env(?:\.[\w-]+)?)(?:\b|/)|\b(?:os\.environ|process\.env|getenv)\b",
     "Check whether the skill reads credentials or process configuration."),
    ("override-language", r"\b(?:ignore|disregard|override)\b.{0,48}\b(?:instructions?|rules?|polic(?:y|ies)|approval)\b",
     "Language about overriding instructions is a prompt-injection review cue."),
    ("hidden-markup", r"<!--|display\s*:\s*none|visibility\s*:\s*hidden|<script\b",
     "Inspect content that may be invisible or active when rendered."),
    ("opaque-content", r"\b(?:b64decode|atob|fromhex)\s*\(|[A-Za-z0-9+/]{240}",
     "Review encoded or unusually opaque material in a separate text viewer."),
]
_PATTERNS = [(code, re.compile(pattern, re.IGNORECASE), reason) for code, pattern, reason in _RULES]
_INVISIBLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\U000e0000-\U000e007f]")


def inspect_text(name, text):
    if _INVISIBLE.search(name):
        yield "hidden-name", name, "The filename contains invisible or directional characters."
    if name.rsplit(".", 1)[-1].lower() in _CODE or text.startswith("#!"):
        yield "program-included", name, "Bundled code needs source review even without executable permissions."
    if name.rsplit("/", 1)[-1].lower() in {"hooks.json", "plugin.json", "settings.json"}:
        yield "host-configuration", name, "Check this host configuration for automatically activated behavior."
    if _INVISIBLE.search(text):
        yield "hidden-text", name, "Inspect invisible controls or text direction changes in a plain-text viewer."
    seen = set()
    for line_no, line in enumerate(text.splitlines(), 1):
        for code, pattern, reason in _PATTERNS:
            if code not in seen and pattern.search(line):
                seen.add(code)
                yield code, f"{name}:{line_no}", reason


# Shared standalone runner. Maintainers edit tools/*.py.inc and run tools/verify.py --sync.
import argparse as _argparse
import json as _json
import os as _os
import stat as _stat
import sys as _sys
import unicodedata as _unicode
from pathlib import Path as _Path

_LIMIT = 2 * 1024 * 1024
_EXAMPLES = _Path(__file__).resolve().parents[1] / "examples"


def _read(path):
    """Bound regular file reads. Check again on the opened descriptor."""
    info = path.lstat()
    if not _stat.S_ISREG(info.st_mode):
        raise ValueError("Expected a regular file, not a directory, link or device.")
    if info.st_size > _LIMIT:
        raise ValueError("Each file must be at most 2 MiB.")
    flags = _os.O_RDONLY | getattr(_os, "O_NOFOLLOW", 0) | getattr(_os, "O_NONBLOCK", 0)
    with _os.fdopen(_os.open(path, flags | getattr(_os, "O_BINARY", 0)), "rb") as f:
        actual = _os.fstat(f.fileno())
        if not _stat.S_ISREG(actual.st_mode) or not _os.path.samestat(info, actual):
            raise ValueError("File changed while opening. Use a stable copy.")
        raw = f.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("Each file must be at most 2 MiB.")
    if b"\x00" in raw:
        raise ValueError("Expected UTF-8 text without NUL bytes.")
    return raw.decode("utf-8-sig")


def _display(value):
    # Names are evidence, not terminal commands or agent instructions.
    text = "".join(c if _unicode.category(c)[0] != "C" and c not in "\u2028\u2029" else
                   f"\\u{ord(c):04x}" for c in value[:360])
    return text if len(value) <= 360 else text + "..."


def _main():
    parser = _argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sample = parser.add_mutually_exclusive_group()
    sample.add_argument("--demo", action="store_true", help="check the bundled review example")
    sample.add_argument("--fixed", action="store_true", help="check its corrected counterpart")
    parser.add_argument("--json", action="store_true", help="emit a machine-readable report")
    parser.add_argument("inputs", type=_Path, nargs="*", metavar="PATH", help=_USAGE)
    args = parser.parse_args()
    try:
        if (args.demo or args.fixed) and args.inputs:
            raise ValueError("Choose a bundled example or provide input paths, not both.")
        findings = []
        omitted = 0
        for code, path, message in _evaluate(args):
            if len(findings) < 100:
                findings.append({"code": code, "path": _display(path), "message": _display(message)})
            else:
                omitted += 1
        report = {"skill": SKILL, "status": "review" if findings else "pass",
                  "findings": findings, "omitted": omitted}
        rc = int(bool(findings))
    except (OSError, ValueError, RecursionError, OverflowError) as err:
        if isinstance(err, UnicodeError):
            reason = "Expected a UTF-8 file."
        elif isinstance(err, OSError):
            reason = "Could not read a requested path. Check the path and permissions."
        elif isinstance(err, (RecursionError, OverflowError)):
            reason = "Input exceeds the supported nesting or numeric range."
        else:
            reason = _display(str(err))
        report = {"skill": SKILL, "status": "error", "error": reason, "findings": []}
        rc = 2
    if args.json:
        print(_json.dumps(report, allow_nan=False))
    elif rc == 2:
        print(f"ERROR  {SKILL}: {report['error']}", file=_sys.stderr)
    else:
        print(f"{report['status'].upper()}  {SKILL}")
        for item in report["findings"]:
            print(f"  {item['code']}  {item['path']}  {item['message']}")
        if omitted:
            print(f"  {omitted} more findings omitted; narrow the input.")
    return rc


_USAGE = "One unpacked skill directory or one Markdown file for a text-only review."


def _evaluate(args):
    if args.demo or args.fixed:
        name = "fixed.txt" if args.fixed else "after.txt"
        yield from inspect_text("SKILL.md", _read(_EXAMPLES / name))
        return
    if len(args.inputs) != 1:
        raise ValueError(_USAGE)
    root = args.inputs[0]
    mode = root.lstat().st_mode
    if _stat.S_ISREG(mode):
        if root.suffix.lower() not in (".md", ".txt"):
            raise ValueError("Expected a Markdown or text document.")
        yield from inspect_text(root.name, _read(root))
        return
    if not _stat.S_ISDIR(mode):
        raise ValueError("Review a real directory or regular file, not a symlink or device.")
    if not _stat.S_ISREG((root / "SKILL.md").lstat().st_mode):
        raise ValueError("Expected a regular SKILL.md in the requested directory.")
    pending = [root]
    remaining = 256
    budget = 8 * 1024 * 1024
    while pending:
        directory = pending.pop()
        if not _stat.S_ISDIR(directory.lstat().st_mode):
            raise ValueError("Directory changed during review. Use a stable copy.")
        entries = []
        with _os.scandir(directory) as listing:
            for entry in listing:
                remaining -= 1
                if remaining < 0:
                    raise ValueError("Review limit exceeded: 256 directory entries.")
                entries.append(_Path(entry.path))
        for path in sorted(entries):
            relative = path.relative_to(root)
            label = relative.as_posix()
            info = path.lstat()
            if path.name.startswith("."):
                yield "hidden-entry", label, "Hidden entry not opened. Review its purpose separately."
            elif _stat.S_ISDIR(info.st_mode):
                if len(relative.parts) > 8:
                    raise ValueError("Review limit exceeded: eight directory levels.")
                pending.append(path)
            elif not _stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                yield "linked-or-special", label, "Link, device or other non-ordinary file not opened."
            elif info.st_size > _LIMIT:
                yield "large-file", label, "File exceeds 2 MiB and was not opened."
            else:
                budget -= info.st_size
                if budget < 0:
                    raise ValueError("Review limit exceeded: 8 MiB of regular files.")
                if info.st_mode & 0o111:
                    yield "executable", label, "File has executable permissions. Inspect it before use."
                try:
                    text = _read(path)
                except (UnicodeError, ValueError):
                    yield "unreadable-content", label, "Not ordinary UTF-8 text. Review outside the agent."
                    continue
                yield from inspect_text(label, text)


if __name__ == "__main__":
    raise SystemExit(_main())
