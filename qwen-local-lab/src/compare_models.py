"""03 실험: 저장된 오답 분석과 같은 조건에서 원본/학습 모델 비교.

python src/compare_models.py --report-only  # GPU 없이 02 결과 분석
python src/compare_models.py                # 기존 12건 + 새 24건 비교
"""

import argparse
import gc
import hashlib
import json
from pathlib import Path

from common import ROOT, CATEGORIES, read_records, validate_split, parse_category, new_output_dir, write_json


def compare_results(rows, before, after):
    """ID로 같은 문제를 연결하고, 원래 맞던 문제를 틀리게 됐는지도 셉니다."""
    expected_ids = {row["id"] for row in rows}
    for results in (before, after):
        if len(results) != len(rows) or {row["id"] for row in results} != expected_ids:
            raise ValueError("평가 문제와 결과의 ID가 다르거나 중복됐습니다.")
    before_by_id = {row["id"]: row for row in before}
    after_by_id = {row["id"]: row for row in after}
    comparison = []
    for row in rows:
        b, a = before_by_id[row["id"]], after_by_id[row["id"]]
        if any(item["input"] != row["input"] or item["category"] != row["category"] for item in (b, a)):
            raise ValueError(f"{row['id']}: 입력 또는 정답이 서로 다릅니다.")
        bp, ap = parse_category(b["response"]), parse_category(a["response"])
        bc, ac = bp == row["category"], ap == row["category"]
        transition = {(True, True): "both_correct", (False, True): "improved",
                      (True, False): "regressed", (False, False): "both_wrong"}[bc, ac]
        comparison.append({
            **row, "before_response": b["response"], "after_response": a["response"],
            "before_prediction": bp, "after_prediction": ap,
            "before_correct": bc, "after_correct": ac, "transition": transition,
        })

    summary = {"total": len(rows)}
    for phase in ("before", "after"):
        summary[phase] = {
            "correct": sum(row[f"{phase}_correct"] for row in comparison),
            "accuracy": sum(row[f"{phase}_correct"] for row in comparison) / len(rows),
            "valid_format_rate": sum(row[f"{phase}_prediction"] is not None for row in comparison) / len(rows),
        }
    summary["transitions"] = {
        name: sum(row["transition"] == name for row in comparison)
        for name in ("both_correct", "improved", "regressed", "both_wrong")
    }
    summary["per_category"] = {}
    for category in CATEGORIES:
        selected = [row for row in comparison if row["category"] == category]
        summary["per_category"][category] = {
            "total": len(selected),
            "before_correct": sum(row["before_correct"] for row in selected),
            "after_correct": sum(row["after_correct"] for row in selected),
        }
    return summary, comparison


def show_comparison(title, summary, comparison):
    print(f"\n[{title}] {summary['total']}건")
    for phase, label in (("before", "원본"), ("after", "학습 후")):
        score = summary[phase]
        print(f"{label}: {score['correct']}/{summary['total']} = {score['accuracy']:.1%}, "
              f"JSON 형식 {score['valid_format_rate']:.1%}")
    counts = summary["transitions"]
    print(f"개선 {counts['improved']} / 악화 {counts['regressed']} / "
          f"둘 다 정답 {counts['both_correct']} / 둘 다 오답 {counts['both_wrong']}")
    print("분류별 정답 수 (원본 → 학습 후):")
    for category, score in summary["per_category"].items():
        print(f"  {category}: {score['before_correct']} → {score['after_correct']} / {score['total']}")
    print("확인할 문의:")
    for row in comparison:
        if row["transition"] != "both_correct":
            print(f"  {row['id']} [{row['transition']}] {row['input']}")
            print(f"    정답={row['category']} | 원본={row['before_response']} | 학습 후={row['after_response']}")


def evaluate_questions(model, tokenizer, rows):
    """정답은 채점에만 사용합니다. 생성 입력에는 문의만 전달합니다."""
    import torch
    from run import generate_answer

    model.eval()
    results = []
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        for index, row in enumerate(rows, 1):
            answer = generate_answer(model, tokenizer, row["input"], classify=True, max_new_tokens=128)
            results.append({**row, "response": answer})
            print(f"  {index}/{len(rows)} {row['id']}: {answer}", flush=True)
    return results


