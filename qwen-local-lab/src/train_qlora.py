"""QLoRA 클래스를 사용하는 PyTorch 학습 실행 파일.
모델 정의는 qlora_model.py, 같은 코드를 담은 노트북은 02_finetune_test.ipynb입니다.
--toy-only: CPU에서 LoRA 구조만 확인. --inspect-only: Qwen 구조까지 확인.
직접 실행하는 실험 파일이며 다른 파일에서 import하는 용도로 사용하지 않습니다.
"""
import argparse

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--toy-only", action="store_true", help="CPU LoRA 예제만 실행. 모델 다운로드 없음")
parser.add_argument("--inspect-only", action="store_true", help="실제 Qwen/LoRA 구조까지만 확인")
parser.add_argument("--model", default="Qwen/Qwen3-1.7B")
parser.add_argument("--train", type=str)
parser.add_argument("--eval", type=str)
parser.add_argument("--epochs", type=int, default=2)
parser.add_argument("--learning-rate", type=float, default=1e-4)
parser.add_argument("--accumulation-steps", type=int, default=4)
parser.add_argument("--max-steps", type=int, help="예: 2. 생략하면 epochs만큼 반복")
parser.add_argument("--max-length", type=int, default=512)
parser.add_argument("--offline", action="store_true")
args = parser.parse_args()
if (args.epochs < 1 or args.learning_rate <= 0 or args.accumulation_steps < 1
        or args.max_length < 32 or (args.max_steps is not None and args.max_steps < 1)):
    parser.error("학습 횟수와 설정값은 양수, max-length는 32 이상이어야 합니다.")

# %% [markdown]
# # QLoRA를 PyTorch 클래스로 만들고 학습하기
# 
# 읽는 순서는 **`QLoRALinear.__init__()` → `forward()` → `QwenQLoRA.__init__()` → 학습 루프**입니다.
# 
# - `QLoRALinear`: 고정된 원본 레이어와 학습할 A·B를 가진 한 층
# - `QwenQLoRA`: Qwen의 Attention에 그 층을 실제로 넣은 전체 모델
# - 학습: `model(**batch)` → `loss.backward()` → `optimizer.step()`
# 
# 이 노트북 안에 클래스 구현을 그대로 넣었습니다. Python 버전의 같은 클래스는 `src/qlora_model.py`, 실행 코드는 `src/train_qlora.py`에 있습니다. 실제 학습도 아래 클래스를 사용합니다.

# %% [markdown]
# # 1. 준비
# 
# 먼저 모델 클래스를 작은 CPU 예제로 확인한 뒤, 같은 클래스를 실제 4비트 Qwen에 넣습니다.

# %%
from pathlib import Path
import os
import json
import gc
from datetime import datetime, timedelta, timezone

candidates = [Path.cwd(), *Path.cwd().parents, Path.cwd() / "projects" / "qwen-local-lab"]
if "__file__" in globals():
    candidates.insert(0, Path(__file__).resolve().parents[1])
ROOT = next((p for p in candidates if (p / "data" / "train.jsonl").exists()), None)
if ROOT is None:
    raise FileNotFoundError("qwen-local-lab 폴더에서 실행하세요.")
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))

import torch
from torch import nn
torch.manual_seed(42)
print("PyTorch:", torch.__version__)



# %% [markdown]
# # 2. 한 레이어를 QLoRALinear 클래스로 정의
# 
# `__init__()`은 **무엇으로 구성되는지**, `forward()`는 **어떻게 계산하는지**를 보여줍니다.
# 
# ```text
# QLoRALinear
#   base_layer: 고정된 원본 Linear ────────────┐
#   dropout → lora_A → lora_B → × alpha/r ────┴→ 더하기
# ```
# 
# 아래 CPU 예제의 원본은 FP32 `nn.Linear`이므로 LoRA입니다. 7번에서는 이 클래스에 실제 NF4 `Linear4bit`를 넣어 QLoRA로 학습합니다. A의 가중치는 `[r, 입력]`, B는 `[출력, r]`입니다.

