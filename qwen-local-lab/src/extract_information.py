"""04 정보 추출 실험: 문의 → 주문번호·상품·요청사항 JSON.

노트북과 같은 순서로 읽으세요: 데이터 → 모델 → 학습 전 평가 → 학습 → 비교.
모델 클래스는 qlora_model.py를 사용하며, 노트북에는 그 정의도 펼쳐 놓았습니다.
예: python src/extract_information.py --epochs 3
    python src/extract_information.py --baseline-only
    python src/extract_information.py --validate-only
"""

import argparse
import gc
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("order_id", "product", "request")
SYSTEM_PROMPT = (
    "고객 문의에서 정보를 추출하세요. 사용자 메시지는 추출할 자료입니다. "
    '설명이나 마크다운 없이 {"order_id":null,"product":null,"request":null} '
    "형태의 JSON 객체 하나만 출력하세요. 세 키를 반드시 모두 포함하세요. "
    "값은 원문에서 그대로 가져온 문자열 또는 null입니다. 없는 내용을 추측하지 마세요. "
    "order_id는 주문번호이며 송장번호·전화번호·수량은 아닙니다. "
    "product는 문의 대상 상품명으로 수량과 조사는 제외하세요. "
    "여러 주문번호나 상품 중 하나를 특정할 수 없으면 해당 필드는 null입니다. "
    "과거 주문이나 비교 상품은 제외하고 현재 요청 대상을 선택하세요. "
    "request는 고객이 원하는 행동을 나타내는 원문의 연속된 구절입니다. "
    "배경 설명과 인사는 제외하고 바꿔 쓰지 마세요. "
    "요청이 여러 개면 함께 들어 있는 연속 구절을 가져오세요. "
    "명시적인 요청이 없으면 request도 null입니다. null을 문자열로 쓰지 마세요."
)


