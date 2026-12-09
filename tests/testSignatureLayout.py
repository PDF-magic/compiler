from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw

from compiler.signatureLayout import (
    DEFAULT_HEIGHT,
    DEFAULT_LINE_WIDTH,
    MAX_LINE_WIDTH,
    MIN_LINE_WIDTH,
    create_signature_asset,
)


class SignatureLayoutTests(unittest.TestCase):
    def make_signature(self, path: Path, size: tuple[int, int]) -> None:
        image = Image.new("RGBA", size, "white")
        draw = ImageDraw.Draw(image)
        draw.line(
            (max(1, size[0] // 10), size[1] * 3 // 4, size[0] * 9 // 10, size[1] // 4),
            fill="black",
            width=max(1, size[1] // 12),
        )
        image.save(path)

    def test_blank_signature_uses_compact_default_line(self):
        asset, layout = create_signature_asset(None)
        try:
            with Image.open(asset) as generated:
                self.assertEqual(generated.size, (DEFAULT_LINE_WIDTH, DEFAULT_HEIGHT))
                self.assertEqual((layout.width, layout.height), (DEFAULT_LINE_WIDTH, DEFAULT_HEIGHT))
        finally:
            asset.unlink(missing_ok=True)

    def test_line_width_tracks_rendered_signature_width_with_bounds(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            narrow = root / "narrow.png"
            wide = root / "wide.png"
            self.make_signature(narrow, (120, 120))
            self.make_signature(wide, (900, 120))

            narrow_asset, narrow_layout = create_signature_asset(narrow)
            wide_asset, wide_layout = create_signature_asset(wide)

            try:
                self.assertGreaterEqual(narrow_layout.width, MIN_LINE_WIDTH)
                self.assertGreater(wide_layout.width, narrow_layout.width)
                self.assertLessEqual(wide_layout.width, MAX_LINE_WIDTH)
            finally:
                narrow_asset.unlink(missing_ok=True)
                wide_asset.unlink(missing_ok=True)

    def test_low_resolution_scan_is_normalized_without_page_sprawl(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            scan = root / "low-res.png"
            self.make_signature(scan, (24, 8))

            asset, layout = create_signature_asset(scan)
            try:
                with Image.open(asset) as generated:
                    self.assertLessEqual(generated.width, 24)
                    self.assertLessEqual(generated.height, 8)
                    self.assertLessEqual(layout.width, MAX_LINE_WIDTH)
                    self.assertLessEqual(layout.height, 60)
                    self.assertIsNotNone(generated.getchannel("A").getbbox())
            finally:
                asset.unlink(missing_ok=True)

    def test_transparent_ink_retains_every_pixel_without_resampling(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "signature.png"
            source = Image.new("RGBA", (2400, 600), (0, 0, 0, 0))
            ImageDraw.Draw(source).line((0, 0, 2399, 599), fill=(10, 20, 30, 128), width=6)
            source.save(path)
            asset, layout = create_signature_asset(path)
            try:
                with Image.open(asset) as generated:
                    self.assertEqual(generated.size, source.size)
                    self.assertEqual(generated.tobytes(), source.tobytes())
                self.assertEqual((layout.ink_width, layout.ink_height), (152, 38))
            finally:
                asset.unlink(missing_ok=True)

    def test_opaque_white_margins_are_cropped_without_losing_faint_ink(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "scan.png"
            source = Image.new("RGB", (1000, 200), "white")
            ImageDraw.Draw(source).line((100, 100, 899, 100), fill=(250, 250, 250), width=1)
            source.save(path)
            asset, layout = create_signature_asset(path)
            try:
                with Image.open(asset) as generated:
                    self.assertEqual(generated.size, (800, 1))
                    self.assertEqual(generated.getpixel((0, 0)), (250, 250, 250, 255))
                self.assertEqual(layout.ink_width, 180)
            finally:
                asset.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
