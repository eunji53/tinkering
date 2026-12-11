"""04 전체 셀을 작은 무작위 Qwen으로 검증. 추출 성능을 측정하는 테스트는 아닙니다.

로컬 Qwen 토크나이저 캐시와 BF16 NVIDIA GPU 필요. 다운로드하지 않습니다.
"""

import gc
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("HF_HOME", str(ROOT / "models/huggingface"))
sys.path.insert(0, str(ROOT / "src"))


def main():
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer, Qwen3Config, Qwen3ForCausalLM
    from qlora_model import QwenQLoRA

    snapshot = snapshot_download("Qwen/Qwen3-1.7B", local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True, fix_mistral_regex=False)
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d_%H%M%S_%f")
    fixture = ROOT / "output" / f"extraction_smoke_{stamp}"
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
    for split, count in (("train", 5), ("eval", 2)):
        lines = (ROOT / "data" / f"extraction_{split}.jsonl").read_text(encoding="utf-8").splitlines()
        (fixture / f"{split}.jsonl").write_text("\n".join(lines[:count]) + "\n", encoding="utf-8")

    notebook = json.loads((ROOT / "notebooks/04_information_extraction.ipynb").read_text(encoding="utf-8"))
    namespace = {"__name__": "__main__"}
    for cell in notebook["cells"]:
        if cell["cell_type"] != "code":
            continue
        print("실행:", cell["id"], flush=True)
        exec(compile("".join(cell["source"]), cell["id"], "exec"), namespace)
        if cell["id"] == "step-1":
            namespace.update(
                MODEL_NAME=str(tiny_path), OUTPUT_ROOT=fixture, ALLOW_DOWNLOAD=False,
                TRAIN_PATH=fixture / "train.jsonl", EVAL_PATH=fixture / "eval.jsonl",
                EPOCHS=1, MAX_STEPS=None, MAX_NEW_TOKENS=8,
            )
            namespace["train_rows"] = namespace["read_extraction_data"](namespace["TRAIN_PATH"])
            namespace["eval_rows"] = namespace["read_extraction_data"](namespace["EVAL_PATH"])
        if cell["id"] == "step-9":
            expected_weights = namespace["model"].adapter_state_dict()
            check_ids = torch.tensor(namespace["encoded_eval"][0]["input_ids"][:32], device="cuda").unsqueeze(0)
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
                expected_logits = namespace["model"](input_ids=check_ids, use_cache=False).logits.cpu()

    assert namespace["update_count"] == 2, "5건을 누적 4건으로 처리하면 2회 업데이트"
    assert namespace["W_unchanged"] and namespace["A_change"] > 0 and namespace["B_change"] > 0
    output = namespace["RUN_DIR"]
    assert json.loads((output / "reload_check.json").read_text(encoding="utf-8"))["same_answer"]
    base = AutoModelForCausalLM.from_pretrained(
        str(tiny_path), quantization_config=namespace["quantization_config"],
        torch_dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa", local_files_only=True,
    )
    restored = QwenQLoRA.from_adapter(base, output / "adapter")
    actual_weights = restored.adapter_state_dict()
    assert actual_weights.keys() == expected_weights.keys()
    assert all(torch.equal(expected_weights[key], actual_weights[key]) for key in expected_weights)
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        actual_logits = restored(input_ids=check_ids, use_cache=False).logits.cpu()
    torch.testing.assert_close(actual_logits, expected_logits, rtol=1e-4, atol=1e-4)
    del base, restored, check_ids
    gc.collect()
    torch.cuda.empty_cache()
    print("PASS: 04 전체 셀, NF4 학습, 마지막 불완전 누적 묶음, W 고정, A·B 변경, 저장/복원 가중치·logits 일치")
    print("산출물:", output)


if __name__ == "__main__":
    main()
