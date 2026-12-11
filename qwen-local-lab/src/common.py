"""모델 없이도 실행할 수 있는 데이터 검증과 평가 도구."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = ("배송", "교환·반품", "주문·결제", "견적·상품", "증빙서류", "기타")
SYSTEM_PROMPT = (
    "고객 문의를 다음 분류 중 하나로 분류하세요: " + ", ".join(CATEGORIES) + ". "
    "배송 상태·일정·주소는 배송, 불량·오배송·교환·반품은 교환·반품, "
    "주문 접수·결제·출고 전 취소는 주문·결제, 가격·사양·인쇄·견적은 견적·상품, "
    "세금계산서·영수증·거래명세서는 증빙서류, 나머지는 기타입니다. "
    '설명이나 마크다운 없이 {"category":"분류명"} 형태의 JSON만 출력하세요.'
)


def read_records(path):
    records = []
    ids, inputs = set(), set()
    with Path(path).open(encoding="utf-8-sig") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{number}: JSON 오류: {exc}") from exc
            if not isinstance(row, dict) or set(row) != {"id", "input", "category"}:
                raise ValueError(f"{path}:{number}: id, input, category 필드만 필요합니다.")
            if any(not isinstance(value, str) or not value.strip() for value in row.values()):
                raise ValueError(f"{path}:{number}: 모든 값은 비어 있지 않은 문자열이어야 합니다.")
            if row["category"] not in CATEGORIES:
                raise ValueError(f"{path}:{number}: 지원하지 않는 분류: {row['category']}")
            normalized = " ".join(row["input"].split())
            if row["id"] in ids or normalized in inputs:
                raise ValueError(f"{path}:{number}: 중복 id 또는 문의입니다.")
            ids.add(row["id"])
            inputs.add(normalized)
            records.append(row)
    if not records:
        raise ValueError(f"{path}: 데이터가 비어 있습니다.")
    return records


def validate_split(train, evaluation):
    ids = {row["id"] for row in train}
    inputs = {" ".join(row["input"].split()) for row in train}
    for row in evaluation:
        if row["id"] in ids or " ".join(row["input"].split()) in inputs:
            raise ValueError(f"학습/평가 데이터 중복: {row['id']}")


def messages_for(text, *, classify=True):
    system = SYSTEM_PROMPT if classify else "한국어로 간결하게 답하세요. 제공되지 않은 사실은 추측하지 마세요."
    return [{"role": "system", "content": system}, {"role": "user", "content": text}]


def parse_category(text):
    """정확한 출력 형식도 평가합니다. 설명/코드펜스/추가 필드는 실패 처리."""
    try:
        result = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(result, dict) or set(result) != {"category"}:
        return None
    category = result["category"]
    return category if category in CATEGORIES else None


def new_output_dir(purpose):
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d_%H%M%S_%f")
    path = ROOT / "output" / f"{purpose}_{stamp}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def encode_training_record(tokenizer, row, max_length):
    """질문은 손실에서 제외하고 정답 및 종료 토큰만 학습합니다."""
    prompt = tokenizer.apply_chat_template(
        messages_for(row["input"]), tokenize=True,
        add_generation_prompt=True, enable_thinking=False,
    )
    answer = json.dumps({"category": row["category"]}, ensure_ascii=False)
    target = tokenizer.encode(answer + tokenizer.eos_token, add_special_tokens=False)
    if len(prompt) + len(target) > max_length:
        raise ValueError(
            f"{row['id']}: {len(prompt) + len(target)}토큰으로 최대 {max_length} 초과. "
            "문의 길이를 줄이거나 --max-length를 늘리세요. 정답을 자동으로 자르지 않습니다."
        )
    if not target:
        raise ValueError(f"{row['id']}: 학습할 정답 토큰이 없습니다.")
    return {
        "input_ids": prompt + target,
        "attention_mask": [1] * (len(prompt) + len(target)),
        "labels": [-100] * len(prompt) + target,
    }