# %%
from qlora_model import QLoRALinear


toy_model = QLoRALinear(nn.Linear(8, 6, bias=False), r=2, alpha=4, dropout=0.0)
toy_x = torch.randn(3, 8)
toy_target = torch.randn(3, 6)
toy_W_before = toy_model.base_layer.weight.detach().clone()
toy_B_before = toy_model.lora_B.weight.detach().clone()
toy_optimizer = torch.optim.AdamW(
    [p for p in toy_model.parameters() if p.requires_grad], lr=0.01, weight_decay=0
)
print(toy_model)
for name, parameter in toy_model.named_parameters():
    print(name, tuple(parameter.shape), '학습:', parameter.requires_grad)


# %% [markdown]
# ## 3. 원본은 고정하고 A·B만 업데이트
# 
# `optimizer`에 A·B만 넣고 `loss.backward()`와 `optimizer.step()`을 직접 호출합니다.
# 
# B를 0으로 시작했으므로 **첫 역전파에서 A의 기울기는 0**입니다. B가 바뀐 다음 단계부터 A에도 기울기가 생깁니다. 아래 두 번의 출력을 비교하세요. 이 예제의 AdamW는 weight_decay=0으로 두어 그 차이를 명확히 보여줍니다.

# %%
for toy_step in range(2):
    toy_optimizer.zero_grad(set_to_none=True)

    toy_prediction = toy_model(toy_x)  # QLoRALinear.forward() 호출

    toy_loss = nn.functional.mse_loss(toy_prediction, toy_target)
    toy_loss.backward()
    print(
        f"단계 {toy_step + 1} | loss={toy_loss.item():.4f} | "
        f"W.grad={toy_model.base_layer.weight.grad} | "
        f"A.grad.norm={toy_model.lora_A.weight.grad.norm().item():.6f} | "
        f"B.grad.norm={toy_model.lora_B.weight.grad.norm().item():.6f}"
    )
    toy_optimizer.step()

toy_W_unchanged = torch.equal(toy_W_before, toy_model.base_layer.weight.detach())
toy_B_changed = not torch.equal(toy_B_before, toy_model.lora_B.weight.detach())
print("원본 W 유지:", toy_W_unchanged)
print("B 업데이트:", toy_B_changed)
assert toy_W_unchanged and toy_B_changed


if args.toy_only:
    raise SystemExit(0)

# %% [markdown]
# ## 4. 실제 실험 설정과 GPU
# 
# 여기부터 실제 Qwen 모델을 사용합니다. 기본 모델은 `Qwen/Qwen3-1.7B`이며, 필요한 파일이 없으면 다운로드합니다.
# 
# - `LORA_R`: 보정 경로의 작은 차원
# - `LORA_ALPHA`: 보정값 배율의 분자. 실제 배율은 alpha/r
# - `TARGET_MODULES`: 각 Decoder 블록에서 LoRA를 붙일 레이어 이름
# - `MAX_STEPS`: 가중치 업데이트 횟수. 첫 실행은 2, 전체 학습은 None
# 
# 기본적으로 모든 Decoder 블록의 q_proj와 v_proj에 붙입니다. 이 두 레이어는 메모리를 아끼는 실험 선택이며, QLoRA가 반드시 이 둘만 학습해야 하는 것은 아닙니다. 이 예제는 현재 RTX 5060 Ti에 맞춰 **BF16 GPU 계산**을 사용합니다.

# %%
MODEL_NAME = "Qwen/Qwen3-1.7B"
OFFLINE = False
LORA_R = 8
LORA_ALPHA = 16
LORA_DROPOUT = 0.05
TARGET_MODULES = ["q_proj", "v_proj"]
EPOCHS = 2
LEARNING_RATE = 1e-4
ACCUMULATION_STEPS = 4
MAX_STEPS = 2
MAX_LENGTH = 512
TRAIN_PATH = ROOT / "data" / "train.jsonl"
EVAL_PATH = ROOT / "data" / "eval.jsonl"



