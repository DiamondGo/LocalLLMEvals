"""Integer and boolean expression evaluator for source data; never uses eval()."""

from __future__ import annotations

import ast
import operator

_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def _walk(node: ast.AST) -> int | bool:
    if isinstance(node, ast.Constant) and type(node.value) in (int, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        return _BINARY[type(node.op)](_walk(node.left), _walk(node.right))
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv)):
        left, right = _walk(node.left), _walk(node.right)
        if right == 0 or left % right:
            raise ValueError("Only exact division is supported")
        return left // right
    if isinstance(node, ast.UnaryOp):
        value = _walk(node.operand)
        if isinstance(node.op, ast.Not):
            return not value
        if isinstance(node.op, ast.USub):
            return -value
        if isinstance(node.op, ast.UAdd):
            return value
    if isinstance(node, ast.BoolOp):
        values = [_walk(v) for v in node.values]
        return all(values) if isinstance(node.op, ast.And) else any(values)
    raise ValueError("Unsupported expression")


def calculate(expression: str) -> int | bool:
    return _walk(ast.parse(expression.strip(), mode="eval").body)
