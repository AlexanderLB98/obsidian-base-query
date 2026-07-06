"""Query executor for obsidian-base-query.

Uses ripgrep for file discovery, then parses frontmatter, evaluates
AST in Python, sorts, and limits.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

from .evaluator import evaluate_expression, expression_uses_this_file
from .types import BaseFile, Expr, NoteRecord, ViewDef


class ExecutorError(Exception):
    """Raised when query execution fails."""


def discover_markdown_files(vault_root: str | Path) -> list[str]:
    """Discover all markdown files in a vault using ripgrep.

    Uses: rg --files --glob '*.md' VAULT_ROOT

    Returns vault-relative paths.
    """
    vault = Path(vault_root)
    if not vault.is_dir():
        raise ExecutorError(f"Vault directory not found: {vault}")

    try:
        result = subprocess.run(
            ["rg", "--files", "--glob", "*.md", str(vault.absolute())],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except FileNotFoundError:
        raise ExecutorError(
            "ripgrep (rg) not found on PATH. Install ripgrep first."
        ) from None
    except subprocess.TimeoutExpired:
        raise ExecutorError("ripgrep timed out scanning the vault") from None

    if result.returncode not in (0, 1):
        raise ExecutorError(f"ripgrep failed: {result.stderr.strip()}")

    vault_abs = vault.resolve()
    relpaths: list[str] = []
    for line in result.stdout.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        p = Path(line)
        try:
            rel = p.relative_to(vault_abs)
        except ValueError:
            rel = p
        relpaths.append(rel.as_posix())

    return relpaths


def parse_note_frontmatter(vault_root: Path, relpath: str) -> NoteRecord | None:
    """Parse a markdown file and extract its frontmatter and metadata.

    Returns None if the file doesn't exist or frontmatter is malformed.
    """
    abs_path = vault_root / relpath
    if not abs_path.exists():
        return None

    try:
        text = abs_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    frontmatter: dict[str, object] = {}
    body = text

    if text.startswith("---"):
        end_idx = text.find("---", 3)
        if end_idx != -1:
            fm_text = text[3:end_idx].strip()
            body = text[end_idx + 3 :]
            if fm_text:
                try:
                    parsed = yaml.safe_load(fm_text)
                except yaml.YAMLError:
                    # Malformed frontmatter — warn with --debug but don't crash
                    return None

                if isinstance(parsed, dict):
                    frontmatter = parsed

    stem = abs_path.stem
    folder = relpath
    if "/" in folder:
        folder = folder.rsplit("/", 1)[0]
    elif "\\" in folder:
        folder = folder.rsplit("\\", 1)[0]
    else:
        folder = ""

    return NoteRecord(
        path=abs_path.resolve(),
        relpath=relpath,
        stem=stem,
        folder=folder,
        frontmatter=frontmatter,
        body=body,
    )


def get_combined_filter(base: BaseFile, view_name: str) -> Expr | None:
    """Get the combined filter for a view (global + view filters ANDed)."""
    view = base.views.get(view_name)
    if view is None:
        return None

    if base.global_filters is not None and view.filters is not None:
        from .types import BoolOp

        return BoolOp(op="and", children=[base.global_filters, view.filters])
    elif base.global_filters is not None:
        return base.global_filters
    else:
        return view.filters


def execute_query(
    vault_root: str | Path,
    base: BaseFile,
    view_name: str,
    context_file: str | None = None,
    sort_override: list[tuple[str, str]] | None = None,
    limit_override: int | None = None,
    debug: bool = False,
) -> list[NoteRecord]:
    """Execute a query and return matching NoteRecords.

    Args:
        vault_root: Path to the vault root.
        base: Parsed BaseFile.
        view_name: Name of the view to query.
        context_file: Context file path for this.file resolution.
        sort_override: Override for sort order.
        limit_override: Override for result limit.
        debug: Enable debug output to stderr.

    Returns:
        List of NoteRecords matching the view's filters.

    Raises:
        ExecutorError: If the view is not found or execution fails.
    """
    vault = Path(vault_root)

    view = base.views.get(view_name)
    if view is None:
        available = ", ".join(base.views.keys())
        raise ExecutorError(
            f"View {view_name!r} not found in .base file. Available views: [{available}]"
        )

    combined_filter = get_combined_filter(base, view_name)

    # Check if this.file is needed
    if combined_filter is not None and expression_uses_this_file(combined_filter):
        if context_file is None:
            raise ExecutorError(
                f"View {view_name!r} uses this.file in its filter. "
                "Use --context-file to specify the current note."
            )

    # Normalise context_file to just the filename stem for comparison
    ctx_stem: str | None = None
    if context_file is not None:
        ctx_path = Path(context_file)
        ctx_stem = ctx_path.stem

    # Discover candidates
    if debug:
        print(f"🔍 Discovering markdown files in {vault}...", file=sys.stderr)

    relpaths = discover_markdown_files(vault)

    if debug:
        print(f"📁 Found {len(relpaths)} markdown files", file=sys.stderr)

    # Parse and evaluate
    results: list[NoteRecord] = []
    skipped = 0

    for i, relpath in enumerate(relpaths):
        note = parse_note_frontmatter(vault, relpath)
        if note is None:
            if debug:
                print(f"  ⏭ Skipping (malformed/empty): {relpath}", file=sys.stderr)
            skipped += 1
            continue

        if combined_filter is not None:
            try:
                if evaluate_expression(combined_filter, note, ctx_stem):
                    results.append(note)
            except Exception as e:
                if debug:
                    print(f"  ⚠ Evaluation error on {relpath}: {e}", file=sys.stderr)
                continue
        else:
            # No filter = include all
            results.append(note)

    if debug:
        print(f"✅ {len(results)} matches, {skipped} skipped, {len(relpaths) - len(results) - skipped} filtered out", file=sys.stderr)

    # Sort
    if sort_override:
        results = sort_results(results, sort_override)
    elif view.order:
        parsed_sort = [(col, "asc") for col in view.order]
        results = sort_results(results, parsed_sort)

    # Limit
    limit = limit_override if limit_override is not None else view.limit
    if limit is not None and limit > 0:
        results = results[:limit]

    return results


def sort_results(
    notes: list[NoteRecord],
    sort_specs: list[tuple[str, str]],
) -> list[NoteRecord]:
    """Sort notes by frontmatter properties.

    sort_specs: list of (property_name, "asc"|"desc")
    """
    for prop, direction in reversed(sort_specs):
        rev = direction.lower() == "desc"
        notes.sort(
            key=lambda n, p=prop, r=rev: (
                _sort_value(n.frontmatter.get(p)),
            ),
            reverse=rev,
        )
    return notes


def _sort_value(val: object) -> object:
    """Get a sortable value from a frontmatter property."""
    if val is None:
        return ""
    if isinstance(val, list):
        return ", ".join(str(v) for v in val) if val else ""
    if isinstance(val, (int, float)):
        return val
    return str(val)
