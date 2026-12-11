"""실제 모델 없이 데이터 누수, 평가 형식, 정답 마스킹을 확인합니다."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from common import encode_training_record, parse_category, read_records, validate_split


class FakeTokenizer:
    eos_token = "<eos>"

    def apply_chat_template(self, messages, **kwargs):
        return [101, 102, 103]

    def encode(self, text, **kwargs):
        assert text.endswith(self.eos_token)
        return [201, 202, 203, 204]


class DataTests(unittest.TestCase):
    def test_sample_split_is_disjoint(self):
        train = read_records(ROOT / "data" / "train.jsonl")
        evaluation = read_records(ROOT / "data" / "eval.jsonl")
        validate_split(train, evaluation)
        self.assertEqual((len(train), len(evaluation)), (24, 12))

    def test_same_input_with_other_id_is_leakage(self):
        train = [{"id": "a", "input": "배송  문의", "category": "배송"}]
        evaluation = [{"id": "b", "input": "배송 문의", "category": "배송"}]
        with self.assertRaisesRegex(ValueError, "중복"):
            validate_split(train, evaluation)

    def test_unknown_label_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.jsonl"
            path.write_text(json.dumps({"id": "a", "input": "질문", "category": "오타"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "지원하지 않는"):
                read_records(path)

    def test_json_format_is_strict(self):
        self.assertEqual(parse_category('{"category":"배송"}'), "배송")
        for invalid in ('배송', '[]', '{"category":"미정"}',
                        '```json\n{"category":"배송"}\n```',
                        '{"category":"배송","reason":"설명"}'):
            with self.subTest(invalid=invalid):
                self.assertIsNone(parse_category(invalid))

    def test_only_answer_tokens_are_trained(self):
        row = {"id": "a", "input": "질문", "category": "배송"}
        encoded = encode_training_record(FakeTokenizer(), row, max_length=7)
        self.assertEqual(encoded["labels"][:3], [-100, -100, -100])
        self.assertEqual(encoded["labels"][3:], [201, 202, 203, 204])
        self.assertEqual(len(encoded["input_ids"]), len(encoded["labels"]))

    def test_long_input_does_not_silently_truncate_answer(self):
        row = {"id": "a", "input": "질문", "category": "배송"}
        with self.assertRaisesRegex(ValueError, "정답을 자동으로 자르지"):
            encode_training_record(FakeTokenizer(), row, max_length=6)


if __name__ == "__main__":
    unittest.main()
