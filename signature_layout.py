"""Full-resolution signature assets and independent PDF layout in points."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image as PILImage
from PIL import ImageChops, ImageDraw
from reportlab.platypus import Image


TARGET_SIGNATURE_HEIGHT = 38
MAX_SIGNATURE_WIDTH = 180
MIN_LINE_WIDTH = 110
MAX_LINE_WIDTH = 196
LINE_SIDE_PADDING = 8
TOP_PADDING = 3
BASELINE_GAP = 3
BOTTOM_PADDING = 8
DEFAULT_LINE_WIDTH = 132
DEFAULT_HEIGHT = 50
DEFAULT_LINE_Y = 40


@dataclass(frozen=True)
class SignatureLayout:
    width: float
    height: float
    line_y: float
    ink_width: float = 0
    ink_height: float = 0


def create_signature_asset(signature_path: Path | None) -> tuple[Path, SignatureLayout]:
    """Crop empty margins without resampling and calculate printed dimensions separately."""
    signature = None
    if signature_path:
        with PILImage.open(signature_path) as source:
            signature = source.convert("RGBA")
        alpha = signature.getchannel("A")
        if alpha.getextrema() == (255, 255):
            # Remove only pure white paper; preserve every other source pixel.
            diff = ImageChops.invert(signature.convert("RGB"))
            red, green, blue = diff.split()
            alpha = ImageChops.lighter(ImageChops.lighter(red, green), blue)
            signature.putalpha(alpha.point(lambda value: 255 if value else 0))
        bbox = signature.getchannel("A").getbbox()
        signature = signature.crop(bbox) if bbox else None

    if signature is not None:
        scale = min(TARGET_SIGNATURE_HEIGHT / signature.height,
                    MAX_SIGNATURE_WIDTH / signature.width)
        ink_width = signature.width * scale
        ink_height = signature.height * scale
        width = max(MIN_LINE_WIDTH, min(MAX_LINE_WIDTH, ink_width + 2 * LINE_SIDE_PADDING))
        line_y = TOP_PADDING + ink_height + BASELINE_GAP
        layout = SignatureLayout(width, line_y + BOTTOM_PADDING, line_y, ink_width, ink_height)
    else:
        layout = SignatureLayout(DEFAULT_LINE_WIDTH, DEFAULT_HEIGHT, DEFAULT_LINE_Y)
        signature = PILImage.new("RGBA", (DEFAULT_LINE_WIDTH, DEFAULT_HEIGHT), (255, 255, 255, 0))
        ImageDraw.Draw(signature).line((2, DEFAULT_LINE_Y, DEFAULT_LINE_WIDTH - 2, DEFAULT_LINE_Y),
                                       fill=(24, 24, 24, 230), width=1)

    with NamedTemporaryFile(prefix="pdf-compiler-signature-", suffix=".png", delete=False) as temp:
        asset = Path(temp.name)
    signature.save(asset, format="PNG")
    return asset, layout


class SignatureImage(Image):
    """Draw the original raster at its intended size and the signing rule as a vector."""

    def __init__(self, path: Path, layout: SignatureLayout, scale: float = 1.0):
        super().__init__(str(path), layout.width * scale, layout.height * scale)
        self.signature_layout = layout
        self.signature_scale = scale

    def draw(self):
        layout = self.signature_layout
        canvas = self.canv
        canvas.saveState()
        try:
            canvas.scale(self.signature_scale, self.signature_scale)
            if layout.ink_width and layout.ink_height:
                canvas.drawImage(self.filename, (layout.width - layout.ink_width) / 2,
                                 layout.height - TOP_PADDING - layout.ink_height,
                                 layout.ink_width, layout.ink_height, mask="auto")
            canvas.setStrokeColorRGB(0.18, 0.18, 0.18)
            canvas.setLineWidth(1)
            canvas.line(2, layout.height - layout.line_y,
                        layout.width - 2, layout.height - layout.line_y)
        finally:
            canvas.restoreState()
