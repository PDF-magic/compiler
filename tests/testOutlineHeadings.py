from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from compiler.configuredRenderer import ConfiguredPdfRenderer
from compiler.firstPageLayout import FirstPagePdfRenderer
from pdfCompiler import PdfRenderer


class OutlineHeadingTests(unittest.TestCase):
    def test_h1_is_an_unnumbered_bookmark_and_visible_toc_entry(self):
        from compiler.configuredRenderer import LetterSettings

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "document.md"
            source.write_text("# Document Title\n\n## First\n\nSee *supra* § I.\n\n# Another Title\n\nText.", encoding="utf-8")
            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer, FirstPagePdfRenderer):
                with self.subTest(renderer=renderer_class.__name__):
                    output = root / "output.pdf"
                    kwargs = {} if renderer_class is PdfRenderer else {"settings": LetterSettings(include_toc=True)}
                    renderer = renderer_class(source, output, **kwargs)
                    if renderer_class is not PdfRenderer:
                        self.assertEqual(renderer._collect_section_entries(),
                                         [(1, "Document Title"), (2, "I. First"), (1, "Another Title")])
                    renderer.build()
                    with pymupdf.open(output) as pdf:
                        self.assertEqual([(depth, title) for depth, title, _ in pdf.get_toc()],
                                         [(1, "Document Title"), (2, "I. First"), (1, "Another Title")])
                        if renderer_class is not PdfRenderer:
                            self.assertIn("Document Title", pdf[0].get_text())
                            self.assertTrue(pdf[0].get_links())

    def test_skipped_heading_levels_generate_valid_nested_bookmarks(self):
        headings = [
            ("###", "Starting without parent"),
            ("#####", "Deep child"),
            ("####", "Intermediate sibling"),
            ("##", "New root"),
            ("####", "Skipped child"),
            ("###", "Sibling of skipped child"),
            ("######", "Deeper child"),
            ("##", "Final root"),
            ("###", "Contiguous child"),
        ]
        expected_depths = [1, 2, 2, 1, 2, 2, 3, 1, 2]

        for renderer_class in (PdfRenderer, ConfiguredPdfRenderer, FirstPagePdfRenderer):
            with self.subTest(renderer=renderer_class.__name__), TemporaryDirectory() as temp:
                root = Path(temp)
                source = root / "document.md"
                source.write_text(
                    "\n\n".join(f"{marker} {title}" for marker, title in headings) + "\n",
                    encoding="utf-8",
                )
                output = root / "output.pdf"
                renderer_class(source, output).build()

                with pymupdf.open(output) as pdf:
                    outlines = pdf.get_toc()
                    self.assertEqual([entry[0] for entry in outlines], expected_depths)
                    self.assertEqual(len(outlines), len(headings))
                    for entry, (_, title) in zip(outlines, headings):
                        self.assertTrue(entry[1].endswith(title), entry)


if __name__ == "__main__":
    unittest.main()
