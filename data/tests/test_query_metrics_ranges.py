"""`CONDITION_RANGES`가 제공 원본과 맞는지. 모델이 지어낸 조건을 막는 검사가 이 범위에 기댄다."""

import csv

import pytest

from watt_data.paths import find_data_dir, provided_files
from watt_data.query import metrics as m

BY_NAME = {metric.name: metric for metric in m.CONDITION_METRICS}


def test_ranges_cover_every_condition_metric_but_temperatures():
    left = set(BY_NAME) - set(m.CONDITION_RANGES)
    assert set(m.CONDITION_RANGES) <= set(BY_NAME) and {BY_NAME[name].unit for name in left} == {"°C"}


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
@pytest.mark.parametrize("name", sorted(m.CONDITION_RANGES))
def test_provided_values_stay_inside_the_range(name):
    metric, (low, high) = BY_NAME[name], m.CONDITION_RANGES[name]
    with provided_files()[metric.source].open(encoding="utf-8-sig", newline="") as handle:
        values = [float(row[metric.column]) for row in csv.DictReader(handle) if row[metric.column] not in ("", None)]
    assert values and low <= min(values) and max(values) <= high