# 터미널에서 지정한 값으로 위 기본 설정을 바꿉니다.
MODEL_NAME, OFFLINE = args.model, args.offline
EPOCHS, LEARNING_RATE = args.epochs, args.learning_rate
ACCUMULATION_STEPS, MAX_STEPS = args.accumulation_steps, args.max_steps
MAX_LENGTH = args.max_length
TRAIN_PATH = Path(args.train) if args.train else TRAIN_PATH
EVAL_PATH = Path(args.eval) if args.eval else EVAL_PATH

# %% [markdown]
# ## 5. 원본 Qwen을 4비트로 불러오기
# 
# **QLoRA의 Q**는 원본 가중치를 양자화해 메모리를 줄이는 부분입니다. 주요 Linear 레이어는 NF4 4비트로 저장하고, 계산에는 BF16을 사용합니다. 임베딩·정규화·추가 LoRA 가중치까지 모두 4비트가 되는 것은 아닙니다.
# 
# 원본을 고정해도 A·B의 기울기를 구하려면 원본 레이어를 통과하는 계산이 필요합니다. 따라서 원본 모델 전체를 `torch.no_grad()`로 감싸서 학습하면 안 됩니다.

# %%
if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
    raise RuntimeError("이 예제는 BF16을 지원하는 NVIDIA GPU용입니다. qwen-local 환경과 GPU를 확인하세요.")
print("GPU:", torch.cuda.get_device_name(0))
COMPUTE_DTYPE = torch.bfloat16

from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

quantization_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_use_double_quant=True,
    bnb_4bit_compute_dtype=COMPUTE_DTYPE,
)
# 일부 Transformers 버전은 local_files_only여도 토크나이저 메타정보를 조회합니다.
# 오프라인에서는 캐시의 실제 폴더를 전달해 외부 조회를 막습니다.
tokenizer_source = MODEL_NAME
if OFFLINE and not Path(MODEL_NAME).is_dir():
    from huggingface_hub import snapshot_download
    tokenizer_source = snapshot_download(MODEL_NAME, local_files_only=True)
tokenizer = AutoTokenizer.from_pretrained(tokenizer_source, local_files_only=OFFLINE, fix_mistral_regex=False)
base_model = AutoModelForCausalLM.from_pretrained(
    MODEL_NAME,
    quantization_config=quantization_config,
    torch_dtype=COMPUTE_DTYPE,
    device_map={"": 0},
    attn_implementation="sdpa",
    local_files_only=OFFLINE,
)


# %% [markdown]
# ## 6. Qwen 모델 구조를 실제 레이어로 보기
# 
# ```text
# 토큰 ID [배치, 문장 길이]
#   ↓ embed_tokens: ID를 벡터로 변환
# 벡터 [배치, 문장 길이, hidden_size]
#   ↓ Decoder 블록 × num_hidden_layers
#       RMSNorm → Self Attention → 원래 입력과 더하기
#                   q_proj: Query 변환  ← 이번에 LoRA 추가
#                   k_proj: Key 변환
#                   v_proj: Value 변환  ← 이번에 LoRA 추가
#                   q/k 정규화·위치 정보·Attention 계산 → o_proj
#       RMSNorm → MLP(gate_proj, up_proj, down_proj) → 잔차 더하기
#   ↓ 최종 RMSNorm
#   ↓ lm_head
# 다음 토큰별 점수 [배치, 문장 길이, vocab_size]
# ```
# 
# 크기와 레이어 수는 아래에서 실제 config를 읽습니다. Qwen은 Query와 Key/Value 헤드 수가 다를 수 있어 q_proj와 v_proj 출력 크기도 다를 수 있습니다.

