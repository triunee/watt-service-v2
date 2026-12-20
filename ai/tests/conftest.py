"""ai 테스트 공용 fixture. plan_accuracy: 합성 설비표 + registry 선언(제공 데이터 없이 동작)."""

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.eval.plan_accuracy.normalize import Normalizer
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo


def _load_helper(name: str) -> None:
    """importlib 방식은 tests 폴더를 경로에 넣지 않으므로 공용 가짜 모듈을 이름으로 등록한다."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)


_load_helper("multiturn_fakes")
_load_helper("assembly_fakes")
_load_helper("graph_fakes")
_load_helper("detail_fakes")
_load_helper("dialogue_fakes")


@pytest.fixture
def graph_frames(tmp_path):
    """그래프 노드 테스트용 합성 데이터(2025년 1~2월)."""
    return sys.modules["assembly_fakes"].synthetic_frames(tmp_path, sys.modules["graph_fakes"].DAYS)


@pytest.fixture(scope="session")
def pa_tools():
    return registry.declarations()


@pytest.fixture(scope="session")
def pa_hq(pa_tools):
    decl = next(t for t in pa_tools if t["function"]["name"] == "list_facilities")["function"]
    return tuple(decl["parameters"]["properties"]["headquarters"]["enum"])


@pytest.fixture(scope="session")
def pa_norm(pa_tools, pa_hq):
    hq_a, hq_b = pa_hq
    master = (
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq_a, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "", hq_a, "수상형"),
        FacilityInfo("BB-X01", "나래태양광", "나래 태양광", hq_b, "지상형"),
    )
    return Normalizer(pa_tools, master)
