"""Small web UI for configuring, validating, formatting, and rendering PDFs."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import json

from flask import Flask, jsonify, render_template, request, send_file
import pymupdf
from werkzeug.utils import secure_filename
from compiler.documentAssets import document_in_folder, safe_upload_path, save_document_images

from compiler.configuredRenderer import (
    DATE_FORMATS,
    IMAGE_TREATMENTS,
    PAGE_NUMBER_STYLES,
    SECTION_NUMBERING_STYLES,
    FOOTNOTE_PLACEMENTS,
    LICENSE_PRESETS,
    LetterSettings,
)
from compiler.firstPageLayout import FirstPagePdfRenderer, parse_letterhead_layout
from compiler.emojiRenderer import EMOJI_STYLES, emoji_preview, validate_emoji_style
from pdfCompiler import ADMONITION_DEFAULT_COLORS, ADMONITION_TYPES, LINK_COLOR
from compiler.pdfa4Export import render_pdf as render_with_format
from compiler.legalStyleValidator import validate_legal_style
from compiler.typographyRenderer import (RENDER_STYLES, PROFESSIONAL_TYPOGRAPHY,
                                 PRESENTATION_CONTROLS, PRESENTATION_TOGGLES, TypographySettings)
from compiler.urlValidator import validate_urls
from compiler.markdownFormatter import format_markdown
from compiler.frontmatter import omit_fenced_frontmatter
from compiler.wordExport import WORD_PROFILES, build_word_document

app = Flask(__name__, template_folder="web", static_folder="web/static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

LETTERHEAD_PRESETS = {
    "whydrs": Path(app.static_folder) / "letterheads" / "whydrsLogo.svg",
    "blocktransfer": Path(app.static_folder) / "letterheads" / "blocktransferLogo.png",
}


def truthy(name: str) -> bool:
    return any(
        value in {"1", "true", "on", "yes"}
        for value in request.form.getlist(name)
    )


def form_float(name: str, default: float) -> float:
    value = request.form.get(name, "").strip()
    return default if not value else float(value)


PDF_METADATA_KEYS = ("title", "author", "subject", "keywords")


def submitted_previous_pdf_metadata() -> tuple[dict[str, str], str | None]:
    upload = request.files.get("previous_pdf")
    if not upload or not upload.filename:
        return {}, None

    try:
        with pymupdf.open(stream=upload.read(), filetype="pdf") as previous_pdf:
            metadata = previous_pdf.metadata or {}
    except (pymupdf.FileDataError, RuntimeError, ValueError):
        return {}, "Previous PDF must be a readable PDF."

    return {
        key: str(metadata.get(key) or "").strip()
        for key in PDF_METADATA_KEYS
    }, None


def submitted_markdown() -> tuple[str | None, str | None, Path | None]:
    """Read the Markdown source and retain a safe folder-relative location."""
    folder_files = request.files.getlist("document_files")
    try:
        folder_source = document_in_folder(folder_files)
    except ValueError as exc:
        return None, str(exc), None
    source_upload = request.files.get("source")
    markdown = request.form.get("markdown", "")
    if truthy("edit_markdown"):
        if not markdown.strip():
            return None, "Enter Markdown text before compiling.", None
        if source_upload and source_upload.filename:
            source_path = Path(secure_filename(source_upload.filename) or "document.md")
        else:
            source_path = safe_upload_path(folder_source.filename) if folder_source else Path("document.md")
        return markdown.removeprefix("\ufeff"), None, source_path
    if source_upload and source_upload.filename:
        try:
            text = source_upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            return None, "Markdown uploads must be UTF-8 text.", None
        finally:
            source_upload.stream.seek(0)
        return text, None, Path(secure_filename(source_upload.filename) or "document.md")

    folder_path = safe_upload_path(folder_source.filename) if folder_source else None
    if markdown.strip() and (not folder_source or truthy("edit_markdown")):
        return markdown.removeprefix("\ufeff"), None, folder_path or Path("document.md")
    if folder_source:
        try:
            text = folder_source.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            return None, "Markdown uploads must be UTF-8 text.", None
        finally:
            folder_source.stream.seek(0)
        return text, None, folder_path
    if markdown.strip():
        return markdown.removeprefix("\ufeff"), None, Path("document.md")
    return None, "Upload a Markdown file or folder, or paste Markdown text.", None


def formatted_markdown_filename() -> str:
    source_upload = request.files.get("source")
    if source_upload and source_upload.filename:
        source_name = secure_filename(source_upload.filename) or "document.md"
        stem = Path(source_name).stem or "document"
        suffix = Path(source_name).suffix.lower()
        if suffix not in {".md", ".markdown"}:
            suffix = ".md"
        return f"{stem}-formatted{suffix}"
    return "document-formatted.md"


def preflight_issues(markdown: str) -> list[dict[str, object]]:
    """Run read-only document validation and return UI-ready issues."""
    issues: list[dict[str, object]] = []
    for issue in validate_legal_style(markdown):
        issues.append({"category": "legal_style", **issue.as_dict()})
    for issue in validate_urls(markdown):
        issues.append({"category": "url", **issue.as_dict()})
    return issues


def latest_public_github_commit(repository: str, source_path: str = "") -> str:
    """Resolve the public default-branch revision for a repo or a specific file."""
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("GitHub repository must be in owner/repository format.")
    owner, name = repository.split("/")
    if name in {".", ".."}:
        raise ValueError("Invalid GitHub repository name.")
    if any(part in {".", ".."} for part in source_path.split("/")):
        raise ValueError("GitHub source path cannot contain . or .. segments.")
    params = {"per_page": 1}
    if source_path.strip("/"):
        params["path"] = source_path.strip("/")
    url = f"https://api.github.com/repos/{owner}/{name}/commits?{urlencode(params)}"
    req = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "PDF-Compiler"})
    try:
        with urlopen(req, timeout=6) as response:
            entries = json.load(response)
    except (HTTPError, URLError, TimeoutError, ValueError, OSError) as exc:
        raise ValueError(
            "Could not look up the latest public GitHub commit. Paste its SHA manually, or check the repository and path."
        ) from exc
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        raise ValueError("No public commits found for that repository and source path.")
    sha = entries[0].get("sha", "")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-fA-F]{40,64}", sha):
        raise ValueError("GitHub did not return a valid commit SHA.")
    return sha


@app.get("/")
def index():
    page = render_template(
        "index.html",
        render_styles=RENDER_STYLES,
        presentation_controls=PRESENTATION_CONTROLS,
        presentation_toggles=PRESENTATION_TOGGLES,
        typography_defaults=TypographySettings(),
        render_presets={style: {
            name: (getattr(TypographySettings.for_style(style), name) * 100
                   if name == "blockquote_background_opacity"
                   else getattr(TypographySettings.for_style(style), name))
            for name in PROFESSIONAL_TYPOGRAPHY
        } for style in RENDER_STYLES},
        emoji_styles=EMOJI_STYLES,
        date_formats=DATE_FORMATS,
        image_treatments=IMAGE_TREATMENTS,
        page_number_styles=PAGE_NUMBER_STYLES,
        section_numbering_styles=SECTION_NUMBERING_STYLES,
        footnote_placements=FOOTNOTE_PLACEMENTS,
        license_presets=LICENSE_PRESETS,
        admonition_types=ADMONITION_TYPES,
        admonition_default_colors=ADMONITION_DEFAULT_COLORS,
        today=date.today().isoformat(),
    )
    return page.replace(
        "</body>",
        '  <script src="/static/letterheadPresets.js"></script>\n'
        '  <script src="/static/plainLinkOptions.js"></script>\n'
        '  <script src="/static/renderStyles.js"></script>\n'
        '  <script src="/static/configuration.js"></script>\n'
        '  <script src="/static/emojiStyles.js"></script>\n'
        '  <script src="/static/metadataInheritance.js"></script>\n</body>',
        1,
    )


@app.post("/emoji-preview")
def preview_emoji_style():
    selected = request.form.get("emoji_style", "twemoji")
    uploaded = request.files.get("emoji_pack")
    try:
        with TemporaryDirectory(prefix="pdf-emoji-preview-") as temp:
            pack = None
            if selected != "twemoji" and uploaded and uploaded.filename:
                pack = Path(temp) / "style.zip"
                uploaded.save(pack)
            content = emoji_preview(selected, pack)
        return send_file(BytesIO(content), mimetype="image/png")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/validate")
def validate_markdown():
    markdown, error, source_relative = submitted_markdown()
    if error:
        return jsonify({"valid": False, "error": error, "issues": []}), 400

    # Preflight must not report success for unsafe or unreadable attachments.
    with TemporaryDirectory(prefix="pdf-compiler-validate-") as temp:
        root = Path(temp)
        source = root / (source_relative or Path("document.md"))
        try:
            save_document_images(
                request.files.getlist("document_files"),
                request.files.getlist("inline_images"),
                root,
                source,
            )
        except ValueError as exc:
            return jsonify({"valid": False, "error": str(exc), "issues": []}), 400
    issues = preflight_issues(markdown or "")
    return jsonify({"valid": not issues, "issues": issues})


@app.post("/format")
def format_markdown_source():
    markdown, error, _source_relative = submitted_markdown()
    if error:
        return jsonify({"error": error}), 400

    formatted = format_markdown(markdown or "")
    payload = BytesIO(formatted.encode("utf-8"))
    return send_file(
        payload,
        mimetype="text/markdown; charset=utf-8",
        download_name=formatted_markdown_filename(),
        as_attachment=True,
    )


@app.post("/render")
def render_pdf():
    markdown, error, source_relative = submitted_markdown()
    if error:
        return jsonify({"error": error}), 400

    if truthy("ignore_fenced_frontmatter"):
        markdown = omit_fenced_frontmatter(markdown or "")
        if not markdown.strip():
            return jsonify({"error": "No document content remains after omitting frontmatter."}), 400

    output_format = request.form.get("output_format", "pdf")
    if output_format not in {"pdf", *WORD_PROFILES}:
        return jsonify({"error": "Unknown output format."}), 400
    if output_format != "pdf":
        try:
            payload = build_word_document(
                markdown or "",
                profile=output_format,
                title=request.form.get("title", "").strip(),
                author=request.form.get("author", "").strip(),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        filename = secure_filename(request.form.get("output_name", "document.docx")) or "document.docx"
        filename = re.sub(r"\.(?:pdf|docx)$", "", filename, flags=re.I) + ".docx"
        return send_file(
            BytesIO(payload),
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            download_name=filename,
            as_attachment=True,
        )

    previous_metadata, error = submitted_previous_pdf_metadata()
    if error:
        return jsonify({"error": error}), 400

    # PDF information follows the visible letterhead unless the user supplied
    # an explicit metadata override. Imported metadata fills any remaining gaps.
    letterhead_metadata = {
        "title": request.form.get("document_title", "").strip(),
        "author": request.form.get("wordmark", "").strip(),
        "subject": request.form.get("document_title", "").strip(),
    }

    def metadata_value(name: str) -> str | None:
        return (
            request.form.get(name, "").strip()
            or letterhead_metadata.get(name)
            or previous_metadata.get(name)
            or None
        )

    preset = request.form.get("letterhead_preset", "").strip()
    if preset and preset not in LETTERHEAD_PRESETS:
        return jsonify({"error": f"Unknown letterhead preset: {preset}"}), 400

    with TemporaryDirectory(prefix="pdf-compiler-") as temp:
        root = Path(temp)
        source = root / (source_relative or Path("document.md"))
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(markdown or "", encoding="utf-8")
        try:
            save_document_images(
                request.files.getlist("document_files"),
                request.files.getlist("inline_images"),
                root,
                source,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        internal_assets = root / ".compiler-internal"
        internal_assets.mkdir()
        logo = None
        logo_upload = request.files.get("logo")
        if logo_upload and logo_upload.filename:
            logo_name = secure_filename(logo_upload.filename) or "logo.png"
            logo = internal_assets / logo_name
            logo_upload.save(logo)
        elif preset:
            logo = LETTERHEAD_PRESETS[preset]
            if not logo.exists():
                return jsonify({"error": f"Letterhead preset asset is missing: {preset}"}), 500
            # Raster presets can go directly to the image pipeline.
            if logo.suffix.lower() == ".svg":
                with pymupdf.open(logo) as artwork:
                    logo = internal_assets / "preset-logo.png"
                    artwork[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=True).save(logo)

        signature = None
        signature_upload = request.files.get("signature")
        if signature_upload and signature_upload.filename:
            signature_name = secure_filename(signature_upload.filename) or "signature.png"
            signature = internal_assets / f"signature-{signature_name}"
            signature_upload.save(signature)

        try:
            link_color = request.form.get("link_color", LINK_COLOR).strip()
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", link_color):
                raise ValueError("Link color must be a six-digit hex color, such as #2E732E.")
            draft_footer = truthy("draft_footer")
            latest_commit = request.form.get("latest_commit", "").strip() if draft_footer else ""
            if draft_footer and not latest_commit:
                repository = request.form.get("source_repository", "").strip()
                if repository:
                    latest_commit = latest_public_github_commit(
                        repository, request.form.get("source_path", "").strip()
                    )
            letterhead_layout = parse_letterhead_layout(request.form.get("letterhead_layout", ""))
            settings = LetterSettings(
                show_date=truthy("show_date"),
                date_format=request.form.get("date_format", "month_day_year"),
                custom_date_format=request.form.get("custom_date_format", "%B %d, %Y"),
                date_value=request.form.get("date_value") or None,
                submission_subtitle=request.form.get("submission_subtitle", "").strip(),
                quote_number=request.form.get("quote_number", "").strip(),
                addressee=request.form.get("addressee", "").strip(),
                addressee_box=truthy("addressee_box"),
                logo_treatment=request.form.get("logo_treatment", "preserve"),
                first_page_header=request.form.get("first_page_header", "").strip(),
                remaining_page_header=request.form.get("remaining_page_header", "").strip(),
                page_number_style=request.form.get("page_number_style", "none"),
                draft_footer=draft_footer,
                draft_reference=request.form.get("draft_reference", "").strip() if draft_footer else "",
                latest_commit=latest_commit,
                include_toc=truthy("include_toc"),
                section_numbering=request.form.get("section_numbering", "legal"),
                footnote_placement=request.form.get("footnote_placement", "page"),
                license_preset=request.form.get("license_preset", "none"),
                license_subtitle=request.form.get("license_subtitle", "").strip(),
            )
            render_style = request.form.get("render_style", "classic")
            defaults = TypographySettings.for_style(render_style)
            typography = TypographySettings(
                render_style=render_style,
                body_alignment=request.form.get("body_alignment", defaults.body_alignment),
                **{name: form_float(name, getattr(defaults, name)) for name in PRESENTATION_CONTROLS},
                **{name: truthy(name) if name in request.form else getattr(defaults, name)
                   for name in PRESENTATION_TOGGLES},
                body_font_size=form_float("body_font_size", defaults.body_font_size),
                line_spacing=form_float("line_spacing", defaults.line_spacing),
                blockquote_corner_radius=form_float("blockquote_corner_radius", defaults.blockquote_corner_radius),
                blockquote_color=request.form.get("blockquote_color", "").strip(),
                blockquote_background_color=request.form.get(
                    "blockquote_background_color", ""
                ).strip(),
                blockquote_background_opacity=(
                    form_float("blockquote_background_opacity", defaults.blockquote_background_opacity * 100) / 100.0
                ),
                blockquote_border=truthy("blockquote_border"),
                blockquote_border_width=form_float("blockquote_border_width", defaults.blockquote_border_width),
                admonitions_enabled=(
                    "admonitions_enabled" not in request.form
                    or truthy("admonitions_enabled")
                ),
                admonition_headers={
                    kind: request.form.get(
                        f"admonition_{kind.lower()}_header", ""
                    ).strip()
                    for kind in ADMONITION_TYPES
                },
                admonition_colors={
                    kind: request.form.get(
                        f"admonition_{kind.lower()}_color",
                        ADMONITION_DEFAULT_COLORS[kind],
                    ).strip()
                    for kind in ADMONITION_TYPES
                },
                admonition_indents={
                    kind: form_float(f"admonition_{kind.lower()}_indent", 18.0)
                    for kind in ADMONITION_TYPES
                },
                h1_font_size=form_float("h1_font_size", defaults.h1_font_size),
                h2_font_size=form_float("h2_font_size", defaults.h2_font_size),
                h3_font_size=form_float("h3_font_size", defaults.h3_font_size),
                h4_font_size=form_float("h4_font_size", defaults.h4_font_size),
                footnote_font_size=form_float("footnote_font_size", defaults.footnote_font_size),
                toc_title_font_size=form_float("toc_title_font_size", defaults.toc_title_font_size),
                toc_entry_font_size=form_float("toc_entry_font_size", defaults.toc_entry_font_size),
                wordmark_font_size=form_float("wordmark_font_size", defaults.wordmark_font_size),
                date_font_size=form_float("date_font_size", defaults.date_font_size),
                subtitle_font_size=form_float("subtitle_font_size", defaults.subtitle_font_size),
                header_font_size=form_float("header_font_size", defaults.header_font_size),
                page_number_font_size=form_float("page_number_font_size", defaults.page_number_font_size),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        emoji_style = request.form.get("emoji_style", "twemoji")
        uploaded_emoji = request.files.get("emoji_pack")
        emoji_pack = None
        if emoji_style != "twemoji" and uploaded_emoji and uploaded_emoji.filename:
            emoji_pack = root / "emoji-style.zip"
            uploaded_emoji.save(emoji_pack)
        try:
            validate_emoji_style(emoji_style, emoji_pack)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        output = root / "output.pdf"
        try:
            renderer = FirstPagePdfRenderer(
                source,
                output,
                settings=settings,
                typography=typography,
                logo=logo,
                signature=signature,
                signature_alignment=request.form.get("signature_alignment", "default"),
                signature_block_spacing=form_float("signature_block_spacing", 0),
                signature_line_spacing=form_float("signature_line_spacing", 0),
                wordmark=request.form.get("wordmark", "").strip() or None,
                visible_document_title=request.form.get("document_title", "").strip() or None,
                letterhead_layout=letterhead_layout,
                title=metadata_value("title"),
                author=metadata_value("author"),
                subject=metadata_value("subject"),
                keywords=metadata_value("keywords"),
                smart_quotes=truthy("smart_quotes"),
                hyphenate=truthy("hyphenate"),
                quote_inline_number_footnotes=truthy("quote_inline_number_footnotes"),
                quote_source_before_footnotes=truthy("quote_source_before_footnotes"),
                repeated_footnotes=request.form.get("repeated_footnotes", "reuse"),
                emoji_style=emoji_style,
                emoji_pack=emoji_pack,
                underline_links=truthy("underline_links"),
                hide_url_scheme=truthy("hide_url_scheme"),
                link_color=link_color,
            )
            # For directory uploads, permit sibling directories inside the
            # selected folder, but never paths outside that folder.
            renderer.allowed_image_root = (
                root / source_relative.parts[0]
                if request.files.getlist("document_files") and source_relative
                and len(source_relative.parts) > 1
                else root
            )
            output_format = request.form.get("pdf_format", "standard")
            if output_format not in {"standard", "pdfa4"}:
                return jsonify({"error": "Unsupported PDF output format."}), 400
            render_with_format(renderer, pdfa4=output_format == "pdfa4")
        except (ValueError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 400
        payload = BytesIO(output.read_bytes())

    filename = secure_filename(request.form.get("output_name", "document.pdf")) or "document.pdf"
    if not filename.lower().endswith(".pdf"):
        filename += ".pdf"
    return send_file(payload, mimetype="application/pdf", download_name=filename, as_attachment=False)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
