"""CLI argument parsing for obsidian-base-query."""

from __future__ import annotations

import argparse
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    parser = argparse.ArgumentParser(
        prog="base-query",
        description="Run one Obsidian .base view from the command line",
    )

    parser.add_argument(
        "--vault", "-v",
        type=str,
        default=".",
        help="Path to the Obsidian vault root (default: current directory)",
    )
    parser.add_argument(
        "--base", "-b",
        type=str,
        default=".",
        help="Path to the .base file (absolute or relative to vault)",
    )
    parser.add_argument(
        "--view", "-w",
        type=str,
        required=True,
        help="Name of the view to query",
    )

    return parser


def resolve_base_path(vault_root: str | Path, base_arg: str) -> str:
    """Resolve the .base file path (absolute or relative to vault)."""
    p = Path(base_arg)
    if p.is_absolute():
        resolved = p.resolve()
        if resolved.is_dir():
            matches = sorted(resolved.rglob("*.base"))
            if len(matches) == 1:
                return str(matches[0])
        return str(resolved)

    vault = Path(vault_root)

    # Try relative to vault
    candidate = (vault / base_arg).resolve()
    if candidate.is_dir():
        matches = sorted(candidate.rglob("*.base"))
        if len(matches) == 1:
            return str(matches[0])
    if candidate.exists():
        return str(candidate)

    return str(base_arg)