def experiment(adapter_dir=None, train_path=ROOT / "data/train.jsonl",
               eval_path=ROOT / "data/eval.jsonl", challenge_path=ROOT / "data/challenge.jsonl",
               offline=True, limit=None, report_only=False):
    # STEP 1: 사용할 학습 결과를 확인합니다.
    if adapter_dir is None:
        candidates = sorted(ROOT.glob("output/qlora_*/adapter/qlora_config.json"))
        if not candidates:
            raise FileNotFoundError("02 실험의 adapter가 없습니다. 02를 완료하거나 --adapter를 지정하세요.")
        adapter_dir = candidates[-1].parent
    adapter_dir = Path(adapter_dir).resolve()
    run_dir = adapter_dir.parent
    adapter_config = json.loads((adapter_dir / "qlora_config.json").read_text(encoding="utf-8-sig"))
    training_config = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8-sig"))
    model_name = adapter_config["base_model_name_or_path"]
    print("비교할 어댑터:", adapter_dir)
    print("원본 모델:", model_name)
    training_history = json.loads((run_dir / "history.json").read_text(encoding="utf-8-sig"))
    batches_per_epoch = {}
    for record in training_history:
        epoch = record["epoch"]
        batches_per_epoch[epoch] = batches_per_epoch.get(epoch, 0) + 1
    accumulation = training_config["accumulation_steps"]
    actual_updates = sum((count + accumulation - 1) // accumulation for count in batches_per_epoch.values())
    step_limit = training_config["max_steps"]
    print("설정한 에폭:", training_config["epochs"], "/ 업데이트 제한:", step_limit if step_limit is not None else "없음")
    print("학습 기록의 배치 수:", len(training_history), "/ 실제 업데이트 횟수:", actual_updates)
    if training_history:
        print("마지막 처리:", f"epoch={training_history[-1]['epoch']}, batch={training_history[-1]['batch']}")

    # STEP 2: GPU 없이 기존 02 결과부터 분석합니다.
    saved_before = json.loads((run_dir / "results_before.json").read_text(encoding="utf-8-sig"))
    saved_after = json.loads((run_dir / "results_after.json").read_text(encoding="utf-8-sig"))
    saved_rows = [{key: row[key] for key in ("id", "input", "category")} for row in saved_before]
    saved_summary, saved_comparison = compare_results(saved_rows, saved_before, saved_after)
    show_comparison("02에 저장된 결과", saved_summary, saved_comparison)
    saved_metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8-sig"))
    print("정답 토큰 loss:", saved_metrics["before"]["eval_loss"], "→", saved_metrics["after"]["eval_loss"])
    print("loss가 줄어도 최종 분류 정답 수는 그대로일 수 있습니다.")
    output_dir = new_output_dir("comparison")
    write_json(output_dir / "saved_02_summary.json", saved_summary)
    write_json(output_dir / "saved_02_comparison.json", saved_comparison)
    write_json(output_dir / "source.json", {"adapter": str(adapter_dir), "report_only": report_only})
    print("결과 저장 위치:", output_dir)
    if report_only:
        return output_dir

    # STEP 3: 기존 평가 12건과 새로운 진단용 문의 24건을 준비합니다.
    if limit is not None and limit < 1:
        raise ValueError("limit은 1 이상이어야 합니다.")
    train_path, eval_path, challenge_path = map(Path, (train_path, eval_path, challenge_path))
    train_rows, eval_rows, challenge_rows = map(read_records, (train_path, eval_path, challenge_path))
    if hashlib.sha256(train_path.read_bytes()).hexdigest() != training_config["train_sha256"]:
        raise ValueError("02에서 사용한 학습 데이터와 다릅니다. TRAIN_PATH/--train을 실제 학습 파일로 맞추세요.")
    validate_split(train_rows, eval_rows)
    validate_split(train_rows, challenge_rows)
    validate_split(eval_rows, challenge_rows)
    datasets = {"existing_eval": eval_rows, "challenge": challenge_rows}
    if limit is not None:
        datasets = {name: rows[:limit] for name, rows in datasets.items()}
    print("비교 건수:", {name: len(rows) for name, rows in datasets.items()})
    print("새 문의는 진단용 합성 데이터입니다. 이후 학습에 쓰면 독립 평가용으로 다시 사용하지 마세요.")

    # STEP 4: 원본을 한 번 로드하고, 어댑터 없이 먼저 평가합니다.
    import torch
    from run import load_model
    from qlora_model import QwenQLoRA

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("이 비교는 BF16을 지원하는 NVIDIA GPU용입니다.")
    base_model, tokenizer = load_model(model_name, offline=offline)
    expected_revision = training_config.get("revision")
    actual_revision = getattr(base_model.config, "_commit_hash", None)
    if expected_revision and actual_revision != expected_revision:
        raise ValueError("02에서 사용한 원본 revision과 다릅니다. 같은 모델 캐시를 사용하세요.")
    # QwenQLoRA가 비양자화 파라미터를 FP32로 유지하므로 원본에도 같은 조건을 적용합니다.
    # 양자화/계산 정밀도 차이를 어댑터의 효과로 오해하지 않도록 맞춥니다.
    base_model.requires_grad_(False)
    for parameter in base_model.parameters():
        if parameter.dtype in (torch.float16, torch.bfloat16):
            parameter.data = parameter.data.float()
    base_model.eval()
    before_results = {}
    for name, rows in datasets.items():
        print("\n원본 평가:", name)
        before_results[name] = evaluate_questions(base_model, tokenizer, rows)
        write_json(output_dir / f"{name}_before.json", before_results[name])

    # STEP 5: 같은 원본 객체에 학습한 A·B를 붙이고, 같은 질문으로 평가합니다.
    model = QwenQLoRA.from_adapter(base_model, adapter_dir)
    model.requires_grad_(False)  # 이번 실험은 추론만 합니다.
    model.eval()
    after_results = {}
    summaries = {}
    for name, rows in datasets.items():
        print("\n학습 후 평가:", name)
        after_results[name] = evaluate_questions(model, tokenizer, rows)
        write_json(output_dir / f"{name}_after.json", after_results[name])
        summary, comparison = compare_results(rows, before_results[name], after_results[name])
        summaries[name] = summary
        show_comparison(name, summary, comparison)
        write_json(output_dir / f"{name}_comparison.json", comparison)
    write_json(output_dir / "summary.json", summaries)
    write_json(output_dir / "conditions.json", {
        "model": model_name, "adapter": str(adapter_dir),
        "revision": getattr(model.config, "_commit_hash", None),
        "quantization": "nf4", "non_quantized_parameter_dtype": "float32",
        "autocast": "bfloat16", "do_sample": False, "enable_thinking": False,
        "max_new_tokens": 128, "limit_per_dataset": limit,
        "data_sha256": {name: hashlib.sha256(path.read_bytes()).hexdigest()
                        for name, path in (("train", train_path), ("eval", eval_path), ("challenge", challenge_path))},
        "note": "합성 문의 진단 실험이며 실무 성능이나 통계적 유의성을 보장하지 않습니다.",
    })

    # STEP 6: 결과를 저장한 뒤 GPU 메모리를 정리합니다.
    del model, base_model, tokenizer, parameter
    gc.collect()
    torch.cuda.empty_cache()
    print("완료. 비교 결과:", output_dir)
    return output_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=Path, help="기본: output 바로 아래의 최신 qlora 실행")
    parser.add_argument("--train", type=Path, default=ROOT / "data/train.jsonl")
    parser.add_argument("--eval", type=Path, default=ROOT / "data/eval.jsonl")
    parser.add_argument("--challenge", type=Path, default=ROOT / "data/challenge.jsonl")
    parser.add_argument("--limit", type=int, help="데이터 묶음별 앞의 N건만 빠르게 확인")
    parser.add_argument("--report-only", action="store_true", help="GPU 로딩 없이 저장된 02 결과만 분석")
    parser.add_argument("--allow-download", action="store_true", help="기본은 캐시만 사용")
    args = parser.parse_args()
    experiment(args.adapter, args.train, args.eval, args.challenge, not args.allow_download,
               args.limit, args.report_only)


if __name__ == "__main__":
    main()
