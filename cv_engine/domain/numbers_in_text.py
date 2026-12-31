"""Reading the numbers a text states, whatever format they are written in."""

from __future__ import annotations

import re
from decimal import Decimal

_SCALES: dict[str, int] = {
    "k": 1_000,
    "thousand": 1_000,
    "אלף": 1_000,
    "אלפים": 1_000,
    "m": 1_000_000,
    "million": 1_000_000,
    "מיליון": 1_000_000,
    "מליון": 1_000_000,
    "b": 1_000_000_000,
    "billion": 1_000_000_000,
    "מיליארד": 1_000_000_000,
}
_PERCENT = ("%", "percent", "per cent", "אחוזים", "אחוז")
_UNITS = "|".join(re.escape(unit) for unit in sorted([*_SCALES, *_PERCENT], key=len, reverse=True))
#: A number as written: an optional currency mark (ignored, as it always was), digits
#: with optional thousands separators and decimals, and an optional scale or percent
#: word. A unit must end the word, so "2 managers" is 2 and "3 B2B" is 3, not billions.
_NUMBER = re.compile(
    r"(?P<number>\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?P<fraction>\.\d+)?"
    rf"(?:\s*(?P<unit>%|(?:{_UNITS})(?!\w)))?",
    re.IGNORECASE,
)


def protected_numbers(value: str) -> dict[str, str]:
    """Each number in `value` by what it states, mapped to how it is first written.

    A number in a fact drafted from a gap answer must already be in the user's own
    answer (`domain/gap_questions.py`).

    `1,000` and `1000`, `40%` and `40 percent` / `40 אחוז`, `2M` and `2 million` and
    `2,000,000` all state the same value, so a reformat is not a new number. A changed
    value, a changed scale, or a plain number becoming a percentage still is. Compare
    the keys; the values are for telling the user which number is new.
    """
    found: dict[str, str] = {}
    for match in _NUMBER.finditer(value):
        amount = Decimal(match["number"].replace(",", "") + (match["fraction"] or ""))
        # A digit inside a Latin word ("B2B", "S3") is part of a name, so a letter after
        # it is no scale; the digit itself is still protected. A Hebrew prefix letter
        # ("ב40%") attaches to a quantity, so it does not count.
        previous = value[match.start() - 1 : match.start()]
        inside_word = previous.isascii() and previous.isalpha()
        unit = "" if inside_word else (match["unit"] or "").casefold()
        amount *= _SCALES.get(unit, 1)
        kind = "%" if unit in _PERCENT else ""
        found.setdefault(f"{kind}{format(amount.normalize(), 'f')}", match[0].strip())
    return found
