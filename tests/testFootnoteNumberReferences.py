from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pdfCompiler import PdfRenderer


class FootnoteNumberReferenceTests(unittest.TestCase):
    def renderer_for(self, markdown: str, **kwargs):
        temp = TemporaryDirectory()
        root = Path(temp.name)
        source = root / "document.md"
        source.write_text(markdown, encoding="utf-8")
        renderer = PdfRenderer(source, root / "output.pdf", **kwargs)
        return temp, renderer

    def test_interpolates_assigned_note_number(self):
        temp, renderer = self.renderer_for(
            """First point.[^ref-a]\n\nLater, see note {ref-a}.\n\n[^ref-a]: First note.\n"""
        )
        self.addCleanup(temp.cleanup)

        rendered, refs = renderer.markdown_inline("Later, see note {ref-a}.")
        self.assertEqual(
            rendered,
            'Later, see note <link href="#footnote-1">1</link>.',
        )
        self.assertEqual(refs, [])

    def test_uses_final_number_after_other_notes(self):
        temp, renderer = self.renderer_for(
            """Alpha.[^ref-a]\nBeta.[^ref-b]\nGamma.[^ref-c]\n\nSee notes {ref-a} and {ref-c}.\n\n[^ref-a]: A.\n[^ref-b]: B.\n[^ref-c]: C.\n"""
        )
        self.addCleanup(temp.cleanup)

        self.assertEqual(renderer.nums, {"ref-a": 1, "ref-b": 2, "ref-c": 3})
        rendered, _ = renderer.markdown_inline("See notes {ref-a} and {ref-c}.")
        self.assertEqual(
            rendered,
            'See notes <link href="#footnote-1">1</link> and '
            '<link href="#footnote-3">3</link>.',
        )

    def test_placeholder_can_appear_before_citation(self):
        temp, renderer = self.renderer_for(
            """Later note number: {ref-b}.\n\nAlpha.[^ref-a]\nBeta.[^ref-b]\n\n[^ref-a]: A.\n[^ref-b]: B.\n"""
        )
        self.addCleanup(temp.cleanup)

        rendered, _ = renderer.markdown_inline("Later note number: {ref-b}.")
        self.assertEqual(
            rendered,
            'Later note number: <link href="#footnote-2">2</link>.',
        )

    def test_repeated_citation_keeps_one_number(self):
        temp, renderer = self.renderer_for(
            """Alpha.[^ref-a]\nAgain.[^ref-a]\n\nSee note {ref-a}.\n\n[^ref-a]: A.\n"""
        )
        self.addCleanup(temp.cleanup)

        self.assertEqual(renderer.order, ["ref-a"])
        self.assertEqual(renderer.nums["ref-a"], 1)

    def test_automatic_short_notes(self):
        temp, renderer = self.renderer_for(
            "A.[^a] Again.[^a]\n\nB.[^b]\n\nA again.[^a] Again.[^a]\n\n"
            "[^a]: Source A.\n[^b]: Source B.\n",
            repeated_footnotes="supra",
        )
        self.addCleanup(temp.cleanup)
        self.assertEqual(len(renderer.order), 5)
        self.assertEqual(renderer.nums["a"], 1)
        self.assertEqual(renderer.nums["b"], 3)
        definitions = [renderer.note_defs[key] for key in renderer.order]
        self.assertEqual(definitions, [
            "Source A.", "_Id._", "Source B.", "_See supra_ note {a}.", "_Id._",
        ])
        rendered, _ = renderer.markdown_inline(definitions[3], False)
        self.assertEqual(rendered, '<i>See supra</i> note <link href="#footnote-1">1</link>.')
        self.assertEqual(renderer.build()[1], 5)
        self.assertIn("Again.[^a]", renderer.source.read_text(encoding="utf-8"))

    def test_automatic_forward_and_backward_short_notes(self):
        temp, renderer = self.renderer_for(
            "Before.[^a] Again.[^a]\n\nB.[^b]\n\nFull.[^a:full] Again.[^a]\n\n"
            "C.[^c]\n\nLater.[^a] Repeated marker.[^a:full]\n\n"
            "[^a]: Source A.\n[^b]: Source B.\n[^c]: Source C.\n",
            repeated_footnotes="supra",
        )
        self.addCleanup(temp.cleanup)
        self.assertEqual(renderer.nums["a"], 4)
        definitions = [renderer.note_defs[key] for key in renderer.order]
        self.assertEqual(definitions, [
            "_See infra_ note {a}.", "_See infra_ note {a}.", "Source B.",
            "Source A.", "_Id._", "Source C.", "_See supra_ note {a}.", "_Id._",
        ])
        for index, direction in [(0, "infra"), (6, "supra")]:
            rendered, _ = renderer.markdown_inline(definitions[index], False)
            self.assertEqual(rendered, f'<i>See {direction}</i> note <link href="#footnote-4">4</link>.')
        self.assertEqual(renderer.build()[1], 8)

    def test_full_markers_ignore_code_and_local_footnotes(self):
        temp, renderer = self.renderer_for(
            "A.[^a]\n\n`[^a:full]`\n\n~~~markdown\n[^a:full]\n~~~\n\n"
            "> [!QUOTE]\n> Quoted.[^a:full]\n> [^a:full]: Local.\n\n"
            "Again.[^a]\n\n[^a]: Source A.\n",
            repeated_footnotes="supra",
        )
        self.addCleanup(temp.cleanup)
        self.assertEqual([renderer.note_defs[key] for key in renderer.order],
                         ["Source A.", "_Id._"])
        self.assertIn("`[^a:full]`", renderer.body_text)

    def test_defined_full_suffix_is_a_literal_key(self):
        temp, renderer = self.renderer_for(
            "A.[^a]\n\nB.[^a:full]\n\nAgain.[^a]\n\n"
            "[^a]: Source A.\n[^a:full]: Source B.\n",
            repeated_footnotes="supra",
        )
        self.addCleanup(temp.cleanup)
        self.assertEqual([renderer.note_defs[key] for key in renderer.order],
                         ["Source A.", "Source B.", "_See supra_ note {a}."])

    def test_full_repeated_notes(self):
        temp, renderer = self.renderer_for(
            "A.[^a] Again.[^a]\n\n[^a]: Source A.\n",
            repeated_footnotes="full",
        )
        self.addCleanup(temp.cleanup)
        self.assertEqual([renderer.note_defs[key] for key in renderer.order],
                         ["Source A.", "Source A."])

    def test_short_notes_ignore_literal_and_quote_local_references(self):
        temp, renderer = self.renderer_for(
            "A.[^a]\n\n`[^b]`\n\n~~~markdown\n[^b]\n~~~\n\n"
            "> [!QUOTE]\n> Quoted.[^b]\n> [^b]: Local.\n\n"
            "Again.[^a]\n\n[^a]: Source A.\n[^b]: Source B.\n",
            repeated_footnotes="supra",
        )
        self.addCleanup(temp.cleanup)
        self.assertEqual([renderer.note_defs[key] for key in renderer.order],
                         ["Source A.", "_Id._"])
        self.assertIn("> Quoted.[^b]", renderer.body_text)
        self.assertIn("`[^b]`", renderer.body_text)
        self.assertEqual(renderer.build()[1], 2)

    def test_single_brace_reference_with_whitespace(self):
        temp, renderer = self.renderer_for(
            "Alpha.[^ref-a]\n\n[^ref-a]: A.\n"
        )
        self.addCleanup(temp.cleanup)

        rendered, refs = renderer.markdown_inline("See note { ref-a }.")
        self.assertEqual(
            rendered,
            'See note <link href="#footnote-1">1</link>.',
        )
        self.assertEqual(refs, [])

    def test_old_double_brace_reference_is_not_partly_replaced(self):
        temp, renderer = self.renderer_for(
            "Alpha.[^ref-a]\n\n[^ref-a]: A.\n"
        )
        self.addCleanup(temp.cleanup)

        rendered, refs = renderer.markdown_inline("Old {{ref-a}}; new {ref-a}.")
        self.assertEqual(
            rendered,
            'Old {{ref-a}}; new <link href="#footnote-1">1</link>.',
        )
        self.assertEqual(refs, [])

    def test_fenced_code_keeps_references_and_definitions_literal(self):
        temp, renderer = self.renderer_for(
            "Example.[^real]\n\n"
            "```markdown\n{real} [^fake]\n[^fake]: Code only.\n```\n\n"
            "[^real]: Real footnote.\n"
        )
        self.addCleanup(temp.cleanup)

        self.assertEqual(renderer.order, ["real"])
        self.assertEqual(renderer.note_defs, {"real": "Real footnote."})
        code_lines = [flowable.getPlainText() for flowable in renderer.build_story()
                      if hasattr(flowable, "getPlainText")]
        self.assertIn("{real} [^fake]", code_lines)
        self.assertIn("[^fake]: Code only.", code_lines)

    def test_long_backtick_and_tilde_fences_leave_code_untouched(self):
        temp, renderer = self.renderer_for(
            "Example.[^real]\n\n"
            "````markdown\n{real}\n```\n[^fake]\n````\n\n"
            "~~~python\n{real} [^also_fake]\n~~~\n\n"
            "[^real]: Real footnote.\n"
        )
        self.addCleanup(temp.cleanup)

        self.assertEqual(renderer.order, ["real"])
        code_lines = [flowable.getPlainText() for flowable in renderer.build_story()
                      if hasattr(flowable, "getPlainText")]
        self.assertIn("{real}", code_lines)
        self.assertIn("[^fake]", code_lines)
        self.assertIn("{real} [^also_fake]", code_lines)

    def test_inline_code_does_not_resolve_or_assign_footnotes(self):
        temp, renderer = self.renderer_for(
            "Example `[^fake]`.[^real]\n\n[^real]: Real footnote.\n"
        )
        self.addCleanup(temp.cleanup)

        self.assertEqual(renderer.nums, {"real": 1})
        rendered, refs = renderer.markdown_inline(
            "See `{real}` and {real}; `[^real]` and [^real]."
        )
        self.assertEqual(
            rendered,
            'See <font name="Courier">{real}</font> and <link href="#footnote-1">1</link>; '
            '<font name="Courier">[^real]</font> and <link href="#footnote-1"><super size="60%" rise="35%"><font color="#666666">1</font></super></link>.',
        )
        self.assertEqual(refs, [1])

    def test_footnote_citation_is_clickable(self):
        temp, renderer = self.renderer_for(
            """Alpha.[^ref-a]\n\n[^ref-a]: A.\n"""
        )
        self.addCleanup(temp.cleanup)

        rendered, refs = renderer.markdown_inline("Alpha.[^ref-a]")
        self.assertEqual(
            rendered,
            'Alpha.<link href="#footnote-1"><super size="60%" rise="35%"><font color="#666666">1</font></super></link>',
        )
        self.assertEqual(refs, [1])

    def test_superscript_citations_scale_with_body_text(self):
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import Paragraph

        temp, renderer = self.renderer_for("Alpha.[^a]\n\n[^a]: Source.")
        self.addCleanup(temp.cleanup)
        rendered, _ = renderer.markdown_inline("Alpha.[^a] See note {a}.")
        for size in (10, 12, 16):
            with self.subTest(size=size):
                paragraph = Paragraph(rendered, ParagraphStyle("Sample", fontSize=size))
                markers = [f for f in paragraph.frags if f.text == "1"]
                self.assertEqual(len(markers), 2)
                self.assertAlmostEqual(markers[0].fontSize, size * 0.60)
                self.assertAlmostEqual(markers[0].rise, size * 0.35)
                self.assertEqual(markers[1].fontSize, size)
                self.assertEqual(markers[1].rise, 0)

    def test_builds_pdf_with_internal_note_destinations(self):
        temp, renderer = self.renderer_for(
            """Alpha.[^ref-a]\n\n_See supra note_ {ref-a}.\n\n[^ref-a]: A.\n"""
        )
        self.addCleanup(temp.cleanup)

        pages, footnotes, continuations = renderer.build()

        self.assertGreaterEqual(pages, 1)
        self.assertEqual(footnotes, 1)
        self.assertEqual(continuations, 0)
        self.assertTrue(renderer.output.exists())
        self.assertGreater(renderer.output.stat().st_size, 0)

    def test_unresolved_placeholder_is_left_visible(self):
        temp, renderer = self.renderer_for("No footnotes.\n")
        self.addCleanup(temp.cleanup)

        rendered, _ = renderer.markdown_inline("See note {missing}.")
        self.assertEqual(rendered, "See note {missing}.")


if __name__ == "__main__":
    unittest.main()
