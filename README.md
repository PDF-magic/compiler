# PDF Compiler

A reusable Markdown-to-PDF renderer for polished, legal-style documents, with a browser configurator for presentation, metadata, validation, section structure, and output settings.

## Install

```bash
python -m pip install -r requirements.txt
```

## Web configurator

Emoji retain their original Unicode characters in the PDF text stream while
rendering as author-selected fixed-color artwork. Each color emoji has an inline
Type 3 text glyph with a ToUnicode mapping for the exact original sequence
(including skin tones, variation selectors, and joined emoji). Copying or
extracting the surrounding paragraph can therefore recover its Unicode emoji.
Twemoji is bundled by default; other styles require a PNG ZIP pack. Viewer
support for complex Unicode copy/paste varies. Twemoji credits are in
[the emoji asset notes](assets/twemoji/README.md).

Run the web app:

```bash
python app.py
```

Then open `http://127.0.0.1:5000`.

The configurator accepts an uploaded Markdown file or pasted Markdown and lets you control the generated PDF without modifying the source text. Settings include:

- output filename
- PDF metadata beneath Letterhead: Title and Subject inherit the visible document title, Author inherits the wordmark, and each can be overridden independently
- optional previous PDF upload that fills otherwise-unset Title, Author, Subject, and Keywords; manual metadata values take priority
- optional automatic English word hyphenation in prose and footnotes (Typography → Paragraphs; off by default)
- Markdown section headings (`#` through `######`), numbered relative to the highest heading when numbering is enabled
- clickable Markdown link labels and bare HTTP(S) URLs
- optional smart quotes in rendered text
- section numbering relative to the highest heading: legal (`I.`, `A.`, `1.`, `a.`, `(1)`, `(a)`), comment (`I.`, `A.`, `1.`, `a)`, `i)`, `(1)`), independent decimal counters, or no visible numbering
- optional visible table of contents using the generated section labels and page locations
- image insertion and document-folder upload, including Markdown with nested raster images
- uploaded logo or text wordmark
- logo treatment: preserve as uploaded, auto-trim empty padding, or auto-trim and optimize for monochrome printing
- optional handwritten signature image rendered over a signing line by a standalone `[[signature]]` Markdown tag
- first-page date and date format, including `September 6, 2026`, `6 Sep 2026`, `6 September 2026`, ISO, US numeric, or a custom `strftime` format
- submission subtitle such as `Submitted by email` or `Submitted via FedEx`
- optional `Quote #` reference rendered in the top-right of the first page
- addressee text with an optional bordered letterhead box
- separate first-page and remaining-page header text, with clickable Markdown links and inline bold/italic formatting
- footer page-count styles: none, `1`, `Page 1`, `1 of 5`, or `Page 1 of 5`
- optional subdued `DRAFT` footer watermark with optional reference and source commit details on every page, including footnote continuations
- optional legal-style preflight validation; findings do not block PDF rendering
- optional HTTP(S) URL validation and canonicalization checks

Every generated PDF identifies the **PDF Magic Compiler** in its PDF **Creator** metadata, with the running compiler commit's seven-character short SHA when available (for example, `PDF Magic Compiler (abcdef1)`). The document **Author** remains whatever the user entered or inherited; software attribution does not replace document authorship. The compiler reads `PDF_MAGIC_COMPILER_COMMIT_SHA`, `VERCEL_GIT_COMMIT_SHA`, or `GITHUB_SHA` (in that order), or uses HEAD of a local compiler Git checkout. Set `PDF_MAGIC_COMPILER_COMMIT_SHA` to the deployed compiler's full SHA when hosting without its Git checkout. If the running revision cannot be verified, it writes only `PDF Magic Compiler` instead of guessing from the latest upstream commit. This attribution is distinct from any draft-footer SHA, which identifies the source document.

The **Running header & footer** step includes an opt-in draft watermark. Leave the metadata fields blank for a plain DRAFT footer, or add an optional draft reference and commit SHA to identify the exact source revision. Alternatively, supply a public GitHub repository (`owner/repository`) and optionally the relative source path; when the SHA field is blank, the compiler resolves the latest commit on the repository's default branch, or the most recent commit affecting that file. The commit is resolved when compiling, not continuously updated after download. GitHub lookup uses its unauthenticated public API; private repositories and rate-limited lookups require a manually pasted SHA. The compiler cannot infer a source commit from a file uploaded through the browser. This footer is disabled by default and is separate from the page-number style.

