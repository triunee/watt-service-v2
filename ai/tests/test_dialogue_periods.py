"""상대 기간(`core.dialogue.periods`): 앞 기간 모양(날·달·해·그 밖)대로 한 단위 옮긴다."""

from __future__ import annotations

from datetime import date

import pytest

from watt_ai.core.dialogue.periods import shift_period, shift_year
from watt_data.query.selection import Period


def p(a: str, b: str) -> Period:
    return Period(date.fromisoformat(a), date.fromisoformat(b))


@pytest.mark.parametrize(
    ("period", "steps", "expected"),
    [
        (p("2024-05-01", "2024-05-31"), -1, p("2024-04-01", "2024-04-30")),
        (p("2024-01-01", "2024-01-31"), -1, p("2023-12-01", "2023-12-31")),
        (p("2024-12-01", "2024-12-31"), 1, p("2025-01-01", "2025-01-31")),
        (p("2024-04-01", "2024-06-30"), -1, p("2024-01-01", "2024-03-31")),
        (p("2024-01-01", "2024-12-31"), -1, p("2023-01-01", "2023-12-31")),
        (p("2024-03-01", "2024-03-01"), -1, p("2024-02-29", "2024-02-29")),
        (p("2024-05-10", "2024-05-16"), 1, p("2024-05-17", "2024-05-23")),
    ],
)
def test_shift_period(period, steps, expected):
    assert shift_period(period, steps) == expected


def test_shift_year_shortens_leap_day():
    assert shift_year(p("2024-02-01", "2024-02-29"), -1) == p("2023-02-01", "2023-02-28")
