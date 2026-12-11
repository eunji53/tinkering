# 작성 및 검증 기록 — 2026-10-26

## 작성한 파일

| 파일 | 내용 |
|---|---|
| `README.md` | 환경 설치, 노트북·Python 실행 순서, 결과 해석 |
| `requirements.txt` | PyTorch 및 모델 실행·QLoRA·노트북 패키지 |
| `.gitignore` | 모델 가중치·결과·개인 데이터의 Git 제외 |
| `notebooks/01_model_test.ipynb` | 환경 확인, 토큰 보기, 자유 질문, 분류, 가상 CRM 테스트 |
| `notebooks/02_finetune_test.ipynb` | 데이터 확인, 학습 전후 평가, PyTorch 학습 루프, 저장·재로딩 |
| `src/run.py` | 모델 로딩, 응답 생성, 분류 평가의 Python 버전 |
| `src/train_qlora.py` | DataLoader·AdamW를 사용하는 PyTorch QLoRA 학습 버전 |
| `src/common.py` | 분류 규칙, JSONL 검증, 정답 토큰 마스킹, 출력 저장 |
| `src/validate_data.py` | 다운로드 없이 실행하는 데이터 점검 |
| `data/train.jsonl` | 가상 학습 문의 24건 |
| `data/eval.jsonl` | 별도 가상 평가 문의 12건 |
| `tests/test_data_and_training_inputs.py` | 데이터 누수·출력 형식·정답 마스킹 검증 |
| `docs/experiment-guide.md` | 용어 설명, 데이터 추가 방법, 실험 순서 |
| `docs/verification-2026-10-26.md` | 이 검증 기록 |

## 실행한 검증

- 학습 24건과 평가 12건의 JSONL 형식·허용 분류·중복·학습/평가 분리 확인: 통과
- 자동 테스트 6건: 통과
- Python 파일 5개의 문법 검사: 통과
- 노트북 2개의 nbformat 스키마 검사 및 모든 코드 셀 문법 검사: 통과
- 두 노트북의 실행 결과가 비어 있고 실행 횟수가 초기화되어 있는지 확인: 통과
- 학습 노트북과 Python 파일의 `train_model` 함수 AST 일치 확인: 통과
- 두 Python 실행 파일의 `--help`: 정상 출력
- 모델·출력·개인 데이터 경로의 Git 제외 확인: 통과

기존 Anaconda Python 3.13.9로 모델을 필요로 하지 않는 검사를 수행했습니다. 임시 파일을 쓰는 자동 테스트는 처음 샌드박스의 임시 폴더 접근 제한으로 실패했으며, 권한 승인 후 재실행하여 6건 모두 통과했습니다.

## 실제 모델 실행의 상태

모델 다운로드, Qwen 응답 생성, GPU 학습, 학습 가중치 저장·재로딩은 아직 수행하지 않았습니다. 따라서 실제 정확도, 속도, 학습 메모리 사용량을 측정한 결과는 없습니다. 현재 확인한 기존 Python 환경에는 `peft`, `bitsandbytes`가 없어 README에 별도 `qwen-local` 환경 설치 절차를 마련했습니다.

노트북 02의 기본값은 가중치 업데이트 2회입니다. 먼저 이 짧은 실행으로 GPU·패키지 조합과 모델 저장·재사용 경로를 확인한 뒤 학습량을 늘리는 구성입니다.
