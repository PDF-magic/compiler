import unittest
from io import BytesIO
from unittest.mock import patch

from PIL import Image
import pymupdf

from app import LETTERHEAD_PRESETS, app


class LetterheadPresetTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def test_index_loads_letterhead_preset_ui(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"/static/letterheadPresets.js", response.data)

    def test_whydrs_preset_assets_are_present(self):
        svg = LETTERHEAD_PRESETS["whydrs"]
        self.assertEqual(svg.suffix, ".svg")
        self.assertTrue(svg.exists())

    def test_whydrs_preset_renders_pdf(self):
        response = self.client.post(
            "/render",
            data={"markdown": "# Test\n\nPreset letterhead.", "letterhead_preset": "whydrs"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertTrue(response.data.startswith(b"%PDF-"))
        with pymupdf.open(stream=response.data, filetype="pdf") as pdf:
            self.assertTrue(pdf[0].get_images())

    def test_blocktransfer_preset_asset_is_renderable(self):
        png = LETTERHEAD_PRESETS["blocktransfer"]
        self.assertEqual(png.suffix, ".png")
        self.assertTrue(png.exists())
        with Image.open(png) as artwork:
            self.assertEqual(artwork.format, "PNG")
            self.assertGreater(artwork.width, artwork.height)
            self.assertIsNotNone(artwork.convert("RGBA").getchannel("A").getbbox())
        preview = self.client.get("/static/letterheads/blocktransferLogo.png")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.mimetype, "image/png")
        self.assertEqual(preview.data, png.read_bytes())
        script = self.client.get("/static/letterheadPresets.js")
        self.assertIn(b"/static/letterheads/blocktransferLogo.png", script.data)

    def test_blocktransfer_preset_renders_pdf(self):
        response = self.client.post(
            "/render",
            data={"markdown": "# Test\n\nBlockTransfer letterhead.", "letterhead_preset": "blocktransfer"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        with pymupdf.open(stream=response.data, filetype="pdf") as pdf:
            self.assertTrue(pdf[0].get_images())

    def test_custom_upload_overrides_svg_preset(self):
        logo = BytesIO()
        Image.new("RGB", (20, 10), "blue").save(logo, format="PNG")
        logo.seek(0)
        with patch("app.pymupdf.open") as open_svg:
            response = self.client.post(
                "/render",
                data={"markdown": "# Test", "letterhead_preset": "whydrs", "logo": (logo, "logo.png")},
            )
        self.assertEqual(response.status_code, 200)
        open_svg.assert_not_called()

    def test_unknown_letterhead_preset_is_rejected(self):
        response = self.client.post(
            "/render",
            data={"markdown": "# Test", "letterhead_preset": "unknown"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Unknown letterhead preset", response.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
