"""run 토큰 합계·스냅샷 집계."""

from watt_ai.eval.plan_accuracy.types import Prediction
from watt_ai.eval.plan_accuracy.usage import usage_summary


def _p(usage=None, served=None, source="tool_calls"):
    return Prediction((), 0.1, source, usage=usage, served_model=served)


def test_sums_tokens_and_counts_snapshots():
    summary = usage_summary(
        [
            _p({"prompt_tokens": 10, "completion_tokens": 2, "cached_tokens": 4}, "a"),
            _p({"prompt_tokens": 20, "completion_tokens": 4}, "a"),
            _p(None, "b"),
            _p(None, None, "error"),
        ]
    )
    assert summary == {
        "n_with_usage": 2,
        "prompt_tokens": 30,
        "completion_tokens": 6,
        "cached_tokens": 4,
        "per_item_mean": {"prompt_tokens": 15.0, "completion_tokens": 3.0, "cached_tokens": 2.0},
        "served_models": {"a": 2, "b": 1},
    }


def test_no_usage_from_server():
    summary = usage_summary([_p(), _p()])
    assert summary["n_with_usage"] == 0 and summary["prompt_tokens"] == 0
    assert summary["per_item_mean"] == {} and summary["served_models"] == {}
