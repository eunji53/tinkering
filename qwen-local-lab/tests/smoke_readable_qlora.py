"""노트북 학습 경로를 작은 무작위 Qwen 모델로 확인합니다. 성능 평가는 아닙니다.

qwen-local 환경에서 실행. 기존 Qwen 토크나이저 캐시와 NVIDIA GPU가 필요합니다.
다운로드하지 않으며, 검증 산출물은 output/structure_smoke_날짜_시각 아래에만 저장합니다.
"""

import ast
import json
import os
import sys
import gc
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "huggingface"))
sys.path.insert(0, str(ROOT / "src"))

import torch
from huggingface_hub import snapshot_download
from transformers import AutoTokenizer, Qwen3Config, Qwen3ForCausalLM


def main():
    notebook = json.loads((ROOT / "notebooks/02_finetune_test.ipynb").read_text(encoding="utf-8-sig"))
    script = ast.parse((ROOT / "src/train_qlora.py").read_text(encoding="utf-8-sig"))
    model_tree = ast.parse((ROOT / "src/qlora_model.py").read_text(encoding="utf-8"))
    definitions = {node.name: node for node in model_tree.body if isinstance(node, ast.ClassDef)}
    expanded = []
    for node in script.body:
        if isinstance(node, ast.ImportFrom) and node.module == "qlora_model":
            expanded.extend(definitions[item.name] for item in node.names)
        else:
            expanded.append(node)
    script_nodes = [ast.dump(node) for node in expanded]
    code_cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
    for cell in code_cells:
        source = "".join(cell["source"])
        nodes = [ast.dump(node) for node in ast.parse(source).body]
        assert any(script_nodes[i:i + len(nodes)] == nodes for i in range(len(script_nodes))), cell["id"]
        assert cell["outputs"] == [] and cell["execution_count"] is None
    print("노트북과 Python 버전의 모든 코드 구간 일치")

    # 원본 경로를 no_grad/detach로 끊으면 실패하는 역전파 검증입니다.
    from qlora_model import QLoRALinear
    layer = QLoRALinear(torch.nn.Linear(8, 6, bias=False), r=2, alpha=4, dropout=0)
    inputs = torch.randn(3, 8, requires_grad=True)
    layer(inputs).sum().backward()
    expected_grad = layer.base_layer.weight.sum(dim=0).expand_as(inputs)
    torch.testing.assert_close(inputs.grad, expected_grad)
    assert layer.base_layer.weight.grad is None
    assert layer.lora_A.weight.grad.count_nonzero() == 0
    assert layer.lora_B.weight.grad.norm() > 0
    print("클래스 검증: 원본 고정, 입력 역전파 유지, A/B 초기 기울기 확인")

    snapshot = snapshot_download("Qwen/Qwen3-1.7B", local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True, fix_mistral_regex=False)
    fixture = ROOT / "output" / ("structure_smoke_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    tiny_path = fixture / "tiny_random_qwen"
    tiny_path.mkdir(parents=True)
    torch.manual_seed(42)
    tiny = Qwen3ForCausalLM(Qwen3Config(
        vocab_size=len(tokenizer), hidden_size=32, intermediate_size=64,
        num_hidden_layers=1, num_attention_heads=4, num_key_value_heads=2,
        head_dim=8, max_position_embeddings=4096, tie_word_embeddings=True,
        bos_token_id=tokenizer.bos_token_id, eos_token_id=tokenizer.eos_token_id,
        pad_token_id=tokenizer.eos_token_id,
    ))
    tiny.save_pretrained(tiny_path)
    tokenizer.save_pretrained(tiny_path)
    del tiny, tokenizer

    for split, count in (("train", 2), ("eval", 1)):
        lines = (ROOT / "data" / f"{split}.jsonl").read_text(encoding="utf-8-sig").splitlines()
        (fixture / f"{split}.jsonl").write_text("\n".join(lines[:count]) + "\n", encoding="utf-8")

    namespace = {"__name__": "__main__", "__file__": str(ROOT / "src/train_qlora.py")}
    for cell in code_cells:
        if cell["id"] == "code-5":
            namespace.update(
                ROOT=fixture, MODEL_NAME=str(tiny_path), OFFLINE=True,
                TRAIN_PATH=fixture / "train.jsonl", EVAL_PATH=fixture / "eval.jsonl",
                EPOCHS=1, MAX_STEPS=1, ACCUMULATION_STEPS=2,
            )
        if cell["id"] == "code-14":
            # B가 실제로 업데이트된 후에도 두 경로를 더하는지 확인합니다.
            current = namespace["model"]
            current.eval()
            q = namespace["q_layer"]
            x = namespace["probe_x"]
            with torch.inference_mode():
                original = q.base_layer(x)
                correction = q.lora_B(q.lora_A(x.float())) * q.scale
                torch.testing.assert_close(q(x), (original + correction).to(original.dtype))
                check_ids = namespace["encoded"]["eval"][0]["input_ids"][:24].unsqueeze(0).to("cuda")
                expected_logits = current(input_ids=check_ids, use_cache=False).logits.cpu()
            expected_weights = current.adapter_state_dict()
            del current, q, x, original, correction
        print("실행:", cell["id"])
        exec(compile("".join(cell["source"]), cell["id"], "exec"), namespace)
    assert namespace["update_count"] == 1
    assert namespace["W_unchanged"] and namespace["B_change"] > 0
    assert (namespace["RUN_DIR"] / "adapter" / "qlora_config.json").exists()
    # 실제 Python 추론 진입점에서도 새 어댑터를 읽고 같은 출력을 내야 합니다.
    from run import load_model
    restored, _ = load_model(str(tiny_path), namespace["RUN_DIR"] / "adapter", offline=True)
    restored_weights = restored.adapter_state_dict()
    assert restored_weights.keys() == expected_weights.keys()
    assert all(torch.equal(expected_weights[name], restored_weights[name]) for name in expected_weights)
    with torch.inference_mode():
        actual_logits = restored(input_ids=check_ids, use_cache=False).logits.cpu()
    torch.testing.assert_close(actual_logits, expected_logits, rtol=1e-4, atol=1e-4)
    del restored, check_ids
    gc.collect()
    torch.cuda.empty_cache()
    print("검증 통과: 클래스 역전파, NF4 학습, 원본 고정, 저장/복원 A·B 및 logits 일치, run.py 호환")
    print("무작위 소형 모델 검증 산출물:", fixture)


if __name__ == "__main__":
    main()
