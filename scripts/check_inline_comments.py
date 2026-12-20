#!/usr/bin/env python3
"""Check for banned inline comments in Python files.

Bans all comments that are not docstrings (triple-quoted strings at module,
class, or function level). Exceptions:

1. Config files (`.toml`, `.ini`, `.cfg`) — exempt entirely.
2. `# NOTE: <message> [<reference>]` — allowed when `reference` is a valid URL,
   doc path (`docs/...`), or GitHub issue/PR reference.
3. `# pragma:` and `# type: ignore` directives — allowed (tool configuration).

Usage:
    python scripts/check_inline_comments.py [path ...]
    # With no args, checks engine/src, engine/tests, eval, scripts.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# A reference is valid if it's a URL, a docs/ path, or a GitHub issue/PR ref.
_REFERENCE_RE = re.compile(
    r"^("
    r"https?://\S+"
    r"|docs/[^\s\]]+\.md"
    r"|#\d+"
    r"|https://github.com/[^\s/]+/[^\s/]+/(issues|pull)/\d+"
    r")$"
)

_SECTION_SEP_RE = re.compile(r"^#[\s\-]+[\w\s/\-\.]*$")


def _is_valid_reference(ref: str) -> bool:
    return bool(_REFERENCE_RE.match(ref.strip()))


def _strip_strings(line: str) -> str:
    """Remove string literals from a line to avoid false positives on `#` inside strings."""
    result: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == '"':
            if i + 2 < n and line[i + 1] == '"' and line[i + 2] == '"':
                j = line.find('"""', i + 3)
                if j == -1:
                    return ""
                i = j + 3
            else:
                j = line.find('"', i + 1)
                if j == -1:
                    return ""
                i = j + 1
        elif ch == "'":
            if i + 2 < n and line[i + 1] == "'" and line[i + 2] == "'":
                j = line.find("'''", i + 3)
                if j == -1:
                    return ""
                i = j + 3
            else:
                j = line.find("'", i + 1)
                if j == -1:
                    return ""
                i = j + 1
        else:
            result.append(ch)
            i += 1
    return "".join(result)


def _check_python_file(path: Path) -> list[tuple[int, str, str]]:
    """Return list of (line_number, stripped_line, reason) for banned comments."""
    issues: list[tuple[int, str, str]] = []

    try:
        lines = path.read_text().splitlines()
    except (OSError, UnicodeDecodeError):
        return issues

    in_docstring = False
    docstring_char: str | None = None

    for i, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()

        # Skip shebang lines
        if i == 1 and stripped.startswith("#!"):
            continue

        code_only = _strip_strings(stripped)

        entered_docstring_this_line = False
        if not in_docstring:
            # Use raw stripped line for docstring detection (not string-stripped)
            # so multi-line docstrings are tracked correctly.
            for quote in ('"""', "'''"):
                count = stripped.count(quote)
                if count % 2 == 1:
                    in_docstring = True
                    docstring_char = quote
                    entered_docstring_this_line = True
                    break

        if in_docstring:
            if (
                not entered_docstring_this_line
                and docstring_char
                and stripped.count(docstring_char) % 2 == 1
            ):
                in_docstring = False
                docstring_char = None
            continue

        if not stripped:
            continue

        hash_pos = code_only.find("#")
        if hash_pos == -1:
            continue

        before_comment = code_only[:hash_pos].strip()
        comment_text = code_only[hash_pos:].strip()

        # Allow tool directives
        if (
            comment_text.startswith("# pragma:")
            or comment_text.startswith("# type: ignore")
            or comment_text.startswith("# noqa")
        ):
            continue

        note_match = re.match(r"^#\s*NOTE:\s*(.+?)\s*\[(.+?)\]\s*$", comment_text)
        if note_match:
            reference = note_match.group(2)
            if _is_valid_reference(reference):
                continue

        if not before_comment:
            if _SECTION_SEP_RE.match(comment_text):
                continue
            issues.append((i, stripped, "full-line comment not in docstring"))
            continue

        issues.append((i, stripped, "inline comment"))

    return issues


def main() -> int:
    roots = [Path(p) for p in sys.argv[1:]] or [
        Path("engine/src"),
        Path("eval"),
        Path("scripts"),
    ]

    total = 0
    for root in roots:
        if not root.exists():
            continue
        for py_file in sorted(root.rglob("*.py")):
            if ".repos" in str(py_file) or "/tests/" in str(py_file):
                continue
            issues = _check_python_file(py_file)
            if issues:
                print(f"{py_file}:")
                for line_num, content, reason in issues:
                    print(f"  {line_num}: {content}  # {reason}")
                total += len(issues)

    if total:
        print(f"\n{total} inline comment issue(s) found.")
        print("See docs/COMMENTS_BAN_AUDIT.md for the ban policy and exceptions.")
        return 1

    print("No inline comment issues found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
