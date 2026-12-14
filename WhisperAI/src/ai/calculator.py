"""Exact arithmetic for standalone expressions. Never execute input code."""
import ast
import operator
import re
from fractions import Fraction

BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
          ast.Div: operator.truediv, ast.Pow: operator.pow}


def _number(node, raw):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Fraction(ast.get_source_segment(raw, node))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _number(node.operand, raw)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
        left, right = _number(node.left, raw), _number(node.right, raw)
        if isinstance(node.op, ast.Pow) and (right.denominator != 1 or abs(right) > 32):
            raise ValueError
        value = BINARY[type(node.op)](left, right)
        if max(value.numerator.bit_length(), value.denominator.bit_length()) > 320:
            raise ValueError
        return value
    raise ValueError


def calculate(text):
    if len(text) > 180:
        return None
    raw = re.sub(r"^(?:what is|calculate|evaluate|compute)\s+", "", text.strip(), flags=re.I)
    raw = re.sub(r"^(?:what's|how much is)\s+", "", raw, flags=re.I)
    words = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "divided by": "/"}
    raw = re.sub(r"\b(plus|minus|times|multiplied by|divided by)\b",
                 lambda m: words[m[1].lower()], raw, flags=re.I)
    raw = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", "*", raw)
    raw = raw.rstrip("?= ").translate(str.maketrans({"×": "*", "÷": "/", "−": "-", "^": "**"}))
    if not re.fullmatch(r"[0-9.()+*/ \-]+", raw) or "//" in raw or not re.search(r"[+*/-]", raw):
        return None
    if re.fullmatch(r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}", raw):
        return None
    try:
        expr = ast.parse(raw, mode="eval").body
        if not any(isinstance(node, ast.BinOp) for node in ast.walk(expr)):
            return None
        value = _number(expr, raw)
        if value.denominator == 1:
            return str(value.numerator)
        formatted = f"{float(value):.12g}"
        if Fraction(formatted) == value:
            return f"{formatted}  (= {value})"
        return f"{value}  (≈ {formatted})"
    except (ArithmeticError, SyntaxError, ValueError, TypeError, RecursionError):
        return None
