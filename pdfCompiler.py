#!/usr/bin/env python
"""Compile Markdown into a polished, legal-style PDF.

The renderer began as the comment-letter compiler in WhyDRS/SEC-Comments#67.
It keeps that renderer's legal-style section numbering, page footnotes with
continuation, first-page branding, and basic Markdown formatting while removing
its OCC- and WhyDRS-specific paths and metadata.
"""

from __future__ import annotations

import argparse
from functools import lru_cache
import html
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
import weakref

from PIL import Image as PILImage
from PIL import ImageChops, ImageDraw, ImageOps
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import (
    HRFlowable,
    Image,
    PageBreak,
    SimpleDocTemplate,
    Spacer,
)


from compiler.emojiRenderer import EmojiParagraph as Paragraph, EMOJI_STYLES, render_with_emoji_style, validate_emoji_style
from compiler.pageBreaks import PAGE_BREAK_SENTINEL, normalize_page_breaks
from compiler.documentAssets import resolve_document_image
from compiler.markdownFootnotes import advance_code_fence, extract_footnotes
from compiler.signatureLayout import SignatureImage, SignatureLayout, create_signature_asset


SIGNATURE_SENTINEL = "@@PDF_COMPILER_SIGNATURE_BLOCK@@"
LINK_COLOR = "#2E732E"
ADMONITION_TYPES = ("NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION")
ADMONITION_DEFAULT_COLORS = {
    "NOTE": "#2563EB",
    "TIP": "#2E732E",
    "IMPORTANT": "#7C3AED",
    "WARNING": "#B45309",
    "CAUTION": "#B42318",
}