# %%
config = base_model.config
print("Decoder 블록 수:", config.num_hidden_layers)
print("입력 벡터 크기 hidden_size:", config.hidden_size)
print("Query 헤드 수:", config.num_attention_heads)
print("Key/Value 헤드 수:", config.num_key_value_heads)
print("MLP 중간 크기:", config.intermediate_size)
print("어휘 크기:", config.vocab_size)
print("\n임베딩:", base_model.model.embed_tokens)
print("출력층:", base_model.lm_head)

first_block = base_model.model.layers[0]
print("\n첫 번째 Decoder 블록 전체:\n", first_block)
print("\nq_proj 구현 클래스:", type(first_block.self_attn.q_proj).__name__)
# 전체 반복 구조까지 보려면 아래 주석을 해제하세요.
# print(base_model)



# %% [markdown]
# # 7. 전체 모델을 QwenQLoRA 클래스로 정의
# 
# `self.backbone`은 다운로드한 Qwen입니다. `__init__()`에서 원본을 고정하고 각 Decoder 블록의 q_proj·v_proj를 **우리가 정의한 `QLoRALinear` 객체로 교체**합니다.
# 
# `model(**batch)`를 호출하면 `QwenQLoRA.forward()` → Qwen Decoder → `QLoRALinear.forward()` 순서로 계산합니다. Qwen의 Attention·MLP 구현은 Transformers를 사용합니다.
# 
# 클래스 아래쪽의 `save_adapter()`와 `from_adapter()`는 A·B의 저장과 복원을 담당합니다. 구조를 볼 때는 먼저 `__init__()`과 `forward()`에 집중하세요.

# %%
from qlora_model import QwenQLoRA


torch.manual_seed(42)
model = QwenQLoRA(
    base_model, r=LORA_R, alpha=LORA_ALPHA, dropout=LORA_DROPOUT,
    target_modules=TARGET_MODULES,
)
q_layer = model.backbone.model.layers[0].self_attn.q_proj
print('첫 q_proj:', q_layer)
print('원본 클래스:', type(q_layer.base_layer).__name__)
print('원본 저장 dtype:', q_layer.base_layer.weight.dtype)
print('원본 학습 여부:', q_layer.base_layer.weight.requires_grad)
print('A:', tuple(q_layer.lora_A.weight.shape))
print('B:', tuple(q_layer.lora_B.weight.shape))
print('보정 배율:', q_layer.scale)
trainable_names = [
    (name, tuple(parameter.shape))
    for name, parameter in model.named_parameters() if parameter.requires_grad
]
assert trainable_names and all('lora_' in name for name, _ in trainable_names)
trainable_count = sum(p.numel() for p in model.parameters() if p.requires_grad)
print(f'학습 파라미터: {trainable_count:,}')
print('처음 8개 학습 가중치:', *trainable_names[:8], sep='\n')


# %% [markdown]
# # 8. 클래스의 forward 계산 확인
# 
# 평가 모드에서는 dropout이 꺼집니다. `원본 + B(A(x)) × 배율`을 직접 계산한 값과 `q_layer(x)`의 출력이 같은지 확인합니다. 처음에는 B=0이므로 보정값도 0입니다.
# 
# 학습 전후에 비교할 첫 q_proj의 W·A·B도 저장합니다.

# %%
model.eval()
probe_x = torch.randn(1, 4, q_layer.in_features, device="cuda", dtype=COMPUTE_DTYPE)
with torch.no_grad():
    base_output = q_layer.base_layer(probe_x)
    adapter_input = probe_x.to(q_layer.lora_A.weight.dtype)
    adapter_output = q_layer.lora_B(
        q_layer.lora_A(adapter_input)
    ) * q_layer.scale
    manual_output = (base_output + adapter_output).to(base_output.dtype)
    class_output = q_layer(probe_x)

