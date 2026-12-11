"""QLoRA 모델 정의. 먼저 QLoRALinear.__init__과 forward를 읽어보세요.

QLoRALinear: 원본 Linear + 학습 가능한 A → B 경로.
QwenQLoRA: Qwen의 Attention에 이 레이어를 넣은 전체 모델.
노트북 02에도 아래 두 클래스의 같은 소스를 그대로 넣었습니다.
"""

import json
from pathlib import Path

import torch
from torch import nn


class QLoRALinear(nn.Module):
    """y = 원본(x) + B(A(dropout(x))) × alpha/r.

    실제 QLoRA에서는 base_layer로 bitsandbytes.Linear4bit를 받습니다.
    CPU 예제에서는 nn.Linear를 넣어 양자화 없는 LoRA 원리를 확인합니다.
    """

    def __init__(self, base_layer, r=8, alpha=16, dropout=0.05):
        super().__init__()
        if r < 1 or alpha <= 0 or not 0 <= dropout < 1:
            raise ValueError("r과 alpha는 양수, dropout은 0 이상 1 미만이어야 합니다.")

        self.in_features = base_layer.in_features
        self.out_features = base_layer.out_features
        self.scale = alpha / r

        # 경로 1: 이미 학습된 원본 가중치. 업데이트하지 않습니다.
        self.base_layer = base_layer
        self.base_layer.requires_grad_(False)

        # 경로 2: 우리가 학습할 작은 A, B. 원본과 같은 장치에 둡니다.
        self.dropout = nn.Dropout(dropout)
        self.lora_A = nn.Linear(
            self.in_features, r, bias=False,
            device=base_layer.weight.device, dtype=torch.float32,
        )
        self.lora_B = nn.Linear(
            r, self.out_features, bias=False,
            device=base_layer.weight.device, dtype=torch.float32,
        )
        nn.init.zeros_(self.lora_B.weight)  # 시작 시 보정값=0 → 원본 출력 유지

    def forward(self, x):
        # 원본 W는 고정해도 입력 x의 역전파는 필요하므로 no_grad를 쓰지 않습니다.
        original = self.base_layer(x)

        adapter_input = x.to(self.lora_A.weight.dtype)
        small = self.lora_A(self.dropout(adapter_input))
        correction = self.lora_B(small) * self.scale

        return (original + correction).to(original.dtype)


class QwenQLoRA(nn.Module):
    """4비트 Qwen3의 q_proj/v_proj를 QLoRALinear로 교체한 모델."""

    def __init__(self, base_model, r=8, alpha=16, dropout=0.05,
                 target_modules=("q_proj", "v_proj"), gradient_checkpointing=True):
        super().__init__()
        from bitsandbytes.nn import Linear4bit

        if base_model.config.model_type != "qwen3" or not getattr(base_model, "is_loaded_in_4bit", False):
            raise ValueError("이 클래스에는 NF4 4비트로 불러온 Qwen3 모델을 넣으세요.")
        targets = tuple(target_modules)
        if not targets or len(set(targets)) != len(targets):
            raise ValueError("target_modules는 중복 없는 Attention 레이어 이름이어야 합니다.")
        # 이미 감싼 모델을 다시 감싸거나 잘못된 대상을 지정하면 즉시 알립니다.
        for block in base_model.model.layers:
            for name in targets:
                if not isinstance(getattr(block.self_attn, name, None), Linear4bit):
                    raise ValueError(f"{name}: 교체할 원본 Linear4bit가 없습니다.")

        self.backbone = base_model
        self.adapter_config = {
            "format": "qwen-local-qlora-v1",
            "base_model_name_or_path": base_model.config._name_or_path,
            "r": r, "alpha": alpha, "dropout": dropout,
            "target_modules": list(targets),
        }

        # 1. 원본 전체를 고정하고, 비양자화 파라미터는 FP32로 유지합니다.
        self.backbone.requires_grad_(False)
        for parameter in self.backbone.parameters():
            if parameter.dtype in (torch.float16, torch.bfloat16):
                parameter.data = parameter.data.float()

        # 2. 각 Decoder 블록의 지정한 Attention 레이어를 우리 클래스로 교체합니다.
        for block in self.backbone.model.layers:
            for name in targets:
                original_linear = getattr(block.self_attn, name)
                qlora_linear = QLoRALinear(original_linear, r, alpha, dropout)
                setattr(block.self_attn, name, qlora_linear)

        # 3. 일부 중간 계산을 재계산해 학습 메모리를 줄입니다.
        self.backbone.config.use_cache = False
        if gradient_checkpointing:
            self.backbone.gradient_checkpointing_enable(
                gradient_checkpointing_kwargs={"use_reentrant": False}
            )

    def forward(self, input_ids, attention_mask=None, labels=None, **kwargs):
        # Qwen이 Decoder를 통과할 때 위에서 넣은 QLoRALinear.forward도 호출됩니다.
        return self.backbone(
            input_ids=input_ids, attention_mask=attention_mask, labels=labels, **kwargs
        )

    def generate(self, **kwargs):
        return self.backbone.generate(**kwargs)

    @property
    def config(self):
        return self.backbone.config

    # 아래부터는 구조가 아니라 학습한 A·B의 파일 저장/복원입니다.
    def adapter_state_dict(self):
        return {
            name: parameter.detach().cpu().contiguous().clone()
            for name, parameter in self.named_parameters()
            if name.endswith((".lora_A.weight", ".lora_B.weight"))
        }

    def save_adapter(self, directory):
        from safetensors.torch import save_file

        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        save_file(self.adapter_state_dict(), str(directory / "adapter.safetensors"))
        (directory / "qlora_config.json").write_text(
            json.dumps(self.adapter_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    @classmethod
    def from_adapter(cls, base_model, directory):
        """같은 원본 모델에 저장했던 A·B만 복원합니다. PEFT 형식과는 별개입니다."""
        from safetensors.torch import load_file

        directory = Path(directory)
        settings = json.loads((directory / "qlora_config.json").read_text(encoding="utf-8"))
        if settings["format"] != "qwen-local-qlora-v1":
            raise ValueError("지원하지 않는 어댑터 형식입니다.")
        if settings["base_model_name_or_path"] != base_model.config._name_or_path:
            raise ValueError(f"어댑터 원본은 {settings['base_model_name_or_path']}입니다.")
        model = cls(
            base_model, r=settings["r"], alpha=settings["alpha"],
            dropout=settings["dropout"], target_modules=settings["target_modules"],
            gradient_checkpointing=False,
        )
        weights = load_file(str(directory / "adapter.safetensors"))
        expected = model.adapter_state_dict()
        if weights.keys() != expected.keys() or any(
            weights[name].shape != expected[name].shape for name in expected
        ):
            raise ValueError("저장한 A·B의 이름 또는 크기가 모델과 맞지 않습니다.")
        # 파일에는 A·B만 있으므로 원본 파라미터의 누락은 의도한 동작입니다.
        model.load_state_dict(weights, strict=False)
        model.eval()
        return model
