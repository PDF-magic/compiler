from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf
from app import app
from pdfCompiler import PdfRenderer


class PastedMarkdownTests(unittest.TestCase):
    def test_pasted_markdown_overrides_single_upload_and_renders_headings_and_links(self):
        markdown = "\ufeff# Correction of Balance Sheet Assets\n\n  ## Details ##\n\nRead [the report](https://example.com/report_(2024)?a=1&b=2)."
        response = app.test_client().post("/render", data={
            "markdown": markdown,
            "edit_markdown": "1",
            "source": (BytesIO(b"Obsolete uploaded text"), "old.md"),
        })
        self.assertEqual(response.status_code, 200)
        with pymupdf.open(stream=response.data, filetype="pdf") as pdf:
            text = "".join(page.get_text() for page in pdf)
            self.assertIn("I. Correction of Balance Sheet Assets", text)
            self.assertIn("A. Details", text)
            self.assertIn("the report", text)
            self.assertNotIn("Obsolete uploaded text", text)
            self.assertNotIn("#", text)
            self.assertNotIn("https://", text)
            self.assertIn("https://example.com/report_(2024)?a=1&b=2",
                          [link.get("uri") for page in pdf for link in page.get_links()])

    def test_prose_has_opt_in_dictionary_hyphenation_and_code_does_not(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.md"
            source.write_text("# Title\n\nInternationalization\n\n```\n# Literal\n```", encoding="utf-8")
            default_renderer = PdfRenderer(source, root / "output.pdf")
            self.assertEqual(default_renderer.styles["BodyX"].hyphenationLang, "")
            self.assertEqual(default_renderer.styles["FootX"].hyphenationLang, "")
            self.assertEqual(default_renderer.build_story()[-1].style.hyphenationLang, "")

            renderer = PdfRenderer(source, root / "output.pdf", hyphenate=True)
            self.assertEqual(renderer.styles["BodyX"].hyphenationLang, "en_US")
            self.assertEqual(renderer.styles["FootX"].hyphenationLang, "en_US")
            story = renderer.build_story()
            self.assertEqual(story[0].getPlainText(), "I. Title")
            self.assertEqual(story[-1].getPlainText(), "# Literal")
            self.assertEqual(story[-1].style.hyphenationLang, "")
            paragraph = renderer.paragraph("internationalization", renderer.styles["BodyX"])
            paragraph.wrap(52, 500)
            self.assertGreater(len(paragraph.blPara.lines), 1)


if __name__ == "__main__":
    unittest.main()
