"""A tiny Markdown reader for the subset our documents use.

It splits text into headings, tables, lists, paragraphs and fenced code, so the
chunker can avoid cutting through a table or a list.
"""

import re
from dataclasses import dataclass

HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_ITEM_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
TABLE_SEPARATOR_PATTERN = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


@dataclass(frozen=True)
class Block:
    kind: str  # "heading", "table", "list", "paragraph" or "code"
    lines: tuple[str, ...]
    level: int = 0  # heading level ("#" is 1, "##" is 2); 0 for every other kind

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def heading_text(self) -> str:
        match = HEADING_PATTERN.match(self.lines[0])
        return match.group(2) if match else self.lines[0].strip()


def is_table_separator(line: str) -> bool:
    return bool(TABLE_SEPARATOR_PATTERN.match(line))


def _starts_new_block(line: str) -> bool:
    stripped = line.lstrip()
    return bool(
        HEADING_PATTERN.match(line)
        or LIST_ITEM_PATTERN.match(line)
        or stripped.startswith("|")
        or stripped.startswith("```")
    )


def parse_blocks(text: str) -> list[Block]:
    lines = text.splitlines()
    blocks: list[Block] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        if line.lstrip().startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith("```"):
                j += 1
            blocks.append(Block("code", tuple(lines[i : j + 1])))
            i = j + 1
            continue

        heading = HEADING_PATTERN.match(line)
        if heading:
            blocks.append(Block("heading", (line.rstrip(),), level=len(heading.group(1))))
            i += 1
            continue

        if line.lstrip().startswith("|"):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            blocks.append(Block("table", tuple(row.rstrip() for row in lines[i:j])))
            i = j
            continue

        if LIST_ITEM_PATTERN.match(line):
            j = i
            while j < len(lines) and LIST_ITEM_PATTERN.match(lines[j]):
                j += 1
            blocks.append(Block("list", tuple(item.rstrip() for item in lines[i:j])))
            i = j
            continue

        j = i + 1
        while j < len(lines) and lines[j].strip() and not _starts_new_block(lines[j]):
            j += 1
        blocks.append(Block("paragraph", tuple(row.rstrip() for row in lines[i:j])))
        i = j
    return blocks


def table_rows(block: Block) -> list[list[str]]:
    """Cell text of a table block, without the '---' separator row."""
    rows = []
    for line in block.lines:
        if is_table_separator(line):
            continue
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows
