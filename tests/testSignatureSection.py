from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import fitz

from PIL import Image, ImageDraw
from reportlab.platypus import Image as FlowableImage

from compiler.configuredRenderer import ConfiguredPdfRenderer
from pdfCompiler import PdfRenderer, SIGNATURE_SENTINEL, replace_signature_tags


class SignatureSectionTests(unittest.TestCase):
    def test_tag_replacement_skips_fenced_examples(self):
        markdown = "In good faith,\n\n[[signature]]\n\n```markdown\n[[signature]]\n```\n"
        processed, count = replace_signature_tags(markdown)

        self.assertEqual(count, 1)
        self.assertIn(SIGNATURE_SENTINEL, processed)
        self.assertIn("```markdown\n[[signature]]\n```", processed)

    def test_signature_image_is_available_to_both_renderers(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "letter.md"
            source.write_text(
                "In good faith,\n\n[[signature]]\n\nJohn Wooten\n\nChief Compliance Officer\n",
                encoding="utf-8",
            )
            signature = root / "signature.png"
            image = Image.new("RGBA", (240, 100), "white")
            ImageDraw.Draw(image).line((35, 65, 205, 35), fill="black", width=6)
            image.save(signature)

            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer):
                renderer = renderer_class(
                    source,
                    root / f"{renderer_class.__name__}.pdf",
                    signature=signature,
                )
                try:
                    self.assertNotIn("[[signature]]", renderer.body_text)
                    self.assertIn("![signature](", renderer.body_text)
                    self.assertIsNotNone(renderer._signature_asset)
                    self.assertTrue(renderer._signature_asset.exists())
                    self.assertTrue(
                        any(isinstance(item, FlowableImage) for item in renderer.build_story())
                    )
                finally:
                    renderer._cleanup_signature_asset()

    def test_full_resolution_ink_is_embedded_at_compact_size_in_both_renderers(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "letter.md"
            source.write_text("Sincerely,\n\n[[signature]]\n\nSigner\n", encoding="utf-8")
            signature = root / "signature.png"
            image = Image.new("RGBA", (2400, 600), (0, 0, 0, 0))
            ImageDraw.Draw(image).line((0, 0, 2399, 599), fill=(10, 20, 30, 128), width=6)
            image.save(signature)

            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer):
                with self.subTest(renderer=renderer_class.__name__):
                    output = root / f"{renderer_class.__name__}.pdf"
                    renderer = renderer_class(source, output, signature=signature)
                    renderer.build()
                    with fitz.open(output) as document:
                        images = document[0].get_images(full=True)
                        self.assertEqual(len(images), 1)
                        self.assertEqual(images[0][2:4], (2400, 600))
                        self.assertNotEqual(images[0][1], 0)
                        bounds = document[0].get_image_rects(images[0][0])[0]
                        self.assertAlmostEqual(bounds.width, 152, places=2)
                        self.assertAlmostEqual(bounds.height, 38, places=2)
                        self.assertTrue(any(
                            any(item[0] == "l" for item in drawing["items"])
                            for drawing in document[0].get_drawings()
                        ))

    def test_right_alignment_moves_the_entire_closing_without_body_prose(self):
        from reportlab.lib.enums import TA_RIGHT
        from compiler.firstPageLayout import FirstPagePdfRenderer

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "letter.md"
            source.write_text(
                "Ordinary body paragraph.\n\nIn good faith,\n\n[[signature]]\n\n"
                "Signer Name\n\nChief Compliance Officer\n\nExample Organization\n\n"
                "## Appendix\n\nAnother body paragraph.",
                encoding="utf-8",
            )
            signature = root / "signature.png"
            ink = Image.new("RGBA", (2400, 600), (0, 0, 0, 0))
            ImageDraw.Draw(ink).line((0, 0, 2399, 599), fill="black", width=6)
            ink.save(signature)
            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer, FirstPagePdfRenderer):
                with self.subTest(renderer=renderer_class.__name__):
                    output = root / f"{renderer_class.__name__}.pdf"
                    renderer = renderer_class(
                        source, output, signature=signature, signature_alignment="right",
                    )
                    story = renderer.build_story()
                    expected = {"In good faith,", "Signer Name", "Chief Compliance Officer",
                                "Example Organization"}
                    for item in story:
                        if isinstance(item, FlowableImage):
                            self.assertEqual(item.hAlign, "RIGHT")
                        elif hasattr(item, "getPlainText"):
                            text = item.getPlainText()
                            if text in expected:
                                self.assertEqual(item.style.alignment, TA_RIGHT)
                                self.assertEqual(item.style.firstLineIndent, 0)
                            elif text in {"Ordinary body paragraph.", "Another body paragraph."}:
                                self.assertNotEqual(item.style.alignment, TA_RIGHT)
                    renderer.build()
                    with fitz.open(output) as document:
                        page = document[0]
                        right = page.rect.width - renderer.right - 6
                        for text in expected:
                            bounds = page.search_for(text)[0]
                            self.assertAlmostEqual(bounds.x1, right, delta=1)
                        images = page.get_images(full=True)
                        self.assertEqual(len(images), 1)
                        self.assertEqual(images[0][2:4], (2400, 600))
                        bounds = page.get_image_rects(images[0][0])[0]
                        self.assertGreater(bounds.x0, right - 200)
                        self.assertAlmostEqual(bounds.width, 152, places=2)

    def test_web_signature_alignment_option(self):
        from app import app
        client = app.test_client()
        self.assertIn(b'name="signature_alignment"', client.get("/").data)
        response = client.post("/render", data={
            "markdown": "In good faith,\n\n[[signature]]\n\nSigner Name\n\nSteward",
            "signature_alignment": "right",
        })
        self.assertEqual(response.status_code, 200)
        with fitz.open(stream=response.data, filetype="pdf") as document:
            page = document[0]
            edges = [page.search_for(text)[0].x1 for text in
                     ("In good faith,", "Signer Name", "Steward")]
            self.assertAlmostEqual(max(edges), min(edges), delta=1)
        self.assertEqual(client.post("/render", data={
            "markdown": "Body", "signature_alignment": "invalid",
        }).status_code, 400)

    def test_tag_without_upload_still_renders_a_signing_line(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "letter.md"
            source.write_text("Sincerely,\n\n[[signature]]\n\nSigner\n", encoding="utf-8")
            renderer = PdfRenderer(source, root / "letter.pdf")
            try:
                self.assertIsNotNone(renderer._signature_asset)
                with Image.open(renderer._signature_asset) as generated:
                    self.assertEqual(generated.size, (132, 50))
                    alpha = generated.getchannel("A")
                    self.assertIsNotNone(alpha.getbbox())
                self.assertTrue(
                    any(isinstance(item, FlowableImage) for item in renderer.build_story())
                )
            finally:
                renderer._cleanup_signature_asset()


if __name__ == "__main__":
    unittest.main()