torch.testing.assert_close(manual_output, class_output, rtol=1e-3, atol=1e-3)
print("입력:", tuple(probe_x.shape))
print("원본 출력:", tuple(base_output.shape))
print("보정 출력:", tuple(adapter_output.shape))
print("직접 계산 = forward 계산: 확인")
print("학습 전 보정값 최대 절댓값:", adapter_output.abs().max().item())

# 전체 모델을 복사하지 않고 첫 q_proj만 추적합니다.
W_before = q_layer.base_layer.weight.detach().cpu().clone()
A_before = q_layer.lora_A.weight.detach().cpu().clone()
B_before = q_layer.lora_B.weight.detach().cpu().clone()


if args.inspect_only:
    raise SystemExit(0)

# %% [markdown]
# ## 9. 문의와 정답을 토큰으로 만들기
# 
# 학습할 값은 `labels`입니다. 질문 부분은 -100으로 두어 손실 계산에서 제외하고, 정답 JSON 및 응답 종료 토큰만 학습합니다. 다음 토큰 예측을 위한 한 칸 이동은 Qwen 모델의 loss 계산이 처리합니다.
# 
# 여기서는 메모리를 아끼고 흐름을 단순하게 하기 위해 **배치 크기 1**을 사용합니다. 길이가 다른 문의를 여러 건씩 묶으려면 별도 padding 처리가 필요합니다.

# %%
CATEGORIES = ("배송", "교환·반품", "주문·결제", "견적·상품", "증빙서류", "기타")
SYSTEM_PROMPT = (
    "고객 문의를 다음 분류 중 하나로 분류하세요: " + ", ".join(CATEGORIES) + ". "
    "배송 상태·일정·주소는 배송, 불량·오배송·교환·반품은 교환·반품, "
    "주문 접수·결제·출고 전 취소는 주문·결제, 가격·사양·인쇄·견적은 견적·상품, "
    "세금계산서·영수증·거래명세서는 증빙서류, 나머지는 기타입니다. "
    '설명이나 마크다운 없이 {"category":"분류명"} 형태의 JSON만 출력하세요.'
)
rows_by_split = {}
for split, path in (("train", TRAIN_PATH), ("eval", EVAL_PATH)):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if not rows:
        raise ValueError(f"{split}: 데이터가 없습니다.")
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"id", "input", "category"}
                or any(not isinstance(value, str) or not value.strip() for value in row.values())
                or row["category"] not in CATEGORIES):
            raise ValueError(f"{split}: id/input/category 형식과 정답 분류를 확인하세요.")
    if len({row["id"] for row in rows}) != len(rows) or len({" ".join(row["input"].split()) for row in rows}) != len(rows):
        raise ValueError(f"{split}: 중복 id 또는 문의가 있습니다.")
    rows_by_split[split] = rows

train_rows, eval_rows = rows_by_split["train"], rows_by_split["eval"]
assert not ({row["id"] for row in train_rows} & {row["id"] for row in eval_rows}), "학습/평가 ID 중복"
assert not ({" ".join(row["input"].split()) for row in train_rows}
            & {" ".join(row["input"].split()) for row in eval_rows}), "학습/평가 문의 중복"

encoded = {}
for split, rows in rows_by_split.items():
    encoded[split] = []
    for row in rows:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": row["input"]},
        ]
        prompt_ids = tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, enable_thinking=False
        )
        answer_text = json.dumps({"category": row["category"]}, ensure_ascii=False)
        answer_ids = tokenizer.encode(answer_text + tokenizer.eos_token, add_special_tokens=False)
        if len(prompt_ids) + len(answer_ids) > MAX_LENGTH:
            raise ValueError(f"{row['id']}: 토큰 길이 초과. 정답을 자동으로 자르지 않습니다.")
        encoded[split].append({
            "input_ids": torch.tensor(prompt_ids + answer_ids),
            "attention_mask": torch.ones(len(prompt_ids) + len(answer_ids), dtype=torch.long),
            "labels": torch.tensor([-100] * len(prompt_ids) + answer_ids),
        })

