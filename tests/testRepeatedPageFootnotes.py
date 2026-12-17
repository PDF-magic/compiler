from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from compiler.configuredRenderer import ConfiguredPdfRenderer
from compiler.typographyRenderer import TypographyPdfRenderer
from pdfCompiler import PdfRenderer


class RepeatedPageFootnoteTests(unittest.TestCase):
    renderers = (PdfRenderer, ConfiguredPdfRenderer, TypographyPdfRenderer)

    def check_render(self, renderer_class, definition, mode="reuse"):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        source = Path(work.name) / "source.md"
        output = source.with_suffix(".pdf")
        source.write_text(
            "First citation.[^source]\n\n[[pagebreak]]\n\n"
            "Later citation.[^source]\n\n" + definition, encoding="utf-8",
        )
        renderer = renderer_class(source, output, repeated_footnotes=mode)
        return renderer.build(), output

    def test_reuse_prints_once_and_both_superscripts_link_to_first_definition(self):
        for renderer in self.renderers:
            with self.subTest(renderer=renderer.__name__):
                (pages, notes, extra), output = self.check_render(
                    renderer, "[^source]: Unique source citation.\n",
                )
                self.assertEqual((pages, notes, extra), (2, 1, 0))
                with pymupdf.open(output) as pdf:
                    first, second = (page.get_text() for page in pdf)
                    self.assertIn("Unique source citation.", first)
                    self.assertNotIn("Unique source citation.", second)
                    self.assertIn("First citation.1", first.replace("\n", ""))
                    self.assertIn("Later citation.1", second.replace("\n", ""))
                    targets = []
                    for page in pdf:
                        link, = page.get_links()
                        self.assertEqual(link["kind"], pymupdf.LINK_GOTO)
                        targets.append((link["page"], link["to"]))
                    self.assertEqual(targets[0], targets[1])
                    self.assertEqual(targets[0][0], 0)

    def test_reused_long_definition_continues_without_restarting(self):
        definition = "[^source]: Unique beginning. " + "Continuing citation. " * 160 + "Unique ending.\n"
        for renderer in self.renderers:
            with self.subTest(renderer=renderer.__name__):
                (pages, notes, _extra), output = self.check_render(renderer, definition)
                self.assertEqual(notes, 1)
                self.assertGreater(pages, 1)
                with pymupdf.open(output) as pdf:
                    self.assertNotIn("Unique ending.", pdf[0].get_text())
                    joined = "\n".join(page.get_text() for page in pdf)
                    self.assertEqual(joined.count("Unique beginning."), 1)
                    self.assertEqual(joined.count("Unique ending."), 1)
                    self.assertEqual([pdf[index].get_links()[0]["page"] for index in (0, 1)], [0, 0])

    def test_full_and_supra_still_assign_later_note_numbers(self):
        for mode, expected in (("full", "Unique source citation."), ("supra", "Id.")):
            with self.subTest(mode=mode):
                (_pages, notes, _extra), output = self.check_render(
                    TypographyPdfRenderer, "[^source]: Unique source citation.\n", mode,
                )
                self.assertEqual(notes, 2)
                with pymupdf.open(output) as pdf:
                    self.assertIn("Later citation.2", pdf[1].get_text().replace("\n", ""))
                    self.assertIn(expected, pdf[1].get_text())
