"""AST evaluator for obsidian-base-query filter expressions.

Evaluates compiled AST nodes against NoteRecord objects.
"""

from __future__ import annotations

from .links import (
    NormalizedLink,
    link_matches_value,
    make_link,
    normalize_wikilink,
)
from .types import (
    BoolOp,
    Compare,
    Expr,
    FilePropertyRef,
    LinkLiteral,
    ListCoerce,
    ListLiteral,
    MethodCall,
    Not,
    NoteRecord,
    PropertyRef,
    ThisFile,
    ValueExpr,
    ValueLiteral,
)


class EvalError(Exception):
    """Raised when evaluation fails."""


def as_list(value: object) -> list[object]:
    """Normalize a value to a list.

    None -> []
    list -> list unchanged
    scalar -> [scalar]
    """
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def resolve_value(expr: ValueExpr, note: NoteRecord, context_file: str | None = None) -> object:
    """Resolve a ValueExpr to a concrete Python value from the note.

    Args:
        expr: The ValueExpr to resolve.
        note: The NoteRecord to resolve against.
        context_file: The context file path for this.file resolution.

    Returns:
        The resolved Python value.

    Raises:
        EvalError: If a value cannot be resolved.
    """
    if isinstance(expr, ValueLiteral):
        return expr.value

    if isinstance(expr, PropertyRef):
        name = expr.name
        if name in note.frontmatter:
            return note.frontmatter[name]
        return None

    if isinstance(expr, FilePropertyRef):
        return resolve_file_property(expr.name, note)

    if isinstance(expr, LinkLiteral):
        return make_link(expr.target)

    if isinstance(expr, ThisFile):
        if context_file is None:
            raise EvalError(
                "this.file requires --context-file"
            )
        return context_file

    if isinstance(expr, ListLiteral):
        return [resolve_value(v, note, context_file) for v in expr.values]

    if isinstance(expr, ListCoerce):
        inner = resolve_value(expr.value, note, context_file)
        return as_list(inner)

    if isinstance(expr, MethodCall):
        return resolve_method_call(expr, note, context_file)

    raise EvalError(f"Unknown value expression: {type(expr).__name__}")


def resolve_file_property(name: str, note: NoteRecord) -> object:
    """Resolve a file.* property."""
    if name == "name":
        return note.stem
    if name == "path":
        return note.relpath
    if name == "folder":
        return note.folder
    if name == "ext":
        return note.path.suffix.lstrip(".")
    if name == "ctime":
        return note.path.stat().st_ctime
    if name == "mtime":
        return note.path.stat().st_mtime
    raise EvalError(f"Unknown file property: file.{name}")


def resolve_method_call(expr: MethodCall, note: NoteRecord, context_file: str | None = None) -> object:
    """Resolve a method call expression.

    Handles .contains(), .containsAny(), .isEmpty().
    """
    receiver = resolve_value(expr.receiver, note, context_file)

    if expr.method == "contains":
        if not expr.args:
            raise EvalError(".contains() requires exactly one argument")
        arg = resolve_value(expr.args[0], note, context_file)
        return _evaluate_contains(receiver, arg)

    if expr.method == "containsAny":
        args = [resolve_value(a, note, context_file) for a in expr.args]
        return _evaluate_contains_any(receiver, args)

    if expr.method == "isEmpty":
        return _evaluate_is_empty(receiver)

    raise EvalError(f"Unsupported method: .{expr.method}()")


def _evaluate_contains(receiver: object, arg: object) -> bool:
    """Evaluate receiver.contains(arg).

    If receiver is a list, true if any item matches arg.
    If receiver is a scalar, true if equals (for links) or contains string.
    """
    if isinstance(receiver, list):
        for item in receiver:
            if _values_match(item, arg):
                return True
        return False

    # Scalar receiver
    if isinstance(arg, NormalizedLink):
        return link_matches_value(arg, receiver)

    return _values_match(receiver, arg)


def _evaluate_contains_any(receiver: object, args: list[object]) -> bool:
    """Evaluate receiver.containsAny(arg1, arg2, ...).

    True if any item in receiver matches any argument.
    """
    items = as_list(receiver)
    for item in items:
        for arg in args:
            if _values_match(item, arg):
                return True
    return False