from torch.utils.data import DataLoader
train_loader = DataLoader(
    encoded["train"], batch_size=1, shuffle=True,
    generator=torch.Generator().manual_seed(42), num_workers=0
)
example = encoded["train"][0]
print("학습/평가 건수:", len(train_rows), "/", len(eval_rows))
print("input_ids:", tuple(example["input_ids"].shape))
print("손실에서 제외하는 질문 토큰:", (example["labels"] == -100).sum().item())
print("실제 정답:", tokenizer.decode(example["labels"][example["labels"] != -100]))



# %% [markdown]
# ## 10. 학습 전 평가
# 
# 평가 코드는 아래 한 함수에 모았습니다. 모델 구조는 앞의 클래스에, 학습 루프는 11번 셀에 있습니다.
# 
# loss를 계산할 때는 정답 토큰이 필요하지만, **분류 답변을 생성할 때는 질문만 다시 구성**합니다. 정답을 입력에 섞으면 평가가 잘못됩니다. 코드는 이 두 입력을 분리합니다.

# %%
def evaluate_current_model():
    model.eval()
    results = []
    weighted_loss, answer_token_count = 0.0, 0
    with torch.inference_mode(), torch.autocast("cuda", dtype=COMPUTE_DTYPE):
        for row, encoded_row in zip(eval_rows, encoded["eval"]):
            evaluation_batch = {key: value.unsqueeze(0).to("cuda") for key, value in encoded_row.items()}
            loss_value = model(**evaluation_batch, use_cache=False).loss.item()
            count = (evaluation_batch["labels"][:, 1:] != -100).sum().item()
            weighted_loss += loss_value * count
            answer_token_count += count

            # 생성에 사용하는 입력에는 정답이 들어가지 않습니다.
            question_ids = tokenizer.apply_chat_template(
                [{"role": "system", "content": SYSTEM_PROMPT},
                 {"role": "user", "content": row["input"]}],
                tokenize=True, add_generation_prompt=True,
                enable_thinking=False, return_tensors="pt",
            ).to("cuda")
            generated = model.generate(
                input_ids=question_ids, attention_mask=torch.ones_like(question_ids),
                max_new_tokens=128, do_sample=False, use_cache=True,
                pad_token_id=tokenizer.eos_token_id,
            )
            answer = tokenizer.decode(generated[0, question_ids.shape[1]:], skip_special_tokens=True)
            try:
                parsed = json.loads(answer)
            except json.JSONDecodeError:
                parsed = None
            valid = isinstance(parsed, dict) and set(parsed) == {"category"} and parsed["category"] in CATEGORIES
            correct = valid and parsed["category"] == row["category"]
            results.append({**row, "response": answer, "correct": correct, "valid_format": valid})
    metrics = {
        "eval_loss": weighted_loss / answer_token_count,
        "accuracy": sum(row["correct"] for row in results) / len(results),
        "valid_format_rate": sum(row["valid_format"] for row in results) / len(results),
    }
    return metrics, results

before_metrics, before_results = evaluate_current_model()
print("학습 전:", before_metrics)



# %% [markdown]
# ## 11. A·B만 학습하는 PyTorch 루프
# 
# 여기서 `trainable_parameters`에 들어가는 것은 앞에서 확인한 LoRA 가중치뿐입니다. **loss → backward → optimizer.step** 순서가 코드에 그대로 있습니다.
# 
# 문의 4건의 기울기를 모아 한 번 업데이트합니다. 마지막 묶음이 4건보다 작으면 실제 건수로 나눕니다. BF16 계산을 사용하므로 이 예제에는 GradScaler를 넣지 않았습니다.
# 
# 이 셀을 다시 실행하면 현재 가중치에서 추가 학습합니다. 독립적인 실험은 커널 재시작 후 실행하세요.

