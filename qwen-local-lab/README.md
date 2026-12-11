# Qwen 로컬 실험실 — PyTorch

Qwen 공개 모델을 PC에 다운로드해 **답변 테스트 → CS 문의 분류 → 작은 미세조정 → 학습 전후 비교**를 해보는 프로젝트입니다.

**노트북 버전과 Python 파일 버전은 같은 모델·데이터·학습 방식을 사용합니다.** 처음에는 설명이 있는 노트북부터 실행하는 것을 추천합니다.

| 실험 | 노트북 버전 | Python 파일 버전 |
|---|---|---|
| 모델 실행·자유 질문·문의 분류 평가 | [01_model_test.ipynb](notebooks/01_model_test.ipynb) | [src/run.py](src/run.py) |
| QLoRA 클래스·PyTorch 학습·어댑터 저장 | [02_finetune_test.ipynb](notebooks/02_finetune_test.ipynb) | [src/train_qlora.py](src/train_qlora.py) |
| 기존 오답 분석·새 문의에서 학습 전후 비교 | [03_compare_models.ipynb](notebooks/03_compare_models.ipynb) | [src/compare_models.py](src/compare_models.py) |
| 문의에서 주문번호·상품·요청사항 추출 및 학습 | [04_information_extraction.ipynb](notebooks/04_information_extraction.ipynb) | [src/extract_information.py](src/extract_information.py) |

## 이번에 사용하는 모델

- 기본: **Qwen/Qwen3-1.7B**. 다운로드·로컬 실행·미세조정이 가능한 공개 모델입니다.
- 더 작은 실험: **Qwen/Qwen3-0.6B**. 모델 이름만 바꿔 사용할 수 있습니다. 학습한 어댑터는 원본 모델 크기를 바꿔서 사용할 수 없습니다.
- `qwen-flash`는 별도 API 모델 이름입니다. 이 프로젝트가 `qwen-flash`와 동일한 가중치·성능을 재현하는 것은 아닙니다.

확인한 PC는 RTX 5060 Ti 8GB입니다. 다운로드된 Qwen3 1.7B의 **4비트 로딩, LoRA 추가, 원본과 보정 경로의 출력 일치**를 실제로 확인했습니다. 학습·저장·재로딩 경로는 작은 무작위 Qwen 모델로 검증했습니다. 이후 저장된 실제 1.7B의 02 실행 결과도 확인했습니다. 업데이트 2회에서 합성 평가 12건의 정답률은 50% → 50%, 정답 토큰 loss는 약 2.09 → 1.93이었습니다. 실제 업무 성능은 별도 데이터로 확인해야 합니다. 실제 메모리 사용량은 입력 길이와 실행 환경에 따라 달라집니다.

## 무엇이 PyTorch인가요?

| 도구 | 역할 |
|---|---|
| **PyTorch** | GPU 계산, DataLoader, 손실 계산, 역전파, AdamW 가중치 업데이트 |
| Transformers | Qwen 모델 구조·가중치·토크나이저 불러오기 |
| 직접 작성한 `QLoRALinear` / `QwenQLoRA` | LoRA 구조 정의, Qwen에 연결, A·B 저장·복원 |
| PEFT | 이전에 저장한 PEFT 형식 어댑터를 읽을 때 사용 |
| bitsandbytes | 원본 모델을 4비트로 읽어 GPU 메모리 절약 |

학습 노트북에는 `loss → backward → optimizer.step` 흐름이 보이는 실제 학습 루프가 들어 있습니다. 자세한 용어와 데이터 작성법은 [실험 안내](docs/experiment-guide.md)를 참고하세요.

## 모델 구조를 읽는 순서

**[src/qlora_model.py](src/qlora_model.py)의 두 클래스부터 보세요.** 02번 노트북에도 같은 클래스 정의가 그대로 들어 있습니다.

| 클래스 / 메서드 | 확인할 내용 |
|---|---|
| `QLoRALinear.__init__()` | 원본 `base_layer`, 학습할 `lora_A`·`lora_B`, dropout과 배율 |
| `QLoRALinear.forward()` | `원본(x) + B(A(dropout(x))) × alpha/r` 계산 |
| `QwenQLoRA.__init__()` | 원본 Qwen 고정 → q_proj·v_proj를 `QLoRALinear`로 교체 |
| `QwenQLoRA.forward()` | Qwen을 호출하고 교체한 레이어를 통과하여 loss 계산 |

