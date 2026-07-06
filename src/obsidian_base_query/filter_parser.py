"""Recursive-descent parser for Obsidian .base filter expressions.

Parses string expressions like:
    categories.contains(link("Tasks"))
    status != ["Done"]
    !status.containsAny("Completed", "Archive")
    project.contains(this.file) || parent.contains(this.file)
    org == "Personal"
    file.folder != "Templates"
    list(type).contains("Documentation")
    pm == true

Grammar (recursive-descent):
    expr        = or_expr
    or_expr     = and_expr ( "||" and_expr )*
    and_expr    = unary_expr ( "&&" unary_expr )*
    unary_expr  = "!" unary_expr | comparison
    comparison  = call_expr ( ("==" | "!=") value )?
    call_expr   = primary ( "." IDENT "(" args? ")" )*
    primary     = IDENT
                | "file" "." IDENT
                | "this" "." "file"
                | "link" "(" STRING ")"
                | "list" "(" value ")"
                | STRING
                | BOOLEAN
                | NUMBER
                | list_literal
                | "(" expr ")"
    value       = primary
    args        = value ( "," value )*
    list_literal = "[" ( value ( "," value )* )? "]"
"""

from __future__ import annotations

import re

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
    PropertyRef,
    ThisFile,
    ValueExpr,
    ValueLiteral,
)

# ─── Tokenizer ───────────────────────────────────────────────────────────────

TOKEN_PATTERNS: list[tuple[str, str]] = [
    ("SKIP", r"\s+"),
    ("COMMENT", r"//[^\n]*"),
    ("LPAREN", r"\("),
    ("RPAREN", r"\)"),
    ("LBRACK", r"\["),
    ("RBRACK", r"\]"),
    ("COMMA", r","),
    ("DOT", r"\."),
    ("OR", r"\|\|"),
    ("AND", r"&&"),
    ("NE", r"!="),
    ("EQ", r"=="),
    ("NOT", r"!"),
    ("TRUE", r"true\b"),
    ("FALSE", r"false\b"),
    ("STRING", r'"(?:[^"\\]|\\.)*"'),
    ("IDENT", r"[a-zA-Z_][a-zA-Z_0-9]*"),
    ("NUMBER", r"\d+(?:\.\d+)?"),
]

TOKEN_RE = re.compile(
    "|".join(f"(?P<{name}>{pattern})" for name, pattern in TOKEN_PATTERNS)
)


class Token:
    __slots__ = ("type", "value", "pos")

    def __init__(self, type: str, value: str, pos: int) -> None:
        self.type = type
        self.value = value
        self.pos = pos

    def __repr__(self) -> str:
        return f"Token({self.type}, {self.value!r}, pos={self.pos})"


def tokenize(text: str) -> list[Token]:
    """Tokenize a filter expression string."""
    tokens: list[Token] = []
    pos = 0
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if m is None:
            raise ParseError(f"Unexpected character {text[pos]!r}", pos)
        kind = m.lastgroup
        if kind is None:
            raise ParseError(f"Unexpected character {text[pos]!r}", pos)
        if kind != "SKIP" and kind != "COMMENT":
            tokens.append(Token(kind, m.group(), m.start()))
        pos = m.end()
    return tokens


# ─── Parser (Recursive Descent) ──────────────────────────────────────────────


class ParseError(Exception):
    """Raised when a filter expression cannot be parsed."""

    def __init__(self, message: str, pos: int = 0) -> None:
        self.pos = pos
        super().__init__(f"Parse error at position {pos}: {message}")