Section structure is always written into the PDF outline/bookmark metadata. Turning off the visible table of contents only removes the TOC pages, and choosing no visible section numbering only removes numbering from displayed section labels; neither setting removes the PDF section outline.

## Table of contents placement

Put `[[TOC]]` on its own line where the visible table of contents should appear in the Markdown body:

```markdown
Introductory text.

[[TOC]]

## First section
```

The TOC marker can also be written as a Markdown heading using `[TOC]` as the complete heading text. All six heading levels are supported, and the generated “Table of Contents” title uses the corresponding heading style:

```markdown
# [TOC]

## First section
```

The same works with `## [TOC]` through `###### [TOC]`. Heading-form markers are insertion directives only: they are not numbered, added to the PDF outline, or listed inside the TOC itself.

A standalone TOC marker enables the visible TOC even when the configurator checkbox is off. When the checkbox is on, the marker overrides the default placement at the start of the document. Only the first standalone marker inserts the TOC; later standalone markers are ignored. Both `[[TOC]]` and heading-form markers inside fenced code blocks remain literal text, so documentation examples can safely show the syntax.

The preflight validator reports line and column locations for required legal-style italics such as `_See_`, `_See, e.g.,_`, `_Id._`, `_Ibid._`, `_supra_`, `_infra_`, `_available at_`, and `_note_ 4`. These checks are case-insensitive. It also checks HTTP(S) URLs for valid structure and resolvable public hostnames, rejecting malformed, nonexistent, localhost, and private-network targets. HTTP URLs must use HTTPS when the same public host can complete a valid TLS connection; HTTP remains allowed when HTTPS is unavailable. Root URLs omit the trailing slash (`https://example.com`, not `https://example.com/`), while trailing slashes on non-root paths remain allowed. Validation is read-only and does not rewrite Markdown.

The web configurator can embed document images without using the CLI. Attach images to a single Markdown upload using **Image files**. Successive selections retain earlier attachments; selecting an existing filename replaces its contents without changing existing references. Remove individual attachments from the list. Click **Insert selected images into Markdown** to add references for the latest selection. Alternatively, choose a **Document folder** containing Markdown files and images. If multiple Markdown files are present, the unique README.md (or README.markdown) nearest the folder root is selected; accompanying PDFs are ignored rather than uploaded by the browser. If no unambiguous README exists, select the intended Markdown file directly. The selected source's relative image paths are preserved; nested paths such as `![Evidence](images/evidence.png)` are preserved. PNG, JPEG, GIF, WebP, BMP and TIFF are supported. SVG, scripts, HTML, invalid images, duplicate filenames and directory traversal are rejected. Image attachments remain selected in the current browser page for repeated compilations; the server stages them in a temporary directory and does not retain them after compilation. Uploads remain subject to the 20 MB request limit.

The web configurator renders the entire supplied Markdown document by default. Enable **Ignore fenced frontmatter in the rendered document** on the Document tab to omit a leading, closed backtick-fenced metadata block containing at least two recognized document fields (such as `title`, `means`, `date`, and `addressee`). This applies to PDF and Word exports without populating letterhead settings, modifying the source, or removing subsequent code blocks. Remove any drafting notes or email instructions from the input before rendering. The rendered PDF opens inline in a new tab so the configurator remains available for another render.

## Signature sections

Keep the sign-off language, signer name, title, and any other designation in the Markdown itself. Put `[[signature]]` on its own line only where the handwritten signature should appear:

```markdown
In good faith,

[[signature]]

John Wooten

Chief Compliance Officer
```

