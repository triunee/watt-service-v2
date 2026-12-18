"""QLoRA 설정: 4bit를 고를 때만 양자화 설정을 넘기고(NF4·이중 양자화·bf16 계산), 아니면 기존 bf16 LoRA 경로 그대로."""

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "finetune_qlora", Path(__file__).resolve().parents[1] / "finetune" / "qlora.py"
)
qlora = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(qlora)
model_load_kwargs, precision_label = qlora.model_load_kwargs, qlora.precision_label


def _config(**kwargs):
    return kwargs


def test_bf16_lora_adds_nothing():
    assert model_load_kwargs(False, _config, "bf16") == {}
    assert precision_label(False) == "bf16 LoRA (no quantization)"


def test_four_bit_uses_nf4_double_quant_and_given_compute_dtype():
    config = model_load_kwargs(True, _config, "bf16")["quantization_config"]
    assert config == {
        "load_in_4bit": True,
        "bnb_4bit_quant_type": "nf4",
        "bnb_4bit_use_double_quant": True,
        "bnb_4bit_compute_dtype": "bf16",
    }
    assert "QLoRA" in precision_label(True) and "bf16 base" in precision_label(True)