@lru_cache(maxsize=1)
def compiler_creator() -> str:
    """Credit the running PDF Magic revision without changing document authorship."""
    for name in ("PDF_MAGIC_COMPILER_COMMIT_SHA", "VERCEL_GIT_COMMIT_SHA", "GITHUB_SHA"):
        sha = os.environ.get(name, "").strip()
        if re.fullmatch(r"[0-9a-fA-F]{40,64}", sha):
            return f"PDF Magic Compiler ({sha[:7].lower()})"

    # Only inspect Git when this module is the root of a real checkout. A
    # parent application's repository would identify the wrong compiler.
    checkout = Path(__file__).resolve().parent
    if (checkout / ".git").exists():
        try:
            sha = subprocess.run(
                ["git", "-C", str(checkout), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
                timeout=2,
            ).stdout.strip()
            if re.fullmatch(r"[0-9a-fA-F]{40,64}", sha):
                return f"PDF Magic Compiler ({sha[:7].lower()})"
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            pass

    # Do not substitute today's upstream HEAD: the deployed code may differ.
    return "PDF Magic Compiler"


class RefParagraph(Paragraph):
    def __init__(
        self,
        text: str,
        style: ParagraphStyle,
        refs: list[int] | None = None,
        outline: tuple[str, int] | None = None,
        bulletText: str | None = None,
        **kwargs,
    ):
        self.footnote_refs = refs or []
        self.outline = outline
        super().__init__(text, style, bulletText=bulletText, **kwargs)

    def split(self, availWidth, availHeight):
        pieces = super().split(availWidth, availHeight)

        def references(fragment):
            found = set()
            if isinstance(fragment, (list, tuple)):
                for item in fragment:
                    found.update(references(item))
            else:
                for _index, target in getattr(fragment, "link", []):
                    match = re.fullmatch(r"#footnote-(\d+)", target)
                    if match:
                        found.add(int(match.group(1)))
            return found

        for index, piece in enumerate(pieces):
            present = references(piece.frags)
            piece.footnote_refs = [number for number in self.footnote_refs if number in present]
            piece.outline = self.outline if index == 0 else None
        return pieces

    def draw(self):
        accent = getattr(self.style, "quoteAccent", None)
        if accent is not None and not getattr(self.style, "quotePlain", False):
            self.canv.saveState()
            x = self.style.leftIndent - 10
            padding_top = getattr(self.style, "quotePaddingTop", 6)
            padding_bottom = getattr(self.style, "quotePaddingBottom", 6)
            background_color = getattr(self.style, "quoteBackground", accent)
            opacity = max(0.0, min(1.0, float(getattr(self.style, "quoteBackgroundOpacity", 0.20))))
            fill = colors.Color(
                1 - (1 - background_color.red) * opacity,
                1 - (1 - background_color.green) * opacity,
                1 - (1 - background_color.blue) * opacity,
            )
            self.canv.setFillColor(fill)
            corner_radius = self.style.quoteCornerRadius
            right = self.width - self.style.rightIndent + corner_radius
            bottom, top = -padding_bottom, self.height + padding_top
            radius = min(corner_radius, (top - bottom) / 2, (right - x) / 2)
            bottom_radius = radius if getattr(self.style, "quoteRoundBottom", True) else 0
            top_radius = radius if getattr(self.style, "quoteRoundTop", True) else 0
            background = self.canv.beginPath()
            background.moveTo(x, bottom)
            background.lineTo(right - bottom_radius, bottom)
            if bottom_radius:
                curve = bottom_radius * 0.5522847498
                background.curveTo(
                    right - bottom_radius + curve,
                    bottom,
                    right,
                    bottom + bottom_radius - curve,
                    right,
                    bottom + bottom_radius,
                )
            else:
                background.lineTo(right, bottom)
            background.lineTo(right, top - top_radius)
            if top_radius:
                curve = top_radius * 0.5522847498
                background.curveTo(
                    right,
                    top - top_radius + curve,
                    right - top_radius + curve,
                    top,
                    right - top_radius,
                    top,
                )
            else:
                background.lineTo(right, top)
            background.lineTo(x, top)
            background.close()

            if getattr(self.style, "quoteBorder", False):
                self.canv.setStrokeColor(accent)
                self.canv.setLineWidth(float(getattr(self.style, "quoteBorderWidth", 1.0)))
                self.canv.drawPath(background, stroke=1, fill=1)
            else:
                self.canv.drawPath(background, stroke=0, fill=1)

            self.canv.setStrokeColor(accent)
            self.canv.setLineWidth(2)
            self.canv.line(x, bottom, x, top)
            self.canv.restoreState()
        super().draw()

class TrackingDoc(SimpleDocTemplate):
    def __init__(self, *args, **kwargs):
        self.page_refs: dict[int, list[int]] = {}
        self._outline_levels: list[int] = []
        self._outline_count = 0
        super().__init__(*args, **kwargs)

    def afterFlowable(self, flowable):
        for ref in getattr(flowable, "footnote_refs", []) or []:
            self.page_refs.setdefault(self.page, [])
            if ref not in self.page_refs[self.page]:
                self.page_refs[self.page].append(ref)

        outline = getattr(flowable, "outline", None)
        if outline:
            title, level = outline
            key = f"h-{self.page}-{self._outline_count}"
            self._outline_count += 1
            self.canv.bookmarkPage(key)
            # ReportLab requires a contiguous outline depth starting at zero.
            # Nest by the nearest preceding shallower heading, even when source
            # headings skip levels or the first heading is not top-level.
            while self._outline_levels and self._outline_levels[-1] >= level:
                self._outline_levels.pop()
            self._outline_levels.append(level)
            self.canv.addOutlineEntry(
                title, key, level=len(self._outline_levels) - 1, closed=False
            )


def roman(number: int) -> str:
    values = [
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ]
    output = ""
    for value, symbol in values:
        while number >= value:
            output += symbol
            number -= value
    return output


def alpha(number: int) -> str:
    output = ""
    while number:
        number -= 1
        output = chr(65 + number % 26) + output
        number //= 26
    return output


def format_section_number(style: str, counts: dict[int, int], level: int, *, root_level: int | None = None) -> str:
    """Format only the current heading's number, with level-specific punctuation."""
    if style == "none":
        return ""

    if not counts.get(level, 0):
        return ""
    if root_level is None:
        root_level = min(item for item in counts if item <= level and counts[item])

    if style == "decimal":
        return f"{counts.get(level, 0)}."
    if style not in ("legal", "comment"):
        raise ValueError(f"Unknown section-numbering style: {style}")

    legal_formatters = (
        lambda value: f"{roman(value)}.",
        lambda value: f"{alpha(value)}.",
        lambda value: f"{value}.",
        lambda value: f"{alpha(value).lower()}.",
        lambda value: f"({value})",
        lambda value: f"({alpha(value).lower()})",
    )
    comment_formatters = legal_formatters[:3] + (
        lambda value: f"{alpha(value).lower()})",
        lambda value: f"{roman(value).lower()})",
        lambda value: f"({value})",
    )
    depth = level - root_level
    formatters = comment_formatters if style == "comment" else legal_formatters
    return formatters[depth](counts[level])


def iter_section_headings(markdown: str):
    """Yield actual ATX headings, excluding fenced code and TOC directives."""
    fence_marker: str | None = None
    for line in markdown.splitlines():
        fence_marker, boundary = advance_code_fence(line, fence_marker)
        if boundary or fence_marker is not None:
            continue
        match = re.match(r"^(#{1,6})\s+(.*)$", line.rstrip())
        if match and match.group(2).strip() != "[TOC]":
            yield len(match.group(1)), match.group(2)


def section_root_level(markdown: str) -> int:
    """Find the shallowest heading anywhere in the rendered document."""
    return min((level for level, _ in iter_section_headings(markdown)), default=2)


def advance_section_counts(counts: dict[int, int], level: int) -> None:
    for deeper in range(level + 1, 7):
        counts[deeper] = 0
    counts[level] += 1


def smarten_quotes(text: str) -> str:
    """Return typographic quotes without changing inline-code spans."""

    def transform(segment: str) -> str:
        # Apostrophes inside words are always closing single quotes.
        segment = re.sub(r"(?<=\w)'(?=\w)", "’", segment)
        # Opening marks normally follow whitespace or opening punctuation.
        segment = re.sub(r'(^|[\s(\[{—-])"(?=\S)', r"\1“", segment)
        segment = segment.replace('"', "”")
        segment = re.sub(r"(^|[\s(\[{—-])'(?=\S)", r"\1‘", segment)
        segment = segment.replace("'", "’")
        return segment

    parts = re.split(r"(`[^`\n]*`)", text)
    return "".join(part if index % 2 else transform(part) for index, part in enumerate(parts))



def protect_inline_code(text: str, *, preserve_source: bool = False) -> tuple[str, dict[str, str]]:
    """Protect backtick code spans and escaped backticks from Markdown parsing.

    Code spans use matching backtick-run lengths. Newlines become spaces;
    one surrounding space is removed unless the content is only spaces.
    """
    prefix = "@@PDFCODE"
    while prefix in text:
        prefix += "X"
    replacements: dict[str, str] = {}
    result: list[str] = []
    cursor = 0
    index = 0

    def token(markup: str) -> str:
        placeholder = f"{prefix}{len(replacements)}@@"
        replacements[placeholder] = markup
        return placeholder

    while index < len(text):
        if text[index] != "`":
            index += 1
            continue

        slash_count = 0
        while index > slash_count and text[index - slash_count - 1] == "\\":
            slash_count += 1
        if slash_count % 2:
            result.append(text[cursor:index - 1])
            result.append(token(text[index - 1:index + 1] if preserve_source else "`"))
            index += 1
            cursor = index
            continue

        opening_end = index
        while opening_end < len(text) and text[opening_end] == "`":
            opening_end += 1
        width = opening_end - index
        search = opening_end
        closing_start = -1
        closing_end = -1
        while search < len(text):
            candidate = text.find("`", search)
            if candidate == -1:
                break
            candidate_end = candidate
            while candidate_end < len(text) and text[candidate_end] == "`":
                candidate_end += 1
            if candidate_end - candidate == width:
                closing_start, closing_end = candidate, candidate_end
                break
            search = candidate_end

        if closing_start == -1:
            index = opening_end
            continue

        content = text[opening_end:closing_start].replace("\n", " ")
        if content.startswith(" ") and content.endswith(" ") and content.strip(" "):
            content = content[1:-1]
        result.append(text[cursor:index])
        result.append(token(
            text[index:closing_end] if preserve_source
            else f'<font name="Courier">{html.escape(content, quote=False)}</font>'
        ))
        index = closing_end
        cursor = index

    result.append(text[cursor:])
    return "".join(result), replacements


def extract_body(markdown: str, start_heading: str | None = None) -> str:
    """Return all Markdown, or only the content after an exact heading."""
    if not start_heading:
        return markdown.strip()

    heading = re.escape(start_heading.strip())
    match = re.search(rf"^#{{1,6}}\s+{heading}\s*$", markdown, re.MULTILINE)
    if not match:
        raise ValueError(f"Could not find heading: {start_heading!r}")
    return markdown[match.end() :].strip()


def normalize_atx_headings(markdown: str) -> str:
    """Normalize Markdown ATX headings outside fenced code for all PDF renderers."""
    lines = []
    fence_marker = None
    for line in markdown.splitlines():
        fence_marker, boundary = advance_code_fence(line, fence_marker)
        if not boundary and fence_marker is None:
            match = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$", line)
            if match:
                title = re.sub(r"[ \t]+#+$", "", match.group(2)).strip()
                line = f"{match.group(1)} {title}"
        lines.append(line)
    return "\n".join(lines)


def replace_signature_tags(markdown: str) -> tuple[str, int]:
    """Replace standalone ``[[signature]]`` tags outside fenced code."""
    output: list[str] = []
    count = 0
    fence_marker: str | None = None

    for raw_line in markdown.splitlines():
        fence_marker, boundary = advance_code_fence(raw_line, fence_marker)
        if boundary:
            output.append(raw_line)
            continue

        if fence_marker is None and raw_line.strip().lower() == "[[signature]]":
            output.append(SIGNATURE_SENTINEL)
            count += 1
        else:
            output.append(raw_line)

    return "\n".join(output), count


def infer_signature_author(markdown: str) -> str:
    """Infer one unambiguous printed signer name, never from signature ink or code."""
    names: set[str] = set()
    fence_marker: str | None = None
    awaiting_name = False
    for line in markdown.splitlines():
        fence_marker, boundary = advance_code_fence(line, fence_marker)
        if boundary or fence_marker is not None:
            awaiting_name = False
            continue
        candidate = line.strip()
        if candidate.lower() == "[[signature]]":
            awaiting_name = True
            continue
        if not awaiting_name or not candidate:
            continue
        awaiting_name = False
        # The first nonblank line after the directive is the printed name;
        # later lines are roles, organizations, or other body content.
        candidate = candidate.strip("*_").strip()
        words = candidate.split()
        if not 2 <= len(words) <= 6:
            continue
        particles = {"da", "de", "del", "di", "du", "la", "le", "van", "von"}
        if all(
            (word[0].isupper() or word in particles or
             (word[0].isalpha() and word[0].upper() == word[0].lower()))
            and any(char.isalpha() for char in word)
            and all(char.isalpha() or char in "-.’'" for char in word)
            and (not word.endswith(".") or len(word) == 2 or word in {"Jr.", "Sr."})
            for word in words
        ):
            names.add(" ".join(words))
    return next(iter(names)) if len(names) == 1 else ""


def _delete_generated_asset(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


class PdfRenderer:
    footnote_marker_size = 60.0
    footnote_marker_rise = 35.0
    mute_footnote_markers = True
    horizontal_rule_re = re.compile(r"(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,}")
    url_re = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
    bare_url_re = re.compile(r"https?://[^\s<]+")
    note_ref_re = re.compile(r"\[\^([^\]]+)\]")
    # Caret-free quotation footnotes are numeric and opt-in because [11] can
    # also be ordinary bracketed text. Do not rewrite images or Markdown links.
    quotation_number_ref_re = re.compile(r"(?<!!)\[([0-9]+)\](?!\(|\[)")
    note_number_ref_re = re.compile(r"(?<!\{)\{\s*([^{}]+?)\s*\}(?!\})")
    inline_code_re = re.compile(r"(?<!`)(`+)(?!`)(.*?)\1(?!`)", re.DOTALL)

    def __init__(
        self,
        source: Path,
        output: Path,
        *,
        logo: Path | None = None,
        signature: Path | None = None,
        signature_alignment: str = "default",
        signature_block_spacing: float = 0,
        signature_line_spacing: float = 0,
        wordmark: str | None = None,
        title: str | None = None,
        author: str | None = None,
        start_heading: str | None = None,
        smart_quotes: bool = False,
        hyphenate: bool = False,
        quote_inline_number_footnotes: bool = False,
        quote_source_before_footnotes: bool = False,
        repeated_footnotes: str = "reuse",
        emoji_style: str = "twemoji",
        emoji_pack: Path | None = None,
        underline_links: bool = True,
        link_color: str = LINK_COLOR,
    ):
        self.source = source
        self.output = output
        self.logo = logo
        self.signature = signature
        if signature_alignment not in {"default", "center", "right"}:
            raise ValueError("Unknown signature block alignment.")
        self.signature_alignment = signature_alignment
        for name, value in (("Space before sign-off", signature_block_spacing),
                            ("Space before signature", signature_line_spacing)):
            if not 0 <= value <= 144:
                raise ValueError(f"{name} must be between 0 and 144 points.")
        self.signature_block_spacing = signature_block_spacing
        self.signature_line_spacing = signature_line_spacing
        self.wordmark = wordmark
        self.title = title or source.stem
        self.author = author or ""
        self.smart_quotes = smart_quotes
        self.hyphenate = hyphenate
        self.quote_inline_number_footnotes = quote_inline_number_footnotes
        self.quote_source_before_footnotes = quote_source_before_footnotes
        if repeated_footnotes not in {"reuse", "full", "supra"}:
            raise ValueError("Unknown repeated footnote mode.")
        self.repeated_footnotes = repeated_footnotes
        validate_emoji_style(emoji_style, emoji_pack)
        self.emoji_style = emoji_style
        self.emoji_pack = emoji_pack
        self.underline_links = underline_links
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", link_color):
            raise ValueError("Link color must be a six-digit hex color, such as #2E732E.")
        self.link_color = link_color.upper()
        self.order: list[str] = []
        self.nums: dict[str, int] = {}
        self._signature_asset: Path | None = None
        self._signature_layout: SignatureLayout | None = None
        self._signature_asset_finalizer = None

        pdfmetrics.registerFontFamily(
            "Times-Roman",
            normal="Times-Roman",
            bold="Times-Bold",
            italic="Times-Italic",
            boldItalic="Times-BoldItalic",
        )

        raw = normalize_atx_headings(self.source.read_text(encoding="utf-8-sig"))
        body = extract_body(raw, start_heading)
        self.body_text, self.note_defs = extract_footnotes(body)
        self.body_text = normalize_page_breaks(self.body_text)
        if not self.author.strip():
            self.author = infer_signature_author(self.body_text)
        self._prepare_signature_directives()
        if self.repeated_footnotes != "reuse":
            self.expand_repeated_footnotes()
        self.prime_note_numbers()
        self.styles = self._styles()

        self.page_width, self.page_height = LETTER
        self.left = 0.78 * inch
        self.right = 0.78 * inch
        self.top = 1.02 * inch
        self.bottom = 3.35 * inch
        self.foot_top = 3.05 * inch
        self.max_foot_width = self.page_width - self.left - self.right
        self.max_foot_height = self.foot_top - 0.12 * inch

    def _prepare_signature_directives(self) -> None:
        processed, count = replace_signature_tags(self.body_text)
        if not count:
            return

        if self.signature and not self.signature.exists():
            raise ValueError(f"Signature image not found: {self.signature}")

        asset, self._signature_layout = self._create_signature_asset()
        self._signature_asset = asset
        self._signature_asset_finalizer = weakref.finalize(self, _delete_generated_asset, asset)
        self.body_text = processed.replace(
            SIGNATURE_SENTINEL,
            f"![signature]({asset.as_posix()})",
        )

    def _create_signature_asset(self) -> tuple[Path, SignatureLayout]:
        """Prepare full-resolution ink and its independent print layout."""
        return create_signature_asset(self.signature)

    def _resolve_image_reference(self, reference: str) -> Path:
        """Allow only this renderer's generated signature outside the document root."""
        if self._signature_asset is not None and reference == self._signature_asset.as_posix():
            return self._signature_asset
        return resolve_document_image(self.source, reference, getattr(self, "allowed_image_root", None))

    def _cleanup_signature_asset(self) -> None:
        finalizer = self._signature_asset_finalizer
        if finalizer is not None and finalizer.alive:
            finalizer()

    def _styles(self):
        styles = getSampleStyleSheet()
        base = "Times-Roman"
        bold = "Times-Bold"
        styles.add(
            ParagraphStyle(
                "BodyX",
                parent=styles["Normal"],
                fontName=base,
                fontSize=11,
                leading=14.2,
                hyphenationLang="en_US" if self.hyphenate else "",
                spaceAfter=5.4,
            )
        )
        styles.add(
            ParagraphStyle(
                "H1X",
                parent=styles["Heading1"],
                fontName=bold,
                fontSize=16.5,
                leading=20,
                spaceBefore=10,
                spaceAfter=6.5,
            )
        )
        styles.add(
            ParagraphStyle(
                "H2X",
                parent=styles["Heading2"],
                fontName=bold,
                fontSize=13.7,
                leading=17,
                spaceBefore=8,
                spaceAfter=5,
            )
        )
        styles.add(
            ParagraphStyle(
                "H3X",
                parent=styles["Heading3"],
                fontName=bold,
                fontSize=12.2,
                leading=15.5,
                spaceBefore=7,
                spaceAfter=4,
            )
        )
        styles.add(
            ParagraphStyle(
                "H4X",
                parent=styles["Heading4"],
                fontName=bold,
                fontSize=11,
                leading=14,
                spaceBefore=6,
                spaceAfter=3,
            )
        )
        styles.add(
            ParagraphStyle(
                "QuoteX",
                parent=styles["BodyX"],
                leftIndent=0.25 * inch,
                rightIndent=0.18 * inch + 10,
                quoteAccent=colors.HexColor(self.link_color),
                quoteCornerRadius=10,
                spaceBefore=18,
                spaceAfter=20,
            )
        )
        styles.add(
            ParagraphStyle(
                "QuotationBodyX",
                parent=styles["QuoteX"],
            )
        )
        styles.add(
            ParagraphStyle(
                "QuotationSourceX",
                parent=styles["QuoteX"],
                fontName="Times-Italic",
                fontSize=10,
                leading=13,
                alignment=TA_RIGHT,
            )
        )
        styles.add(
            ParagraphStyle(
                "QuotationFootnoteX",
                parent=styles["QuoteX"],
                fontSize=8.8,
                leading=9.9,
                spaceBefore=0,
                spaceAfter=0,
            )
        )
        for kind, color in ADMONITION_DEFAULT_COLORS.items():
            prefix = f"Admonition{kind.title()}"
            styles.add(
                ParagraphStyle(
                    f"{prefix}BodyX",
                    parent=styles["QuoteX"],
                    quoteAccent=colors.HexColor(color),
                )
            )
            styles.add(
                ParagraphStyle(
                    f"{prefix}HeaderX",
                    parent=styles["QuoteX"],
                    fontName=base,
                    alignment=TA_CENTER,
                    quoteAccent=colors.HexColor(color),
                )
            )
        styles.add(
            ParagraphStyle(
                "ListX",
                parent=styles["BodyX"],
                leftIndent=0.34 * inch,
                firstLineIndent=0,
                bulletIndent=0.16 * inch,
                bulletFontName=base,
                spaceBefore=1.5,
                spaceAfter=4.5,
            )
        )
        styles.add(
            ParagraphStyle(
                "FootX",
                fontName=base,
                fontSize=8.8,
                leading=9.9,
                hyphenationLang="en_US" if self.hyphenate else "",
                leftIndent=0,
                firstLineIndent=0,
                spaceAfter=4,
            )
        )
        # ReportLab otherwise lets long unbroken tokens extend past the frame.
        # Split them so raw URLs and other long text stay within page margins.
        for style in styles.byName.values():
            style.splitLongWords = 1
        return styles

    @staticmethod
    def admonition_kind(text: str) -> str | None:
        match = re.fullmatch(
            r"\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*",
            text.strip(),
            re.IGNORECASE,
        )
        return match.group(1).upper() if match else None

    def admonitions_enabled(self) -> bool:
        return True

    def admonition_header(self, kind: str) -> str:
        return ""

    @staticmethod
    def small_caps_markup(text: str, font_size: float) -> str:
        """Render lowercase runs as reduced uppercase glyphs for small caps."""
        small_size = font_size * 0.82
        parts = re.split(r"(<[^>]+>|&[^;]+;)", text)
        for index, part in enumerate(parts):
            if not part or part.startswith("<") or (
                part.startswith("&") and part.endswith(";")
            ):
                continue
            parts[index] = re.sub(
                r"[a-z]+",
                lambda match: (
                    f'<font size="{small_size:g}">'
                    f"{match.group(0).upper()}</font>"
                ),
                part,
            )
        return "".join(parts)

    @staticmethod
    def quotation_source(text: str) -> str | None:
        match = re.fullmatch(
            r"\[!(?:SOURCE|SRC)\]\s+(.+?)\s*",
            text.strip(),
            re.IGNORECASE,
        )
        return match.group(1) if match else None

    def quotation_footnote_definition(self, text: str) -> tuple[str, str] | None:
        # Explicit caret footnotes work regardless of the shorthand option.
        match = re.fullmatch(r"\[\^([^\]\n]+)\]:\s*(.*?)\s*", text.strip())
        if match:
            return match.group(1), match.group(2)
        if self.quote_inline_number_footnotes:
            match = re.fullmatch(r"\[([0-9]+)\]:\s*(.*?)\s*", text.strip())
            if match:
                return match.group(1), match.group(2)
        return None

    def quotation_local_notes(self, quote_lines: list[str]) -> dict[str, str]:
        return dict(
            definition
            for line in quote_lines[1:]
            if (definition := self.quotation_footnote_definition(line)) is not None
        )

    def quotation_inline(
        self,
        text: str,
        local_notes: dict[str, str],
    ) -> tuple[str, list[int]]:
        """Render quote-local citations without consuming document note numbers."""
        placeholders: dict[str, str] = {}
        shielded, code_spans = protect_inline_code(text)

        def replace_local_ref(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in local_notes:
                return match.group(0)
            placeholder = f"@@QUOTEFOOTNOTE{len(placeholders)}@@"
            placeholders[placeholder] = key
            return placeholder

        text = self.note_ref_re.sub(replace_local_ref, shielded)
        if self.quote_inline_number_footnotes:
            text = self.quotation_number_ref_re.sub(replace_local_ref, text)
        rendered, refs = self.markdown_inline(text, True)
        for placeholder, key in placeholders.items():
            rendered = rendered.replace(
                placeholder,
                f"<super>{html.escape(key)}</super>",
            )
        for placeholder, markup in code_spans.items():
            rendered = rendered.replace(placeholder, markup)
        return rendered, refs

    def quotation_flowables(self, quote_lines: list[str]) -> list[RefParagraph]:
        """Render a first-class quotation with an optional source attribution."""
        source = None
        body_lines: list[str] = []
        local_note_items: list[tuple[str, str]] = []
        for line in quote_lines[1:]:
            parsed_source = self.quotation_source(line)
            if parsed_source is not None:
                source = parsed_source
                continue
            definition = self.quotation_footnote_definition(line)
            if definition is not None:
                local_note_items.append(definition)
                continue
            body_lines.append(line)

        local_notes = dict(local_note_items)

        body_chunks = []
        body_refs = []
        for line in body_lines:
            rendered, refs = self.quotation_inline(line.strip(), local_notes)
            body_chunks.append(rendered)
            body_refs.extend(refs)

        flowables: list[RefParagraph] = []
        while body_chunks and not body_chunks[0]:
            body_chunks.pop(0)
        while body_chunks and not body_chunks[-1]:
            body_chunks.pop()
        body_text = "<br/>".join(body_chunks)
        if body_text:
            body_style = self.styles["QuotationBodyX"]
            if local_note_items or source:
                body_style = ParagraphStyle(
                    "QuotationBodyJoinedX",
                    parent=body_style,
                    quoteRoundBottom=False,
                    quotePaddingBottom=0,
                    spaceAfter=0,
                )
            flowables.append(RefParagraph(body_text, body_style, body_refs))

        def append_source(has_following: bool) -> None:
            rendered_source, source_refs = self.quotation_inline(source, local_notes)
            source_style = self.styles["QuotationSourceX"]
            has_preceding = bool(flowables)
            if has_preceding or has_following:
                source_style = ParagraphStyle(
                    "QuotationSourceJoinedX",
                    parent=source_style,
                    quoteRoundTop=not has_preceding,
                    quoteRoundBottom=not has_following,
                    quotePaddingTop=0 if has_preceding else 6,
                    quotePaddingBottom=0 if has_following else 6,
                    spaceBefore=0,
                    spaceAfter=0,
                )
            flowables.append(
                RefParagraph(f"— {rendered_source}", source_style, source_refs)
            )

        if source and self.quote_source_before_footnotes:
            append_source(has_following=bool(local_note_items))

        for index, (key, note_text) in enumerate(local_note_items):
            rendered_note, note_refs = self.quotation_inline(note_text, local_notes)
            note_style = self.styles["QuotationFootnoteX"]
            has_preceding = bool(flowables)
            has_following = index < len(local_note_items) - 1 or bool(
                source and not self.quote_source_before_footnotes
            )
            if has_preceding or has_following:
                note_style = ParagraphStyle(
                    f"QuotationFootnoteJoinedX{index}",
                    parent=note_style,
                    quoteRoundTop=not has_preceding,
                    quoteRoundBottom=not has_following,
                    quotePaddingTop=0 if has_preceding else 6,
                    quotePaddingBottom=0 if has_following else 6,
                    spaceBefore=0,
                    spaceAfter=0,
                )
            flowables.append(
                RefParagraph(
                    f"{html.escape(key)}. {rendered_note}",
                    note_style,
                    note_refs,
                )
            )

        if source and not self.quote_source_before_footnotes:
            append_source(has_following=False)

        if not flowables:
            flowables.append(RefParagraph("&#160;", self.styles["QuotationBodyX"]))
        return flowables

    @staticmethod
    def blockquote_color(text: str) -> str | None:
        """Return a six-digit hex color from a blockquote color directive."""
        match = re.fullmatch(
            r"\[!COLOR\s+(#[0-9a-fA-F]{6})\]\s*",
            text.strip(),
            re.IGNORECASE,
        )
        return match.group(1).upper() if match else None

    def extract_blockquote_color(
        self,
        quote_lines: list[str],
    ) -> tuple[list[str], str | None]:
        """Remove an optional leading color directive from one blockquote."""
        lines = list(quote_lines)
        if not lines:
            return lines, None

        marker_index = 1 if (
            re.fullmatch(r"\[!QUOTE\]\s*", lines[0].strip(), re.IGNORECASE)
            or self.admonition_kind(lines[0]) is not None
        ) else 0
        if marker_index >= len(lines):
            return lines, None

        color = self.blockquote_color(lines[marker_index])
        if color is None:
            return lines, None

        del lines[marker_index]
        return lines, color

    @staticmethod
    def apply_blockquote_color(
        flowables: list[RefParagraph],
        color: str | None,
    ) -> list[RefParagraph]:
        """Override one blockquote's accent and any accent-derived background."""
        if color is None:
            return flowables

        accent = colors.HexColor(color)
        for index, flowable in enumerate(flowables):
            old_accent = getattr(flowable.style, "quoteAccent", None)
            old_background = getattr(flowable.style, "quoteBackground", None)
            overrides = {"quoteAccent": accent}
            if old_background is None or old_background == old_accent:
                overrides["quoteBackground"] = accent
            flowable.style = ParagraphStyle(
                f"{flowable.style.name}ColorOverride{index}",
                parent=flowable.style,
                **overrides,
            )
        return flowables

    def blockquote_flowables(self, quote_lines: list[str]) -> list[RefParagraph]:
        """Render a normal quote or a GitHub-flavored admonition blockquote."""
        if not quote_lines:
            return []

        quote_lines, color = self.extract_blockquote_color(quote_lines)
        if not quote_lines:
            return []

        if re.fullmatch(r"\[!QUOTE\]\s*", quote_lines[0].strip(), re.IGNORECASE):
            return self.apply_blockquote_color(
                self.quotation_flowables(quote_lines),
                color,
            )

        kind = self.admonition_kind(quote_lines[0])
        if not kind or not self.admonitions_enabled():
            chunks = []
            refs = []
            for quote in quote_lines:
                rendered, quote_refs = self.markdown_inline(quote.strip(), True)
                chunks.append(rendered)
                refs.extend(quote_refs)
            return self.apply_blockquote_color(
                [RefParagraph("<br/>".join(chunks), self.styles["QuoteX"], refs)],
                color,
            )

        body_lines = quote_lines[1:]
        body_chunks = []
        body_refs = []
        for quote in body_lines:
            rendered, quote_refs = self.markdown_inline(quote.strip(), True)
            body_chunks.append(rendered)
            body_refs.extend(quote_refs)

        prefix = f"Admonition{kind.title()}"
        header = self.admonition_header(kind).strip()
        flowables: list[RefParagraph] = []
        has_body = bool(body_lines)

        if header:
            rendered_header, _ = self.markdown_inline(header, False)
            header_style = self.styles[f"{prefix}HeaderX"]
            rendered_header = self.small_caps_markup(
                rendered_header,
                header_style.fontSize,
            )
            if has_body:
                header_style = ParagraphStyle(
                    f"{prefix}HeaderJoinedX",
                    parent=header_style,
                    quoteRoundBottom=False,
                    quotePaddingBottom=0,
                    spaceAfter=0,
                )
            flowables.append(RefParagraph(rendered_header, header_style))

        if has_body or not header:
            body_text = "<br/>".join(body_chunks) if body_chunks else "&#160;"
            body_style = self.styles[f"{prefix}BodyX"]
            if header:
                body_style = ParagraphStyle(
                    f"{prefix}BodyJoinedX",
                    parent=body_style,
                    quoteRoundTop=False,
                    quotePaddingTop=0,
                    spaceBefore=0,
                )
            flowables.append(RefParagraph(body_text, body_style, body_refs))

        return self.apply_blockquote_color(flowables, color)

    def note_number(self, key: str) -> int:
        if key not in self.nums:
            self.nums[key] = len(self.order) + 1
            self.order.append(key)
        return self.nums[key]

    @staticmethod
    def note_destination(number: int) -> str:
        return f"footnote-{number}"

    def expand_repeated_footnotes(self) -> None:
        """Give repeated document citations unique keys without changing the source file."""
        prefix = "pdfcompiler-repeat-"
        reserved = self.body_text + "\n" + "\n".join(self.note_defs) + "\n" + "\n".join(self.note_defs.values())
        while prefix in reserved:
            prefix += "x"
        seen: set[str] = set()
        anchored: set[str] = set()
        previous: str | None = None
        serial = 0

        def full_key(raw: str, local_notes: dict[str, str]) -> str | None:
            # A real definition (including a local one) takes precedence.
            if self.repeated_footnotes != "supra" or not raw.endswith(":full"):
                return None
            key = raw[:-5]
            if raw not in self.note_defs and raw not in local_notes and key in self.note_defs and key not in local_notes:
                return key
            return None

        def expand(text: str, local_notes: dict[str, str]) -> str:
            nonlocal previous, serial

            def replace(match: re.Match[str]) -> str:
                nonlocal previous, serial
                raw = match.group(1)
                if raw in local_notes:
                    return match.group(0)
                marked = full_key(raw, local_notes)
                key = marked if marked is not None else raw
                consecutive = key == previous
                previous = key
                # Do not turn an unresolved reference into an apparently valid citation.
                if key not in self.note_defs:
                    return match.group(0)
                if key not in seen and (key not in anchored or marked is not None):
                    seen.add(key)
                    return f"[^{key}]"
                serial += 1
                alias = f"{prefix}{serial}"
                if self.repeated_footnotes == "full":
                    self.note_defs[alias] = self.note_defs[key]
                elif key not in seen:
                    self.note_defs[alias] = f"_See infra_ note {{{key}}}."
                elif consecutive:
                    self.note_defs[alias] = "_Id._"
                else:
                    self.note_defs[alias] = f"_See supra_ note {{{key}}}."
                return f"[^{alias}]"

            return self.note_ref_re.sub(replace, text)

        # Fence boundaries must be identified before shielding inline code. Preserve
        # original code spans rather than replacing them with rendered HTML.
        lines = self.body_text.splitlines()
        chunks: list[tuple[int, int, str, dict[str, str], dict[str, str]]] = []
        index = 0
        fence_marker: str | None = None
        while index < len(lines):
            fence_marker, boundary = advance_code_fence(lines[index], fence_marker)
            if boundary or fence_marker is not None:
                index += 1
                continue
            start = index
            if lines[index].startswith(">"):
                while index < len(lines) and lines[index].startswith(">"):
                    index += 1
                quote_lines = [line.lstrip(">").strip() for line in lines[start:index]]
                local_notes = self.quotation_local_notes(quote_lines) if (
                    quote_lines and re.fullmatch(r"\[!QUOTE\]\s*", quote_lines[0], re.IGNORECASE)
                ) else {}
            else:
                while index < len(lines) and not lines[index].startswith(">"):
                    _, boundary = advance_code_fence(lines[index], None)
                    if boundary:
                        break
                    index += 1
                local_notes = {}
            chunk = "\n".join(lines[start:index])
            shielded, spans = protect_inline_code(chunk, preserve_source=True)
            chunks.append((start, index, shielded, spans, local_notes))
            for match in self.note_ref_re.finditer(shielded):
                key = full_key(match.group(1), local_notes)
                if key is not None:
                    anchored.add(key)

        for start, end, shielded, spans, local_notes in chunks:
            expanded = expand(shielded, local_notes)
            for token, original in spans.items():
                expanded = expanded.replace(token, original)
            lines[start:end] = expanded.split("\n")
        self.body_text = "\n".join(lines)

    def prime_note_numbers(self) -> None:
        """Assign final note numbers from real footnote citations before rendering."""
        shielded, _ = protect_inline_code(self.body_text)
        lines = shielded.splitlines()
        index = 0
        fence_marker: str | None = None
        while index < len(lines):
            fence_marker, boundary = advance_code_fence(lines[index], fence_marker)
            if boundary or fence_marker is not None:
                index += 1
                continue
            if not lines[index].startswith(">"):
                for match in self.note_ref_re.finditer(
                    self.inline_code_re.sub("", lines[index])
                ):
                    self.note_number(match.group(1))
                index += 1
                continue

            quote_lines = []
            while index < len(lines) and lines[index].startswith(">"):
                quote_lines.append(lines[index].lstrip(">").strip())
                index += 1

            is_quotation = bool(quote_lines) and re.fullmatch(
                r"\[!QUOTE\]\s*",
                quote_lines[0],
                re.IGNORECASE,
            )
            local_notes = self.quotation_local_notes(quote_lines) if is_quotation else {}
            for line in quote_lines:
                for match in self.note_ref_re.finditer(self.inline_code_re.sub("", line)):
                    if match.group(1) not in local_notes:
                        self.note_number(match.group(1))

    def interpolate_note_numbers(self, text: str, *, linked: bool = False) -> str:
        """Replace ``{key}`` with an already-assigned footnote number."""

        def replace(match: re.Match[str]) -> str:
            key = match.group(1).strip()
            number = self.nums.get(key)
            if number is None:
                return match.group(0)
            if linked:
                return f"@@FNREF{number}@@"
            return str(number)

        return self.note_number_ref_re.sub(replace, text)

    @classmethod
    def linkify_urls(cls, text: str, *, underline: bool = True, color: str = LINK_COLOR) -> str:
        """Wrap bare HTTP(S) URLs in ReportLab link markup."""

        def replace(match: re.Match[str]) -> str:
            url = match.group(0)
            trailing = ""
            while url and url[-1] in ".,;:!?":
                trailing = url[-1] + trailing
                url = url[:-1]

            closing_pairs = {")": "(", "]": "[", "}": "{"}
            while url and url[-1] in closing_pairs:
                closing = url[-1]
                opening = closing_pairs[closing]
                if url.count(opening) >= url.count(closing):
                    break
                trailing = closing + trailing
                url = url[:-1]

            if not url:
                return match.group(0)

            href = html.escape(html.unescape(url), quote=True)
            label = f"<u>{url}</u>" if underline else url
            return f'<link href="{href}" color="{color}">{label}</link>{trailing}'

        parts = re.split(r"(<[^>]+>)", text)
        return "".join(
            part if index % 2 else cls.bare_url_re.sub(replace, part)
            for index, part in enumerate(parts)
        )

    def markdown_inline(self, text: str, refs_on: bool = True) -> tuple[str, list[int]]:
        text, code_spans = protect_inline_code(text)
        refs: list[int] = []
        if refs_on:

            def replace_ref(match):
                number = self.note_number(match.group(1))
                refs.append(number)
                return f"@@FNCITE{number}@@"

            text = self.note_ref_re.sub(replace_ref, text)
        else:
            text = self.note_ref_re.sub("", text)

        text = self.interpolate_note_numbers(text, linked=True)
        text = text.replace("&nbsp;", " ")
        markdown_links: dict[str, tuple[str, str]] = {}
        def protect_link(match):
            key = f"@@MDLINK{len(markdown_links)}@@"
            while key in text or key in markdown_links:
                key += "@"
            markdown_links[key] = (match.group(1), match.group(2))
            return key

        text = re.sub(r"(?<!!)\[([^\]\n]+)\]\((https?://(?:[^()\s]|\([^()\s]*\))+)\)",
                      protect_link, text)
        if self.smart_quotes:
            text = smarten_quotes(text)
        text = html.escape(text, quote=False)
        text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
        text = re.sub(r"__([^_]+)__", r"<b>\1</b>", text)
        text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", text)
        text = re.sub(r"(?<![\w/])_([^_\n]+)_(?![\w/])", r"<i>\1</i>", text)
        text = re.sub(
            r"@@FNCITE(\d+)@@",
            lambda match: (
                f'<link href="#footnote-{match[1]}">'
                f'{self.footnote_marker(int(match[1]))}</link>'
            ),
            text,
        )
        text = re.sub(
            r"@@FNREF(\d+)@@",
            r'<link href="#footnote-\1">\1</link>',
            text,
        )
        # An adjacent code span must not be swallowed by a bare URL.
        parts = (
            re.split("(" + "|".join(map(re.escape, code_spans)) + ")", text)
            if code_spans else [text]
        )
        text = "".join(
            part if part in code_spans else self.linkify_urls(
                part, underline=self.underline_links, color=self.link_color
            )
            for part in parts
        )
        for placeholder, (label, url) in markdown_links.items():
            if self.smart_quotes:
                label = smarten_quotes(label)
            label = html.escape(label, quote=False)
            label = re.sub(r"\*\*([^*]+)\*\*|__([^_]+)__",
                           lambda m: f"<b>{m.group(1) or m.group(2)}</b>", label)
            label = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)|(?<![\w/])_([^_\n]+)_(?![\w/])",
                           lambda m: f"<i>{m.group(1) or m.group(2)}</i>", label)
            if self.underline_links:
                label = f"<u>{label}</u>"
            href = html.escape(url, quote=True)
            text = text.replace(placeholder, f'<link href="{href}" color="{self.link_color}">{label}</link>')
        for placeholder, markup in code_spans.items():
            text = text.replace(placeholder, markup)
        return text, refs

    def code_paragraph(self, text: str) -> RefParagraph:
        """Render a fenced-code line literally, without Markdown substitutions."""
        style = ParagraphStyle("CodeLineX", parent=self.styles["BodyX"], hyphenationLang="")
        return RefParagraph(html.escape(text, quote=False), style, [])

    def paragraph(self, text: str, style: ParagraphStyle) -> RefParagraph | PageBreak:
        if text.strip() == PAGE_BREAK_SENTINEL:
            return PageBreak()
        rendered, refs = self.markdown_inline(text, True)
        return RefParagraph(rendered, style, refs)

    @staticmethod
    def list_indent_columns(indent: str) -> int:
        """Return Markdown indentation width, expanding tabs to four-column stops."""
        return len(indent.expandtabs(4))

    def list_item(
        self,
        text: str,
        marker: str = "-",
        indent_columns: int = 0,
    ) -> RefParagraph:
        rendered, refs = self.markdown_inline(text, True)
        base_style = self.styles["ListX"]
        indent_columns = max(0, indent_columns)
        if indent_columns:
            offset = indent_columns * 0.075 * inch
            style = ParagraphStyle(
                f"ListXIndent{indent_columns}",
                parent=base_style,
                leftIndent=base_style.leftIndent + offset,
                bulletIndent=base_style.bulletIndent + offset,
            )
        else:
            style = base_style
        return RefParagraph(rendered, style, refs, bulletText=marker)

    def document_heading(self, text: str, anchor: str | None = None) -> RefParagraph:
        """Render an unnumbered Markdown H1 and expose it in the document outline."""
        base = self.styles["H1X"]
        style = ParagraphStyle(
            "DocumentHeadingX", parent=base,
            fontSize=base.fontSize * 1.2, leading=base.leading * 1.2,
            keepWithNext=True,
        )
        rendered, refs = self.markdown_inline(text, True)
        if anchor is not None:
            rendered = f'<a name="{anchor}"/>{rendered}'
        return RefParagraph(rendered, style, refs, outline=(text.strip(), -1))

    @staticmethod
    def clean_heading(text: str) -> str:
        return re.sub(
            r"^\s*(?:\d+(?:\.\d+)*\.?|[IVXLCDM]+\.?|[A-Z]\.)(?:\s+|$)",
            "",
            text,
        ).strip()

    def align_signature_blocks(self, story):
        """Align short closing paragraphs surrounding a real signature tag."""
        alignment, image_alignment = {
            "default": (TA_LEFT, "LEFT"),
            "center": (TA_CENTER, "CENTER"),
            "right": (TA_RIGHT, "RIGHT"),
        }[self.signature_alignment]

        def closing_text(item):
            if not isinstance(item, RefParagraph) or item.outline or item.footnote_refs:
                return None
            if item.style.name not in {"BodyX", "OpeningBodyX"}:
                return None
            text = item.getPlainText().strip()
            # Do not absorb ordinary prose, headings, quotations, or appendices.
            if not text or len(text) > 120 or len(text.split()) > 12:
                return None
            return text

        def align_text(item):
            item.style = ParagraphStyle(
                "SignatureTextX", parent=item.style, alignment=alignment,
                leftIndent=0, rightIndent=0, firstLineIndent=0,
            )

        spacing = {}
        for index, item in enumerate(story):
            if not isinstance(item, SignatureImage):
                continue
            item.hAlign = image_alignment
            start = index
            if index:
                preceding = closing_text(story[index - 1])
                if preceding and preceding.endswith(","):
                    start -= 1
                    align_text(story[start])
            end = index
            for following in story[index + 1:]:
                text = closing_text(following)
                if not text or text.endswith((".", "?", "!", ";")):
                    break
                end += 1
                align_text(following)
            # Insert explicit spacers after scanning, so paragraph spacing does not
            # collapse them and the closing remains a single keep-with-next chain.
            spacing[start] = spacing.get(start, 0) + self.signature_block_spacing
            spacing[index] = spacing.get(index, 0) + self.signature_line_spacing
            # Keep the closing together when it fits on a fresh page.
            for member in story[start:end]:
                member.keepWithNext = True
        for index, height in sorted(spacing.items(), reverse=True):
            if height:
                spacer = Spacer(1, height)
                spacer.keepWithNext = True
                story.insert(index, spacer)

    def markdown_image(self, image_path: Path) -> Image:
        """Size embedded Markdown images to the document's available body frame."""
        signature_layout = self._signature_layout if image_path == self._signature_asset else None
        if signature_layout is not None:
            width, height = signature_layout.width, signature_layout.height
        else:
            with PILImage.open(image_path) as source_image:
                width, height = source_image.size

        # SimpleDocTemplate frames have 6-point padding on every edge.
        # Reserve the following 8-point gap and 1 point for fit-rounding safety.
        max_width = min(6.45 * inch, self.page_width - self.left - self.right - 12)
        max_height = self.page_height - self.top - self.bottom - 12 - 8 - 1
        scale = min(max_width / width, max_height / height, 1.0)

        if signature_layout is not None:
            flowable = SignatureImage(image_path, signature_layout, scale)
        else:
            flowable = Image(str(image_path), width * scale, height * scale)
        flowable.spaceAfter = 8
        return flowable

    def build_story(self, extra_pages: int = 0):
        story = []
        paragraph_lines: list[str] = []
        quote_lines: list[str] = []
        fence_marker: str | None = None
        root_level = section_root_level(self.body_text)
        counts = {level: 0 for level in range(root_level, 7)}

        def flush_paragraph():
            nonlocal paragraph_lines
            if paragraph_lines:
                text = " ".join(line.strip() for line in paragraph_lines if line.strip())
                story.append(self.paragraph(text, self.styles["BodyX"]))
                paragraph_lines = []

        def flush_quote():
            nonlocal quote_lines
            if quote_lines:
                story.extend(self.blockquote_flowables(quote_lines))
                quote_lines = []

        def add_heading(level: int, heading: str):
            advance_section_counts(counts, level)
            tag = format_section_number("legal", counts, level, root_level=root_level)

            label = f"{tag} {self.clean_heading(heading)}"
            rendered, refs = self.markdown_inline(label, True)
            depth = level - root_level
            style = self.styles[f"H{min(depth + 1, 4)}X"]
            story.append(RefParagraph(rendered, style, refs, outline=(label, depth)))

        for raw_line in self.body_text.splitlines():
            line = raw_line.rstrip()

            fence_marker, boundary = advance_code_fence(line, fence_marker)
            if boundary:
                flush_paragraph()
                flush_quote()
                continue
            if fence_marker is not None:
                if line.strip():
                    story.append(self.code_paragraph(line))
                continue
            if not line.strip():
                flush_paragraph()
                flush_quote()
                continue
            if self.horizontal_rule_re.fullmatch(line.strip()):
                flush_paragraph()
                flush_quote()
                story += [
                    Spacer(1, 4),
                    HRFlowable(
                        width="100%",
                        thickness=0.5,
                        color=colors.HexColor("#9AA3AE"),
                    ),
                    Spacer(1, 7),
                ]
                continue

            image_match = re.match(r"!\[[^\]]*\]\(([^)]+)\)", line.strip())
            if image_match:
                self._resolve_image_reference(image_match.group(1))
                flush_paragraph()
                flush_quote()
                image_path = (self.source.parent / image_match.group(1)).resolve()
                if image_path.exists():
                    story.append(self.markdown_image(image_path))
                continue

            if line.startswith(">"):
                flush_paragraph()
                quote_lines.append(line.lstrip(">").strip())
                continue

            heading_match = re.match(r"^(#{1,6})\s+(.*)$", line)
            if heading_match:
                flush_paragraph()
                flush_quote()
                level = len(heading_match.group(1))
                if heading_match.group(2).strip() != "[TOC]":
                    add_heading(level, heading_match.group(2))
                continue

            list_match = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
            if list_match:
                flush_paragraph()
                flush_quote()
                marker = list_match.group(2) if list_match.group(2).endswith(".") else "-"
                story.append(
                    self.list_item(
                        list_match.group(3),
                        marker,
                        self.list_indent_columns(list_match.group(1)),
                    )
                )
                continue

            paragraph_lines.append(line)

        flush_paragraph()
        flush_quote()
        self.align_signature_blocks(story)
        for _ in range(extra_pages):
            story += [PageBreak(), Spacer(1, 1)]
        return story

    def footnote_marker(self, number: int) -> str:
        """Use the same relative superscript typography for citations and note labels."""
        label = str(number)
        if self.mute_footnote_markers:
            label = f'<font color="#666666">{label}</font>'
        return (
            f'<super size="{self.footnote_marker_size:g}%" rise="{self.footnote_marker_rise:g}%">'
            f"{label}</super>"
        )

    def footnote_paragraph(self, number: int) -> Paragraph:
        key = self.order[number - 1]
        text, _ = self.markdown_inline(
            self.note_defs.get(key, f"Missing footnote definition for {key}."),
            False,
        )
        paragraph = Paragraph(f"{self.footnote_marker(number)} {text}", self.styles["FootX"])
        paragraph.footnote_number = number
        return paragraph

    def process_page_items(self, items: list[Paragraph]) -> list[Paragraph]:
        y = self.max_foot_height
        remaining: list[Paragraph] = []
        for index, paragraph in enumerate(items):
            _, height = paragraph.wrap(self.max_foot_width, y)
            if height <= y:
                y -= height + self.footnote_gap()
                continue

            pieces = paragraph.split(self.max_foot_width, y)
            if pieces:
                first = pieces[0]
                _, first_height = first.wrap(self.max_foot_width, y)
                if first_height <= y:
                    y -= first_height + self.footnote_gap()
                    remaining.extend(pieces[1:])
                else:
                    remaining.append(paragraph)
            else:
                remaining.append(paragraph)
            remaining.extend(items[index + 1 :])
            break
        return remaining

    def footnote_gap(self) -> float:
        return self.styles["FootX"].spaceAfter

    @staticmethod
    def first_citation_refs_by_page(page_refs: dict[int, list[int]]) -> dict[int, list[int]]:
        """Assign each document footnote number to its first cited page.

        Superscripts retain their original references; only the definitions to
        be laid out are filtered. Full and short-note modes use distinct numbers.
        """
        first_refs: dict[int, list[int]] = {}
        seen: set[int] = set()
        for page in sorted(page_refs):
            for number in page_refs[page]:
                if number not in seen:
                    first_refs.setdefault(page, []).append(number)
                    seen.add(number)
        return first_refs

    def continuation_pages_needed(self, page_refs: dict[int, list[int]], base_pages: int) -> int:
        page_refs = self.first_citation_refs_by_page(page_refs)
        carry: list[Paragraph] = []
        extra = 0
        page = 1
        while page <= base_pages or carry:
            refs = page_refs.get(page, []) if page <= base_pages else []
            items = carry + [self.footnote_paragraph(number) for number in refs]
            carry = self.process_page_items(items) if items else []
            if page > base_pages:
                extra += 1
            if extra > 30:
                raise RuntimeError("Footnote continuation required more than 30 pages")
            page += 1
        return extra

    def draw_branding(self, canvas, doc):
        if not (self.logo and self.logo.exists()) and not self.wordmark:
            return

        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#1F2937"))
        canvas.setLineWidth(0.7)
        if self.logo and self.logo.exists():
            with PILImage.open(self.logo) as image:
                width, height = image.size
            target_width = 1.55 * inch
            target_height = target_width * height / width
            if target_height > 0.42 * inch:
                target_height = 0.42 * inch
                target_width = target_height * width / height
            canvas.drawImage(
                str(self.logo),
                doc.leftMargin,
                self.page_height - 0.63 * inch,
                width=target_width,
                height=target_height,
                preserveAspectRatio=True,
                mask="auto",
            )
        elif self.wordmark:
            canvas.setFont("Times-Bold", 18)
            canvas.drawString(doc.leftMargin, self.page_height - 0.58 * inch, self.wordmark)

        canvas.line(
            doc.leftMargin,
            self.page_height - 0.78 * inch,
            self.page_width - doc.rightMargin,
            self.page_height - 0.78 * inch,
        )
        canvas.restoreState()

    def first_pass_note_destinations(self, canvas, doc):
        if doc.page != 1:
            return
        for number in range(1, len(self.order) + 1):
            canvas.bookmarkPage(self.note_destination(number))

    def page_drawer(self, page_refs: dict[int, list[int]]):
        page_refs = self.first_citation_refs_by_page(page_refs)
        carry: list[Paragraph] = []
        anchored_notes: set[int] = set()

        def anchor_note(canvas, doc, paragraph: Paragraph, top: float) -> None:
            number = getattr(paragraph, "footnote_number", None)
            if number is None or number in anchored_notes:
                return
            canvas.bookmarkHorizontalAbsolute(
                self.note_destination(number),
                top,
                left=doc.leftMargin,
            )
            anchored_notes.add(number)

        def draw(canvas, doc):
            nonlocal carry
            canvas.setCreator(compiler_creator())
            if doc.page == 1:
                self.draw_branding(canvas, doc)

            refs = page_refs.get(doc.page, [])
            items = carry + [self.footnote_paragraph(number) for number in refs]
            carry = []
            if not items:
                return

            canvas.saveState()
            yline = 0.30 * inch + self.foot_top
            canvas.setStrokeColor(colors.HexColor("#B8C0CC"))
            canvas.setLineWidth(0.45)
            canvas.line(doc.leftMargin, yline, self.page_width - doc.rightMargin, yline)
            y = yline - 0.08 * inch

            for index, paragraph in enumerate(items):
                available = y - 0.24 * inch
                _, height = paragraph.wrap(self.max_foot_width, available)
                if height <= available:
                    y -= height
                    anchor_note(canvas, doc, paragraph, y + height)
                    paragraph.drawOn(canvas, doc.leftMargin, y)
                    y -= self.footnote_gap()
                    continue

                pieces = paragraph.split(self.max_foot_width, available)
                if pieces:
                    first = pieces[0]
                    _, first_height = first.wrap(self.max_foot_width, available)
                    if first_height <= available:
                        y -= first_height
                        anchor_note(canvas, doc, paragraph, y + first_height)
                        first.drawOn(canvas, doc.leftMargin, y)
                        carry = pieces[1:] + items[index + 1 :]
                        break
                carry = items[index:]
                break

            canvas.restoreState()

        draw.carry = lambda: carry
        return draw

    def document(self, path: Path) -> TrackingDoc:
        return TrackingDoc(
            str(path),
            pagesize=LETTER,
            leftMargin=self.left,
            rightMargin=self.right,
            topMargin=self.top,
            bottomMargin=self.bottom,
            title=self.title,
            author=self.author,
        )

    @render_with_emoji_style
    def build(self) -> tuple[int, int, int]:
        self.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.output.with_suffix(".tmp.pdf")
        if tmp.exists():
            tmp.unlink()

        try:
            first_doc = self.document(tmp)
            first_doc.build(
                self.build_story(),
                onFirstPage=self.first_pass_note_destinations,
                onLaterPages=lambda _canvas, _doc: None,
            )

            extra_pages = self.continuation_pages_needed(first_doc.page_refs, first_doc.page)
            drawer = self.page_drawer(first_doc.page_refs)
            final_doc = self.document(self.output)
            final_doc.build(
                self.build_story(extra_pages),
                onFirstPage=drawer,
                onLaterPages=drawer,
            )

            if drawer.carry():
                raise RuntimeError("Footnote continuation text remained after final page")
            return final_doc.page, len(self.order), extra_pages
        finally:
            if tmp.exists():
                tmp.unlink()
            self._cleanup_signature_asset()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Markdown source file")
    parser.add_argument(
        "--output",
        type=Path,
        help="PDF output path (default: source path with .pdf suffix)",
    )
    parser.add_argument("--logo", type=Path, help="First-page logo image")
    parser.add_argument(
        "--signature",
        type=Path,
        help="Optional handwritten signature image used by [[signature]] tags",
    )
    parser.add_argument("--signature-alignment", choices=("default", "center", "right"), default="default",
                        help="Align the signature, closing, and signer details (default: left)")
    parser.add_argument("--signature-block-spacing", type=float, default=0,
                        help="Extra points before the sign-off (0–144)")
    parser.add_argument("--signature-line-spacing", type=float, default=0,
                        help="Extra points before the signing line or signature (0–144)")
    parser.add_argument(
        "--wordmark",
        help="Text wordmark used when no logo file is supplied",
    )
    parser.add_argument("--title", help="PDF document title metadata")
    parser.add_argument("--author", help="PDF document author metadata")
    parser.add_argument("--pdfa4", action="store_true", help="Export validated PDF/A-4 (requires pikepdf and veraPDF)")
    parser.add_argument(
        "--render-style", choices=("classic", "professional"), default="classic",
        help="Presentation style (professional uses a restrained filing layout)",
    )
    parser.add_argument(
        "--start-heading",
        help="Compile only content after an exact Markdown heading",
    )
    parser.add_argument(
        "--smart-quotes",
        action="store_true",
        help="Convert straight quotes to typographic quotes in rendered text",
    )
    parser.add_argument("--hyphenate", action="store_true", help="Enable automatic English hyphenation in prose and footnotes (off by default)")
    parser.add_argument("--emoji-style", choices=tuple(EMOJI_STYLES), default="twemoji",
                        help="Author-selected fixed emoji artwork style")
    parser.add_argument("--emoji-pack", type=Path,
                        help="PNG ZIP asset pack for a non-Twemoji style")
    parser.add_argument(
        "--quote-inline-number-footnotes",
        action="store_true",
        help="Interpret [11] citations and [11]: definitions inside [!QUOTE] blocks (off by default)",
    )
    parser.add_argument(
        "--quote-source-before-footnotes",
        action="store_true",
        help="Place [!SOURCE] attribution before quote-local footnotes (off by default)",
    )
    parser.add_argument(
        "--repeated-footnotes", choices=("reuse", "full", "supra"), default="reuse",
        help="Reuse note numbers, or generate full or Id./supra/infra notes for repeated citations",
    )
    args = parser.parse_args()

    output = args.output or args.source.with_suffix(".pdf")
    renderer_class = PdfRenderer
    presentation = {}
    if args.render_style == "professional":
        from compiler.firstPageLayout import FirstPagePdfRenderer
        from compiler.configuredRenderer import LetterSettings
        from compiler.typographyRenderer import TypographySettings

        renderer_class = FirstPagePdfRenderer
        presentation = {
            "settings": LetterSettings(show_date=False, page_number_style="page_number_of_total"),
            "typography": TypographySettings.for_style("professional"),
        }
    renderer = renderer_class(
        args.source,
        output,
        logo=args.logo,
        signature=args.signature,
        signature_alignment=args.signature_alignment,
        signature_block_spacing=args.signature_block_spacing,
        signature_line_spacing=args.signature_line_spacing,
        wordmark=args.wordmark,
        title=args.title,
        author=args.author,
        start_heading=args.start_heading,
        smart_quotes=args.smart_quotes,
        hyphenate=args.hyphenate,
        quote_inline_number_footnotes=args.quote_inline_number_footnotes,
        quote_source_before_footnotes=args.quote_source_before_footnotes,
        repeated_footnotes=args.repeated_footnotes,
        emoji_style=args.emoji_style,
        emoji_pack=args.emoji_pack,
        **presentation,
    )
    from compiler.pdfa4Export import render_pdf
    pages, footnotes, continuations = render_pdf(renderer, pdfa4=args.pdfa4)
    print(output)
    print(f"pages: {pages}")
    print(f"footnotes: {footnotes}")
    print(f"continuation pages: {continuations}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