Upload a signature image in the web configurator or pass `--signature path/to/signature.png` on the command line. The compiler trims white or transparent padding, places the handwriting over a short signing line, and renders just the blank line when no image is supplied. The tag is recognized only on its own line outside fenced code blocks, so examples can safely show `[[signature]]` inside a code fence. In the Signature tab, choose **Default (left)**, **Center**, or **Right** (or use `--signature-alignment default`, `center`, or `right`) to align the signing line, signature, a short comma-ended closing immediately before the tag, and consecutive short signer-detail paragraphs afterward. Separate the closing and signer details into Markdown paragraphs. Alignment stops at ordinary sentence-like prose or other document elements.

The Signature tab also has independent **Extra space before sign-off (pt)** and **Extra space before signature (pt)** controls (`--signature-block-spacing` and `--signature-line-spacing` on the CLI). Each accepts 0–144 points and defaults to 0, preserving the existing layout. The first adds space before a recognized closing paragraph; the second adds space immediately before the handwriting or blank signing line. If there is no recognized closing, both values add space before the signature tag. These PDF-only controls preserve the original signature image and are saved with exported configurations.

## Footnote number references

Under Typography → Footnotes, footnote marker size and superscript rise are independently adjustable as percentages of the surrounding font size (defaults: 60% and 35%). Both inline citations and document-level PDF footnote and endnote labels use these settings. Note labels have no trailing period, wrapped note text aligns with the left margin, and notes have 4 pt of spacing by default. The **Use muted gray footnote numerals** toggle is enabled by default and uses neutral gray (#666666) for these markers; disabling it restores the surrounding text color. These settings do not change the footnote text size or ordinary numbered cross-references.

Markdown footnote keys can be reused as stable references to the final rendered note number. A normal footnote citation assigns the number:

```markdown
The first proposition.[^ref-a]
```

Elsewhere in the document, `{ref-a}` is replaced with a linked, baseline note number:

```markdown
_See supra note_ {ref-a}.
```

If `ref-a` is ultimately note 7, the rendered text reads `See supra note 7.` The compiler determines numbers from real `[^key]` citations before rendering, so `{key}` does not create a footnote or change numbering and can safely appear before or after the citation. An unknown `{key}` is left visible rather than being assigned a number. The previous double-braced syntax (`{{key}}`) is no longer interpolated. References and citations inside fenced code blocks or inline code spans are shown literally and never influence footnote numbering.

### Multiline footnote definitions

A footnote definition may contain its text on the marker line or begin on
the next indented line. Indent each continuation with spaces or a tab.
Both PDF and editable Word exports join the continuation text into the
same note.

```markdown
First claim.[^a] Second claim.[^b]

[^a]:
    First part of the citation.
    Additional details.
[^b]: Single-line citation.
```

### Repeated footnote citations

Under **Sections & TOC**, choose **Repeated footnote references**, or use
`--repeated-footnotes reuse|full|supra` on the CLI. The default (`reuse`)
preserves the original numbering. The `full` mode assigns each occurrence
a new number with the full definition. The `supra` mode assigns each
occurrence a new number. By default the first citation is full; subsequent
consecutive citations use _Id._, and nonconsecutive citations use
_See supra_ note {key}. To place the full citation later, mark its occurrence
as `[^key:full]` (with the usual `[^key]:` definition). Earlier occurrences
of `[^key]` automatically become _See infra_ note {key}. The first valid
full marker wins; a real footnote definition with the literal `:full` key
takes precedence. All supra and infra references link to the designated full citation.
The word “note” and the number are not italicized. Numbering depends on citation order,
not page or paragraph placement. The source Markdown, code spans, fences,
and quotation-local citations are unchanged. This option applies to PDF
output, including endnotes; Word exports retain their existing behavior.

## Optional PDF/A-4 output

Standard PDF remains the default. Choose **PDF/A-4 (ISO 19005-4:2020)**
on the Document page, or use `--pdfa4` in the command-line
compiler. Only the base PDF/A-4 profile is supported: no PDF/A-4e,
PDF/A-4f, PDF/A-4a, PDF/A-4u, or PDF/UA claim is made.

```bash
python pdfCompiler.py filing.md --pdfa4 --output filing.pdf
```

The server must have both the `pikepdf` Python dependency (included in
`requirements.txt`) and the [veraPDF CLI](https://verapdf.org/install/)
installed as `verapdf` on `PATH`. veraPDF profile `4` is mandatory.
If either prerequisite is missing or validation fails, the compiler
returns an error **without publishing the would-be archival PDF**;
the existing output file is left unchanged.

The archival export uses the existing ReportLab rendering and page-layout
logic, temporarily substituting embeddable TrueType fonts for standard PDF
base fonts. This can slightly change text metrics and pagination, depending
on fonts installed on the server. The standard-PDF renderer is unaffected.
It then converts the generated document to PDF 2.0 using pikepdf, adds an
sRGB ICC output intent, migrates document-info fields to XMP, sets
`pdfaid:part=4` and `pdfaid:rev=2020`, and makes link annotations
printable. The result is installed only after veraPDF confirms compliance.
The renderer serializes exports under a lock because ReportLab's font
registry is process-global.

PDF/A-4 addresses long-term preservation, not the additional structural
tagging and accessibility requirements of PDF/UA. It does not make filing
portals accept PDF 2.0; confirm the recipient's accepted PDF versions
before submitting. For detailed validation rules see
[veraPDF](https://docs.verapdf.org/validation/) and the
[PDF Association's PDF/A-4 standard overview](https://pdfa.org/resource/iso-19005-4-pdf-a-4/).

## Command line

Render a Markdown file directly:

```bash
python pdfCompiler.py path/to/document.md
```

The default output is the source path with a `.pdf` suffix.

Useful options:

```text
--output PATH          choose the output PDF
--logo PATH            add an image logo to the first page
--signature PATH       add a handwritten image for [[signature]] tags
--wordmark TEXT        use a text wordmark when no logo is supplied
--title TEXT           set PDF title metadata
--author TEXT          set PDF author metadata
--start-heading TEXT   compile only content after an exact Markdown heading
--smart-quotes         use typographic quotes in rendered text
--hyphenate            enable automatic English hyphenation (off by default)
--quote-inline-number-footnotes   opt in to [11] notation inside [!QUOTE] blocks
--quote-source-before-footnotes   put a quotation's source above its local footnotes
--pdfa4                export verified PDF/A-4 (veraPDF required)
```

For example:

```bash
python pdfCompiler.py comment.md \
  --output comment.pdf \
  --logo imgs/logo.png \
  --signature imgs/signature.png \
  --title "Comment Letter" \
  --author "WhyDRS" \
  --start-heading "Letter" \
  --smart-quotes
```

The additional presentation controls for subject/keywords metadata, visible TOC, section-numbering style, letterhead, running headers, footer page counts, and document preflight are provided by the web configurator and `ConfiguredPdfRenderer`.

## Formatting and document behavior

The compiler supports:

- US Letter output with Times typography
- hierarchical section numbering for nested Markdown headings, including legal, comment, and decimal styles
- PDF outline/bookmark entries for sections regardless of visible TOC settings
- an optional visible table of contents with hierarchical indentation and page numbers
- configurable Markdown footnote placement: bottom of the referenced page, a single endnote list, or document-end endnotes grouped by the H1 where each note is first cited
- `{key}` interpolation for stable references to final Markdown footnote numbers
- basic bold, italic, inline code, links, block quotes with optional per-block hex colors, sourced quotation blocks, GitHub-flavored admonition blockquotes, lists, rules, and local images
- standalone `[[signature]]` sections with an optional handwritten image over a signing line
- optional first-page logo or text wordmark, including bundled WhyDRS and BlockTransfer letterhead presets (custom logo uploads take precedence). The BlockTransfer preset is an unmodified copy of the [website logo.png](https://github.com/blocktransfer/website/blob/main/logo.png) (AGPL-3.0).
- configurable PDF metadata
- configurable first-page letterhead date, submission subtitle, and top-right `Quote #` reference
- optional drag-and-drop first-page letterhead canvas: move, resize, align, or hide existing header, logo/wordmark, visible title, quote number, date, subtitle, and addressee; add up to 12 labeled custom text fields. Keyboard arrows nudge focused fields (Shift for larger steps). Turning the editor off retains the original fixed letterhead layout. The PDF renderer reserves space below the lowest visible field.
- optional boxed addressee block
- separate first-page and later-page headers
- selectable footer page-count formats using the final PDF page count
- optional logo cleanup for padded assets and monochrome printing
- optional smart-quote rendering without changing the Markdown source
- read-only legal-style and HTTP(S) URL validation before PDF generation

### Literal inline code

Use backticks for a literal filename, path, command, or other short code fragment, including inside footnotes and quotation-local footnotes:

```markdown
An attachment is named `records_2026_[final].csv`.[^file]

[^file]: The exact filename is `records_2026_[final].csv` in `reports/2026/`.
```

Inline code is rendered in Courier at the surrounding paragraph's size. Its contents are not interpreted as emphasis, links, smart quotes, Markdown footnote citations, or `{{key}}` note-number placeholders. Backslash-escaped backticks appear as literal backticks rather than starting code, and matching runs of two or more backticks let a code span include backtick characters. Unmatched backticks remain visible.

### GitHub-flavored admonition blockquotes

The compiler recognizes GitHub-style blockquote markers for `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, and `CAUTION`:

```markdown
> [!NOTE]
> This text uses the NOTE style slot.
```

The marker selects a blockquote style and is not printed as a label. In the web configurator's Style page, each category has an independent optional header, accent color, and left indent. Optional headers are centered in Times small caps, with lowercase letters rendered as reduced capitals. Category colors can be cleared to inherit the ordinary blockquote accent, and the existing blockquote corner-radius setting applies to both ordinary quotes and admonitions.

### Per-blockquote hex colors

A blockquote can override its configured accent color with a six-digit hex directive. The directive is metadata and is not printed:

```markdown
> [!COLOR #7C3AED]
> This blockquote uses #7C3AED.
```

For sourced quotations and GitHub-flavored admonitions, put the color directive immediately after the block type marker:

```markdown
> [!QUOTE]
> [!COLOR #2563EB]
> The quotation body uses the custom color.
> [!SOURCE] Example source

> [!WARNING]
> [!COLOR #B42318]
> This warning uses the custom color.
```

Only full six-digit colors such as `#2E732E` are treated as directives. Invalid or abbreviated values remain ordinary quoted text. A per-block color overrides the quote accent and any background that was derived from that accent; an explicitly configured separate blockquote background remains unchanged.

### Sourced quotation blocks

Use a `QUOTE` marker and a final `SOURCE` line to keep the quotation text and its attribution distinct in the document source. `SRC` is accepted as a shorter alias for `SOURCE`.

```markdown
> [!QUOTE]
> The important thing is not to stop questioning.
> [!SOURCE] Albert Einstein
```

The equivalent shorthand is `> [!SRC] Albert Einstein`.

Neither marker is printed. The source renders beneath the quotation, right-aligned and prefixed with an em dash. Inline Markdown, links, and footnote references remain available in both the quotation and its source.

To preserve footnotes from the quoted source, define them inside the quotation. The default (unambiguous) syntax uses caret-prefixed markers `[^17]` and `[^17]:`; their original labels remain independent of the document's footnote sequence:

```markdown
> [!QUOTE]
> First quoted passage.[^4] Later quoted passage.[^17]
> [^4]: The source's original fourth footnote.
> [^17]: The source's original seventeenth footnote.
> [!SOURCE] Author, *Work*
```

By default, quote-local footnotes render inside the quotation after its text and before the right-aligned source attribution. To place the source attribution immediately after the quotation text with its local footnotes underneath, check **Place quotation source attribution before its footnotes** under **Sections & TOC**, or use `--quote-source-before-footnotes` on the CLI. This optional layout works with both caret-prefixed and inline numbered quotation footnotes, and does not change ordinary document footnotes. Each `[!QUOTE]` has its own labels, so different quotations can each use footnote 17 with different definitions. An ordinary document footnote outside the quotation still uses `[^key]` and receives the document's sequential numbering.

**Optional inline numbered quotation footnotes:** Check **Enable inline numbered footnotes ([11]) in sourced blockquotes** under **Sections & TOC**, or pass `--quote-inline-number-footnotes` on the CLI. This allows copied source text of the form `[11]` and `[11]:` *only inside* a `[!QUOTE]` block, provided a matching local definition exists:

```markdown
> [!QUOTE]
> First quoted passage.[4] Later passage.[17]
> [4]: Original fourth source footnote.
> [17]: Original seventeenth source footnote.
> [!SOURCE] Author, *Work*
```

The shorthand is **off by default** because `[11]` may be ordinary bracketed text. Without it, those characters remain literal instead of becoming citations. When enabled, only numeric caret-free references are recognized; unknown numbers, Markdown links and image labels are not converted. Standard `[^key]` quotation footnotes work with or without the option. Quote-local shorthand does not change document-wide footnote numbering, and remains a compiler-specific extension rather than portable Markdown syntax. The setting is included in exported/imported web configurations.

The rendering engine, presentation settings, and validation layer are kept separate so document generation does not alter source content.

## Microsoft Word exports for court and Federal Register drafts

On the **Document** step, choose **Export format**. The existing PDF format
remains the default. Two new options download editable .docx documents:

- **Court pleading:** US Letter, one-inch margins, 14 pt Times New Roman,
  double-spaced body, centered top-level headings, and footer page numbers.
  Include the court, caption, docket/case number, title and signature directly
  in the Markdown. Individual federal and state courts have different rules;
  this is a starting point, not a court-specific certification.
- **Federal Register agency draft:** US Letter, one-inch margins, 12 pt Times
  New Roman, double-spaced body and bold preamble labels when the source
  includes AGENCY:, ACTION:, SUMMARY:, DATES:, ADDRESSES:,
  FOR FURTHER INFORMATION CONTACT:, or SUPPLEMENTARY INFORMATION:.
  List numbers remain literal (not automatic numbering), links become
  label plus plain-text URL (not clickable hyperlink objects), and document
  core title/author/subject fields are cleared. It adds no automatic page
  numbers or table-of-contents fields.

Basic Markdown headings, paragraphs, bold/italic, lists, fenced code,
blockquote text, sourced quotations, and link text are supported. Markdown
footnote references are retained as numbered **editable endnote paragraphs**;
they are not native Word footnotes. Unlike the full PDF engine, Word export
does not yet recreate uploaded logos, handwritten signatures, movable
letterhead elements, or specialized page-footnote layout. PDF outputs and
their typography controls remain independent of Word export.

**Federal Register agency manuscripts and public comment attachments are
different types of submissions.** The Federal Register option is an unsigned
draft for official agency publication; it does not file or digitally sign a
document and is not a substitute for substantive and format review. For the
current requirements see the [Office of the Federal Register Document
Drafting Handbook](https://www.archives.gov/federal-register/write/ddh),
2018 Edition, Revision 2.2, especially the rules for DOCX metadata,
active hyperlinks and fields, auto-numbering, signatures, and headings.
The responsible agency must approve and sign the completed document.

## Professional filing style

Select **Professional filing** in the Typography preset selector for a restrained presentation inspired by [the reference SEC comment letter](https://www.sec.gov/comments/sr-occ-2025-801/srocc2025801-598095-1737722.pdf). It uses one-inch side margins, 12 pt Times body text with 1.5 line spacing, justified paragraphs with first-line indents except at the document opening and after headings, compact headings, 10.5 pt footnotes, plain inset quotations, and page numbers positioned inside the bottom margin. By default, page footnotes are bottom-aligned, and body space is reserved separately for each page’s notes, including continuations. Pages without notes use the normal bottom margin. The configured maximum footnote area still limits long notes; fixed reserves remain available by disabling automatic sizing and full-page height without notes.

Choosing a preset fills the existing typography and quotation controls and the additional page, paragraph, heading, and footnote controls. It adds no hidden rendering rules: margins, alignment, indents, spacing, heading behavior, quotation decoration, footnote reserve and alignment, and footer position all remain individually editable. The Typography page shows compact, always-visible settings cards, including numeric controls for paragraph indentation. **Classic** restores the default values, including a 21.6 pt first-line indent; set it to 0 to disable indentation. The Paragraphs card also lets you independently enable or disable indentation of opening paragraphs; Professional filing disables it. Letterhead, metadata, numbering, and footnote placement remain independently configurable.

The same option is available on the command line:

```bash
python pdfCompiler.py comment.md --render-style professional --output comment.pdf
```

The professional CLI style includes `Page 1 of N` footers. In Python, pass `TypographySettings.for_style("professional", body_font_size=12.5)` to `FirstPagePdfRenderer` to select the preset with optional overrides.

## Review Markdown formatting without replacing it automatically

On a supported browser, open **Document → Open local Markdown for review** and pick the original UTF-8 Markdown file. The selected snapshot is used to compile. **Review formatting changes** requests an independent diff; **Apply changes to local file** requires approval and browser write permission. If the file changes, relink it and review again. **Reject changes** leaves it untouched. Use **Download formatted Markdown** if local file access is unavailable, or to review an uploaded folder or pasted text. The browser never accesses Git.

For a local Git workflow, run:

```sh
python -m compiler.formatLocalMarkdown path/to/notes.md
```

The command prints a diff and asks before writing. For an initially clean, tracked source with no existing staged changes, it separately offers to stage that file and then to commit it. The default title is `PDF Magic autoformatter`, editable at the prompt. Declining the commit leaves approved changes staged; nothing is ever pushed.

## Export and import configurations

Use **Export config** at the top of the configurator to download `pdf-compiler-config.json`. Use **Import config** to restore that file, including the selected render style, custom typography, section and footnote settings, metadata, letterhead text and preset, headers, footer options, colors, and licensing settings. Custom values are restored after the typography preset is applied. Configurations also preserve first-page field positions, widths, alignments, visibility, custom labeled fields, and whether the layout editor is enabled.

Version 2 configurations include actual uploaded logos, signatures, custom emoji packs, previous PDFs, and separately attached inline images, as well as the formatted Markdown download preference and all letterhead text. Import restores the files and previews, including empty selections, without replacing the current Markdown or uploaded document folder. Version 1 settings-only exports still import without replacing existing uploads. The combined asset limit is 20 MB and 200 files; JSON files may be up to 30 MB. Configurations can contain sensitive signature images and previous PDF contents, so share them only with trusted recipients. Invalid or unsupported configurations are rejected before changing settings.

## First-page letterhead editor

Enable **Customize positions on the first page** in Letterhead to arrange the existing header, logo or wordmark, title, reference, date, submission subtitle, and addressee. Select a field to change its visibility, alignment, width, and horizontal or vertical position; you can also drag it or use arrow keys (Shift for larger movements). Add up to 12 custom labeled text fields. Existing text inputs remain the source of field content.

The editor uses the current page margins and reserves room above the body for visible fields. A positioned addressee appears once. Disabling the editor restores the fixed letterhead layout, while configuration export preserves your custom arrangement for later reuse. This integrates the editor from:

https://github.com/PDF-magic/compiler/pull/37


### Author-selected emoji appearance

Choose --emoji-style from twemoji, fluent, noto, openmoji, blobmoji, emojitwo,
or mutant-standard. Twemoji is the built-in default. For other styles, supply
--emoji-pack /path/to/artwork.zip, upload the ZIP in the web form, or install
the pack at assets/emoji-styles/STYLE/72x72.zip. Individual PNG files are
named by lowercase Unicode codepoints, joined with hyphens for sequences,
such as 1f600.png, 1f44d-1f3fd.png or
1f468-200d-1f469-200d-1f467-200d-1f466.png. Nested ZIP folders are allowed.

Missing supported emoji fail compilation rather than changing the style.
The author must source artwork and comply with the selected project's license.
Mutant Standard uses a noncommercial license and is not bundled. These images
fix the visual appearance; accompanying Type 3 ToUnicode glyphs preserve the
original emoji as inline selectable text. PDF/A output still needs independent
conformance validation.

## Repository layout

- `app.py` — Flask and Vercel entry point.
- `pdfCompiler.py` — CLI entry point and core PDF renderer.
- `compiler/` — rendering, Markdown processing, validation, and export modules.
- `web/` — browser HTML and static assets.
- `docs/` — documentation and example Markdown.
- `tests/` — Python and JavaScript regression tests.

Source filenames use lower camelCase; standard entry points, dependency manifests, and third-party distribution filenames retain their established names. Python imports previously targeting standalone helper modules now use the `compiler` package.
