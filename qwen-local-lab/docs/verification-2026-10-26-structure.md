# 모델 구조를 보이도록 수정한 기록 — 2026-10-26

## 달라진 파일

| 파일 | 변경 내용 |
|---|---|
| `notebooks/02_finetune_test.ipynb` | 외부 모델·학습 함수 호출을 풀어 쓴 15개 단계. CPU LoRA 예제, 실제 레이어, A·B, 양자화, 학습·변화 확인 |
| `src/train_qlora.py` | 노트북과 같은 코드를 위에서 아래로 읽는 실행 파일. `--toy-only`, `--inspect-only` 추가 |
| `notebooks/01_model_test.ipynb` | 모델 로딩 코드를 직접 표시하고 첫 Decoder 블록을 출력 |
| `src/run.py` | 오프라인 토크나이저 로딩 시 캐시 폴더를 직접 전달 |
| `README.md` | 구조부터 읽는 순서, 새 명령, 실제 검증 범위 반영 |
| `docs/experiment-guide.md` | LoRA가 들어가는 위치, 가중치 저장 형식과 계산 정밀도 설명 |
| `tests/smoke_readable_qlora.py` | 작은 무작위 Qwen으로 노트북의 전체 학습 경로를 실행하는 검증 |
| `docs/verification-2026-10-26-structure.md` | 이 기록 |

## 확인한 환경

- RTX 5060 Ti 8GB
- `qwen-local` 환경의 PyTorch 2.11.0+cu128
- Transformers 4.57.6, PEFT 0.21.2, bitsandbytes 0.50.2
- 기존 Anaconda 기본 환경에서는 OpenMP 중복 초기화 오류가 발생해, 정상 작동하는 `qwen-local` 환경에서 검증했습니다.

## 실제 Qwen3 1.7B 구조 검사

`python src/train_qlora.py --inspect-only --offline` 실행 완료:

- Decoder 블록 28개, hidden_size 2048
- Query 헤드 16개, Key/Value 헤드 8개
- 첫 q_proj: 원본 논리적 크기 2048×2048, Linear4bit, requires_grad=False
- 첫 q_proj의 A: 8×2048, B: 2048×8, 배율 alpha/r=2
- 첫 v_proj의 A: 8×2048, B: 1024×8
- PEFT가 보고한 학습 파라미터 1,605,632개, 전체 대비 약 0.093%
- 직접 계산한 `원본 출력 + B(A(x)) × 배율`과 PEFT 레이어 출력의 일치 검사 통과
- 학습 전 B=0이고 보정값=0임을 확인

일부 Transformers 버전에서 `local_files_only=True`를 지정해도 토크나이저 메타정보 조회가 발생했습니다. 처음 검사는 해당 조회의 네트워크 제한으로 실패했고, 승인 후 재실행했습니다. 이후 오프라인 토크나이저에 실제 캐시 폴더를 전달하도록 수정하여, 샌드박스에서도 위 명령이 외부 조회 없이 통과했습니다. Qwen 토크나이저에는 Mistral 전용 정규식 수정을 적용하지 않습니다.

## 학습 경로 검사

노트북 코드와 Python 코드의 각 구간 AST가 일치하는지 검사했습니다. 작은 무작위 Qwen 모델(Decoder 1개, hidden_size 32)과 기존 로컬 토크나이저로 다음을 실행했습니다.

1. 4비트 모델 로딩 및 A·B 추가
2. 직접 계산한 원본·보정 경로와 PEFT 출력 비교
3. 정답 토큰 마스킹과 학습 전 평가
4. PyTorch 역전파 및 가중치 업데이트 1회
5. 원본 W가 그대로인지, B가 변경됐는지 확인
6. 학습 후 평가와 어댑터 저장
7. 원본 모델과 저장한 어댑터를 다시 불러와 생성 실행

모든 단계가 통과했습니다. **이 검사는 학습 코드의 작동 확인이며, 무작위 모델의 답변 점수는 업무 성능 자료가 아닙니다.** 전체 Qwen3 1.7B로 CS 데이터 미세조정을 완료하거나 성능 향상을 측정한 것은 아닙니다.

검증 결과는 Git 제외 대상인 `output/structure_smoke_*` 아래에 저장됩니다. 이 폴더의 어댑터는 검증용 작은 무작위 모델에만 해당하며, Qwen3 1.7B에 붙여서 사용하지 않습니다.
