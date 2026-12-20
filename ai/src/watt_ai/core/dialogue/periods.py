"""상대 기간 계산(순수 함수): 앞 기간을 한 단위 옮긴다. 단위는 앞 기간의 모양에서 정한다.

- 하루 → 날, 달로 딱 떨어지는 기간(한 달·분기·반기·한 해) → 그 달 수만큼, 그 밖 → 기간 길이(일)만큼
- `shift_year`: 같은 날짜의 앞(뒤) 해. 2월 29일은 28일로 줄인다
"""

from __future__ import annotations

from datetime import date, timedelta

from watt_data.query.selection import Period


def shift_period(period: Period, steps: int) -> Period:
    start, end = period.start, period.end
    if start == end:
        return Period(start + timedelta(days=steps), end + timedelta(days=steps))
    months = _whole_months(period)
    if months:
        first = _add_months(start, steps * months)
        last = month_end(_add_months(date(end.year, end.month, 1), steps * months))
        return Period(first, last)
    length = timedelta(days=(end - start).days + 1)
    return Period(start + steps * length, end + steps * length)


def shift_year(period: Period, steps: int) -> Period:
    return Period(_year_later(period.start, steps), _year_later(period.end, steps))


def _whole_months(period: Period) -> int:
    """달로 딱 떨어지면 달 수, 아니면 0."""
    if period.start.day != 1 or month_end(period.end) != period.end:
        return 0
    return (period.end.year - period.start.year) * 12 + period.end.month - period.start.month + 1


def _add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def month_end(day: date) -> date:
    following = date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)
    return following - timedelta(days=1)


def _year_later(day: date, steps: int) -> date:
    try:
        return day.replace(year=day.year + steps)
    except ValueError:  # 2월 29일
        return day.replace(year=day.year + steps, day=28)