# %%
model.train()
trainable_parameters = [p for p in model.parameters() if p.requires_grad]
optimizer = torch.optim.AdamW(trainable_parameters, lr=LEARNING_RATE, weight_decay=0.01)
optimizer.zero_grad(set_to_none=True)
history = []
update_count = 0

for epoch in range(EPOCHS):
    for batch_index, batch in enumerate(train_loader, start=1):
        batch = {key: value.to("cuda") for key, value in batch.items()}
        group_start = ((batch_index - 1) // ACCUMULATION_STEPS) * ACCUMULATION_STEPS
        group_size = min(ACCUMULATION_STEPS, len(train_loader) - group_start)

        with torch.autocast("cuda", dtype=COMPUTE_DTYPE):
            loss = model(**batch, use_cache=False).loss
        if not torch.isfinite(loss):
            raise RuntimeError("loss가 유한한 값이 아닙니다. 학습을 중단합니다.")
        (loss / group_size).backward()

        if epoch == 0 and batch_index == 1:
            print("첫 q_proj 원본의 grad:", q_layer.base_layer.weight.grad)
            print("첫 q_proj B의 grad 크기:", q_layer.lora_B.weight.grad.norm().item())

        history.append({"epoch": epoch + 1, "batch": batch_index, "loss": loss.item()})
        print(f"epoch={epoch + 1} batch={batch_index} loss={loss.item():.4f}")

        if batch_index % ACCUMULATION_STEPS == 0 or batch_index == len(train_loader):
            torch.nn.utils.clip_grad_norm_(trainable_parameters, max_norm=1.0)
            optimizer.step()  # 실제로 A·B 가중치가 바뀌는 줄
            optimizer.zero_grad(set_to_none=True)
            update_count += 1
            if MAX_STEPS is not None and update_count >= MAX_STEPS:
                break
    if MAX_STEPS is not None and update_count >= MAX_STEPS:
        break

print("가중치 업데이트 횟수:", update_count)


# %% [markdown]
# ## 12. 어떤 가중치가 바뀌었는지 확인
# 
# 첫 q_proj의 양자화된 원본 가중치와 A·B를 학습 전후 비교합니다. 원본이 그대로인지, 보정 경로가 얼마나 달라졌는지 수치로 확인하세요. 모든 원본 레이어의 복사본을 만드는 것은 메모리를 많이 쓰므로 여기서는 첫 q_proj를 추적합니다.

# %%
W_unchanged = torch.equal(W_before, q_layer.base_layer.weight.detach().cpu())
A_change = (q_layer.lora_A.weight.detach().cpu() - A_before).abs().max().item()
B_change = (q_layer.lora_B.weight.detach().cpu() - B_before).abs().max().item()
assert W_unchanged, "원본 가중치가 바뀌었습니다."
print("원본 W 유지:", W_unchanged)
print("A 최대 변화량:", A_change)
print("B 최대 변화량:", B_change)

after_metrics, after_results = evaluate_current_model()
print("학습 전:", before_metrics)
print("학습 후:", after_metrics)


# %% [markdown]
# ## 13. 결과와 어댑터 저장
# 
# 저장되는 `adapter`는 이번에 학습한 작은 가중치입니다. 실행할 때는 **같은 원본 Qwen + 이 어댑터**를 함께 읽습니다. 이 프로젝트의 클래스용 형식(`qlora_config.json`, `adapter.safetensors`)으로 저장합니다. 기존 PEFT 형식은 `src/run.py`에서 계속 읽을 수 있습니다. 작은 합성 데이터 24건·평가 12건으로 절차를 확인하는 실험이므로 점수 상승을 보장하지 않습니다.

# %%
import hashlib
import importlib.metadata

timestamp = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d_%H%M%S_%f")
RUN_DIR = ROOT / "output" / f"qlora_{timestamp}"
RUN_DIR.mkdir(parents=True, exist_ok=False)
model.save_adapter(RUN_DIR / "adapter")
tokenizer.save_pretrained(RUN_DIR / "adapter")
run_config = {
    "model": MODEL_NAME, "epochs": EPOCHS, "learning_rate": LEARNING_RATE,
    "max_steps": MAX_STEPS, "max_length": MAX_LENGTH,
    "accumulation_steps": ACCUMULATION_STEPS,
    "lora_r": LORA_R, "lora_alpha": LORA_ALPHA, "lora_dropout": LORA_DROPOUT,
    "target_modules": TARGET_MODULES, "seed": 42,
    "quantization": "nf4", "compute_dtype": "bfloat16",
    "revision": getattr(model.config, "_commit_hash", None),
    "train_sha256": hashlib.sha256(TRAIN_PATH.read_bytes()).hexdigest(),
    "eval_sha256": hashlib.sha256(EVAL_PATH.read_bytes()).hexdigest(),
    "versions": {name: importlib.metadata.version(name) for name in
                 ("torch", "transformers", "bitsandbytes", "safetensors")},
}
for filename, payload in (
    ("run_config.json", run_config), ("history.json", history),
    ("metrics.json", {"before": before_metrics, "after": after_metrics,
                     "base_weight_unchanged": W_unchanged, "A_change": A_change, "B_change": B_change}),
    ("results_before.json", before_results), ("results_after.json", after_results),
):
    (RUN_DIR / filename).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
print("저장 위치:", RUN_DIR)
print(f'다시 평가: python src/run.py --evaluate --model {MODEL_NAME} --adapter "{RUN_DIR / "adapter"}"')


# %% [markdown]
# ## 14. 메모리 정리
# 
# 구조를 확인하며 만든 `base_model`, `first_block`, `q_layer`도 GPU 가중치를 참조합니다. `model` 변수만 지우면 이 참조가 남을 수 있어 함께 정리합니다. 학습 노트북에서 가중치를 새로 로드할 때는 커널 재시작이 가장 간단합니다.

# %%
# 구조 확인과 학습 중 만들어진 GPU 참조를 함께 지웁니다.
del model, base_model, first_block, q_layer
del optimizer, trainable_parameters, batch, loss
del probe_x, base_output, adapter_input, adapter_output, manual_output, class_output
gc.collect()
torch.cuda.empty_cache()
print("GPU 메모리를 정리했습니다.")


# %% [markdown]
# # 15. 같은 클래스로 A·B를 복원해서 질문하기
# 
# `QwenQLoRA.from_adapter()`는 원본에 같은 `QLoRALinear` 구조를 만들고 저장한 A·B를 읽습니다. 원본 모델 이름은 학습 때와 같아야 합니다.

# %%
restored_base = AutoModelForCausalLM.from_pretrained(
    MODEL_NAME, quantization_config=quantization_config,
    torch_dtype=COMPUTE_DTYPE, device_map={"": 0},
    attn_implementation="sdpa", local_files_only=True,
)
restored_model = QwenQLoRA.from_adapter(restored_base, RUN_DIR / "adapter")
restored_model.eval()
restored_input = tokenizer.apply_chat_template(
    [{"role": "system", "content": SYSTEM_PROMPT},
     {"role": "user", "content": "결제 영수증을 다시 받고 싶어요."}],
    tokenize=True, add_generation_prompt=True,
    enable_thinking=False, return_tensors="pt",
).to("cuda")
with torch.inference_mode():
    restored_output = restored_model.generate(
        input_ids=restored_input, attention_mask=torch.ones_like(restored_input),
        max_new_tokens=128, do_sample=False, pad_token_id=tokenizer.eos_token_id,
    )
print(tokenizer.decode(restored_output[0, restored_input.shape[1]:], skip_special_tokens=True))
del restored_model, restored_base, restored_input, restored_output
gc.collect()
torch.cuda.empty_cache()


