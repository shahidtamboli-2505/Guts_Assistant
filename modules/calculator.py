"""Safe calculator: parses arithmetic with the ast module (no eval)."""
import ast
import math
import operator
import re

_BIN = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "round": round, "log": math.log10,
          "ln": math.log, "sin": math.sin, "cos": math.cos, "tan": math.tan}
_CONSTS = {"pi": math.pi, "e": math.e}

_WORD_OPS = [
    (r"\bmultiplied by\b|\btimes\b|\binto\b|\bx\b", "*"),
    (r"\bdivided by\b|\bdivide by\b|\bover\b", "/"),
    (r"\bplus\b|\badd\b", "+"),
    (r"\bminus\b|\bsubtract\b", "-"),
    (r"\bto the power of\b|\bpower\b|\braised to\b", "**"),
    (r"\bmod\b|\bmodulo\b", "%"),
    (r"\bsquare root of\b", "sqrt "),
    (r"\bpercent of\b|% of\b", "/100*"),
]


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("power too large")
        return _BIN[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    raise ValueError("unsupported expression")


def evaluate(expression: str):
    expr = expression.lower().replace("^", "**").replace("×", "*").replace("÷", "/")
    for pattern, sym in _WORD_OPS:
        expr = re.sub(pattern, f" {sym} ", expr)
    expr = re.sub(r"(sqrt)\s+([\d.]+)", r"\1(\2)", expr)
    expr = re.sub(r"[^0-9a-z+\-*/%().,\s]", " ", expr).replace(",", "")
    expr = re.sub(r"\b(what is|what's|calculate|calc|compute|kitna hai|kitna)\b", " ", expr)
    expr = expr.strip(" ?")
    result = _eval(ast.parse(expr, mode="eval"))
    if isinstance(result, float):
        result = round(result, 10)
        if result.is_integer():
            result = int(result)
    return result


def calculate_from_text(text: str) -> str:
    try:
        return f"That's {evaluate(text)}, sir."
    except ZeroDivisionError:
        return "You can't divide by zero, sir."
    except Exception:
        return "I couldn't understand that expression, sir."