class Parser:
    """Recursive-descent parser for filter expressions."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> str | None:
        """Return the type of the current token, or None if at end."""
        if self.pos < len(self.tokens):
            return self.tokens[self.pos].type
        return None

    def peek_value(self) -> str | None:
        """Return the value of the current token."""
        if self.pos < len(self.tokens):
            return self.tokens[self.pos].value
        return None

    def consume(self, expected: str) -> Token | None:
        """If current token matches `expected`, advance and return it."""
        if self.peek() == expected:
            t = self.tokens[self.pos]
            self.pos += 1
            return t
        return None

    def expect(self, expected: str) -> Token:
        """Consume a token of the given type, or raise ParseError."""
        t = self.consume(expected)
        if t is not None:
            return t
        if self.pos < len(self.tokens):
            found = self.tokens[self.pos]
            raise ParseError(
                f"Expected {expected!r}, got {found.type!r} ({found.value!r})",
                found.pos,
            )
        raise ParseError(
            f"Expected {expected!r}, but reached end of expression"
        )

    def parse(self) -> Expr:
        """Parse a full filter expression."""
        if not self.tokens:
            raise ParseError("Empty expression")
        result = self.parse_or_expr()
        if self.pos < len(self.tokens):
            extra = self.tokens[self.pos]
            raise ParseError(
                f"Unexpected token {extra.type!r} ({extra.value!r})",
                extra.pos,
            )
        return result

    def parse_or_expr(self) -> Expr:
        """or_expr = and_expr ( "||" and_expr )*"""
        left = self.parse_and_expr()
        while self.consume("OR"):
            right = self.parse_and_expr()
            if isinstance(left, BoolOp) and left.op == "or":
                left.children.append(right)
            else:
                left = BoolOp(op="or", children=[left, right])
        return left

    def parse_and_expr(self) -> Expr:
        """and_expr = unary_expr ( "&&" unary_expr )*"""
        left = self.parse_unary_expr()
        while self.consume("AND"):
            right = self.parse_unary_expr()
            if isinstance(left, BoolOp) and left.op == "and":
                left.children.append(right)
            else:
                left = BoolOp(op="and", children=[left, right])
        return left

    def parse_unary_expr(self) -> Expr:
        """unary_expr = "!" unary_expr | comparison"""
        if self.consume("NOT"):
            child = self.parse_unary_expr()
            return Not(child=child)
        return self.parse_comparison()

    def parse_comparison(self) -> Expr:
        """comparison = call_expr ( ("==" | "!=") value )?"""
        left = self.parse_call_expr()
        if self.peek() in ("EQ", "NE"):
            op_token = self.tokens[self.pos]
            self.pos += 1
            op: str = "==" if op_token.type == "EQ" else "!="
            right = self.parse_value()
            return Compare(left=left, op=op, right=right)
        return left

    def parse_call_expr(self) -> ValueExpr:
        """call_expr = primary ( "." IDENT "(" args? ")" )*"""
        receiver = self.parse_primary()

        while self.consume("DOT"):
            method_token = self.expect("IDENT")
            method = method_token.value
            self.expect("LPAREN")
            args: list[ValueExpr] = []
            if self.peek() != "RPAREN":
                args.append(self.parse_value())
                while self.consume("COMMA"):
                    args.append(self.parse_value())
            self.expect("RPAREN")
            receiver = MethodCall(receiver=receiver, method=method, args=args)

        return receiver

    def parse_primary(self) -> ValueExpr:
        """primary = IDENT | "file" "." IDENT | "this" "." "file"
                  | "link" "(" STRING ")" | "list" "(" value ")"
                  | STRING | BOOLEAN | NUMBER | list_literal | "(" expr ")"
        """
        # "(" expr ")"
        if self.consume("LPAREN"):
            expr = self.parse_or_expr()
            self.expect("RPAREN")
            if isinstance(expr, ValueExpr):
                return expr
            raise ParseError("Parenthesized expression must produce a value")

        # "link" "(" STRING ")"
        if (
            self.peek() == "IDENT"
            and self.peek_value() == "link"
            and self.pos + 1 < len(self.tokens)
            and self.tokens[self.pos + 1].type == "LPAREN"
        ):
            self.pos += 1  # consume "link"
            self.expect("LPAREN")
            str_token = self.expect("STRING")
            target = str_token.value[1:-1]  # strip quotes
            self.expect("RPAREN")
            return LinkLiteral(target=target)

        # "list" "(" value ")"
        if (
            self.peek() == "IDENT"
            and self.peek_value() == "list"
            and self.pos + 1 < len(self.tokens)
            and self.tokens[self.pos + 1].type == "LPAREN"
        ):
            self.pos += 1  # consume "list"
            self.expect("LPAREN")
            value = self.parse_value()
            self.expect("RPAREN")
            return ListCoerce(value=value)

        # "this" "." "file"
        if self.peek() == "IDENT" and self.peek_value() == "this":
            if (
                self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].type == "DOT"
            ):
                after_dot = self.tokens[self.pos + 2]
                if after_dot.type == "IDENT" and after_dot.value == "file":
                    self.pos += 3
                    return ThisFile()
            # Just "this" alone - treat as property ref
            self.pos += 1
            return PropertyRef(name="this")

        # "file" "." IDENT
        if self.peek() == "IDENT" and self.peek_value() == "file":
            if (
                self.pos + 2 < len(self.tokens)
                and self.tokens[self.pos + 1].type == "DOT"
            ):
                after_dot = self.tokens[self.pos + 2]
                if after_dot.type == "IDENT":
                    self.pos += 3
                    return FilePropertyRef(name=after_dot.value)
            # bare "file" as property ref
            self.pos += 1
            return PropertyRef(name="file")

        # STRING
        if self.peek() == "STRING":
            t = self.tokens[self.pos]
            self.pos += 1
            return ValueLiteral(value=t.value[1:-1])  # strip quotes

        # BOOLEAN
        if self.peek() == "TRUE":
            self.pos += 1
            return ValueLiteral(value=True)
        if self.peek() == "FALSE":
            self.pos += 1
            return ValueLiteral(value=False)

        # NUMBER
        if self.peek() == "NUMBER":
            t = self.tokens[self.pos]
            self.pos += 1
            val = t.value
            if "." in val:
                return ValueLiteral(value=float(val))
            return ValueLiteral(value=int(val))

        # list_literal
        if self.peek() == "LBRACK":
            return self.parse_list_literal()

        # IDENT (property reference)
        if self.peek() == "IDENT":
            t = self.tokens[self.pos]
            self.pos += 1
            return PropertyRef(name=t.value)

        # Nothing matched
        if self.pos < len(self.tokens):
            t = self.tokens[self.pos]
            raise ParseError(f"Unexpected token {t.type!r} ({t.value!r})", t.pos)
        raise ParseError("Unexpected end of expression")

    def parse_value(self) -> ValueExpr:
        """value = primary"""
        return self.parse_primary()

    def parse_list_literal(self) -> ListLiteral:
        """list_literal = "[" ( value ( "," value )* )? "]" """
        self.expect("LBRACK")
        values: list[ValueExpr] = []
        if self.peek() != "RBRACK":
            values.append(self.parse_value())
            while self.consume("COMMA"):
                values.append(self.parse_value())
        self.expect("RBRACK")
        return ListLiteral(values=values)


def parse_expression(text: str) -> Expr:
    """Parse a filter expression string into an AST node.

    Args:
        text: The filter expression string.

    Returns:
        An Expr AST node.

    Raises:
        ParseError: If the expression cannot be parsed.
    """
    tokens = tokenize(text)
    if not tokens:
        raise ParseError("Empty expression")
    parser = Parser(tokens)
    return parser.parse()


# ─── YAML boolean structure parser ───────────────────────────────────────────


def parse_yaml_filter(
    yaml_value: object,
) -> Expr | None:
    """Parse a YAML boolean filter structure into an AST.

    Handles:
        and: [A, B]  -> BoolOp("and", [parse(A), parse(B)])
        or: [A, B]   -> BoolOp("or", [parse(A), parse(B)])
        not: [A]     -> Not(parse(A))
        not: A       -> Not(parse(A))
        string expr  -> parse_expression(string)
        list of items -> BoolOp("and", [parse(item) for item in items])
    """
    if yaml_value is None:
        return None

    if isinstance(yaml_value, dict):
        # Check for and/or/not keys
        if "and" in yaml_value:
            children = yaml_value["and"]
            if isinstance(children, list):
                parsed_raw = [
                    parse_yaml_filter(c)
                    for c in children
                ]
                parsed: list[Expr] = [p for p in parsed_raw if p is not None]
                if not parsed:
                    return None
                return BoolOp(op="and", children=parsed)
            return parse_yaml_filter(children)

        elif "or" in yaml_value:
            children = yaml_value["or"]
            if isinstance(children, list):
                parsed_raw = [parse_yaml_filter(c) for c in children]
                parsed: list[Expr] = [p for p in parsed_raw if p is not None]
                if not parsed:
                    return None
                return BoolOp(op="or", children=parsed)
            return parse_yaml_filter(children)

        elif "not" in yaml_value:
            child_value = yaml_value["not"]
            if isinstance(child_value, list):
                if child_value:
                    child = parse_yaml_filter(child_value[0])
                else:
                    return None
            else:
                child = parse_yaml_filter(child_value)
            if child is None:
                return None
            return Not(child=child)

        # Unknown dict structure — skip
        return None

    if isinstance(yaml_value, list):
        # Implicit AND over items
        parsed_raw = [parse_yaml_filter(c) for c in yaml_value]
        parsed: list[Expr] = [p for p in parsed_raw if p is not None]
        if not parsed:
            return None
        if len(parsed) == 1:
            return parsed[0]
        return BoolOp(op="and", children=parsed)

    if isinstance(yaml_value, str):
        return parse_expression(yaml_value)

    return None
