"""Regression checks for document-level multiline Markdown footnotes."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from docx import Document
from pdfCompiler import PdfRenderer, extract_footnotes
from compiler.wordExport import build_word_document


class MultilineFootnoteTests(unittest.TestCase):
    def test_marker_only_and_inline_definitions(self):
        body, notes = extract_footnotes(
            "Alpha.[^a] Beta.[^b] Gamma.[^c]\n\n"
            "[^a]:\n  First part.\n    Second part.\n\tThird part.\n"
            "[^b]: Inline first.\n  Inline continuation.\n"
            "[^c]: Single line.\n"
        )
        self.assertEqual(body.strip(), "Alpha.[^a] Beta.[^b] Gamma.[^c]")
        self.assertEqual(notes, {
            "a": "First part. Second part. Third part.",
            "b": "Inline first. Inline continuation.",
            "c": "Single line.",
        })

    def test_blank_lines_between_continuations_and_body(self):
        body, notes = extract_footnotes(
            "Before.[^a]\n\n[^a]:\n\n  First.\n\n"
            "    Second.\n\nAfter.\n\nAnother paragraph."
        )
        self.assertEqual(body, "Before.[^a]\n\n\nAfter.\n\nAnother paragraph.")
        self.assertEqual(notes, {"a": "First. Second."})

    def test_fenced_examples_are_not_definitions(self):
        example = "```markdown\n[^fake]:\n    Literal example.\n```"
        body, notes = extract_footnotes(
            example + "\n\nReal.[^real]\n\n[^real]:\n  Actual note."
        )
        self.assertIn(example, body)
        self.assertEqual(notes, {"real": "Actual note."})

    def test_pdf_builds_with_multiline_and_single_line_notes(self):
        markdown = (
            "Alpha.[^a] Beta.[^b]\n\n"
            "[^a]:\n  First part.\n  Second part.\n"
            "[^b]: Single line."
        )
        with TemporaryDirectory() as directory:
            source = Path(directory) / "document.md"
            output = Path(directory) / "output.pdf"
            source.write_text(markdown, encoding="utf-8")
            renderer = PdfRenderer(source, output)
            self.assertEqual(renderer.note_defs, {
                "a": "First part. Second part.", "b": "Single line."
            })
            self.assertEqual(renderer.nums, {"a": 1, "b": 2})
            self.assertEqual(renderer.build()[1], 2)
            self.assertTrue(output.is_file())

    def test_word_exports_keep_continuations_in_the_note(self):
        markdown = (
            "Alpha.[^a] Beta.[^b]\n\n"
            "[^a]:\n  First part.\n\n\tSecond part.\n"
            "[^b]: Single line.\n\nAfter."
        )
        for profile in ("court_docx", "federal_register_docx"):
            with self.subTest(profile=profile):
                payload = build_word_document(markdown, profile=profile)
                paragraphs = [p.text for p in Document(BytesIO(payload)).paragraphs]
                self.assertIn("1. First part. Second part.", paragraphs)
                self.assertIn("2. Single line.", paragraphs)
                self.assertIn("After.", paragraphs)
                self.assertNotIn("First part.", paragraphs)
                self.assertNotIn("Second part.", paragraphs)


if __name__ == "__main__":
    unittest.main()
