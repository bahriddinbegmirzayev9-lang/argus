"""Tools that only help to think: a plan, a calculator, and a clock."""

import ast
import math
import operator
import statistics
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field

from ..errors import AppError, ErrorCode
from ..schemas import PlanState
from .tools import Arguments, Prepared, Result, Tool, Work


class PlanStep(Arguments):
    text: Annotated[
        str, Field(min_length=1, max_length=200, description="What is to be done, in the user's language")
    ]
    state: PlanState


class Plan(Arguments):
    steps: Annotated[list[PlanStep], Field(min_length=1, max_length=20)]


async def _plan(_: Work, wanted: Plan) -> Prepared:
    async def act() -> Result:
        left = [step for step in wanted.steps if step.state in ("open", "doing")]
        return Result("Noted. Go on with the next step." if left else "Noted. Everything is done.")

    return Prepared(act, "none")


PLAN = Tool(
    name="plan",
    effect="none",
    arguments=Plan,
    description="""Write down how you go about a task that takes three or more steps, before you begin, and bring it
    up to date as you go. The user follows it. Always send the whole list. Exactly one step is "doing" while you work;
    what turns out not to be needed is "dropped". Do not use it for a question that you can simply answer.""",
    about=lambda wanted: next(
        (step.text for step in wanted.steps if step.state == "doing"), wanted.steps[-1].text if wanted.steps else ""
    ),
    prepare=_plan,
)


# Calculating

type Number = int | float
_MOST_BITS = 4096
_OPERATORS: Mapping[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_FUNCTIONS: Mapping[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "cbrt": math.cbrt,
    "exp": math.exp,
    "log": math.log,
    "ln": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "degrees": math.degrees,
    "radians": math.radians,
    "hypot": math.hypot,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
    "abs": abs,
    "min": min,
    "max": max,
    "sum": lambda *values: math.fsum(values[0] if isinstance(values[0], list) else values),
    "mean": lambda *values: statistics.fmean(values[0] if isinstance(values[0], list) else values),
    "median": lambda *values: statistics.median(values[0] if isinstance(values[0], list) else values),
    "stdev": lambda *values: statistics.stdev(values[0] if isinstance(values[0], list) else values),
    "gcd": math.gcd,
    "lcm": math.lcm,
    "factorial": lambda n: math.factorial(n) if n <= 500 else _too_large(),
    "comb": lambda n, k: math.comb(n, k) if n <= 2000 else _too_large(),
    "perm": lambda n, k: math.perm(n, k) if n <= 500 else _too_large(),
}
_CONSTANTS = {"pi": math.pi, "e": math.e, "tau": math.tau}
_SIGNS = str.maketrans({"×": "*", "·": "*", "÷": "/", ":": "/", "−": "-", "–": "-", "^": "**", "\u00a0": " "})


def _too_large() -> Number:
    raise OverflowError


def _power(base: Number, exponent: Number) -> Number:
    whole = isinstance(base, int) and isinstance(exponent, int)
    if whole and abs(base) > 1 and abs(exponent) * math.log2(abs(base)) > _MOST_BITS:
        _too_large()
    result = base**exponent
    if isinstance(result, complex):
        raise ValueError
    return result


def evaluate(expression: str) -> Number:
    """What an expression comes to. Nothing but numbers and the functions above can stand in it."""
    tree = ast.parse(expression.translate(_SIGNS).strip(), mode="eval")

    def value(node: ast.expr) -> Any:
        match node:
            case ast.Constant(value=int() | float() as number) if not isinstance(number, bool):
                return number
            case ast.Name(id=name) if name in _CONSTANTS:
                return _CONSTANTS[name]
            case ast.UnaryOp(op=ast.USub(), operand=operand):
                return -value(operand)
            case ast.UnaryOp(op=ast.UAdd(), operand=operand):
                return value(operand)
            case ast.BinOp(left=left, op=ast.Pow(), right=right):
                return _power(value(left), value(right))
            case ast.BinOp(left=left, op=op, right=right) if type(op) in _OPERATORS:
                return _OPERATORS[type(op)](value(left), value(right))
            case ast.Call(func=ast.Name(id=name), args=args, keywords=[]) if name in _FUNCTIONS:
                return _FUNCTIONS[name](*(value(arg) for arg in args))
            case ast.List(elts=items) | ast.Tuple(elts=items):
                return [value(item) for item in items]
        raise SyntaxError

    found = value(tree.body)
    if isinstance(found, list):
        raise SyntaxError
    return found  # type: ignore[no-any-return]


def written(number: Number) -> str:
    if isinstance(number, float):
        # Fifteen digits are exact. After them comes what a computer adds to 0.1 + 0.2.
        return str(int(number)) if number.is_integer() and abs(number) < 1e15 else format(number, ".15g")
    text = str(number)
    return text if len(text) <= 60 else f"{text[:20]}… ({len(text.lstrip('-'))} digits)"


class Calculation(Arguments):
    expressions: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=500)]],
        Field(min_length=1, max_length=20, description='Like "1250 * 1.12" or "sqrt(2) / 3"'),
    ]


async def _calculate(_: Work, wanted: Calculation) -> Prepared:
    async def act() -> Result:
        lines, worked = [], 0
        for expression in wanted.expressions:
            try:
                lines.append(f"{expression} = {written(evaluate(expression))}")
                worked += 1
            except ZeroDivisionError:
                lines.append(f"{expression}: division by zero")
            except OverflowError:
                lines.append(f"{expression}: the result is too large")
            except (SyntaxError, ValueError, TypeError, RecursionError, MemoryError):
                known = ", ".join(_FUNCTIONS)
                lines.append(f"{expression}: not understood. Use numbers, + - * / // % ** ( ) and {known}")
        return Result("\n".join(lines), error=None if worked else ErrorCode.BAD_ARGUMENTS)

    return Prepared(act, "none")


CALCULATE = Tool(
    name="calculate",
    effect="none",
    arguments=Calculation,
    description="""Calculate exactly. Use it for every calculation that is more than trivial, instead of working it
    out in your head. Several expressions can be sent at once.""",
    about=lambda wanted: "; ".join(wanted.expressions),
    prepare=_calculate,
    seconds=10,
)


class Zone(Arguments):
    zone: Annotated[
        str | None,
        Field(max_length=60, description='A name like "Asia/Tashkent". null means where the user is.'),
    ] = None


async def _clock(_: Work, wanted: Zone) -> Prepared:
    try:
        now = datetime.now(ZoneInfo(wanted.zone)) if wanted.zone else datetime.now().astimezone()
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise AppError(
            422, ErrorCode.BAD_ARGUMENTS, 'There is no such time zone. Use a name like "Asia/Tashkent".'
        ) from None

    async def act() -> Result:
        return Result(f"{now:%Y-%m-%d %H:%M:%S}, day {now:%u} of the week (1 is Monday), UTC{now:%z}")

    return Prepared(act, "none")


CLOCK = Tool(
    name="clock",
    effect="none",
    arguments=Zone,
    description="Tells the date and time now, where the user is or in another time zone.",
    about=lambda wanted: wanted.zone or "",
    prepare=_clock,
    seconds=5,
)
