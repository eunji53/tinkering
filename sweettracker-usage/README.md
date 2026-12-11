# 스윗트래커 API 사용량 확인

Python 3.10 이상에서 실행합니다. 추가 패키지는 필요하지 않습니다.

## 노트북으로 실행

`notebooks/01_sweettracker_usage.ipynb`를 VS Code 또는 Jupyter에서 열고 Python 3.10 이상 커널을 선택하세요. 준비 → API 키 설정 불러오기 → 사용량 조회 순서로 코드 셀 3개를 실행하면 됩니다.

노트북에 조회 코드가 모두 포함되어 있어 별도의 `.py` 파일 없이 실행할 수 있습니다. 프로젝트 폴더의 `.env`에 다음 형식으로 키를 저장하세요.

```dotenv
SWEETTRACKER_API_KEY=발급받은_API_키
```

두 번째 코드 셀은 프로젝트의 `.env`를 읽고, 키가 없으면 환경변수 `SWEETTRACKER_API_KEY`를 사용합니다. 키가 없는 경우 안내만 표시하고 종료하므로 숨김 입력을 기다리며 멈추지 않습니다. 저장소 루트·프로젝트·notebooks 폴더에서는 `.env`를 자동으로 찾습니다. 노트북만 다른 위치로 옮겼다면 두 번째 셀의 `ENV_FILE`에 `.env`의 절대 경로를 지정하세요. 최신 사용량은 마지막 코드 셀을 다시 실행해 확인하세요.

저장된 노트북에는 실행 결과와 실제 인증키를 포함하지 않았습니다. 실행 후 공유하거나 커밋하기 전에는 **Clear All Outputs**로 출력을 지우세요.

### 두 번째 셀이 계속 실행 중일 때

이전 버전에서는 코드에 직접 입력한 키가 환경변수의 빈 값으로 덮어써진 뒤 `getpass`의 숨김 입력을 기다릴 수 있었습니다. 2026-10-22 수정본에서는 이 입력 대기를 제거했습니다.

실행 중인 커널을 중지하거나 재시작하고, 기존 노트북 창은 저장하지 않고 닫은 뒤 디스크의 수정본을 다시 열어 셀 3개를 순서대로 실행하세요. 파일 수정만으로 이미 실행 중인 셀이 중단되지는 않습니다.

## 스크립트로 실행

저장소 루트에서 다음 명령을 실행하고, 입력창에 발급받은 API 키를 붙여 넣은 뒤 Enter를 누르세요. 키를 입력해도 화면에는 나타나지 않습니다.

```powershell
python sweettracker-usage/src/sweettracker_usage.py
```

이 PC에서 `python` 명령이 Microsoft Store로 연결되거나 실행되지 않으면 설치된 Anaconda의 Python으로 실행할 수 있습니다.

```powershell
& "$env:USERPROFILE\anaconda3\python.exe" -X utf8 sweettracker-usage/src/sweettracker_usage.py
```

자동 실행 시에는 `SWEETTRACKER_API_KEY` 환경변수를 사용합니다. 환경변수가 없으면 터미널에서 숨김 입력을 요청합니다. `.env` 파일은 자동으로 읽지 않습니다.

```powershell
$env:SWEETTRACKER_API_KEY = "발급받은_API_키"
python sweettracker-usage/src/sweettracker_usage.py --json
```

## 결과 예시

다음 수치는 설명용 예시이며 실제 조회 결과가 아닙니다.

```text
스윗트래커 현재 이용권 사용량
전체 건수 : 10,000건
사용 건수 : 2,500건 (전체 - 잔여)
잔여 건수 : 7,500건
사용 비율 : 25.00%
이용 시작 : 2026-10-01 00:00:00
이용 종료 : 2026-10-31 23:59:59
```

`totalAmount`를 이용권 전체 건수, `leftAmount`를 잔여 건수로 해석하여 사용 건수는 **`totalAmount - leftAmount`로 계산**합니다. `usedAmount`와 `usagePercent`는 이 코드에서 계산해 추가한 값입니다. 공식 명세에는 `totalAmount`가 “총 사용량”, `leftAmount`가 “잔여 사용량”으로 설명되어 있습니다.

현재 API 키의 이용권 정보이며, 오늘 호출 횟수·날짜별 내역·계정 전체의 과거 누적 횟수는 이 API에서 제공하지 않습니다. 별도의 배송추적 계약 API를 사용하는 경우 해당 계약의 명세를 확인해야 합니다.

## 요청 규격

2026-10-21에 확인한 [공식 문서](https://info.sweettracker.co.kr/apidoc) 및 [공식 Swagger 명세](https://info.sweettracker.co.kr/v2/api-docs)를 기준으로 작성했습니다.

- 주소: `https://info.sweettracker.co.kr/api/v1/key/usage`
- 방식: `POST`
- 헤더: `Content-Type: application/json`, `Accept: application/json`
- JSON 본문: `{"t_key": "발급받은_API_키"}`
- 응답 필드: `totalAmount`, `leftAmount`, `startDate`, `endDate`, `key`

공식 문서에 기존 GET 방식은 종료 예정으로 표시되어 있어 POST를 사용합니다. 서버 응답의 `key`는 반환하거나 출력하지 않습니다. 요청 대기시간은 기본 15초이며 자동 재시도는 하지 않습니다.

인증 오류, 연결 실패, 잘못된 JSON, 사용량 필드 누락은 오류 메시지와 종료 코드 1로 처리합니다. 사용량이 누락되면 0으로 표시하지 않습니다.

## 코드에서 재사용

`src`를 모듈 검색 경로에 추가하거나 같은 폴더에서 다음처럼 사용하세요.

```python
import os
from sweettracker_usage import get_usage

usage = get_usage(os.environ["SWEETTRACKER_API_KEY"])
print("사용:", usage["usedAmount"], "잔여:", usage["leftAmount"])
```

## 검증

```powershell
python -m unittest discover -s sweettracker-usage/tests -v
```

테스트는 가짜 응답으로 요청 형식, 계산, 오류 처리 및 인증키 미출력을 확인합니다. 실제 계정 조회는 발급받은 API 키로 실행해야 확인할 수 있습니다.
