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

    def test_left_and_center_align_the_entire_closing(self):
        from reportlab.lib.enums import TA_LEFT, TA_CENTER
        from compiler.firstPageLayout import FirstPagePdfRenderer

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "letter.md"
            source.write_text(
                "Ordinary body paragraph.\n\nIn good faith,\n\n[[signature]]\n\n"
                "Signer Name\n\nChief Compliance Officer\n\n## Appendix\n\nAnother body paragraph.",
                encoding="utf-8",
            )
            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer, FirstPagePdfRenderer):
                for mode, paragraph_alignment, image_alignment in (
                    ("default", TA_LEFT, "LEFT"), ("center", TA_CENTER, "CENTER"),
                ):
                    with self.subTest(renderer=renderer_class.__name__, mode=mode):
                        renderer = renderer_class(
                            source, root / f"{renderer_class.__name__}-{mode}.pdf",
                            signature_alignment=mode,
                        )
                        try:
                            expected = {"In good faith,", "Signer Name", "Chief Compliance Officer"}
                            for item in renderer.build_story():
                                if isinstance(item, FlowableImage):
                                    self.assertEqual(item.hAlign, image_alignment)
                                elif hasattr(item, "getPlainText"):
                                    if item.getPlainText() in expected:
                                        self.assertEqual(item.style.alignment, paragraph_alignment)
                                        self.assertEqual(item.style.firstLineIndent, 0)
                                    elif item.getPlainText() in {"Ordinary body paragraph.", "Another body paragraph."}:
                                        self.assertNotEqual(item.style.name, "SignatureTextX")
                        finally:
                            renderer._cleanup_signature_asset()

    def test_web_signature_alignment_option(self):
        from app import app
        client = app.test_client()
        html = client.get("/").data
        self.assertIn(b'name="signature_alignment"', html)
        self.assertIn(b'value="default">Default (left)', html)
        self.assertIn(b'value="center">Center', html)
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
        response = client.post("/render", data={
            "markdown": "In good faith,\n\n[[signature]]\n\nSigner Name\n\nSteward",
            "signature_alignment": "center",
        })
        self.assertEqual(response.status_code, 200)
        with fitz.open(stream=response.data, filetype="pdf") as document:
            page = document[0]
            bounds = [page.search_for(text)[0] for text in
                      ("In good faith,", "Signer Name", "Steward")]
            centers = [(rect.x0 + rect.x1) / 2 for rect in bounds]
            self.assertAlmostEqual(max(centers), min(centers), delta=1)
        self.assertEqual(client.post("/render", data={
            "markdown": "Body", "signature_alignment": "invalid",
        }).status_code, 400)

    def test_extra_spacing_moves_closing_and_signature_independently(self):
        from compiler.firstPageLayout import FirstPagePdfRenderer
        from reportlab.platypus import Spacer

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "letter.md"
            source.write_text("Ordinary body paragraph.\n\nSincerely,\n\n[[signature]]\n\nSigner Name\n",
                              encoding="utf-8")
            for renderer_class in (PdfRenderer, ConfiguredPdfRenderer, FirstPagePdfRenderer):
                with self.subTest(renderer=renderer_class.__name__):
                    positions = []
                    for block, line in ((0, 0), (24, 36)):
                        output = root / "letter.pdf"
                        renderer = renderer_class(source, output, signature_block_spacing=block,
                                                  signature_line_spacing=line)
                        story = renderer.build_story()
                        if block:
                            closing = next(i for i, item in enumerate(story)
                                           if hasattr(item, "getPlainText") and item.getPlainText() == "Sincerely,")
                            signature = next(i for i, item in enumerate(story)
                                             if isinstance(item, FlowableImage))
                            for index, height in ((closing - 1, block), (signature - 1, line)):
                                self.assertIsInstance(story[index], Spacer)
                                self.assertEqual(story[index].height, height)
                                self.assertTrue(story[index].keepWithNext)
                        renderer.build()
                        with fitz.open(output) as document:
                            self.assertEqual(len(document), 1)
                            positions.append([document[0].search_for(text)[0].y0 for text in
                                              ("Ordinary body paragraph.", "Sincerely,", "Signer Name")])
                    for old, new, expected in zip(*positions, (0, 24, 60)):
                        self.assertAlmostEqual(new - old, expected, delta=0.5)

    def test_signature_spacing_without_closing_and_invalid_values(self):
        from reportlab.platypus import Spacer

        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "letter.md"
            source.write_text("Ordinary body paragraph.\n\n[[signature]]\n\nSigner Name\n",
                              encoding="utf-8")
            renderer = PdfRenderer(source, root / "letter.pdf", signature_block_spacing=12,
                                   signature_line_spacing=18)
            try:
                story = renderer.build_story()
                signature = next(i for i, item in enumerate(story) if isinstance(item, FlowableImage))
                self.assertIsInstance(story[signature - 1], Spacer)
                self.assertEqual(story[signature - 1].height, 30)
            finally:
                renderer._cleanup_signature_asset()
            for field in ("signature_block_spacing", "signature_line_spacing"):
                for value in (-1, 145, float("nan"), float("inf")):
                    with self.assertRaises(ValueError):
                        PdfRenderer(source, root / "letter.pdf", **{field: value})

    def test_web_signature_spacing(self):
        from app import app
        client = app.test_client()
        html = client.get("/").data
        for field in ("signature_block_spacing", "signature_line_spacing"):
            self.assertIn(f'name="{field}"'.encode(), html)
            response = client.post("/render", data={"markdown": "Body", field: "nan"})
            self.assertEqual(response.status_code, 400)
        data = {"markdown": "Body paragraph.\n\nSincerely,\n\n[[signature]]\n\nSigner Name"}
        positions = []
        for extra in ({}, {"signature_block_spacing": "24", "signature_line_spacing": "36"}):
            response = client.post("/render", data={**data, **extra})
            self.assertEqual(response.status_code, 200)
            with fitz.open(stream=response.data, filetype="pdf") as document:
                positions.append([document[0].search_for(text)[0].y0 for text in
                                  ("Body paragraph.", "Sincerely,", "Signer Name")])
        for old, new, expected in zip(*positions, (0, 24, 60)):
            self.assertAlmostEqual(new - old, expected, delta=0.5)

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
