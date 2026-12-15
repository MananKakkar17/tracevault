"""Render a Markdown document as a Word or PDF file.

Used by tests to create realistic binary files, so we can check that Docling
reads our tables back correctly. python-docx and reportlab are dev-only
dependencies and are imported inside the functions.
"""

import re
from pathlib import Path
from xml.sax.saxutils import escape

from tracevault.ingestion.blocks import LIST_ITEM_PATTERN, parse_blocks, table_rows

_NUMBERED = re.compile(r"^\s*\d+[.)]\s+")


def _item_text(line: str) -> str:
    return LIST_ITEM_PATTERN.sub("", line, count=1).strip()


def render_docx(markdown: str, path: Path) -> None:
    from docx import Document

    document = Document()
    for block in parse_blocks(markdown):
        if block.kind == "heading":
            document.add_heading(block.heading_text, level=min(block.level, 3))
        elif block.kind == "table":
            rows = table_rows(block)
            table = document.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, cell_text in enumerate(row):
                    cell = table.cell(r, c)
                    cell.text = cell_text
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
        elif block.kind == "list":
            style = "List Number" if _NUMBERED.match(block.lines[0]) else "List Bullet"
            for line in block.lines:
                document.add_paragraph(_item_text(line), style=style)
        else:
            document.add_paragraph(" ".join(block.lines))
    document.save(str(path))


def render_pdf(markdown: str, path: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    story: list = []
    for block in parse_blocks(markdown):
        if block.kind == "heading":
            style = styles["Heading1"] if block.level == 1 else styles["Heading2"]
            story.append(Paragraph(escape(block.heading_text), style))
        elif block.kind == "table":
            data = [
                [Paragraph(escape(cell), styles["BodyText"]) for cell in row]
                for row in table_rows(block)
            ]
            table = Table(data, repeatRows=1, hAlign="LEFT")
            table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story += [table, Spacer(1, 10)]
        elif block.kind == "list":
            numbered = bool(_NUMBERED.match(block.lines[0]))
            for number, line in enumerate(block.lines, start=1):
                marker = f"{number}." if numbered else "&bull;"
                story.append(Paragraph(f"{marker} {escape(_item_text(line))}", styles["BodyText"]))
        else:
            story.append(Paragraph(escape(" ".join(block.lines)), styles["BodyText"]))
    SimpleDocTemplate(str(path), pagesize=A4).build(story)
