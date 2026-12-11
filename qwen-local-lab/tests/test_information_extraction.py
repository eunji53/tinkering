"""GPU 없이 추출 규칙·채점·정답 마스킹·노트북 일치를 확인합니다."""

import ast
import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from extract_information import (
    FIELDS, SYSTEM_PROMPT, encode_extraction, parse_extraction, read_extraction_data,
    score_extractions, validate_extraction_split,
)


class ExtractionTests(unittest.TestCase):
    def test_data_and_split_cover_missing_ambiguous_and_present_values(self):
        train = read_extraction_data(ROOT / "data/extraction_train.jsonl")
        evaluation = read_extraction_data(ROOT / "data/extraction_eval.jsonl")
        self.assertEqual((len(train), len(evaluation)), (32, 16))
        validate_extraction_split(train, evaluation)
        for rows in (train, evaluation):
            for field in FIELDS:
                self.assertTrue(any(row["expected"][field] is None for row in rows))
                self.assertTrue(any(row["expected"][field] is not None for row in rows))
            self.assertTrue(any(all(v is None for v in row["expected"].values()) for row in rows))
        with self.assertRaises(ValueError):
            validate_extraction_split(train, [dict(train[0], id="new-id")])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.jsonl"
            row = {"id": "bad", "input": "안녕하세요", "expected": dict.fromkeys(FIELDS, "없는 값")}
            path.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError):
                read_extraction_data(path)

    def test_strict_json_and_null(self):
        valid = '{"order_id":null,"product":null,"request":null}'
        self.assertEqual(parse_extraction(valid), dict.fromkeys(FIELDS))
        for invalid in (
            "```json\n" + valid + "\n```", "결과: " + valid,
            '{"order_id":null}',
            '{"order_id":null,"product":null,"request":null,"extra":1}',
            '{"order_id":"A","order_id":"B","product":null,"request":null}',
            '{"order_id":123,"product":null,"request":null}',
            '{"order_id":null,"product":[],"request":null}',
            '{"order_id":null,"product":null,"request":" "}',
        ):
            with self.subTest(invalid=invalid):
                self.assertIsNone(parse_extraction(invalid))

    def test_all_null_cannot_pass_present_fields_and_invalid_json_is_wrong(self):
        rows = [
            {"id": "a", "input": "A 컵 교환해주세요", "expected": {"order_id": "A", "product": "컵", "request": "교환해주세요"}},
            {"id": "b", "input": "안녕하세요", "expected": dict.fromkeys(FIELDS)},
        ]
        metrics, results = score_extractions(rows, [json.dumps(dict.fromkeys(FIELDS)), "invalid"])
        self.assertEqual(metrics["exact_match"], 0)
        self.assertEqual(metrics["nonnull_field_accuracy"], 0)
        self.assertEqual(metrics["null_field_accuracy"], 0)
        self.assertEqual(metrics["json_valid_rate"], 0.5)
        self.assertEqual(results[1]["wrong_fields"], list(FIELDS))
        fabricated = {"order_id": "B", "product": None, "request": None}
        metrics, _ = score_extractions(rows[1:], [json.dumps(fabricated)])
        self.assertAlmostEqual(metrics["null_fill_rate"], 1 / 3)
        self.assertAlmostEqual(metrics["null_field_accuracy"], 2 / 3)

    def test_scoring_ignores_key_order_and_sentence_punctuation_not_meaning(self):
        row = {"id": "a", "input": "주문번호 0003 컵 교환해주세요", "expected": {"order_id": "0003", "product": "컵", "request": "교환해주세요"}}
        metrics, _ = score_extractions([row], ['{"request":"교환해주세요.","product":"컵","order_id":"0003"}'])
        self.assertEqual(metrics["exact_match"], 1)
        metrics, _ = score_extractions([row], ['{"request":"교환 요청","product":"컵","order_id":"3"}'])
        self.assertEqual(metrics["field_accuracy"], {"order_id": 0, "product": 1, "request": 0})
        with self.assertRaises(ValueError):
            score_extractions([row], [])

    def test_answer_tokens_only_and_no_target_in_prompt(self):
        class Tokenizer:
            eos_token = "<eos>"

            def apply_chat_template(self, messages, **kwargs):
                self.messages = messages
                return [11, 12, 13]

            def encode(self, answer, **kwargs):
                self.answer = answer
                return [21, 22, 23, 99]

        tokenizer = Tokenizer()
        row = {"id": "a", "input": "배송일을 알려주세요", "expected": {"order_id": None, "product": None, "request": "배송일을 알려주세요"}}
        encoded = encode_extraction(tokenizer, row, 7)
        self.assertEqual(encoded["input_ids"], [11, 12, 13, 21, 22, 23, 99])
        self.assertEqual(encoded["labels"], [-100, -100, -100, 21, 22, 23, 99])
        self.assertEqual(tokenizer.messages, [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": row["input"]}])
        self.assertTrue(tokenizer.answer.endswith("<eos>"))
        with self.assertRaises(ValueError):
            encode_extraction(tokenizer, row, 6)

    def test_notebook_script_and_model_definitions_match(self):
        source = (ROOT / "src/extract_information.py").read_text(encoding="utf-8")
        functions = {node.name: ast.get_source_segment(source, node) for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}
        notebook = json.loads((ROOT / "notebooks/04_information_extraction.ipynb").read_text(encoding="utf-8"))
        cells = {cell["id"]: cell for cell in notebook["cells"]}
        for cell in notebook["cells"]:
            if cell["cell_type"] == "code":
                ast.parse("".join(cell["source"]))
        for names, cell_id in (
            (("unique_object", "parse_extraction", "read_extraction_data", "validate_extraction_split", "messages_for_extraction", "encode_extraction", "field_matches", "score_extractions"), "data-helpers"),
            (("generate_extraction", "evaluate_extraction"), "eval-helpers"),
        ):
            expected = "\n\n".join(functions[name] for name in names)
            self.assertEqual(ast.dump(ast.parse(expected)), ast.dump(ast.parse("".join(cells[cell_id]["source"]))))
        for chunk in functions["experiment"].split("    # STEP ")[1:]:
            number = int(chunk.split(":", 1)[0])
            if number == 1:  # CLI arguments versus editable notebook configuration
                continue
            expected = textwrap.dedent("\n".join(chunk.splitlines()[1:]))
            expected = expected.replace("from qlora_model import QLoRALinear, QwenQLoRA\n", "")
            expected = expected.removesuffix("return RUN_DIR")
            actual = "".join(cells[f"step-{number}"]["source"])
            self.assertEqual(ast.dump(ast.parse(expected)), ast.dump(ast.parse(actual)), number)
        source = (ROOT / "src/qlora_model.py").read_text(encoding="utf-8")
        classes = {node.name: node for node in ast.parse(source).body if isinstance(node, ast.ClassDef)}
        for name, cell_id in (("QLoRALinear", "class-linear"), ("QwenQLoRA", "class-model")):
            self.assertEqual(ast.dump(classes[name]), ast.dump(ast.parse("".join(cells[cell_id]["source"])).body[0]))


if __name__ == "__main__":
    unittest.main()
