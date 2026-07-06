"""AST node definitions and data types for obsidian-base-query."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal as TypingLiteral


# ─── Filter AST Nodes ────────────────────────────────────────────────────────


class Expr:
    """Base class for all filter expression nodes."""


class ValueExpr(Expr):
    """Base class for expression nodes that produce a value."""


@dataclass(frozen=True)
class BoolOp(Expr):
    """Boolean combination of child expressions."""

    op: TypingLiteral["and", "or"]
    children: list[Expr]


@dataclass(frozen=True)
class Not(Expr):
    """Unary negation."""

    child: Expr


@dataclass(frozen=True)
class Compare(Expr):
    """Comparison between two values."""

    left: ValueExpr
    op: TypingLiteral["==", "!="]
    right: ValueExpr


@dataclass(frozen=True)
class MethodCall(ValueExpr):
    """Method call on a receiver value."""

    receiver: ValueExpr
    method: str
    args: list[ValueExpr]


@dataclass(frozen=True)
class PropertyRef(ValueExpr):
    """Reference to a frontmatter property by name."""

    name: str


@dataclass(frozen=True)
class FilePropertyRef(ValueExpr):
    """Reference to a file metadata property (file.name, file.folder, etc.)."""

    name: str  # name, folder, path, ext, ctime, mtime


@dataclass(frozen=True)
class ValueLiteral(ValueExpr):
    """A literal value (string, boolean, int, etc.)."""

    value: object


@dataclass(frozen=True)
class ListLiteral(ValueExpr):
    """A list literal like ["a", "b"]."""

    values: list[ValueExpr]


@dataclass(frozen=True)
class LinkLiteral(ValueExpr):
    """A link value from link("Target")."""

    target: str


@dataclass(frozen=True)
class ThisFile(ValueExpr):
    """Reference to --context-file (this.file)."""


@dataclass(frozen=True)
class ListCoerce(ValueExpr):
    """Explicit list coercion via list(expr)."""

    value: ValueExpr


# ─── Note Record ─────────────────────────────────────────────────────────────


@dataclass
class NoteRecord:
    """Represents a single vault note with parsed metadata."""

    path: Path  # absolute path
    relpath: str  # vault-relative POSIX path
    stem: str  # file basename without .md
    folder: str  # vault-relative folder, no trailing slash
    frontmatter: dict[str, object]
    body: str


# ─── View / Filter definitions ───────────────────────────────────────────────


@dataclass
class ViewDef:
    """A parsed view definition from a .base file."""

    name: str
    filters: Expr | None = None
    order: list[str] = field(default_factory=list)
    limit: int | None = None


@dataclass
class BaseFile:
    """A complete parsed .base file."""

    global_filters: Expr | None = None
    views: dict[str, ViewDef] = field(default_factory=dict)
