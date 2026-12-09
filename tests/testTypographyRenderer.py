from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reportlab.lib import colors

from compiler.typographyRenderer import TypographyPdfRenderer, TypographySettings


class TypographyRendererTests(unittest.TestCase):
    def _renderer(self, root: Path, typography: TypographySettings | None = None):
        source = root / "source.md"
        source.write_text("## Heading\n\nBody text.\n\n[^1]: Footnote text.", encoding="utf-8")
        return TypographyPdfRenderer(
            source,
            root / "output.pdf",
            typography=typography,
        )

    def test_default_body_is_twelve_point_with_1_3_spacing(self):
        with TemporaryDirectory() as temp:
            renderer = self._renderer(Path(temp))
            self.assertEqual(renderer.typography.body_font_size, 12.0)
            self.assertEqual(renderer.typography.line_spacing, 1.3)
            self.assertEqual(renderer.styles["BodyX"].fontSize, 12.0)
            self.assertAlmostEqual(renderer.styles["BodyX"].leading, 15.6)
            self.assertEqual(renderer.styles["ListX"].fontSize, 12.0)
            self.assertAlmostEqual(renderer.styles["QuoteX"].leading, 15.6)

    def test_opening_paragraph_indentation_follows_preset_and_override(self):
        text = (
            "Opening prose.\n\nSecond prose.\n\n"
            "## Section\n\nSection opening.\n\nSection continuation.\n\n"
            "### Subsection\n\nSubsection opening.\n\nSubsection continuation."
        )
        for preset, override, opening_indent in (
            ("professional", {}, 0),
            ("classic", {}, 21.6),
            ("professional", {"indent_opening_paragraphs": True}, 21.6),
            ("classic", {"indent_opening_paragraphs": False}, 0),
        ):
            with self.subTest(preset=preset, override=override), TemporaryDirectory() as temp:
                root = Path(temp)
                source = root / "source.md"
                source.write_text(text, encoding="utf-8")
                renderer = TypographyPdfRenderer(
                    source, root / "output.pdf",
                    typography=TypographySettings.for_style(preset, **override),
                )
                body = [
                    item.style.firstLineIndent for item in renderer.build_story()
                    if getattr(getattr(item, "style", None), "name", "") in
                    {"BodyX", "OpeningBodyX"}
                ]
                self.assertEqual(body, [opening_indent, 21.6] * 3)

    def test_font_sizes_and_spacing_are_customizable(self):
        typography = TypographySettings(
            body_font_size=10.5,
            line_spacing=1.5,
            h1_font_size=18.0,
            h2_font_size=15.0,
            h3_font_size=13.0,
            h4_font_size=12.0,
            footnote_font_size=9.0,
        )
        with TemporaryDirectory() as temp:
            renderer = self._renderer(Path(temp), typography)
            self.assertEqual(renderer.styles["BodyX"].fontSize, 10.5)
            self.assertAlmostEqual(renderer.styles["BodyX"].leading, 15.75)
            self.assertEqual(renderer.styles["H1X"].fontSize, 18.0)
            self.assertEqual(renderer.styles["H2X"].fontSize, 15.0)
            self.assertEqual(renderer.styles["H3X"].fontSize, 13.0)
            self.assertEqual(renderer.styles["H4X"].fontSize, 12.0)
            self.assertEqual(renderer.styles["FootX"].fontSize, 9.0)

    def test_custom_citation_marker_size_and_rise(self):
        from reportlab.platypus import Paragraph

        for preset in ("classic", "professional"):
            defaults = TypographySettings.for_style(preset)
            self.assertEqual(defaults.footnote_marker_size, 60)
            self.assertEqual(defaults.footnote_marker_rise, 35)
            self.assertTrue(defaults.mute_footnote_markers)

        with TemporaryDirectory() as temp:
            renderer = self._renderer(
                Path(temp), TypographySettings(
                    body_font_size=16, footnote_font_size=9,
                    footnote_marker_size=45, footnote_marker_rise=20,
                ),
            )
            rendered, refs = renderer.markdown_inline("Body.[^1] See note {1}.")
            paragraph = Paragraph(rendered, renderer.styles["BodyX"])
            markers = [fragment for fragment in paragraph.frags if fragment.text == "1"]
            self.assertEqual(refs, [1])
            self.assertEqual(len(markers), 2)
            self.assertAlmostEqual(markers[0].fontSize, 7.2)
            self.assertAlmostEqual(markers[0].rise, 3.2)
            self.assertEqual(markers[1].fontSize, 16)
            self.assertEqual(markers[1].rise, 0)
            self.assertEqual(renderer.styles["FootX"].fontSize, 9)
            note = renderer.footnote_paragraph(1)
            self.assertEqual(note.getPlainText(), "1 Footnote text.")
            marker = note.frags[0]
            self.assertEqual(marker.text, "1")
            self.assertAlmostEqual(marker.fontSize, 4.05)
            self.assertAlmostEqual(marker.rise, 1.8)
            self.assertEqual(note.style.leftIndent, 0)
            self.assertEqual(note.style.firstLineIndent, 0)
            self.assertEqual(renderer.footnote_gap(), 4)

    def test_muted_footnote_markers_can_inherit_text_color(self):
        from reportlab.platypus import Paragraph

        for muted in (True, False):
            with self.subTest(muted=muted), TemporaryDirectory() as temp:
                renderer = self._renderer(Path(temp), TypographySettings(mute_footnote_markers=muted))
                rendered, _ = renderer.markdown_inline("Body.[^1] See note {1}.")
                body = Paragraph(rendered, renderer.styles["BodyX"])
                markers = [fragment for fragment in body.frags if fragment.text == "1"]
                note = renderer.footnote_paragraph(1)
                expected = colors.HexColor("#666666") if muted else renderer.styles["BodyX"].textColor
                self.assertEqual(markers[0].textColor, expected)
                self.assertEqual(markers[1].textColor, renderer.styles["BodyX"].textColor)
                expected_note = colors.HexColor("#666666") if muted else note.style.textColor
                self.assertEqual(note.frags[0].textColor, expected_note)
                self.assertEqual(note.frags[-1].textColor, note.style.textColor)

    def test_blockquote_background_border_and_contrast_are_customizable(self):
        typography = TypographySettings(
            blockquote_color="#2E732E",
            blockquote_background_color="#111111",
            blockquote_background_opacity=1.0,
            blockquote_border=True,
            blockquote_border_width=1.5,
        )
        with TemporaryDirectory() as temp:
            renderer = self._renderer(Path(temp), typography)
            style = renderer.styles["QuoteX"]
            self.assertEqual(style.quoteAccent, colors.HexColor("#2E732E"))
            self.assertEqual(style.quoteBackground, colors.HexColor("#111111"))
            self.assertEqual(style.quoteBackgroundOpacity, 1.0)
            self.assertTrue(style.quoteBorder)
            self.assertEqual(style.quoteBorderWidth, 1.5)
            self.assertEqual(style.textColor, colors.white)

    def test_blockquote_translucent_background_keeps_dark_text(self):
        typography = TypographySettings(
            blockquote_background_color="#2E732E",
            blockquote_background_opacity=0.20,
        )
        with TemporaryDirectory() as temp:
            renderer = self._renderer(Path(temp), typography)
            self.assertEqual(renderer.styles["QuoteX"].textColor, colors.black)

    def test_toc_marker_renders_with_typography(self):
        from app import app
        response = app.test_client().post("/render", data={
            "markdown": "Intro.\n\n[[TOC]]\n\n## Heading\n\nBody.",
            "toc_title_font_size": "18",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data.startswith(b"%PDF-"))

    def test_heading_toc_marker_renders_with_typography(self):
        from app import app
        response = app.test_client().post("/render", data={
            "markdown": "Intro.\n\n### [TOC]\n\n## Heading\n\nBody.",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data.startswith(b"%PDF-"))

    def test_typography_ranges_are_validated(self):
        with self.assertRaises(ValueError):
            TypographySettings(body_font_size=5.9)
        with self.assertRaises(ValueError):
            TypographySettings(line_spacing=3.1)
        with self.assertRaises(ValueError):
            TypographySettings(blockquote_background_opacity=1.01)
        with self.assertRaises(ValueError):
            TypographySettings(blockquote_border_width=0.0)


if __name__ == "__main__":
    unittest.main()
