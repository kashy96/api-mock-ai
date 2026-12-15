"""Generate strings that match a regular expression (the schema ``pattern`` keyword).

The pattern is parsed with Python's own regex parser and walked once, picking a
random choice at every alternation, character class and repetition. Unbounded
repetitions (``*``, ``+``, ``{2,}``) are kept short so values stay readable.

Lookarounds and backreferences can't be generated this way; for those, and for
any pattern Python can't parse, :func:`from_pattern` returns ``None`` and the
caller falls back to its normal value.
"""

from __future__ import annotations

import random
import re
import string

try:  # Python 3.11+
    from re import _parser as _sre  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - Python 3.10
    import sre_parse as _sre  # type: ignore[no-redef]

MAXREPEAT = _sre.MAXREPEAT
MAX_EXTRA_REPEATS = 5  # how far past the minimum an unbounded repeat may go

_PRINTABLE = string.ascii_letters + string.digits + " -_.,:/@#"
_WORD = string.ascii_letters + string.digits + "_"
_CATEGORIES = {
    "CATEGORY_DIGIT": string.digits,
    "CATEGORY_NOT_DIGIT": string.ascii_letters + " -_.",
    "CATEGORY_WORD": _WORD,
    "CATEGORY_NOT_WORD": " -.,:/@#",
    "CATEGORY_SPACE": " ",
    "CATEGORY_NOT_SPACE": string.ascii_letters + string.digits,
}


class _Unsupported(Exception):
    pass


def from_pattern(
    pattern: str,
    rng: random.Random,
    attempts: int = 20,
    min_length: int | None = None,
    max_length: int | None = None,
) -> str | None:
    """A random string matching ``pattern``, or ``None`` if it can't be generated.

    Like JSON Schema, the match is unanchored (``re.search``); the generated
    string always matches the whole pattern, which satisfies both readings.
    ``min_length`` / ``max_length`` (the schema's ``minLength`` / ``maxLength``)
    are respected too.
    """
    extra = max(MAX_EXTRA_REPEATS, min_length or 0)
    try:
        parsed = _sre.parse(pattern)
        compiled = re.compile(pattern)
    except (re.error, TypeError, ValueError, OverflowError):
        return None
    for _ in range(attempts):
        try:
            value = _emit(parsed, rng, extra)
        except _Unsupported:
            return None
        if min_length is not None and len(value) < min_length:
            continue
        if max_length is not None and len(value) > max_length:
            continue
        if compiled.search(value):
            return value
    return None


def matches(pattern: str, value: str) -> bool:
    """True if ``value`` satisfies ``pattern`` (or the pattern is invalid)."""
    try:
        return re.search(pattern, value) is not None
    except re.error:
        return True  # an invalid pattern can't be enforced, so don't fight it


# ---------------------------------------------------------------------- internals


def _emit(items, rng: random.Random, extra: int) -> str:
    return "".join(_node(op, arg, rng, extra) for op, arg in items)


def _node(op, arg, rng: random.Random, extra: int) -> str:
    name = getattr(op, "name", str(op))
    if name == "LITERAL":
        return chr(arg)
    if name == "NOT_LITERAL":
        return rng.choice([c for c in _PRINTABLE if ord(c) != arg])
    if name == "ANY":
        return rng.choice(string.ascii_letters + string.digits)
    if name == "IN":
        return _char_class(arg, rng)
    if name in {"MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"}:
        low, high, sub = arg
        high = low + extra if high == MAXREPEAT else min(high, low + extra)
        return "".join(_emit(sub, rng, extra) for _ in range(rng.randint(low, high)))
    if name == "SUBPATTERN":
        return _emit(arg[-1], rng, extra)
    if name == "ATOMIC_GROUP":
        return _emit(arg, rng, extra)
    if name == "BRANCH":
        return _emit(rng.choice(arg[1]), rng, extra)
    if name == "AT":  # ^, $, \b, \A, \Z: no characters to produce
        return ""
    if name == "CATEGORY":
        return rng.choice(_CATEGORIES.get(getattr(arg, "name", str(arg)), _WORD))
    raise _Unsupported(name)  # lookarounds, backreferences, conditionals


def _char_class(items, rng: random.Random) -> str:
    chars: set[str] = set()
    negate = False
    for op, arg in items:
        name = getattr(op, "name", str(op))
        if name == "NEGATE":
            negate = True
        elif name == "LITERAL":
            chars.add(chr(arg))
        elif name == "RANGE":
            low, high = arg
            # Keep huge ranges (e.g. \u0000-￿) to their printable ASCII part.
            span = [chr(c) for c in range(low, min(high, low + 512) + 1)]
            printable = [c for c in span if c in _PRINTABLE]
            chars.update(printable or span)
        elif name == "CATEGORY":
            chars.update(_CATEGORIES.get(getattr(arg, "name", str(arg)), _WORD))
        else:
            raise _Unsupported(name)
    options = [c for c in _PRINTABLE if c not in chars] if negate else sorted(chars)
    if not options:
        raise _Unsupported("empty character class")
    return rng.choice(options)
