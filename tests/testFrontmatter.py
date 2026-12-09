"""Regression coverage for optional omission of leading fenced frontmatter."""

from io import BytesIO
import unittest
from unittest.mock import patch

import pymupdf
from app import app
from compiler.frontmatter import omit_fenced_frontmatter

HEADER = (
    "```\n"
    "title: Collection Appeal Request, Box 15 — Additional Pages\n"
    "means: via Document Upload Tool\n"
    "date: 9 Dec 2026\n"
    "addressee: |\n"
    "  Department of the Treasury\n"
    "  Internal Revenue Service\n"
    "```\n"
)
BODY = "\n## Relief sought\n\nBody text.\n\n```\ntitle: Later example\ndate: Today\n```\n"


class FrontmatterTests(unittest.TestCase):
    def test_only_leading_metadata_is_omitted(self):
        self.assertEqual(omit_fenced_frontmatter(HEADER + BODY), BODY)
        self.assertEqual(omit_fenced_frontmatter("\n" + HEADER + BODY), BODY)
        self.assertEqual(
            omit_fenced_frontmatter(HEADER.replace("```", "````") + BODY), BODY,
        )
        self.assertEqual(
            omit_fenced_frontmatter(HEADER.replace("```\n", "```yaml\n", 1) + BODY), BODY,
        )

    def test_other_code_and_unclosed_blocks_are_preserved(self):
        for source in (
            "```python\nprint('example')\n```\n",
            "```\ntitle: Single key\n```\n",
            "```\ntitle: Sample\ndate: Today\nunknown: Value\n```\n",
            "```\ntitle: Sample\ndate: Today\n",
            "````\ntitle: Sample\ndate: Today\n```\n",
            "Opening text.\n\n" + HEADER,
        ):
            with self.subTest(source=source):
                self.assertEqual(omit_fenced_frontmatter(source), source)

    def test_pdf_checkbox_controls_omission_for_paste_and_upload(self):
        client = app.test_client()
        for upload in (False, True):
            for enabled in (False, True):
                with self.subTest(upload=upload, enabled=enabled):
                    source = HEADER + BODY
                    data = ({"source": (BytesIO(source.encode()), "appeal.md")}
                            if upload else {"markdown": source})
                    data["ignore_fenced_frontmatter"] = "1" if enabled else "0"
                    response = client.post("/render", data=data)
                    self.assertEqual(response.status_code, 200, response.data[:400])
                    with pymupdf.open(stream=response.data, filetype="pdf") as pdf:
                        text = "".join(page.get_text() for page in pdf)
                    self.assertEqual("via Document Upload Tool" in text, not enabled)
                    self.assertIn("Relief sought", text)
                    self.assertIn("Later example", text)

    def test_word_and_formatted_download_are_independent(self):
        client = app.test_client()
        with patch("app.build_word_document", return_value=b"DOCX") as export:
            response = client.post("/render", data={
                "markdown": HEADER + BODY, "ignore_fenced_frontmatter": "1",
                "output_format": "court_docx",
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(export.call_args.args[0], BODY)
        response = client.post("/format", data={
            "markdown": HEADER + BODY, "ignore_fenced_frontmatter": "1",
        })
        self.assertEqual(response.get_data(as_text=True), HEADER + BODY)

    def test_ui_exposes_opt_in_checkbox(self):
        html = app.test_client().get("/").get_data(as_text=True)
        self.assertIn('name="ignore_fenced_frontmatter"', html)
        self.assertIn("Ignore fenced frontmatter", html)


if __name__ == "__main__":
    unittest.main()
