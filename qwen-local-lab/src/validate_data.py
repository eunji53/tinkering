"""다운로드나 GPU 없이 샘플 데이터의 형식과 분리를 점검합니다."""

import argparse
from collections import Counter

from common import ROOT, read_records, validate_split


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", default=ROOT / "data" / "train.jsonl")
    parser.add_argument("--eval", default=ROOT / "data" / "eval.jsonl")
    args = parser.parse_args()
    train = read_records(args.train)
    evaluation = read_records(args.eval)
    validate_split(train, evaluation)
    for name, rows in (("학습", train), ("평가", evaluation)):
        print(f"{name}: {len(rows)}건 / {dict(Counter(row['category'] for row in rows))}")
    print("검증 통과: 형식·분류값·중복·학습/평가 분리")


if __name__ == "__main__":
    main()