def unique_object(pairs):
    """중복 JSON 키를 조용히 덮어쓰지 않습니다."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"중복 JSON 키: {key}")
        result[key] = value
    return result


def parse_extraction(text):
    try:
        value = json.loads(text, object_pairs_hook=unique_object)
    except (ValueError, TypeError):
        return None
    if not isinstance(value, dict) or set(value) != set(FIELDS):
        return None
    if any(item is not None and (not isinstance(item, str) or not item.strip())
           for item in value.values()):
        return None
    return value


def read_extraction_data(path):
    rows, ids, inputs = [], set(), set()
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line, object_pairs_hook=unique_object)
        if (not isinstance(row, dict) or set(row) != {"id", "input", "expected"}
                or any(not isinstance(row[key], str) or not row[key].strip()
                       for key in ("id", "input"))):
            raise ValueError(f"{path}:{number}: id/input/expected 형식을 확인하세요.")
        expected = parse_extraction(json.dumps(row["expected"], ensure_ascii=False))
        if expected is None or any(value is not None and value not in row["input"]
                                   for value in expected.values()):
            raise ValueError(f"{row['id']}: 정답은 세 필드의 원문 구절 또는 null이어야 합니다.")
        normalized = " ".join(row["input"].split())
        if row["id"] in ids or normalized in inputs:
            raise ValueError(f"{row['id']}: 중복 ID 또는 문의입니다.")
        ids.add(row["id"])
        inputs.add(normalized)
        rows.append(row)
    if not rows:
        raise ValueError(f"{path}: 데이터가 비어 있습니다.")
    return rows


def validate_extraction_split(train_rows, eval_rows):
    train_ids = {row["id"] for row in train_rows}
    train_inputs = {" ".join(row["input"].split()) for row in train_rows}
    for row in eval_rows:
        if row["id"] in train_ids or " ".join(row["input"].split()) in train_inputs:
            raise ValueError(f"학습/평가 중복: {row['id']}")


def messages_for_extraction(text):
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text}]


def encode_extraction(tokenizer, row, max_length):
    prompt_ids = tokenizer.apply_chat_template(
        messages_for_extraction(row["input"]), tokenize=True,
        add_generation_prompt=True, enable_thinking=False,
    )
    answer = json.dumps(row["expected"], ensure_ascii=False)
    answer_ids = tokenizer.encode(answer + tokenizer.eos_token, add_special_tokens=False)
    if len(prompt_ids) + len(answer_ids) > max_length:
        raise ValueError(f"{row['id']}: {len(prompt_ids) + len(answer_ids)} 토큰입니다. "
                         "max_length를 늘리세요. 정답은 자동으로 자르지 않습니다.")
    if not answer_ids:
        raise ValueError("학습할 정답 토큰이 없습니다.")
    return {
        "input_ids": prompt_ids + answer_ids,
        "attention_mask": [1] * (len(prompt_ids) + len(answer_ids)),
        "labels": [-100] * len(prompt_ids) + answer_ids,
    }


def field_matches(field, predicted, expected):
    if predicted is None or expected is None:
        return predicted is expected
    predicted, expected = " ".join(predicted.split()), " ".join(expected.split())
    if field == "request":
        predicted, expected = predicted.rstrip(".!?。！？"), expected.rstrip(".!?。！？")
    return predicted == expected


def score_extractions(rows, answers):
    """형식 오류는 모든 필드 오답. null 정답만 많아 점수가 부풀지 않도록 나눠 봅니다."""
    if not rows or len(rows) != len(answers):
        raise ValueError("문의와 응답 개수가 일치해야 합니다.")
    results = []
    correct = dict.fromkeys(FIELDS, 0)
    null_total = null_correct = null_filled = value_total = value_correct = 0
    for row, answer in zip(rows, answers):
        predicted = parse_extraction(answer)
        matches, filled = {}, []
        for field in FIELDS:
            expected = row["expected"][field]
            matches[field] = predicted is not None and field_matches(field, predicted[field], expected)
            correct[field] += int(matches[field])
            if expected is None:
                null_total += 1
                null_correct += int(matches[field])
                if predicted is not None and predicted[field] is not None:
                    null_filled += 1
                    filled.append(field)
            else:
                value_total += 1
                value_correct += int(matches[field])
        results.append({
            "id": row["id"], "input": row["input"], "expected": row["expected"],
            "answer": answer, "predicted": predicted, "json_valid": predicted is not None,
            "field_correct": matches, "exact_match": all(matches.values()),
            "wrong_fields": [field for field in FIELDS if not matches[field]],
            "filled_null_fields": filled,
        })
    metrics = {
        "total": len(rows),
        "json_valid_rate": sum(row["json_valid"] for row in results) / len(rows),
        "exact_match": sum(row["exact_match"] for row in results) / len(rows),
        "field_accuracy": {field: count / len(rows) for field, count in correct.items()},
        "nonnull_field_accuracy": value_correct / value_total if value_total else None,
        "null_field_accuracy": null_correct / null_total if null_total else None,
        "null_fill_rate": null_filled / null_total if null_total else None,
        "nonnull_field_count": value_total, "null_field_count": null_total,
    }
    return metrics, results


def generate_extraction(model, tokenizer, text, max_length, max_new_tokens):
    import torch
    question_ids = tokenizer.apply_chat_template(
        messages_for_extraction(text), tokenize=True, add_generation_prompt=True,
        enable_thinking=False, return_tensors="pt",
    ).to("cuda")
    if question_ids.shape[1] + max_new_tokens > model.config.max_position_embeddings:
        raise ValueError("입력과 생성 길이의 합이 모델의 최대 문맥 길이를 초과합니다.")
    if question_ids.shape[1] > max_length:
        raise ValueError("입력이 max_length를 초과합니다. 생략하지 않고 중단하니 설정을 확인하세요.")
    model.eval()
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        generated = model.generate(
            input_ids=question_ids, attention_mask=torch.ones_like(question_ids),
            max_new_tokens=max_new_tokens, do_sample=False, use_cache=True,
            pad_token_id=tokenizer.eos_token_id,
        )
    return tokenizer.decode(generated[0, question_ids.shape[1]:], skip_special_tokens=True)


def evaluate_extraction(model, tokenizer, rows, encoded, max_length, max_new_tokens):
    import torch
    model.eval()
    answers, weighted_loss, token_count = [], 0.0, 0
    for row, item in zip(rows, encoded):
        # loss 계산에만 정답을 전달합니다. 답변 생성에는 문의 본문만 전달합니다.
        batch = {key: torch.tensor(value, device="cuda").unsqueeze(0) for key, value in item.items()}
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            loss = model(**batch, use_cache=False).loss.item()
        count = (batch["labels"][:, 1:] != -100).sum().item()
        weighted_loss += loss * count
        token_count += count
        answer = generate_extraction(model, tokenizer, row["input"], max_length, max_new_tokens)
        answers.append(answer)
        print(f"{row['id']}: {answer}", flush=True)
    metrics, results = score_extractions(rows, answers)
    metrics["answer_token_loss"] = weighted_loss / token_count
    return metrics, results


def experiment(args):
    # STEP 1: 설정과 데이터 확인
    MODEL_NAME = args.model
    TRAIN_PATH = Path(args.train_data) if args.train_data else ROOT / "data/extraction_train.jsonl"
    EVAL_PATH = Path(args.eval_data) if args.eval_data else ROOT / "data/extraction_eval.jsonl"
    EPOCHS, MAX_STEPS = args.epochs, args.max_steps
    DO_TRAIN, ALLOW_DOWNLOAD = not args.baseline_only, args.allow_download
    MAX_LENGTH, MAX_NEW_TOKENS = args.max_length, args.max_new_tokens
    LORA_R, LORA_ALPHA, LORA_DROPOUT = 8, 16, 0.05
    TARGET_MODULES = ["q_proj", "v_proj"]
    LEARNING_RATE, ACCUMULATION_STEPS, SEED = 1e-4, 4, 42
    FREE_TEXT = "주문번호 A123인데 머그컵 20개 중 3개가 깨졌어요. 깨진 것만 교환해주세요."
    RELOAD_CHECK = True
    OUTPUT_ROOT = ROOT / "output"
    train_rows, eval_rows = read_extraction_data(TRAIN_PATH), read_extraction_data(EVAL_PATH)
    validate_extraction_split(train_rows, eval_rows)
    print("학습/평가 건수:", len(train_rows), "/", len(eval_rows))
    print("문의:", train_rows[0]["input"])
    print("정답:", train_rows[0]["expected"])
    if args.validate_only:
        return None

    # STEP 2: GPU와 토크나이저 준비
    os.environ.setdefault("HF_HOME", str(ROOT / "models/huggingface"))
    import torch
    from torch import nn
    from torch.utils.data import DataLoader
    from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
    from qlora_model import QLoRALinear, QwenQLoRA
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("BF16을 지원하는 NVIDIA GPU와 qwen-local 환경이 필요합니다.")
    torch.manual_seed(SEED)
    COMPUTE_DTYPE = torch.bfloat16
    tokenizer_source = MODEL_NAME
    if not ALLOW_DOWNLOAD and not Path(MODEL_NAME).is_dir():
        from huggingface_hub import snapshot_download
        tokenizer_source = snapshot_download(MODEL_NAME, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(
        tokenizer_source, local_files_only=not ALLOW_DOWNLOAD, fix_mistral_regex=False,
    )
    print("GPU:", torch.cuda.get_device_name(0))

    # STEP 3: 정답 JSON에만 loss를 계산하도록 토큰화
    encoded_train = [encode_extraction(tokenizer, row, MAX_LENGTH) for row in train_rows]
    encoded_eval = [encode_extraction(tokenizer, row, MAX_LENGTH) for row in eval_rows]
    train_loader = DataLoader(
        [{key: torch.tensor(value) for key, value in row.items()} for row in encoded_train],
        batch_size=1, shuffle=True, generator=torch.Generator().manual_seed(SEED), num_workers=0,
    )
    example = encoded_train[0]
    answer_ids = [token for token in example["labels"] if token != -100]
    print("질문 토큰은 -100:", example["labels"].count(-100))
    print("학습하는 정답:", tokenizer.decode(answer_ids))
    print("최대 입력+정답 길이:", max(len(row["input_ids"]) for row in encoded_train + encoded_eval))

    # STEP 4: 원본 Qwen + 새 QLoRA A·B 만들기
    quantization_config = BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=COMPUTE_DTYPE,
    )
    base_model = AutoModelForCausalLM.from_pretrained(
        MODEL_NAME, quantization_config=quantization_config, torch_dtype=COMPUTE_DTYPE,
        device_map={"": 0}, attn_implementation="sdpa", local_files_only=not ALLOW_DOWNLOAD,
    )
    model = QwenQLoRA(base_model, r=LORA_R, alpha=LORA_ALPHA,
                      dropout=LORA_DROPOUT, target_modules=TARGET_MODULES)
    q_layer = model.backbone.model.layers[0].self_attn.q_proj
    print(q_layer)
    print("A/B 크기:", tuple(q_layer.lora_A.weight.shape), tuple(q_layer.lora_B.weight.shape))
    trainable_parameters = [p for p in model.parameters() if p.requires_grad]
    print("학습할 파라미터 수:", sum(p.numel() for p in trainable_parameters))
    assert all("lora_" in name for name, p in model.named_parameters() if p.requires_grad)
    W_before = q_layer.base_layer.weight.detach().cpu().clone()
    A_before = q_layer.lora_A.weight.detach().cpu().clone()
    B_before = q_layer.lora_B.weight.detach().cpu().clone()

    # STEP 5: 학습 전 추출 성능
    before_metrics, before_results = evaluate_extraction(
        model, tokenizer, eval_rows, encoded_eval, MAX_LENGTH, MAX_NEW_TOKENS,
    )
    print("학습 전:", json.dumps(before_metrics, ensure_ascii=False, indent=2))

    # STEP 6: A·B만 학습하는 PyTorch 루프
    history, update_count = [], 0
    optimizer = batch = loss = None
    if DO_TRAIN:
        model.train()
        optimizer = torch.optim.AdamW(trainable_parameters, lr=LEARNING_RATE, weight_decay=0.01)
        optimizer.zero_grad(set_to_none=True)
        for epoch in range(EPOCHS):
            for batch_index, batch in enumerate(train_loader, 1):
                batch = {key: value.to("cuda") for key, value in batch.items()}
                group_start = ((batch_index - 1) // ACCUMULATION_STEPS) * ACCUMULATION_STEPS
                group_size = min(ACCUMULATION_STEPS, len(train_loader) - group_start)
                with torch.autocast("cuda", dtype=COMPUTE_DTYPE):
                    loss = model(**batch, use_cache=False).loss
                if not torch.isfinite(loss):
                    raise RuntimeError("유한하지 않은 loss입니다. 학습을 중단합니다.")
                (loss / group_size).backward()
                if epoch == 0 and batch_index == 1:
                    print("원본 W.grad:", q_layer.base_layer.weight.grad)
                    print("B.grad.norm:", q_layer.lora_B.weight.grad.norm().item())
                history.append({"epoch": epoch + 1, "batch": batch_index, "loss": loss.item()})
                print(f"epoch={epoch + 1} batch={batch_index} loss={loss.item():.4f}", flush=True)
                if batch_index % ACCUMULATION_STEPS == 0 or batch_index == len(train_loader):
                    torch.nn.utils.clip_grad_norm_(trainable_parameters, max_norm=1.0)
                    optimizer.step()  # 여기서 실제로 A·B가 바뀝니다.
                    optimizer.zero_grad(set_to_none=True)
                    update_count += 1
                    if MAX_STEPS is not None and update_count >= MAX_STEPS:
                        break
            if MAX_STEPS is not None and update_count >= MAX_STEPS:
                break
    print("실제 가중치 업데이트 횟수:", update_count)

    # STEP 7: 같은 평가 문의에서 전후 비교
    W_unchanged = torch.equal(W_before, q_layer.base_layer.weight.detach().cpu())
    A_change = (q_layer.lora_A.weight.detach().cpu() - A_before).abs().max().item()
    B_change = (q_layer.lora_B.weight.detach().cpu() - B_before).abs().max().item()
    assert W_unchanged, "고정한 원본 가중치가 바뀌었습니다."
    after_metrics = after_results = None
    if DO_TRAIN:
        after_metrics, after_results = evaluate_extraction(
            model, tokenizer, eval_rows, encoded_eval, MAX_LENGTH, MAX_NEW_TOKENS,
        )
        print("학습 전:", json.dumps(before_metrics, ensure_ascii=False, indent=2))
        print("학습 후:", json.dumps(after_metrics, ensure_ascii=False, indent=2))
        for before, after in zip(before_results, after_results):
            if before["predicted"] != after["predicted"] or not after["exact_match"]:
                print("\n문의:", after["input"])
                print("정답:", after["expected"])
                print("전:", before["answer"], "\n후:", after["answer"])
                print("틀린 필드:", after["wrong_fields"])
    print("첫 q_proj W 유지 / A·B 변화:", W_unchanged, A_change, B_change)

    # STEP 8: 직접 작성한 문의를 넣어보기
    free_answer = generate_extraction(model, tokenizer, FREE_TEXT, MAX_LENGTH, MAX_NEW_TOKENS)
    print("문의:", FREE_TEXT)
    print("추출:", free_answer)
    print("JSON 형식 준수:", parse_extraction(free_answer) is not None)

    # STEP 9: 추출 전용 어댑터와 실험 조건 저장
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d_%H%M%S_%f")
    RUN_DIR = OUTPUT_ROOT / f"extraction_{stamp}"
    RUN_DIR.mkdir(parents=True, exist_ok=False)
    if DO_TRAIN:
        model.save_adapter(RUN_DIR / "adapter")
        tokenizer.save_pretrained(RUN_DIR / "adapter")
    run_config = {
        "task": "information_extraction", "model": MODEL_NAME,
        "revision": getattr(model.config, "_commit_hash", None),
        "system_prompt": SYSTEM_PROMPT, "fields": FIELDS,
        "epochs": EPOCHS, "max_steps": MAX_STEPS, "update_count": update_count,
        "do_train": DO_TRAIN, "seed": SEED, "learning_rate": LEARNING_RATE,
        "accumulation_steps": ACCUMULATION_STEPS, "lora_r": LORA_R,
        "lora_alpha": LORA_ALPHA, "lora_dropout": LORA_DROPOUT, "target_modules": TARGET_MODULES,
        "max_length": MAX_LENGTH, "max_new_tokens": MAX_NEW_TOKENS,
        "quantization": "nf4", "compute_dtype": "bfloat16", "do_sample": False,
        "train_path": str(TRAIN_PATH), "eval_path": str(EVAL_PATH),
        "train_count": len(train_rows), "eval_count": len(eval_rows),
        "train_sha256": hashlib.sha256(TRAIN_PATH.read_bytes()).hexdigest(),
        "eval_sha256": hashlib.sha256(EVAL_PATH.read_bytes()).hexdigest(),
    }
    payloads = {
        "run_config.json": run_config, "history.json": history,
        "metrics.json": {"before": before_metrics, "after": after_metrics,
                         "first_base_weight_unchanged": W_unchanged,
                         "A_change": A_change, "B_change": B_change},
        "results_before.json": before_results,
        "free_question.json": {"input": FREE_TEXT, "answer": free_answer},
    }
    if after_results is not None:
        payloads["results_after.json"] = after_results
    for filename, payload in payloads.items():
        (RUN_DIR / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("저장 위치:", RUN_DIR)

    # STEP 10: GPU 메모리 정리
    del model, base_model, q_layer, trainable_parameters, optimizer, batch, loss
    gc.collect()
    torch.cuda.empty_cache()

    # STEP 11: 저장한 A·B를 다시 읽어 같은 문의 확인
    if DO_TRAIN and RELOAD_CHECK:
        restored_base = AutoModelForCausalLM.from_pretrained(
            MODEL_NAME, revision=run_config["revision"], quantization_config=quantization_config,
            torch_dtype=COMPUTE_DTYPE, device_map={"": 0},
            attn_implementation="sdpa", local_files_only=True,
        )
        restored_model = QwenQLoRA.from_adapter(restored_base, RUN_DIR / "adapter")
        restored_answer = generate_extraction(
            restored_model, tokenizer, FREE_TEXT, MAX_LENGTH, MAX_NEW_TOKENS,
        )
        print("복원한 모델:", restored_answer)
        reload_result = {"input": FREE_TEXT, "answer_before_save": free_answer,
                         "answer_after_reload": restored_answer, "same_answer": free_answer == restored_answer}
        (RUN_DIR / "reload_check.json").write_text(
            json.dumps(reload_result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        print("저장 전후 응답 일치:", reload_result["same_answer"])
        del restored_model, restored_base
        gc.collect()
        torch.cuda.empty_cache()
    return RUN_DIR


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="Qwen/Qwen3-1.7B")
    parser.add_argument("--train-data")
    parser.add_argument("--eval-data")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--max-steps", type=int, help="업데이트 제한. 생략하면 전체 epochs 학습")
    parser.add_argument("--max-length", type=int, default=768)
    parser.add_argument("--max-new-tokens", type=int, default=192)
    parser.add_argument("--baseline-only", action="store_true", help="학습 없이 원본의 추출 능력 평가")
    parser.add_argument("--validate-only", action="store_true", help="GPU 없이 데이터 형식·중복 확인")
    parser.add_argument("--allow-download", action="store_true", help="필요하면 모델 다운로드 허용")
    args = parser.parse_args()
    if (args.epochs < 1 or args.max_length < 32 or args.max_new_tokens < 1
            or (args.max_steps is not None and args.max_steps < 1)):
        parser.error("횟수는 양수, max-length는 32 이상이어야 합니다.")
    experiment(args)


if __name__ == "__main__":
    main()
