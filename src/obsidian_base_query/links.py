"""Link normalization for Obsidian wikilinks.

Handles matching link("Target") against frontmatter values in various
Obsidian-compatible forms: [[Target]], [[Target|Alias]], Target, etc.
"""

from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass


@dataclass(frozen=True)
class NormalizedLink:
    """A normalized representation of an Obsidian link target."""

    target: str  # The canonical target name (from link(...) or stripped wikilink)
    basename: str  # Just the file basename (no extension)
    wikilink: str  # [[wikilink]] form


def normalize_wikilink(value: str) -> str:
    """Normalize a wikilink to its bare target name.

    [[Tasks]] -> Tasks
    [[Tasks|Alias]] -> Tasks
    Tasks -> Tasks
    """
    s = value.strip()
    if s.startswith("[[") and s.endswith("]]"):
        inner = s[2:-2]
        if "|" in inner:
            return inner.split("|", 1)[0]
        return inner
    if s.endswith(".md"):
        return s[:-3]
    return s


def _without_markdown_suffix(value: str) -> str:
    return value[:-3] if value.endswith(".md") else value


def _link_key(value: str) -> str:
    return Path(_without_markdown_suffix(value)).name


def make_link(target: str) -> NormalizedLink:
    """Create a NormalizedLink from a link target string."""
    basename = _link_key(target)
    wikilink = f"[[{target}]]"
    return NormalizedLink(target=target, basename=basename, wikilink=wikilink)


def link_matches_value(link: NormalizedLink, value: object) -> bool:
    """Check if a NormalizedLink matches a frontmatter value.

    Accepts:
    - [[Target]]
    - [[Target|Alias]]
    - Target
    - A path whose basename is Target
    """
    if isinstance(value, str):
        stripped = value.strip()
        # Check [[Target]] or [[Target|Alias]]
        if stripped.startswith("[["):
            inner = stripped[2:-2] if stripped.endswith("]]") else stripped[2:]
            target_name = inner.split("|", 1)[0] if "|" in inner else inner
            return _link_key(target_name) == link.basename
        # Check bare target name
        return _link_key(stripped) == link.basename
    return False


def looks_like_wikilink(value: str) -> bool:
    """Check if a string looks like a wikilink (starts with [[)."""
    return isinstance(value, str) and value.strip().startswith("[[")

