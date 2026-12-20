"""Compare closed-form LaTeX answers without a third-party maths library.

The only runtime dependency is ``httpx``, so HMMT's ``\\frac{875}{128}``
and ``5\\sqrt{5}`` cannot be graded with sympy or ``math_verify``. This module
translates the small set of LaTeX forms that actually occur in the paper into
Python arithmetic and evaluates them with ``decimal.Decimal`` at 60 digits, which
keeps ``3^{2025}`` (about 10^963, far past float64) and
``(3+\\sqrt{6})^{-1/3}`` both representable.

``evaluate`` returns ``None`` for anything it cannot read, so an unparseable model
answer is reported as ``invalid_answer`` rather than silently scored wrong.
"""

from __future__ import annotations

import ast
import operator
import re
from decimal import Decimal, localcontext

PRECISION = 60
# Loose enough for a model that reports 3.1231056 instead of \sqrt{17} - 1,
# tight enough that no two gold answers in this paper collide.
REL_TOLERANCE = Decimal("1e-6")
# Answers written exactly (no decimal fraction anywhere) must agree to near the working
# precision: HMMT's 50(1 - 1/(2^101 - 1)) is within 1e-30 of a bare "50".
EXACT_TOLERANCE = Decimal("1e-40")
_DECIMAL_FRACTION = re.compile(r"\d\.\d")

_PI = Decimal("3.14159265358979323846264338327950288419716939937510582097494")

# Applied in order. Degree markers and spacing macros go first, before the
# caret is turned into an exponent.
_MACROS = (
    (r"\left", ""),
    (r"\right", ""),
    (r"\!", ""),
    (r"\,", ""),
    (r"\;", ""),
    (r"\:", ""),
    (r"\quad", " "),
    (r"\qquad", " "),
    (r"\dfrac", r"\frac"),
    (r"\tfrac", r"\frac"),
    (r"\cfrac", r"\frac"),
    (r"^\circ", ""),
    (r"\\circ", ""),
    (r"\percent", ""),
)

