"""Recognize leading, backtick-fenced document metadata without parsing YAML."""

from __future__ import annotations

import re

from compiler.markdownFootnotes import advance_code_fence

_METADATA_KEYS = {
    "title", "means", "date", "addressee", "author", "subject",
    "subtitle", "keywords", "recipient", "sender", "reference",
}
_FIELD = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(?:[ \t].*|)$")
_OPEN = re.compile(r"^ {0,3}(`{3,})[ \t]*(?:ya?ml)?[ \t]*$", re.I)


def omit_fenced_frontmatter(markdown: str) -> str:
    """Omit only a closed leading metadata block; preserve all other source."""
    lines = markdown.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.strip()), len(lines))
    if start == len(lines):
        return markdown
    opening = _OPEN.fullmatch(lines[start].rstrip("\r\n").removeprefix("\ufeff"))
    if not opening:
        return markdown
    active = opening.group(1)
    keys = set()
    for index in range(start + 1, len(lines)):
        line = lines[index].rstrip("\r\n")
        active, boundary = advance_code_fence(line, active)
        if boundary and active is None:
            return "".join(lines[index + 1:]) if len(keys) >= 2 else markdown
        if not line.strip():
            continue
        # Indented values (including YAML block scalars) belong to the last field.
        if line.startswith((" ", "\t")) and keys:
            continue
        field = _FIELD.fullmatch(line)
        if not field or field.group(1).lower() not in _METADATA_KEYS:
            return markdown
        keys.add(field.group(1).lower())
    return markdown
