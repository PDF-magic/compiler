from pathlib import Path
import tempfile
import unittest

from compiler.formatLocalMarkdown import DEFAULT_COMMIT_TITLE, git, run


class LocalFormatTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / "notes.md"
        self.original = b"* original *italic*\n"
        self.formatted = b"- original _italic_\n"
        self.source.write_bytes(self.original)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "test@example.com")
        git(self.root, "config", "user.name", "Test")
        git(self.root, "add", "--", "notes.md")
        git(self.root, "commit", "-qm", "Initial")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.prompts = []
        self.messages = []

    def apply_steps(self, *answers):
        pending = iter(answers)

        def confirm(prompt):
            self.prompts.append(prompt)
            return next(pending)

        return run(self.source, ask=confirm, emit=self.messages.append)

    def test_rejection_does_not_write_or_stage(self):
        self.apply_steps("no")
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(git(self.root, "diff", "--cached"), b"")
        self.assertIn("-* original *italic*", self.messages[0])

    def test_detects_intervening_edits(self):
        def confirm(_prompt):
            self.source.write_bytes(b"external edit\n")
            return "apply"

        with self.assertRaisesRegex(ValueError, "changed since review"):
            run(self.source, ask=confirm, emit=self.messages.append)
        self.assertEqual(self.source.read_bytes(), b"external edit\n")
        self.assertEqual(git(self.root, "diff", "--cached"), b"")

    def test_explicit_stage_and_commit_default_title(self):
        self.apply_steps("apply", "stage", "", "commit")
        self.assertEqual(self.source.read_bytes(), self.formatted)
        self.assertEqual(git(self.root, "log", "-1", "--format=%s").strip().decode(), DEFAULT_COMMIT_TITLE)
        self.assertIn(f"[{DEFAULT_COMMIT_TITLE}]", self.prompts[2])
        self.assertEqual(git(self.root, "rev-parse", "HEAD^"), self.base)
        self.assertEqual(git(self.root, "status", "--porcelain"), b"")

    def test_can_rename_or_decline_commit(self):
        self.apply_steps("apply", "stage", "My title", "no")
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), self.base)
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only"), b"notes.md\n")
        self.assertNotIn("Created a local commit.", self.messages[-1])

    def test_does_not_stage_when_existing_unrelated_content_is_staged(self):
        (self.root / "unrelated.txt").write_text("existing staged changes\n")
        git(self.root, "add", "--", "unrelated.txt")
        self.apply_steps("apply")
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only"), b"unrelated.txt\n")
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), self.base)
        self.assertEqual(len(self.prompts), 1)

    def test_fallback_writes_only_approved_snapshot_for_untracked_source(self):
        self.source = self.root / "untracked.markdown"
        self.source.write_bytes(self.original)
        self.apply_steps("apply")
        self.assertEqual(self.source.read_bytes(), self.formatted)
        self.assertEqual(git(self.root, "diff", "--cached"), b"")
        self.assertEqual(len(self.prompts), 1)