그다음 [src/train_qlora.py](src/train_qlora.py)의 `model = QwenQLoRA(...)`와 `loss.backward()`를 읽으면 됩니다. 클래스가 실제 학습에 사용되며, 노트북은 2번 셀에 한 층, 7번 셀에 전체 모델을 정의합니다. 저장·복원 메서드는 모델 클래스의 아래쪽에 모았습니다.

CPU 예제는 FP32 원본을 넣은 LoRA입니다. 실제 Qwen 실험은 NF4 `Linear4bit` 원본을 같은 클래스에 넣는 QLoRA입니다. Qwen의 Decoder·Attention 자체는 Transformers 구현을 사용합니다.

파일 목록과 실제로 확인한 범위는 [작성·검증 기록](docs/verification-2026-10-26.md)에 정리했습니다.

현재 클래스 구현과 실행 검증은 [클래스 변경 기록](docs/verification-2026-10-26-classes.md)에 정리했습니다. 이전 단계는 [구조 실험 기록](docs/verification-2026-10-26-structure.md)에 남아 있습니다.

## 1. 환경 준비 — 처음 한 번

**Anaconda Prompt**를 열고 다음을 실행합니다. 기존 작업 환경과 충돌하지 않도록 별도 환경을 만듭니다.

```powershell
cd <tinkering 경로>\qwen-local-lab
conda create -n qwen-local python=3.11 -y
conda activate qwen-local
python -m pip install "torch>=2.7,<3" --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements.txt
python -m ipykernel install --user --name qwen-local --display-name "Python (qwen-local)"
```

RTX 50 시리즈 지원을 고려해 CUDA 12.8용 PyTorch를 사용합니다. 여기서 설치하는 PyTorch 패키지에는 실행에 필요한 CUDA 라이브러리가 포함됩니다. NVIDIA 드라이버는 별도로 설치되어 있어야 합니다.

GPU 확인:

```powershell
python -c "import torch; print(torch.__version__); print('CUDA:', torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'GPU 확인 필요')"
```

`CUDA: True`와 GPU 이름이 나와야 합니다. 다음에 다시 시작할 때는 환경 생성·설치를 반복하지 않고 `conda activate qwen-local`만 실행합니다.

## 2. 노트북으로 실행 — 처음 해보는 경우 추천

```powershell
python -m jupyterlab
```

1. `notebooks/01_model_test.ipynb`를 엽니다.
2. 커널을 **Python (qwen-local)**로 선택합니다.
3. 위에서 아래로 `Shift+Enter`를 눌러 실행합니다.
4. 마지막 메모리 정리 셀 실행 후 커널을 종료합니다.
5. `notebooks/02_finetune_test.ipynb`를 열어 같은 순서로 실행합니다.

학습 노트북의 기본 `MAX_STEPS = 2`는 가중치를 두 번만 업데이트하는 짧은 실행입니다. 전체 예제를 학습하려면 **커널 재시작 후** `MAX_STEPS = None`으로 바꿉니다. 학습 셀만 다시 실행하면 이전 학습 결과에 추가로 학습하게 됩니다.

첫 모델 로딩 때 Hugging Face에서 원본 모델 파일을 다운로드합니다. 1.7B 원본 가중치는 약 4.1GB이며, 패키지·캐시·학습 결과를 위한 디스크 여유도 필요합니다. 기본 모델 캐시는 `models/huggingface`입니다. 이미 `HF_HOME`을 설정했다면 그 경로를 사용합니다.

## 3. Python 파일로 실행

아래 명령은 프로젝트 폴더에서 실행합니다. 데이터 확인은 PyTorch 설치 없이도 가능합니다.

**모델 다운로드 없이 작은 LoRA 구조부터 확인:**

```powershell
python src/train_qlora.py --toy-only
```

**실제 Qwen 레이어·A·B 행렬만 확인하고 종료:**

```powershell
python src/train_qlora.py --inspect-only
```

