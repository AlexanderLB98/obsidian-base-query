"""Markdown output for obsidian-base-query."""

from __future__ import annotations

from .types import NoteRecord, ViewDef


def format_md(notes: list[NoteRecord], view: ViewDef) -> str:
    """Format as a markdown table.

    Column order from view's 'order' list.
    file.name renders as [[wikilink]].
    List values comma-separated.
    Missing values as empty cells.
    """
    headers = view.order if view.order else ["Name"]
    if not headers:
        headers = ["Name"]

    # Build rows
    rows: list[list[str]] = []
    for note in notes:
        row: list[str] = []
        for header in headers:
            val = _get_column_value(note, header)
            row.append(val)
        rows.append(row)

    return _format_table(headers, rows)


def _format_table(headers: list[str], rows: list[list[str]]) -> str:
    """Format a markdown table from headers and rows."""
    if not rows:
        sep = "|".join("---" for _ in headers)
        return f"|{'|'.join(headers)}|\n|{sep}|\n"

    # Ensure all rows have same column count
    col_count = len(headers)
    padded_rows: list[list[str]] = []
    for row in rows:
        padded = row[:col_count] + [""] * (col_count - len(row))
        padded_rows.append(padded)

    lines: list[str] = []
    lines.append("|" + "|".join(headers) + "|")
    lines.append("|" + "|".join("---" for _ in headers) + "|")
    for row in padded_rows:
        lines.append("|" + "|".join(row) + "|")

    return "\n".join(lines) + "\n"


def _get_column_value(note: NoteRecord, column: str) -> str:
    """Get the display value for a column from a note."""
    if column == "Name" or column == "file.name":
        return f"[[{note.stem}]]"
    if column == "file.path":
        return note.relpath
    if column == "file.folder":
        return note.folder
    if column == "file.ext":
        return note.path.suffix.lstrip(".")

    val = note.frontmatter.get(column)
    if val is None:
        return ""
    if isinstance(val, list):
        return ", ".join(str(v) for v in val)
    if isinstance(val, bool):
        return str(val).lower()
    return str(val)
