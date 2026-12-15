"""Regression coverage for opt-in English PDF hyphenation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app import app
from compiler.firstPageLayout import FirstPagePdfRenderer
from compiler.typographyRenderer import TypographySettings
from pdfCompiler import PdfRenderer


class HyphenationTests(unittest.TestCase):
    def test_renderer_styles_default_to_no_hyphenation_and_allow_opt_in(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "source.md"
            source.write_text("A paragraph with a reference.[^note]\n\n[^note]: A footnote.", encoding="utf-8")
            output = source.with_suffix(".pdf")
            for renderer_class, kwargs in (
                (PdfRenderer, {}),
                (FirstPagePdfRenderer, {"typography": TypographySettings.for_style("classic")}),
                (FirstPagePdfRenderer, {"typography": TypographySettings.for_style("professional")}),
            ):
                with self.subTest(renderer=renderer_class.__name__, settings=kwargs):
                    default = renderer_class(source, output, **kwargs)
                    enabled = renderer_class(source, output, hyphenate=True, **kwargs)
                    for style in ("BodyX", "FootX", "QuoteX", "ListX", "QuotationFootnoteX"):
                        self.assertEqual(default.styles[style].hyphenationLang, "")
                        self.assertEqual(enabled.styles[style].hyphenationLang, "en_US")

    def test_browser_toggle_is_unchecked(self):
        with app.test_client() as client:
            response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.get_data(as_text=True),
                         r'<input type="checkbox" name="hyphenate" value="1">')


if __name__ == "__main__":
    unittest.main()