모델을 이미 받았다면 `--offline`을 붙여 캐시만 사용할 수 있습니다. 구조 확인은 학습을 진행하지 않습니다. 노트북에서는 1~8번까지 실행하면 같은 내용을 볼 수 있습니다.

```powershell
python src/validate_data.py
```

**모델에 질문하기:**

```powershell
python src/run.py --prompt "CRM과 CS의 차이를 짧게 설명해줘."
python src/run.py --prompt "배송 조회가 멈춰 있어요." --classify
```

**학습 전 분류 점수 기록:**

```powershell
python src/run.py --evaluate
```

**가중치 업데이트 2회만 시험:**

```powershell
python src/train_qlora.py --max-steps 2
```

**학습 데이터를 두 번 반복:**

```powershell
python src/train_qlora.py --epochs 2
```

**저장한 어댑터로 학습 후 평가:**

학습 완료 시 출력되는 평가 명령을 그대로 실행하면 됩니다. 직접 입력할 경우 아래 경로를 실제 생성된 `adapter` 폴더로 바꾸세요.

```powershell
python src/run.py --evaluate --adapter "output\qlora_실행시각\adapter"
```

0.6B로 바꿀 때는 모델 실행·학습·학습 후 평가 모두에 `--model Qwen/Qwen3-0.6B`를 넣습니다. 다운로드를 마친 모델만 사용하려면 `--offline`을 추가합니다.

## 4. 02를 완료했다면 — 학습 효과 비교

[03_compare_models.ipynb](notebooks/03_compare_models.ipynb)를 엽니다.

1. `ADAPTER_DIR=None`으로 최신 02 실행을 자동 선택합니다. 출력된 어댑터 경로와 실제 업데이트 횟수를 확인하세요. 특정 실행을 비교하려면 경로를 직접 지정합니다.
2. **2번 단계까지** 실행하여 기존 결과의 정답·오답·분류별 성적을 읽습니다. 여기까지는 GPU가 필요 없습니다.
3. 01·02 노트북 커널을 종료하고, 3번 이후를 실행합니다. 02를 다시 학습했다면 03도 커널 재시작 후 위에서부터 실행합니다.
4. 기존 12건과 새 합성 문의 24건에서 원본/학습 후 결과를 비교합니다.

새 문의는 간접 표현, 오탈자, 배경 설명, 취소와 반품의 구분 등을 포함합니다. 두 모델은 같은 원본 객체·분류 지시문·정밀도·greedy 생성 조건을 사용하며, 어댑터 유무만 바꾸어 비교합니다. 결과는 `output/comparison_실행시각/`에 저장합니다.

```powershell
# GPU 없이 02의 저장된 결과만 분석
python src/compare_models.py --report-only

# 원본과 학습한 모델을 기존/새 문의에서 비교
python src/compare_models.py

# 연결 확인용으로 각 데이터 묶음의 앞 2건만 실행
python src/compare_models.py --limit 2
```

Python 버전은 output 바로 아래의 최신 `qlora_*` 실행을 기본으로 선택합니다. 직접 선택하려면 `--adapter "output/qlora_실행시각/adapter"`를 지정합니다. 다운로드 없이 캐시를 사용하며 필요할 때만 `--allow-download`를 붙입니다.

원본부터 충분히 잘한다면 추가 학습 없이 활용하는 선택도 가능합니다. 두 모델이 모두 틀리는 유형은 분류 기준과 정답부터 검수하세요. 더 학습해 보고 싶다면 02를 커널 재시작부터 실행하고 `MAX_STEPS=None`으로 바꾸어 새로운 어댑터를 저장한 뒤 비교합니다. 현재 24건·2 epoch·누적 4건에서는 12회 업데이트입니다.

학습에 활용한 평가 문의는 이후 독립 시험용으로 쓸 수 없습니다. 최종 확인용 실제 문의는 별도로 남겨 둡니다. 이번 구현과 확인 범위는 [03 검증 기록](docs/verification-2026-10-26-comparison.md)에 정리했습니다.

## 5. 정보 추출 — 분류 다음 실험

[04_information_extraction.ipynb](notebooks/04_information_extraction.ipynb)는 문의에서 다음 JSON을 생성합니다.

