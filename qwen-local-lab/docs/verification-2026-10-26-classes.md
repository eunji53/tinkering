# QLoRA 클래스 변경·검증 — 2026-10-26

## 요청과 변경

모델 구조를 출력하는 방식에서, PyTorch `nn.Module`의 `__init__()`과 `forward()`로 구조를 직접 정의하는 방식으로 바꿨습니다.

- `QLoRALinear`: 고정된 원본 레이어, 학습할 A·B, dropout, alpha/r 배율을 정의합니다. forward는 두 경로의 출력을 더합니다.
- `QwenQLoRA`: 다운로드한 Qwen3를 보관하고 Attention의 지정한 레이어를 실제 `QLoRALinear` 객체로 교체합니다.
- 실제 학습·평가·저장·복원에 위 클래스를 사용합니다. Qwen의 Attention·MLP 본체는 Transformers 구현입니다.
- 노트북에는 클래스 전체 정의를 넣었습니다. Python 버전은 `src/qlora_model.py`에 정의하고 `src/train_qlora.py`에서 사용합니다.

## 변경 파일

| 파일 | 변경 내용 |
|---|---|
| `src/qlora_model.py` | 두 모델 클래스, A·B 저장·복원 메서드 추가 |
| `src/train_qlora.py` | 클래스 객체를 생성하여 CPU 예제·QLoRA 학습·복원에 사용 |
| `notebooks/02_finetune_test.ipynb` | 2번에 QLoRALinear, 7번에 QwenQLoRA 클래스 정의를 직접 포함 |
| `src/run.py` | 새 클래스용 어댑터 읽기 추가, 기존 PEFT 형식 읽기 유지 |
| `tests/smoke_readable_qlora.py` | 클래스와 노트북 소스 일치, 역전파, 실제 4비트 학습, 저장·복원 출력 검증 |
| `README.md` | 클래스 중심 읽는 순서·파일 역할·어댑터 형식 안내 |
| `docs/experiment-guide.md` | 두 클래스의 구성과 호출 흐름 설명 |
| `docs/verification-2026-10-26-classes.md` | 이번 변경 및 실제 확인 범위 기록 |

## 실행 환경

- Python: `%USERPROFILE%/anaconda3/envs/qwen-local/python.exe`
- GPU: RTX 5060 Ti 8GB
- torch 2.11.0+cu128, transformers 4.57.6, bitsandbytes 0.50.2
- 기존 다운로드 캐시 사용. 새 모델 다운로드 없음.

## 실제 확인 결과

### 1. CPU 클래스 예제

`python src/train_qlora.py --toy-only` 종료 코드 0.

- 원본 W 고정, B 업데이트 확인.
- 첫 단계 A의 기울기 0, B의 기울기는 0이 아님.
- 다음 단계 A의 기울기도 발생.
- 별도 검증에서 원본 W를 고정해도 입력 x로의 역전파는 유지되는지 확인. 원본 경로를 no_grad/detach로 끊으면 이 검증이 실패합니다.

### 2. 작은 무작위 Qwen3로 학습·저장·재로딩

`python tests/smoke_readable_qlora.py` 종료 코드 0.

- Python 모델 클래스와 노트북 클래스의 AST 일치.
- 클래스 import를 펼친 Python 실행 코드와 모든 노트북 코드 구간의 AST 일치.
- NF4 4비트 로딩, QLoRALinear 교체, 두 문의의 기울기를 모아 1회 업데이트.
- 원본 가중치 유지, B 변화량 약 0.0001 확인.
- B 업데이트 후에도 클래스 출력이 원본 + 보정값의 직접 계산과 일치.
- 노트북의 저장·복원 경로 실행 완료.
- `src/run.py`의 새 어댑터 로딩 경로에서도 저장 전후 A·B가 정확히 일치.
- 같은 입력의 저장 전후 logits 일치 확인(rtol=1e-4, atol=1e-4).

검증용 산출물: `output/structure_smoke_20261026_143240_618211/`.
이 모델은 무작위 초기화한 작은 검증용 모델로, CS 분류 성능을 측정한 결과가 아닙니다.

### 3. 실제 Qwen3-1.7B 클래스 연결

`python src/train_qlora.py --inspect-only --offline` 종료 코드 0.

- 실제 q_proj가 QLoRALinear 객체이며 원본은 Linear4bit / uint8 / requires_grad=False.
- 첫 q_proj의 A 크기 [8, 2048], B 크기 [2048, 8], 배율 2.
- 학습 가능한 A·B 파라미터 1,605,632개.
- 클래스 forward 출력과 두 경로의 직접 계산 결과 일치.
- 로그: `output/class_inspect_20261026.log`.

이번 변경에서 전체 1.7B 모델의 CS 학습 성능은 측정하지 않았습니다.

## 사용법

프로젝트 폴더에서 qwen-local 환경으로 실행합니다.

```powershell
python src/train_qlora.py --toy-only
python src/train_qlora.py --inspect-only --offline
python src/train_qlora.py --max-steps 2 --offline
```

모델 구조는 `src/qlora_model.py`의 QLoRALinear → QwenQLoRA 순서로 읽습니다. 노트북은 `02_finetune_test.ipynb`를 위에서 아래로 실행합니다.

새 어댑터는 `qlora_config.json`과 `adapter.safetensors`로 저장되는 이 프로젝트의 클래스용 형식입니다. 새 형식은 QwenQLoRA.from_adapter 또는 src/run.py로 읽습니다. 기존 PEFT 어댑터도 src/run.py의 기존 분기로 읽을 수 있습니다.
