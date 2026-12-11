"""PyTorch로 Qwen 모델을 불러와 대화하거나 CS 문의 분류를 평가합니다."""

import argparse
import hashlib
import os
import time
from pathlib import Path

from common import ROOT, messages_for, new_output_dir, parse_category, read_records, write_json


def load_model(model_name="Qwen/Qwen3-1.7B", adapter=None, offline=False):
    """원본 모델을 4비트로 로드합니다. 학습 전후 모두 같은 설정을 씁니다."""
    os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    if not torch.cuda.is_available():
        raise RuntimeError("NVIDIA GPU용 PyTorch가 필요합니다. README의 설치 절차를 참고하세요.")
    # GPU를 실제로 사용할 수 있는지 다운로드 전에 확인합니다.
    torch.ones(1, device="cuda").add_(1)
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    tokenizer_source = model_name
    if offline and not Path(model_name).is_dir():
        from huggingface_hub import snapshot_download
        tokenizer_source = snapshot_download(model_name, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_source, local_files_only=offline, fix_mistral_regex=False)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        model_name, local_files_only=offline, device_map={"": 0},
        torch_dtype=dtype, attn_implementation="sdpa",
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=dtype,
        ),
    )
    if adapter is not None:
        if not Path(adapter).is_dir():
            raise ValueError(f"어댑터 폴더가 없습니다: {adapter}")
        if (Path(adapter) / "qlora_config.json").exists():
            from qlora_model import QwenQLoRA
            model = QwenQLoRA.from_adapter(model, adapter)
        else:
            # 이전에 만든 PEFT 형식 어댑터도 읽을 수 있습니다.
            from peft import PeftConfig, PeftModel
            config = PeftConfig.from_pretrained(str(adapter), local_files_only=True)
            if config.base_model_name_or_path != model_name:
                raise ValueError(f"어댑터 원본은 {config.base_model_name_or_path}입니다. model_name을 맞추세요.")
            model = PeftModel.from_pretrained(model, str(adapter), local_files_only=True)
    model.eval()
    return model, tokenizer


def generate_answer(model, tokenizer, text, classify=False, max_new_tokens=128):
    """텍스트 → 토큰 → GPU 계산 → 응답 텍스트 순서로 실행합니다."""
    import torch

    prompt = tokenizer.apply_chat_template(
        messages_for(text, classify=classify), tokenize=False,
        add_generation_prompt=True, enable_thinking=False,
    )
    inputs = tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to("cuda:0")
    if inputs.input_ids.shape[1] > 4096:
        raise ValueError("이번 실험의 입력 한도는 4096토큰입니다. 입력을 줄이세요.")
    model.eval()
    with torch.inference_mode():
        output = model.generate(
            **inputs, max_new_tokens=max_new_tokens, do_sample=False,
            pad_token_id=tokenizer.eos_token_id, use_cache=True,
        )
    # 생성 결과 앞부분의 원래 질문을 제외하고 새로 생성한 토큰만 읽습니다.
    answer_tokens = output[0, inputs.input_ids.shape[1]:]
    return tokenizer.decode(answer_tokens, skip_special_tokens=True)


def evaluate_model(model, tokenizer, data_path=ROOT / "data" / "eval.jsonl", label="baseline"):
    """정답 분류 일치율과 JSON 형식 준수율을 계산하고 결과를 저장합니다."""
    rows = read_records(data_path)
    results = []
    for row in rows:
        started = time.perf_counter()
        answer = generate_answer(model, tokenizer, row["input"], classify=True)
        predicted = parse_category(answer)
        results.append({
            **row, "response": answer, "predicted": predicted,
            "valid_format": predicted is not None, "correct": predicted == row["category"],
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        })
        print(f"{row['id']}: 정답={row['category']} / 응답={answer}")
    summary = {
        "label": label, "total": len(results), "correct": sum(r["correct"] for r in results),
        "accuracy": sum(r["correct"] for r in results) / len(results),
        "valid_format_rate": sum(r["valid_format"] for r in results) / len(results),
        "model": getattr(model.config, "_name_or_path", None),
        "revision": getattr(model.config, "_commit_hash", None),
        "quantization": "nf4", "thinking": False, "max_new_tokens": 128,
        "data_sha256": hashlib.sha256(Path(data_path).read_bytes()).hexdigest(),
        "note": "작은 합성 데이터의 동작 확인용이며 실무 성능을 보장하지 않습니다.",
    }
    output = new_output_dir("evaluation")
    write_json(output / "results.json", results)
    write_json(output / "summary.json", summary)
    print(f"정확도: {summary['correct']}/{len(results)} / 저장 위치: {output}")
    return summary, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--evaluate", action="store_true", help="샘플 문의 12건 평가")
    action.add_argument("--prompt", help="모델에 질문할 내용")
    parser.add_argument("--classify", action="store_true", help="입력한 질문을 CS 분류로 처리")
    parser.add_argument("--model", default="Qwen/Qwen3-1.7B")
    parser.add_argument("--adapter", type=Path, help="학습 후 생성된 adapter 폴더")
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "eval.jsonl")
    parser.add_argument("--max-new-tokens", type=int, default=128, help="자유 질문의 최대 출력 토큰")
    parser.add_argument("--offline", action="store_true", help="다운로드 없이 모델 캐시만 사용")
    args = parser.parse_args()
    if args.max_new_tokens < 1:
        parser.error("--max-new-tokens는 1 이상이어야 합니다.")
    if args.evaluate:
        read_records(args.data)
    model, tokenizer = load_model(args.model, args.adapter, args.offline)
    if args.evaluate:
        evaluate_model(model, tokenizer, args.data, label=str(args.adapter) if args.adapter else "baseline")
    else:
        print(generate_answer(model, tokenizer, args.prompt, args.classify, args.max_new_tokens))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, ImportError, OSError) as exc:
        raise SystemExit(f"실행 실패: {exc}") from exc