```json
{"order_id":"A123","product":"머그컵","request":"깨진 것만 교환해주세요"}
```

없는 정보는 `null`, 요청사항은 원문 구절 그대로 추출합니다. 여러 주문이나 상품 중 하나를 특정할 수 없을 때도 해당 필드를 `null`로 둡니다. 현재 문의 대상과 배경 설명을 구별하는 예제도 포함했습니다.

- 가상 데이터: `data/extraction_train.jsonl` 32건, `data/extraction_eval.jsonl` 16건.
- 원본 Qwen에서 새 A·B를 만들어 **학습 전 평가 → PyTorch 학습 → 같은 문의로 재평가 → 저장·복원**합니다.
- `QLoRALinear`와 `QwenQLoRA`의 클래스 정의가 노트북에 들어 있으며 Python 파일은 기존 `src/qlora_model.py`의 같은 클래스를 사용합니다.
- 기본값은 `EPOCHS=3`, `MAX_STEPS=None`, 누적 4건으로 **24회 업데이트**입니다. 원본만 시험하려면 `DO_TRAIN=False`, 짧은 연결 확인은 `MAX_STEPS=2`로 바꿉니다.
- 설정 셀의 `FREE_TEXT`로 직접 문의를 넣습니다. 8번 단계는 메모리 정리 전까지 여러 번 실행할 수 있습니다.

프로젝트 폴더의 `qwen-local` 환경에서 실행:

```powershell
# GPU 없이 데이터만 검사
python src/extract_information.py --validate-only

# 원본 모델의 추출 능력만 평가
python src/extract_information.py --baseline-only

# 두 번 업데이트해 전체 흐름 확인
python src/extract_information.py --max-steps 2

# 전체 학습 3회 반복 후 전후 비교
python src/extract_information.py --epochs 3
```

기본은 로컬 캐시만 사용합니다. 모델이 없다면 `--allow-download`를 붙입니다. 다른 데이터를 쓰려면 `--train-data`, `--eval-data`로 JSONL 경로를 지정합니다. 이전 GPU 모델을 사용하던 노트북 커널을 종료한 뒤 실행하세요.

결과는 `output/extraction_실행시각/`에 저장합니다. `metrics.json`에서 세 필드 전체 정답률, 필드별 정확도, JSON 준수율, 실제 값 추출 정확도, null 처리 정확도를 확인하세요. `results_before.json`과 `results_after.json`에는 원문·정답·생성 결과·틀린 필드가 들어 있습니다. 학습 시 `adapter/`에 추출용 A·B를 저장하고 `reload_check.json`으로 복원 후 같은 문의의 응답을 확인합니다.

`null_fill_rate`는 null 대상에 값을 넣은 비율입니다. 형식 오류는 이 비율의 값 채움으로 세지 않으므로 JSON 준수율과 함께 봅니다. 공백과 요청 끝 문장부호는 무시하지만, 같은 의미의 다른 표현까지 자동으로 정답 처리하지는 않습니다. 세부 결과를 함께 읽으세요.

추출용 어댑터는 분류용 03 노트북과 다른 작업입니다. 추출 평가는 04에서 진행합니다. 평가 예제를 보며 수정했다면 최종 확인에는 새로운 문의를 사용하세요. [작성·검증 기록](docs/verification-2026-10-29-extraction.md)에 실행 범위를 기록했습니다.

## 실험 결과 읽기

| 파일 | 의미 |
|---|---|
| `output/evaluation_날짜_시각/summary.json` | 분류 정확도, JSON 형식 준수율, 모델·데이터 정보 |
| `output/evaluation_날짜_시각/results.json` | 문의별 실제 응답과 정답 비교 |
| `output/qlora_날짜_시각/adapter/` | `adapter.safetensors`의 A·B와 `qlora_config.json` 설정. 같은 원본 Qwen과 함께 로드 |
| `output/qlora_날짜_시각/history.json` | 학습 중 loss 기록 |
| `output/qlora_날짜_시각/metrics.json` | 학습 전후 loss·분류 정확도와 원본 W·A·B 변화 기록 |
| `output/qlora_날짜_시각/run_config.json` | 모델·학습 설정·패키지 버전·데이터 해시 |

