"""03 노트북 전체를 기존 소형 검증 모델로 실행합니다. 업무 성능 평가는 아닙니다.

먼저 smoke_readable_qlora.py로 소형 모델/어댑터를 생성해야 합니다.
실제 사용자 어댑터를 학습하거나 변경하지 않습니다.
"""

import ast
import json
import textwrap
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    notebook = json.loads((ROOT / "notebooks/03_compare_models.ipynb").read_text(encoding="utf-8"))
    source = (ROOT / "src/compare_models.py").read_text(encoding="utf-8")
    functions = {node.name: ast.get_source_segment(source, node)
                 for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}
    # 중복된 구현이 달라지는 일을 막기 위해 노트북과 Python 함수 본문을 대조합니다.
    cells = {cell["id"]: cell for cell in notebook["cells"]}
    helpers = "\n\n\n".join(functions[name] for name in ("compare_results", "show_comparison", "evaluate_questions"))
    assert ast.dump(ast.parse(helpers)) == ast.dump(ast.parse("".join(cells["helpers"]["source"])))
    for chunk in functions["experiment"].split("    # STEP ")[1:]:
        number = int(chunk.split(":", 1)[0])
        expected = textwrap.dedent("\n".join(chunk.splitlines()[1:]))
        expected = expected.replace("if report_only:\n    return output_dir\n", "")
        if expected.rstrip().endswith("return output_dir"):
            expected = expected.rstrip()[:-len("return output_dir")]
        actual = "".join(cells[f"step-{number}"]["source"])
        assert ast.dump(ast.parse(expected)) == ast.dump(ast.parse(actual)), number

    candidates = sorted(ROOT.glob("output/structure_smoke_*/output/qlora_*/adapter/qlora_config.json"))
    if not candidates:
        raise FileNotFoundError("smoke_readable_qlora.py를 먼저 실행하세요.")
    adapter = candidates[-1].parent
    fixture = adapter.parents[2]
    def smoke_output_dir(purpose):
        path = fixture / f"{purpose}_smoke_{datetime.now():%Y%m%d_%H%M%S_%f}"
        path.mkdir()
        return path

    namespace = {"__name__": "__main__"}
    for cell in notebook["cells"]:
        if cell["cell_type"] != "code":
            continue
        assert cell["outputs"] == [] and cell["execution_count"] is None
        if cell["id"] == "step-1":
            namespace.update(
                adapter_dir=adapter, train_path=fixture / "train.jsonl",
                eval_path=fixture / "eval.jsonl", limit=1, new_output_dir=smoke_output_dir,
            )
        print("Execute:", cell["id"], flush=True)
        exec(compile("".join(cell["source"]), cell["id"], "exec"), namespace)
    output = namespace["output_dir"]
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert set(summary) == {"existing_eval", "challenge"}
    assert all(item["total"] == 1 for item in summary.values())
    for name in summary:
        comparisons = json.loads((output / f"{name}_comparison.json").read_text(encoding="utf-8"))
        assert len(comparisons) == 1
        assert sum(summary[name]["transitions"].values()) == 1
    print("PASS: notebook/script parity, base evaluation, adapter evaluation, matched results, saved output")
    print("Tiny random model output:", output)


if __name__ == "__main__":
    main()
