"""비교 채점, 결과 연결, 새 진단 데이터 분리를 GPU 없이 검증합니다."""

import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from common import CATEGORIES, read_records, validate_split
from compare_models import compare_results


class ComparisonTests(unittest.TestCase):
    def test_improvement_regression_and_invalid_json(self):
        rows = [{"id": str(i), "input": f"문의 {i}", "category": "배송"} for i in range(4)]
        def answers(values):
            return [{**row, "response": value} for row, value in zip(rows, values)]
        correct = json.dumps({"category": "배송"}, ensure_ascii=False)
        wrong = json.dumps({"category": "기타"}, ensure_ascii=False)
        before = answers([correct, wrong, correct, wrong])
        after = answers([correct, correct, wrong, "배송입니다"])
        summary, comparison = compare_results(rows, before, list(reversed(after)))
        self.assertEqual(summary["transitions"], {
            "both_correct": 1, "improved": 1, "regressed": 1, "both_wrong": 1,
        })
        self.assertEqual(summary["before"]["accuracy"], 0.5)
        self.assertEqual(summary["after"]["accuracy"], 0.5)
        self.assertEqual(summary["after"]["valid_format_rate"], 0.75)
        self.assertEqual(comparison[1]["transition"], "improved")
        self.assertEqual(comparison[2]["transition"], "regressed")

    def test_mismatched_or_duplicate_results_rejected(self):
        rows = [{"id": "a", "input": "문의", "category": "배송"}]
        result = {**rows[0], "response": '{"category":"배송"}'}
        with self.assertRaises(ValueError):
            compare_results(rows, [result], [{**result, "input": "다른 문의"}])
        with self.assertRaises(ValueError):
            compare_results(rows, [result], [result, result])

    def test_challenge_is_balanced_and_separate(self):
        training = read_records(ROOT / "data/train.jsonl")
        existing = read_records(ROOT / "data/eval.jsonl")
        challenge = read_records(ROOT / "data/challenge.jsonl")
        validate_split(training, challenge)
        validate_split(existing, challenge)
        self.assertEqual(Counter(row["category"] for row in challenge), dict.fromkeys(CATEGORIES, 4))


if __name__ == "__main__":
    unittest.main()