# Order matters. An exponent's braces would hide its contents from the \frac and
# \sqrt patterns, so x^{...} is unwrapped first and \frac{a}{b} last.
_NESTED = (
    (re.compile(r"\^\s*\{([^{}]*)\}"), r"**(\1)"),
    (re.compile(r"\\sqrt\s*\[([^{}]*)\]\s*\{([^{}]*)\}"), r"((\2)**(1/(\1)))"),
    (re.compile(r"\\sqrt\s*\{([^{}]*)\}"), r"sqrt(\1)"),
    (re.compile(r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}"), r"((\1)/(\2))"),
)


def _repeat(pattern: re.Pattern[str], replacement: str, text: str, limit: int = 8) -> str:
    for _ in range(limit):
        stripped = pattern.sub(replacement, text)
        if stripped == text:
            break
        text = stripped
    return text


def to_python(text: str) -> str:
    """Translate a LaTeX fragment into Python arithmetic. Returns "" if empty."""
    result = text.strip()
    if not result:
        return ""
    result = result.strip().strip("$").strip()
    # Only the \( ... \) and \[ ... \] delimiters, never a closing paren that
    # belongs to the expression itself.
    result = re.sub(r"^\\[\[(]", "", result)
    result = re.sub(r"\\[\])]$", "", result)
    result = result.strip()
    result = re.sub(r"\\text[a-z]*\s*\{([^{}]*)\}", r" \1 ", result)
    result = re.sub(r"\\mathrm\s*\{([^{}]*)\}", r" \1 ", result)
    # Models also answer with the Unicode radical: √17, √(17).
    result = result.replace("\u221a(", "sqrt(")
    result = re.sub(r"\u221a\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", result)
    for source, target in _MACROS:
        result = result.replace(source, target)
    # Run the patterns together until nothing changes: \sqrt[3]{\frac{3-\sqrt{6}}{3}}
    # only matches the root pattern once the fraction inside it is gone.
    for _ in range(16):
        before = result
        for pattern, replacement in _NESTED:
            result = _repeat(pattern, replacement, result)
        if result == before:
            break
    result = re.sub(r"\\sqrt\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", result)
    result = result.replace(r"\pi", " pi ").replace(r"\cdot", "*").replace(r"\times", "*")
    result = re.sub(r"\\[a-zA-Z]+", " ", result)
    result = re.sub(r"\^\s*([0-9A-Za-z.])", r"**\1", result)
    # Decimal.str() emits 1.48E+963; Python only knows lowercase e.
    result = re.sub(r"(?<=\d)E(?=[+-]?\d)", "e", result)
    # Implicit multiplication: 5\sqrt{5}, 2\pi, (a)(b), 2(x).
    result = re.sub(r"(\d)\s*\(", r"\1*(", result)
    result = re.sub(r"\)\s*(\d)", r")*\1", result)
    result = re.sub(r"\)\s*\(", r")*(", result)
    result = re.sub(r"\)\s*(pi|sqrt)\b", r")*\1", result)
    result = re.sub(r"(\d)\s*(pi|sqrt)\b", r"\1*\2", result)
    return result.strip()


def _numbers(text: str) -> str:
    """Turn numeric literals into Decimals so 1/3 is exact decimal division.

    Scientific notation is wrapped first; the quote guards keep the second pass
    from rewriting digits inside an already-wrapped literal.
    """
    text = re.sub(r"(?<![\w.'])(\d+\.?\d*[eE][+-]?\d+)", r"Decimal('\1')", text)
    return re.sub(r"(?<![\w.'])(\d+)(?![\w.eE'])", r"Decimal('\1')", text)


_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_FUNCTIONS = {"sqrt": (Decimal.sqrt, 1), "abs": (abs, 1), "min": (min, 2), "max": (max, 2)}


def _walk(node: ast.AST) -> Decimal:
    """Evaluate arithmetic only. The input is model output, so it is never passed to eval():
    names, attributes, subscripts and unknown calls all raise ValueError."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(str(node.value))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        return _OPERATORS[type(node.op)](_walk(node.left), _walk(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _walk(node.operand)
        return -value if isinstance(node.op, ast.USub) else +value
    if isinstance(node, ast.Name) and node.id == "pi":
        return _PI
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        if node.func.id == "Decimal" and len(node.args) == 1:
            literal = node.args[0]
            if isinstance(literal, ast.Constant) and isinstance(literal.value, str):
                return Decimal(literal.value)
        elif node.func.id in _FUNCTIONS:
            function, minimum = _FUNCTIONS[node.func.id]
            if len(node.args) >= minimum:
                return function(*[_walk(arg) for arg in node.args])
    raise ValueError("Unsupported expression")


def evaluate(text: str) -> Decimal | None:
    """Numeric value of a LaTeX fragment, or None when it cannot be read."""
    source = to_python(text)
    if not source:
        return None
    if not re.fullmatch(r"[0-9A-Za-z_*/+\-()., ]*", source):
        return None
    with localcontext() as ctx:
        ctx.prec = PRECISION
        try:
            value = _walk(ast.parse(_numbers(source), mode="eval").body)
        except (ArithmeticError, ValueError, TypeError, SyntaxError, RecursionError, MemoryError):
            return None
        return value if value.is_finite() else None


def _pieces(text: str) -> list[str]:
    """Split an answer written as "X = Y" into its sides."""
    return [part.strip() for part in text.split("=") if part.strip()]


def equivalent(left: str, right: str) -> bool:
    """True when two LaTeX fragments denote the same number, to 1e-6 relative.

    Either side may be written as an equation; the pair matches when any of its
    sides agrees, so "S = 50 - 50/(2^101 - 1)" still grades against the closed form.
    The loose 1e-6 applies only when a side is a decimal approximation such as 3.1231056.
    """
    for left_piece in _pieces(left) or [left]:
        for right_piece in _pieces(right) or [right]:
            a, b = evaluate(left_piece), evaluate(right_piece)
            if a is None or b is None:
                continue
            approximate = _DECIMAL_FRACTION.search(left_piece + " " + right_piece)
            tolerance = REL_TOLERANCE if approximate else EXACT_TOLERANCE
            if abs(a - b) <= tolerance * max(Decimal(1), abs(b)):
                return True
    return False
