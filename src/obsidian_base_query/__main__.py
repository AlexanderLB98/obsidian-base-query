"""CLI entry point for obsidian-base-query."""

from __future__ import annotations

import sys
from pathlib import Path

from .base_parser import BaseParseError, parse_base_file
from .cli import build_parser, resolve_base_path
from .executor import ExecutorError, execute_query
from .formatter import format_md


def main(argv: list[str] | None = None) -> int:
    """Main entry point.

    Returns:
        Exit code: 0 = success, 1 = error
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        vault = Path(args.vault).resolve()
        if not vault.is_dir():
            print(f"❌ Vault directory not found: {vault}", file=sys.stderr)
            return 1

        base_path = resolve_base_path(vault, args.base)
        if not Path(base_path).exists():
            print(f"❌ Base file not found: {base_path}", file=sys.stderr)
            return 1

        try:
            base = parse_base_file(base_path)
        except BaseParseError as e:
            print(f"❌ Failed to parse base file: {e}", file=sys.stderr)
            return 1

        if args.view not in base.views:
            available = ", ".join(base.views.keys())
            print(f"❌ View {args.view!r} not found. Available views: [{available}]", file=sys.stderr)
            return 1

        try:
            results = execute_query(
                vault_root=vault,
                base=base,
                view_name=args.view,
            )
        except ExecutorError as e:
            print(f"❌ {e}", file=sys.stderr)
            return 1

        view = base.views[args.view]
        output = format_md(results, view)
        print(output, end="")

        return 0

    except Exception as e:
        print(f"❌ Unexpected error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
