import pytest

from modules.calculator import evaluate, calculate_from_text


@pytest.mark.parametrize("expr, expected", [
    ("2+3*4", 14),
    ("(2+3)*4", 20),
    ("2^10", 1024),
    ("10 / 4", 2.5),
    ("sqrt(81)", 9),
    ("square root of 144", 12),
    ("5 times 6", 30),
    ("100 divided by 8", 12.5),
    ("1,000 + 1", 1001),
    ("what is 7 minus 10", -3),
])
def test_evaluate(expr, expected):
    assert evaluate(expr) == expected


def test_zero_division_is_friendly():
    assert "divide by zero" in calculate_from_text("5/0")


@pytest.mark.parametrize("bad", [
    "__import__('os').system('calc')",
    "open('x')",
    "2 ** 100000",
    "",
])
def test_rejects_unsafe_or_huge(bad):
    assert calculate_from_text(bad) == "I couldn't understand that expression, sir."