새 어댑터는 이 프로젝트의 `QwenQLoRA` 클래스용 형식입니다. `src/run.py --adapter`는 새 형식과 기존 PEFT 형식을 모두 읽습니다. 새 형식을 다른 도구의 `PeftModel.from_pretrained()`로 직접 읽을 수는 없습니다.

시간은 한국 시간 기준입니다. 매번 새 폴더를 만들어 저장합니다. 샘플은 **가상 학습 문의 24건 + 별도 평가 문의 12건**입니다. 작은 예제로 절차를 익히는 목적이며, 짧게 학습하면 점수가 그대로이거나 낮아질 수 있습니다. 평가 문제를 보고 설정을 계속 바꿨다면 최종 확인에는 새로운 시험 데이터를 사용하세요.

## 문제 해결

- **`ModuleNotFoundError`**: `qwen-local` 환경에 패키지를 설치했는지, 노트북 커널도 같은 환경인지 확인합니다.
- **CUDA가 False**: NVIDIA용 PyTorch 설치 명령과 드라이버를 확인합니다.
- **`no kernel image is available`**: GPU를 지원하지 않는 PyTorch/CUDA 조합일 수 있습니다. README의 CUDA 12.8 설치를 확인합니다.
- **GPU 메모리 부족**: 다른 노트북 커널·모델 실행 프로그램을 종료합니다. 계속 부족하면 0.6B 모델로 바꿉니다. 입력 길이를 줄일 때 정답까지 잘리지 않도록 데이터 검증 결과를 확인합니다.
- **입력 토큰 한도 초과**: 해당 문의를 짧게 정리합니다. 코드는 정답을 조용히 잘라서 학습하지 않고 오류로 알려줍니다.
- **Windows에서 bitsandbytes/CUDA 로딩 실패**: [공식 설치 문서](https://huggingface.co/docs/bitsandbytes/installation)의 지원 조합을 확인합니다. Windows x64용 CUDA 12.8 패키지는 Blackwell 지원 대상을 포함합니다.
- **`OMP: Error #15`**: 기존 Anaconda 기본 환경에서 OpenMP 라이브러리가 충돌할 수 있습니다. 이 프로젝트의 `qwen-local` 환경과 커널을 선택하세요.

## 폴더

```text
qwen-local-lab/
├─ README.md
├─ requirements.txt
├─ notebooks/                # 설명과 셀별 실행
│  ├─ 01_model_test.ipynb
│  ├─ 02_finetune_test.ipynb
│  ├─ 03_compare_models.ipynb
│  └─ 04_information_extraction.ipynb
├─ src/                      # 같은 실험의 Python 파일 버전
│  ├─ run.py
│  ├─ train_qlora.py         # 학습 실행
│  ├─ qlora_model.py         # QLoRALinear / QwenQLoRA 클래스
│  ├─ compare_models.py      # 같은 조건에서 원본/어댑터 비교
│  ├─ extract_information.py # 주문번호·상품·요청사항 추출 및 학습
│  ├─ common.py
│  └─ validate_data.py
├─ data/                     # 가상 학습·평가 예제
├─ docs/                     # 용어 설명·검증 기록
├─ tests/                    # 데이터·평가·정답 마스킹 검증
├─ models/                   # 실행 시 생성, Git 제외
└─ output/                   # 실행 시 생성, Git 제외
```

실제 업무 데이터는 Git 제외 대상인 `data/private/`에 두고 `--train`, `--eval`, `--data`로 지정할 수 있습니다. 노트북의 실행 결과는 저장소에 올리기 전에 지웁니다.

## 참고한 공식 자료

- [Qwen3-1.7B 모델과 다운로드](https://huggingface.co/Qwen/Qwen3-1.7B)
- [Qwen3 미세조정 안내](https://github.com/QwenLM/Qwen3#finetuning)
- [Hugging Face PEFT의 4비트 LoRA 학습](https://huggingface.co/docs/peft/developer_guides/quantization)
- [PyTorch AMP 학습 예제](https://docs.pytorch.org/docs/stable/notes/amp_examples.html)
- [qwen-flash API 모델 정보](https://help.aliyun.com/en/model-studio/qwen-flash)

