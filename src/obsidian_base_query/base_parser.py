"""Parser for Obsidian .base YAML files.

Reads a .base file and produces a BaseFile structure with views and filters.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .filter_parser import parse_yaml_filter
from .types import BaseFile, ViewDef


class BaseParseError(Exception):
    """Raised when a .base file cannot be parsed."""


def parse_base_file(path: str | Path) -> BaseFile:
    """Parse a .base YAML file into a BaseFile structure.

    Args:
        path: Path to the .base file (absolute or relative to current dir).

    Returns:
        A BaseFile object with parsed views and filters.

    Raises:
        BaseParseError: If the file cannot be read or parsed.
    """
    p = Path(path)
    if not p.exists():
        raise BaseParseError(f"Base file not found: {p}")

    try:
        raw = p.read_text(encoding="utf-8")
        data = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        raise BaseParseError(f"YAML parse error in {p}: {e}") from e
    except OSError as e:
        raise BaseParseError(f"Failed to read {p}: {e}") from e

    if not isinstance(data, dict):
        raise BaseParseError(f"Base file must contain a YAML mapping, got {type(data).__name__}")

    result = BaseFile()

    # Parse global filters
    result.global_filters = parse_yaml_filter(data.get("filters"))

    # Parse views
    raw_views = data.get("views")
    if isinstance(raw_views, dict):
        for name, raw_view in raw_views.items():
            if not isinstance(raw_view, dict):
                continue
            view = ViewDef(name=name)
            view.filters = parse_yaml_filter(raw_view.get("filters"))
            view.order = _parse_order(raw_view)
            view.limit = _parse_limit(raw_view)
            result.views[name] = view
    elif isinstance(raw_views, list):
        for raw_view in raw_views:
            if not isinstance(raw_view, dict):
                continue
            view = _parse_view_from_list_item(raw_view)
            if view is not None:
                result.views[view.name] = view

    return result


def _parse_order(raw_view: dict[str, Any]) -> list[str]:
    """Parse the order property from a view definition."""
    raw_order = raw_view.get("order")
    if isinstance(raw_order, list):
        return [str(o) for o in raw_order]
    if isinstance(raw_order, str):
        return [raw_order]
    return []


def _parse_limit(raw_view: dict[str, Any]) -> int | None:
    """Parse the limit property from a view definition."""
    raw_limit = raw_view.get("limit")
    if isinstance(raw_limit, (int, float)):
        return int(raw_limit)
    return None


def _parse_view_from_list_item(raw_view: dict[str, Any]) -> ViewDef | None:
    """Parse a view from a list-style definition (with 'name' key)."""
    name = raw_view.get("name")
    if not isinstance(name, str) or not name:
        return None
    view = ViewDef(name=name)
    view.filters = parse_yaml_filter(raw_view.get("filters"))
    view.order = _parse_order(raw_view)
    view.limit = _parse_limit(raw_view)
    return view
