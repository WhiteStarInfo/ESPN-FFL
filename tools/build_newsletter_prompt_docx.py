"""Convert prompts/league_newsletter_prompt.md into a Word document.

Optional helper; requires `pip install python-docx`.
Usage: python tools/build_newsletter_prompt_docx.py --output "C:\\path\\Newsletter Prompt.docx"
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parents[1]


def add_inline(paragraph, text: str) -> None:
    for part in re.split(r"(\*\*[^*]+\*\*)", text):
        if part.startswith("**") and part.endswith("**"):
            paragraph.add_run(part[2:-2]).bold = True
        elif part:
            paragraph.add_run(part.replace("`", ""))


def build(source: Path, output: Path) -> None:
    doc = Document()
    table_rows: list[list[str]] = []

    def flush_table() -> None:
        if not table_rows:
            return
        table = doc.add_table(rows=0, cols=len(table_rows[0]))
        table.style = "Table Grid"
        for cells in table_rows:
            row = table.add_row().cells
            for cell, value in zip(row, cells):
                add_inline(cell.paragraphs[0], value)
        table_rows.clear()

    for raw in source.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if not all(set(c) <= set("-: ") for c in cells):
                table_rows.append(cells)
            continue
        flush_table()
        if not line.strip() or line.strip() == "---":
            continue
        heading = re.match(r"^(#{1,4})\s+(.*)", line)
        if heading:
            doc.add_heading(heading.group(2).replace("**", ""), level=len(heading.group(1)))
        elif re.match(r"^\s*[-*]\s+", line):
            add_inline(doc.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*]\s+", "", line))
        elif re.match(r"^\s*\d+\.\s+", line):
            add_inline(doc.add_paragraph(style="List Number"), re.sub(r"^\s*\d+\.\s+", "", line))
        else:
            add_inline(doc.add_paragraph(), line)
    flush_table()
    doc.save(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(ROOT / "prompts" / "league_newsletter_prompt.md"))
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    build(Path(args.source), Path(args.output))
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
