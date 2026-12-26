"""Arithmetic of a standard rule: a small formula language, evaluated with Decimal.

A formula is written by the person who enters a rule (never by a model) and can only contain numbers, the
rule's named inputs, + - * / ** and the functions sqrt, min, max and abs. Nothing is executed: the text is
parsed and every other construct is refused.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from decimal import Context, Decimal, DecimalException, DivisionByZero, InvalidOperation, Overflow

CONTEXT = Context(prec=28, traps=[InvalidOperation, DivisionByZero, Overflow])
MAX_LENGTH, MAX_NODES, MAX_EXPONENT = 400, 150, 10
FUNCTIONS = ("sqrt", "min", "max", "abs")


class FormulaError(ValueError):
    """``code`` is stable; ``detail`` names the part that is wrong."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


def _parse(text: str) -> ast.expr:
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_LENGTH:
        raise FormulaError("FORMULA_LENGTH")
    try:
        tree = ast.parse(text.strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise FormulaError("FORMULA_SYNTAX", text[:60]) from None
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise FormulaError("FORMULA_LENGTH")
    return tree


def names(text: str) -> set[str]:
    """The inputs a formula uses (functions left out)."""
    tree = _parse(text)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in called}


def evaluate(text: str, values: Mapping[str, Decimal]) -> Decimal:
    tree = _parse(text)

    def number(node: ast.expr) -> Decimal:
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            segment = ast.get_source_segment(text.strip(), node)  # the digits as written, never the float
            try:
                return CONTEXT.create_decimal(segment or "")
            except (DecimalException, TypeError):
                raise FormulaError("FORMULA_NUMBER", str(segment)) from None
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise FormulaError("FORMULA_UNKNOWN_NAME", node.id)
            return values[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = number(node.operand)
            return CONTEXT.minus(v) if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp):
            a, b = number(node.left), number(node.right)
            if isinstance(node.op, ast.Add):
                return CONTEXT.add(a, b)
            if isinstance(node.op, ast.Sub):
                return CONTEXT.subtract(a, b)
            if isinstance(node.op, ast.Mult):
                return CONTEXT.multiply(a, b)
            if isinstance(node.op, ast.Div):
                return CONTEXT.divide(a, b)
            if isinstance(node.op, ast.Pow):
                if abs(b) > MAX_EXPONENT:
                    raise FormulaError("FORMULA_EXPONENT", str(b))
                return CONTEXT.power(a, b)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS \
                and not node.keywords and node.args:
            args = [number(a) for a in node.args]
            if node.func.id == "min":
                return min(args)
            if node.func.id == "max":
                return max(args)
            if len(args) == 1:
                return CONTEXT.sqrt(args[0]) if node.func.id == "sqrt" else abs(args[0])
        raise FormulaError("FORMULA_NOT_ALLOWED", type(node).__name__)

    try:
        return number(tree)
    except DecimalException:
        raise FormulaError("FORMULA_ARITHMETIC", text[:60]) from None
