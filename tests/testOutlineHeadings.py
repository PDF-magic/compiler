from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from compiler.configuredRenderer import ConfiguredPdfRenderer
from compiler.firstPageLayout import FirstPagePdfRenderer
from pdfCompiler import PdfRenderer


class OutlineHeadingTests(unittest.TestCase):
    def test_numbering_uses_highest_heading_in_entire_document(self):
        from compiler.configuredRenderer import LetterSettings

        for root_level in (1, 2, 3):
            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer, FirstPagePdfRenderer):
                with self.subTest(root=root_level, renderer=renderer_class.__name__), TemporaryDirectory() as temp:
                    root = Path(temp)
                    source = root / "document.md"
                    marker = "#" * root_level
                    source.write_text(
                        f"```markdown\n# Not a heading\n```\n\n"
                        f"{marker} First\n\n{marker}# Child\n\n"
                        f"{marker}## Grandchild\n\n{marker} Second\n\n"
                        f"{marker}# Child again\n\nSee *supra* § II.A.\n",
                        encoding="utf-8",
                    )
                    output = root / "output.pdf"
                    kwargs = {} if renderer_class is PdfRenderer else {"settings": LetterSettings(include_toc=True)}
                    renderer = renderer_class(source, output, **kwargs)
                    labels = ["I. First", "A. Child", "1. Grandchild", "II. Second", "A. Child again"]
                    if renderer_class is not PdfRenderer:
                        self.assertEqual(renderer._collect_section_entries(),
                                         list(zip([root_level, root_level+1, root_level+2, root_level, root_level+1], labels)))
                    if renderer_class is FirstPagePdfRenderer:
                        self.assertEqual(renderer._section_reference_targets()["II.A"], 4)
                    renderer.build()
                    with pymupdf.open(output) as pdf:
                        self.assertEqual([(depth, title) for depth, title, _ in pdf.get_toc()],
                                         list(zip([1, 2, 3, 1, 2], labels)))
                        if renderer_class is not PdfRenderer:
                            self.assertTrue(pdf[0].get_links())

    def test_six_distinct_legal_numbering_levels(self):
        from compiler.configuredRenderer import LetterSettings, format_section_number

        labels = ["I.", "A.", "1.", "a.", "(1)", "(a)"]
        second = ["II.", "B.", "2.", "b.", "(2)", "(b)"]
        for root_level in range(1, 7):
            for level in range(root_level, 7):
                for count, expected in ((1, labels), (2, second)):
                    self.assertEqual(
                        format_section_number("legal", {level: count}, level, root_level=root_level),
                        expected[level - root_level],
                    )

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "document.md"
            source.write_text(
                "\n\n".join(f"{'#' * level} Heading {level}" for level in range(1, 7))
                + "\n\nSee *supra* § I.A.1.a(1)(a).",
                encoding="utf-8",
            )
            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer, FirstPagePdfRenderer):
                with self.subTest(renderer=renderer_class.__name__):
                    output = root / "output.pdf"
                    kwargs = {} if renderer_class is PdfRenderer else {"settings": LetterSettings(include_toc=True)}
                    renderer = renderer_class(source, output, **kwargs)
                    expected = [(level, f"{label} Heading {level}")
                                for level, label in enumerate(labels, 1)]
                    if renderer_class is not PdfRenderer:
                        self.assertEqual(renderer._collect_section_entries(), expected)
                    if renderer_class is FirstPagePdfRenderer:
                        targets = renderer._section_reference_targets()
                        self.assertEqual(targets["I.A.1.a(1)(a)"], 5)
                        self.assertEqual(targets["(1)"], 4)
                        self.assertEqual(targets["1"], 2)
                        rendered, _ = renderer.markdown_inline("See *supra* § I.A.1.a(1)(a).")
                        self.assertIn('href="#section-5"', rendered)
                    renderer.build()
                    with pymupdf.open(output) as pdf:
                        self.assertEqual([(depth, title) for depth, title, _ in pdf.get_toc()], expected)

    def test_comment_numbering_preserves_legacy_markers_and_adds_sixth_level(self):
        from compiler.configuredRenderer import LetterSettings, format_section_number

        labels = ["I.", "A.", "1.", "a)", "i)", "(1)"]
        second = ["II.", "B.", "2.", "b)", "ii)", "(2)"]
        for root_level in range(1, 7):
            for level in range(root_level, 7):
                for count, expected in ((1, labels), (2, second)):
                    self.assertEqual(
                        format_section_number("comment", {level: count}, level, root_level=root_level),
                        expected[level - root_level],
                    )

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "document.md"
            source.write_text(
                "\n\n".join(f"{'#' * level} Heading {level}" for level in range(1, 7))
                + "\n\n###### Another subdivision\n\nSee *supra* § I.A.1.a.i(2).",
                encoding="utf-8",
            )
            expected = [(level, f"{label} Heading {level}")
                        for level, label in enumerate(labels, 1)]
            expected.append((6, "(2) Another subdivision"))
            for renderer_class in (ConfiguredPdfRenderer, FirstPagePdfRenderer):
                with self.subTest(renderer=renderer_class.__name__):
                    output = root / "output.pdf"
                    renderer = renderer_class(
                        source, output, settings=LetterSettings(include_toc=True, section_numbering="comment"),
                    )
                    self.assertEqual(renderer._collect_section_entries(), expected)
                    if renderer_class is FirstPagePdfRenderer:
                        targets = renderer._section_reference_targets()
                        self.assertEqual(targets["I.A.1.a.i(2)"], 6)
                        self.assertEqual(targets["i"], 4)
                        self.assertEqual(targets["(2)"], 6)
                        rendered, _ = renderer.markdown_inline("See *supra* § I.A.1.a.i(2).")
                        self.assertIn('href="#section-6"', rendered)
                    renderer.build()
                    with pymupdf.open(output) as pdf:
                        self.assertEqual([(depth, title) for depth, title, _ in pdf.get_toc()], expected)

    def test_later_shallower_heading_and_toc_marker(self):
        from compiler.configuredRenderer import LetterSettings

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "document.md"
            source.write_text("# [TOC]\n\n### Early child\n\n## Later root\n\n### Child\n",
                              encoding="utf-8")
            for style, labels in (
                ("legal", ["A. Early child", "I. Later root", "A. Child"]),
                ("decimal", ["1. Early child", "1. Later root", "1. Child"]),
                ("none", ["Early child", "Later root", "Child"]),
            ):
                renderer = ConfiguredPdfRenderer(
                    source, root / "output.pdf", settings=LetterSettings(section_numbering=style),
                )
                self.assertEqual(renderer._collect_section_entries(), list(zip([3, 2, 3], labels)))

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
