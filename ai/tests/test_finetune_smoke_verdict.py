"""smoke_verdict: 예상 비용·메모리 비율로 진행/중단을 가른다."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "finetune" / "smoke_verdict.py"
_SPEC = importlib.util.spec_from_file_location("finetune_smoke_verdict", _PATH)
sv = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = sv
_SPEC.loader.exec_module(sv)


def _manifest(runtime=80.0, steps=8, reserved=30.0, total=44.4, **kw):
    m = {
        "train": {"epochs": 1, "lr": 1e-4, "batch": 1, "grad_accum": 16},
        "train_runtime_s": runtime,
        "max_steps": steps,
        "cuda_peak_gb": reserved - 2,
        "cuda_peak_reserved_gb": reserved,
        "cuda_total_gb": total,
    }
    m.update(kw)
    return m


def test_proceed_when_cheap_and_fits():
    v = sv.judge(_manifest(), price=0.86)  # 10 s/step × 297 = 0.825h
    assert v.full_steps == 297
    assert v.train_hours == pytest.approx(0.82, abs=0.01)
    assert v.proceed and v.reasons == ()
    assert sv.verdict_line(v).startswith("판정: 진행")


def test_stop_when_cost_over_limit():
    v = sv.judge(_manifest(runtime=8 * 150), price=0.86)  # 150 s/step → 12.4h → $10.6
    assert not v.proceed
    assert "예상 GPU 비용" in v.reasons[0]
    assert "terminate" in sv.verdict_line(v)


def test_stop_when_memory_at_85_percent_uses_reserved():
    v = sv.judge(_manifest(reserved=34.0, total=40.0), price=0.5)
    assert not v.proceed and "최대 메모리" in v.reasons[0]
    fits = sv.judge(_manifest(reserved=33.9, total=40.0), price=0.5)
    assert fits.proceed


def test_falls_back_to_allocated_when_no_reserved():
    v = sv.judge(_manifest(cuda_peak_reserved_gb=None, cuda_peak_gb=20.0), price=0.5)
    assert v.peak_gb == 20.0


@pytest.mark.parametrize(
    ("kw", "price"),
    [({}, 0.0), ({"max_steps": -1}, 0.5), ({"cuda_total_gb": None}, 0.5)],
)
def test_bad_input_raises(kw, price):
    with pytest.raises(ValueError):
        sv.judge(_manifest(**kw), price=price)


def test_main_exit_codes(tmp_path, capsys):
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps(_manifest()), encoding="utf-8")
    assert sv.main([str(p), "--price", "0.86"]) == 0
    p.write_text(json.dumps(_manifest(reserved=43.0)), encoding="utf-8")
    assert sv.main([str(p), "--price", "0.86"]) == 3
    assert sv.main([str(tmp_path / "none.json"), "--price", "0.86"]) == 2
    assert "판정: 중단" in capsys.readouterr().out
