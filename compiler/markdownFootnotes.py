"""Extract document-level Markdown footnotes without modifying the source."""

from __future__ import annotations

import re


NOTE = re.compile(r"^\[\^([^\]]+)\]:[ \t]*(.*)$")


def advance_code_fence(line: str, active: str | None) -> tuple[str | None, bool]:
    """Track Markdown backtick/tilde fences, including longer closing markers."""
    match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
    if match is None:
        return active, False
    marker, remainder = match.groups()
    if active is None:
        if marker.startswith("`") and "`" in remainder:
            return None, False
        return marker, True
    if marker[0] == active[0] and len(marker) >= len(active) and not remainder.strip():
        return None, True
    return active, False


def extract_footnotes(
    markdown: str, definition: re.Pattern[str] = NOTE
) -> tuple[str, dict[str, str]]:
    """Collect inline and indented note bodies, preserving body separators.

    A marker may end at the colon. One or more indented lines (including
    tabs) continue the note; blank lines are consumed only when followed by
    a continuation. Definitions inside fenced code remain literal.
    """
    notes: dict[str, str] = {}
    body: list[str] = []
    lines = markdown.splitlines()
    index = 0
    fence_marker: str | None = None

    while index < len(lines):
        line = lines[index]
        fence_marker, boundary = advance_code_fence(line, fence_marker)
        match = definition.match(line) if not boundary and fence_marker is None else None
        if match is None:
            body.append(line)
            index += 1
            continue

        key, first = match.groups()
        parts = [first.strip()] if first.strip() else []
        index += 1
        while index < len(lines):
            continuation = index
            while continuation < len(lines) and not lines[continuation].strip():
                continuation += 1
            if continuation == len(lines):
                break
            next_line = lines[continuation]
            if not next_line.startswith((" ", "\t")):
                break
            parts.append(next_line.strip())
            index = continuation + 1
        notes[key] = " ".join(parts)

    return "\n".join(body), notes
