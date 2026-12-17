"""Review and optionally apply Markdown formatting on this computer.

Run with python -m compiler.formatLocalMarkdown PATH. The browser never calls
this module or receives local Git access.
"""

from __future__ import annotations

import argparse
import difflib
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from .markdownFormatter import format_markdown


DEFAULT_COMMIT_TITLE = "PDF Magic autoformatter"


def git(root: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "--literal-pathspecs", "-C", str(root), *args],
        capture_output=True,
        check=True,
    )
    return result.stdout


def git_candidate(source: Path) -> tuple[Path, str, bytes] | None:
    """Return a tracked clean source in a worktree with no staged changes."""
    try:
        top = git(source.parent, "rev-parse", "--show-toplevel")
        root = Path(os.fsdecode(top.rstrip(b"\n")))
        relative = source.relative_to(root).as_posix()
        head = git(root, "rev-parse", "HEAD")
        git(root, "diff", "--cached", "--quiet", "HEAD", "--")
        git(root, "ls-files", "--error-unmatch", "--", relative)
        git(root, "diff", "--quiet", "--", relative)
        return root, relative, head
    except (ValueError, FileNotFoundError, subprocess.CalledProcessError):
        return None


def replace_source(source: Path, before: bytes, after: bytes) -> None:
    source_stat = source.lstat()
    if not stat.S_ISREG(source_stat.st_mode) or source_stat.st_nlink != 1:
        raise ValueError("Select a regular source file without symbolic or hard links.")
    if source.read_bytes() != before:
        raise ValueError("The source changed since review. Review the new version before retrying.")
    descriptor, temporary = tempfile.mkstemp(prefix=".pdf-magic-format-", dir=source.parent)
    temp = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        temp.chmod(stat.S_IMODE(source_stat.st_mode))
        current = source.lstat()
        if (current.st_dev, current.st_ino) != (source_stat.st_dev, source_stat.st_ino) or source.read_bytes() != before:
            raise ValueError("The source changed since review. Review the new version before retrying.")
        os.replace(temp, source)
    finally:
        temp.unlink(missing_ok=True)


def safe_diff(before: str, after: str) -> str:
    # Treat a document's terminal control characters as literal text.
    def escape(line: str) -> str:
        return "".join(char if char.isprintable() or char in "\t\n" else repr(char)[1:-1] for char in line)

    lines = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile="original", tofile="formatted", lineterm="\n",
    )
    return "".join(escape(line) if line.endswith("\n") else escape(line) + "\n" for line in lines)


def run(source: Path, *, ask=input, emit=print) -> int:
    source = source.expanduser().absolute()
    if source.suffix.lower() not in {".md", ".markdown"} or source.is_symlink():
        raise ValueError("Select a regular .md or .markdown file.")
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Select a regular .md or .markdown file.")
    before = source.read_bytes()
    original = before.decode("utf-8")
    bom = "\ufeff" if original.startswith("\ufeff") else ""
    formatted = bom + format_markdown(original.removeprefix("\ufeff"))
    after = formatted.encode("utf-8")
    if before == after:
        emit("No formatting changes needed.")
        return 0

    candidate = git_candidate(source)
    emit(safe_diff(original, formatted))
    if ask("Type 'apply' to save this diff to the original source: ").strip() != "apply":
        emit("Not applied. The source was not changed.")
        return 0
    replace_source(source, before, after)
    emit("Approved formatting saved.")

    if candidate is None:
        emit("Git staging unavailable: the source wasn't a clean tracked file or the index already had changes.")
        return 0
    root, relative, head = candidate
    if ask("Type 'stage' to stage only the approved changes: ").strip() != "stage":
        return 0
    if (source.read_bytes() != after or git(root, "rev-parse", "HEAD") != head
            or git(root, "diff", "--cached", "--name-only", "-z")):
        raise ValueError("Source, HEAD or staging changed after review; nothing more was staged.")
    git(root, "add", "--", relative)
    staged = git(root, "diff", "--cached", "--name-only", "-z")
    staged_path = os.fsencode(relative) + b"\0"
    if not staged:
        emit("Git found no staged change to commit.")
        return 0
    if staged != staged_path or git(root, "diff", "--", relative):
        raise ValueError("Staging no longer matches the review. Inspect the index manually; no commit was made.")
    diff_options = ("diff", "--cached", "--no-ext-diff", "--no-textconv", "--", relative)
    staged_diff = git(root, *diff_options)
    emit("Staged diff:")
    emit("".join(char if char.isprintable() or char in "\t\n" else repr(char)[1:-1]
                 for char in staged_diff.decode("utf-8", "replace")))
    title = ask(f"Commit title [{DEFAULT_COMMIT_TITLE}]: ").strip() or DEFAULT_COMMIT_TITLE
    if ask("Type 'commit' to create this local commit: ").strip() != "commit":
        emit("Left changes staged. No commit was made.")
        return 0
    if (git(root, "rev-parse", "HEAD") != head
            or git(root, "diff", "--cached", "--name-only", "-z") != staged_path
            or git(root, *diff_options) != staged_diff):
        raise ValueError("The staged content changed after review; no commit was made.")
    git(root, "commit", "-m", title)
    emit("Created a local commit. Nothing was pushed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Local Markdown file to review")
    args = parser.parse_args()
    try:
        return run(args.source)
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Only already approved steps were applied.", file=sys.stderr)
    except subprocess.CalledProcessError as exc:
        print(f"Git could not complete the approved step (exit {exc.returncode}). Inspect git status.", file=sys.stderr)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