def _evaluate_is_empty(value: object) -> bool:
    """Evaluate value.isEmpty().

    True when value is: missing, None, empty string, empty list, or list
    whose items are all empty/None.
    """
    if value is None:
        return True
    if isinstance(value, list):
        if len(value) == 0:
            return True
        return all(_value_is_emptyish(item) for item in value)
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _value_is_emptyish(value: object) -> bool:
    """Check if a value is 'empty-ish' (None, empty string)."""
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _values_match(a: object, b: object) -> bool:
    """Check if two values match semantically.

    Handles:
    - Direct equality
    - NormalizedLink matching (Wikilinks)
    - String comparison with normalization
    - Single-item list vs scalar compatibility
    - List vs NormalizedLink compatibility
    """
    # Handle single-item list vs value
    if isinstance(a, list) and len(a) == 1:
        return _values_match(a[0], b)
    if isinstance(b, list) and len(b) == 1:
        return _values_match(a, b[0])

    # Link matching
    if isinstance(a, NormalizedLink) and isinstance(b, NormalizedLink):
        return a.target.rstrip(".md") == b.target.rstrip(".md")

    if isinstance(a, NormalizedLink):
        if isinstance(b, str):
            return link_matches_value(a, b)
        return False

    if isinstance(b, NormalizedLink):
        if isinstance(a, str):
            return link_matches_value(b, a)
        return False

    # String comparison with normalization
    if isinstance(a, str) and isinstance(b, str):
        # Handle wikilink comparisons
        a_stripped = normalize_wikilink(a)
        b_stripped = normalize_wikilink(b)

        # If both look like wikilinks, compare the normalized targets
        if (a.strip().startswith("[[") and b.strip().startswith("[[")) or \
           (a_stripped != a and b_stripped != b):
            return a_stripped == b_stripped

        # Direct string comparison
        return a == b

    # Boolean/numeric comparison
    return a == b


def evaluate_expression(expr: Expr, note: NoteRecord, context_file: str | None = None) -> bool:
    """Evaluate an expression against a note record.

    Args:
        expr: The expression AST to evaluate.
        note: The note to evaluate against.
        context_file: Context file for this.file resolution (required for this.file refs).

    Returns:
        True if the expression evaluates to True for this note.
    """
    if isinstance(expr, BoolOp):
        if expr.op == "and":
            return all(
                evaluate_expression(child, note, context_file)
                for child in expr.children
            )
        elif expr.op == "or":
            return any(
                evaluate_expression(child, note, context_file)
                for child in expr.children
            )
        return True

    if isinstance(expr, Not):
        return not evaluate_expression(expr.child, note, context_file)

    if isinstance(expr, Compare):
        left = resolve_value(expr.left, note, context_file)
        right = resolve_value(expr.right, note, context_file)

        if expr.op == "==":
            return _values_match(left, right)
        elif expr.op == "!=":
            return not _values_match(left, right)

    if isinstance(expr, MethodCall):
        result = resolve_method_call(expr, note, context_file)
        if isinstance(result, bool):
            return result
        # Non-boolean method call - truthy check
        if result is None:
            return False
        if isinstance(result, list):
            return len(result) > 0
        if isinstance(result, str):
            return len(result) > 0
        return True

    # ValueExpr used as a bool expression (e.g., bare property ref)
    if isinstance(expr, ValueExpr):
        value = resolve_value(expr, note, context_file)
        if value is None:
            return False
        if isinstance(value, bool):
            return value
        if isinstance(value, list):
            return len(value) > 0
        if isinstance(value, str):
            return len(value.strip()) > 0
        return True

    raise EvalError(f"Cannot evaluate expression of type {type(expr).__name__}")


def expression_uses_this_file(expr: Expr | None) -> bool:
    """Check if an expression tree references this.file."""
    if expr is None:
        return False
    if isinstance(expr, ThisFile):
        return True
    if isinstance(expr, Not):
        return expression_uses_this_file(expr.child)
    if isinstance(expr, BoolOp):
        return any(expression_uses_this_file(c) for c in expr.children)
    if isinstance(expr, Compare):
        return _value_expr_uses_this_file(expr.left) or _value_expr_uses_this_file(expr.right)
    if isinstance(expr, MethodCall):
        if _value_expr_uses_this_file(expr.receiver):
            return True
        return any(_value_expr_uses_this_file(a) for a in expr.args)
    return False


def _value_expr_uses_this_file(expr: ValueExpr) -> bool:
    """Check if a value expression references this.file."""
    if isinstance(expr, ThisFile):
        return True
    if isinstance(expr, MethodCall):
        if _value_expr_uses_this_file(expr.receiver):
            return True
        return any(_value_expr_uses_this_file(a) for a in expr.args)
    if isinstance(expr, ListLiteral):
        return any(_value_expr_uses_this_file(v) for v in expr.values)
    if isinstance(expr, ListCoerce):
        return _value_expr_uses_this_file(expr.value)
    return False
