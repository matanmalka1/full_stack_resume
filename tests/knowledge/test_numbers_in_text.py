"""Reading numbers compares what they state, not how they are written."""

from __future__ import annotations

import pytest

from cv_engine.domain.numbers_in_text import protected_numbers


def _new_numbers(source: str, text: str) -> set[str]:
    return protected_numbers(text).keys() - protected_numbers(source).keys()


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("Grew a book of 1,000 accounts", "Grew a 1000-account book"),
        ("Raised retention by 40%", "Raised retention by 40 percent"),
        ("Raised retention by 40 percent", "Raised retention by 40%"),
        ("Closed $2M in new business", "Closed 2 million dollars in new business"),
        ("Closed $2M in new business", "Closed $2,000,000 in new business"),
        ("Managed a 1.5M budget", "Managed a $1,500,000 budget"),
        ("Served 12K users", "Served 12,000 users"),
        ("Served 12 thousand users", "Served 12K users"),
        ("הגדלת שימור לקוחות ב-40%", "הגדלת שימור לקוחות ב-40 אחוז"),
        ("הגדלת שימור לקוחות ב40 אחוזים", "הגדלת שימור לקוחות ב-40%"),
        ("ניהול תקציב של 2 מיליון ₪", "ניהול תקציב של ₪2,000,000"),
        # A digit inside a name stays a digit; it is not read as a scale.
        ("Sold B2B software to 3 banks", "Sold B2B software to 3 banks"),
    ],
)
def test_a_reformatted_number_is_the_same_number(source: str, text: str) -> None:
    assert _new_numbers(source, text) == set()


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("Grew a book of 1,000 accounts", "Grew a book of 1,001 accounts"),
        ("Grew a book of 1,000 accounts", "Grew a book of 10,000 accounts"),
        ("Raised retention by 40%", "Raised retention by 45 percent"),
        ("Closed $2M in new business", "Closed $2B in new business"),
        ("Closed $2M in new business", "Closed $2 in new business"),
        ("Closed 2 deals", "Closed 2M in deals"),
        ("Managed 40 accounts", "Grew revenue 40%"),
        ("Grew revenue 40%", "Managed 40 accounts"),
        ("Managed 40 accounts", "Managed 40 accounts across 7 regions"),
        ("Managed 1.5M budget", "Managed 1.6M budget"),
    ],
)
def test_a_new_or_changed_number_is_found(source: str, text: str) -> None:
    assert _new_numbers(source, text)


def test_a_new_number_is_found_in_hebrew_too() -> None:
    assert _new_numbers("הגדלת שימור לקוחות ב-40%", "הגדלת שימור לקוחות ב-45 אחוז") == {"%45"}
