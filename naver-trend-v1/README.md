# naver-trend-v1

네이버 공식 DataLab의 **키워드 관심 상승**을 탐지하는 로컬 Python 프로젝트입니다.
키워드 관리 → 최근 90일 수집 → SQLite 저장 → 1/3/7/30일 변화 및 점수 계산 → Top N 리포트를 제공합니다.
가격·매출·실제 검색량을 추정하는 프로그램이 아닙니다.

## 먼저 확인: 2026년 API 이관

2026-09-08 기준 [네이버 공식 이관 공지](https://developers.naver.com/notice/article/32530)를 확인했습니다.
검색어 트렌드와 쇼핑인사이트는 NAVER API HUB에서 제공됩니다. 개발자센터 신규 신청은
2026-07-31 중단되었으며, 기존 신청자의 개발자센터 방식은 2027-06-30까지 지원됩니다.
따라서 **기본값은 `hub`**, 기존 키를 가진 경우에만 `legacy`를 선택합니다.
키 이름은 요청대로 `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`을 유지하되, 선택한 서비스에서 발급한 값을 넣습니다.
두 서비스의 키는 서로 대체할 수 없습니다.

쇼핑 상품 검색 API는 이 프로젝트에서 사용하지 않습니다. 키워드 클릭 추이를 제공하는
쇼핑인사이트와 상품 목록을 제공하던 쇼핑 검색 API는 다릅니다.

## 설치: Anaconda 권장

요구사항은 Python 3.11 이상입니다. 현재 PC의 Anaconda Python 3.13.9를 확인했으며
사용자 요청에 따라 프로젝트 안의 `.conda-env`를 전용 Conda 환경으로 사용합니다.
상위/다른 프로젝트의 환경과 DB는 수정하지 않습니다.

### 현재 Windows PC에서 새로 설치할 때 (PowerShell)

```powershell
cd <tinkering 경로>\naver-trend-v1
& "$env:USERPROFILE\anaconda3\Scripts\conda.exe" env create --prefix .\.conda-env --file environment.yml
& "$env:USERPROFILE\anaconda3\Scripts\conda.exe" run --prefix .\.conda-env python -m app sample --top 5
```

이미 `.conda-env`가 생성되어 있다면 생성 명령을 반복하지 말고 실행만 하면 됩니다.
Conda 활성화가 가능한 **Anaconda Prompt**에서는 다음과 같이 사용합니다.

```bat
cd /d <tinkering 경로>\naver-trend-v1
conda activate .\.conda-env
python -m app sample --top 5
pytest
```

PowerShell에서 `conda activate`를 쓸 수 없는 경우 `conda init`으로 시스템 설정을 바꿀 필요 없이
위의 `conda run --prefix` 명령을 사용하면 됩니다. 아래 설명의 `python`도 같은 방식으로 실행할 수 있습니다.

Windows의 검증 버전을 그대로 재현하려면 다음 명령을 사용합니다.

```powershell
& "$env:USERPROFILE\anaconda3\Scripts\conda.exe" create --prefix .\.conda-env --file conda-win64-specs.txt -c defaults -c conda-forge --yes
```

`conda-win64-specs.txt`는 현재 Anaconda에서 확인한 최소 의존성들의 Windows 전용 버전 목록입니다.
Conda 환경 전체를 복제하지 않습니다. 다른 OS에서는 `environment.yml`을 사용하세요.

### macOS/Linux (Conda)

```bash
cd /your/path/naver-trend-v1
conda env create --prefix ./.conda-env --file environment.yml
conda activate ./.conda-env
python -m app sample --top 5
pytest
```

### 표준 Python 대안

Conda 대신 사용할 수 있는 `requirements.txt`도 제공합니다. 두 방식을 동시에 사용할 필요는 없습니다.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 키 없이 전체 파이프라인 확인

```bash
python -m app sample --top 5
python -m app calculate --sample
python -m app report --sample --top 20
```

`sample`은 샘플 키워드 등록 → 인공 시계열 생성 → DB 저장 → 점수 계산 → 리포트까지 실행합니다.
평탄한 고지수, 최근 급등, 하락, 완만한 상승, 데이터 부족 사례를 포함합니다.
**모든 sample 시계열은 인공 데이터이며 실제 네이버 데이터가 아닙니다.** 리포트에도 SAMPLE을 표시합니다.

- 실제 DB: `data/naver_trends.db`
- 샘플 DB: `data/sample.db`
- `--sample`이 없으면 실제 DB만 선택합니다. 샘플 입력을 실제 DB로 보내는 경로는 제공하지 않습니다.
- 모든 DB 경로와 `.env`는 프로젝트 위치 기준입니다. 상위 폴더의 `.env`는 읽지 않습니다.

## API 인증 준비

1. [NCP 시작 가이드](https://guide.ncloud-docs.com/docs/en/apihub-procedure)를 따라 NAVER API HUB 이용을 신청합니다.
2. NAVER API HUB의 Application에서 검색어 트렌드와 쇼핑인사이트를 선택합니다.
3. 해당 Application의 Client ID와 Client Secret을 확인합니다.
4. 이 프로젝트의 `.env.example`을 `.env`로 복사하고 값을 입력합니다.

```powershell
Copy-Item .env.example .env
notepad .env
```

```bash
cp .env.example .env
# 원하는 편집기로 .env 편집
```

기존 `.env`가 있다면 복사로 덮어쓰지 말고 편집하세요.

```dotenv
NAVER_CLIENT_ID=your_client_id
NAVER_CLIENT_SECRET=your_client_secret
NAVER_API_PROVIDER=hub
```

기존 개발자센터 키로 이용하려면 `NAVER_API_PROVIDER=legacy`로 설정합니다.
시스템 환경변수가 있으면 `.env`보다 우선합니다. 키 종류를 바꿀 때 기존 셸의 환경변수도 확인하세요.
실제 인증정보, 요청 헤더와 원본 오류 본문은 로그로 출력하지 않습니다.

## 실제 데이터 실행 순서

```bash
python -m app init-db
python -m app seed
python -m app keyword-list
python -m app collect
python -m app calculate
python -m app report --top 20
```

`seed`는 제습기, 냉감패드, 휴대용 선풍기, 휴대용 제빙기, 미니건조기, 초경량 우산을 등록합니다.
반복해도 중복 등록되지 않으며, 비활성화한 키워드를 임의로 다시 활성화하지 않습니다.

**이 여섯 키워드에 대한 정확한 공식 쇼핑 카테고리는 확인되지 않아 category/category_id를 비워 두었습니다.**
카테고리가 없는 키워드는 검색 트렌드만 수집하고 쇼핑은 `N/A`로 남깁니다.
추정 카테고리를 넣거나 검색 지수로 쇼핑 지수를 대체하지 않습니다.

### 키워드와 카테고리 관리

```bash
python -m app keyword-add "새 키워드"
python -m app keyword-disable "초경량 우산"
python -m app keyword-enable "초경량 우산"
python -m app keyword-list
```

쇼핑을 수집하려면 [공식 쇼핑 키워드 문서](https://api.ncloud-docs.com/docs/naver-api-hub-shopping-insight-keywords)의
안내대로 네이버쇼핑에서 해당 카테고리를 직접 선택하고 URL의 `cat_id`를 확인하세요.
아래는 **형식 예시**이며 대괄호 부분을 직접 확인한 값으로 바꿉니다.

```text
python -m app keyword-add "제습기" --category "[확인한 분야명]" --category-id "[확인한 숫자 코드]"
python -m app keyword-add "제습기" --clear-category
```

같은 키워드에 다시 `keyword-add`하면 설정을 수정합니다. V1은 한 키워드당 한 카테고리만 지원합니다.
카테고리를 바꾸면 그 키워드의 기존 일별 데이터와 점수를 비우고 다음 수집에서 다시 채웁니다.
숫자 형식만 로컬 검증하며, 유효한 분야인지 최종 확인은 공식 API 응답이 필요합니다.

초기 설정 후 일상 실행은 다음 한 줄입니다.

```bash
python -m app daily --top 20
```

`daily`는 collect → calculate → report 순서이며 실패하면 다음 단계로 진행하지 않습니다.
성공은 exit code 0, 설정/API/DB 오류는 1, 사용자 중단은 130입니다. 인자 오류는 argparse의 2입니다.
종료 코드를 받기 쉬운 단일 CLI를 선택하여 개별 `app.collect` 모듈은 두지 않았습니다.
서비스 함수는 CLI와 분리되어 있어 이후 scheduler에서 직접 호출할 수 있습니다.

## 조회 기간, 저장과 정규화

기본 기준일은 **한국시간 어제**, 기간은 기준일 포함 90일입니다. 당일 미완성 데이터를 피하기 위한 V1 정책이며
어제 데이터가 반드시 제공된다는 보장은 아닙니다. 기준일 데이터가 없으면 해당 값을 `N/A`로 처리합니다.
두 소스 모두 기준일 값이 없으면 순위에서 제외하며, 오래된 날짜로 자동 대체하지 않습니다.

```bash
python -m app collect --end-date 2026-09-07
python -m app collect --force
```

동일한 최신 조회 기간·키워드 설정·API 방식이면 재호출을 건너뜁니다. 네이버 데이터가 보완된 후 다시 받으려면
`--force`를 사용합니다. 과거 날짜를 지정하면 그 날짜가 최신 수집 기준이 되며 리포트는 과거 기준일임을 표시합니다.

저장 방식은 **A: 최신 rolling 값 upsert**입니다. `(date, keyword_id)`가 유일하므로 겹치는 날짜는 갱신됩니다.
한 번의 수집에 대해 `collection_runs`에 조회 기간/출처/호출 횟수/설정 fingerprint를 기록하고
각 데이터에 `run_id`를 붙입니다. 원본 응답과 시점별 전체 snapshot은 저장하지 않습니다.

API 데이터는 조회 조건에 따라 최대값을 기준으로 정규화한 **상대지수**입니다.
window 또는 비교 그룹이 바뀌면 과거 날짜의 지수도 바뀔 수 있습니다. 저장된 지수는 절대 검색량이나
영구 고정된 역사적 측정값이 아닙니다. 배치·카테고리가 다른 키워드의 raw 지수로 수요 크기를 비교하지 마세요.

계산은 가장 최근 성공한 run에 속한 데이터만 사용합니다. window 밖에 남아 있는 옛 행과 이어 붙이지 않습니다.
누락일은 NULL로 갱신하므로 예전에 수집된 값이 최신 관측값처럼 남지 않습니다.
검색/쇼핑 호출과 응답 검증이 모두 끝난 뒤 한 트랜잭션에서 저장합니다. 중간 API 실패 시 기존 성공 데이터가 보존됩니다.
조회 결과 갱신 시 기존 점수를 무효화하고 `calculate`에서 최신 기준일 점수를 다시 만듭니다.
`trend_scores`도 날짜+키워드가 유일합니다. 과거 점수의 backtest 기록은 V1에서 제공하지 않습니다.

## 점수 계산

API raw ratio는 DB에 그대로 보관합니다. 계산할 때만 **동일 run 내 각 키워드·소스의 최고값을 100으로 맞춥니다.**
이를 통해 배치의 다른 키워드 때문에 작은 raw ratio를 받은 경우에도 같은 형태의 변화가 비슷한 점수를 받게 합니다.
이 재조정은 실제 검색량을 복원하는 과정이 아닙니다.

`x(t)`를 위 계산용 지수라고 할 때:

- n일 변화: `clip(100 × (x(t) - x(t-n)) / max(x(t-n), 5), -300, 300)`; n=1,3,7,30.
- 검색/쇼핑 momentum: 최근 3일 평균을 바로 앞 7일 평균과 비교하여 같은 floor/clipping 적용. 10일 모두 필요합니다.
- 상승 지속성: 최근 7개 일간 구간 중 계산용 지수가 1포인트 이상 상승한 구간의 비율. 연속 8일이 필요합니다.
- 신뢰도 계수: 기준일까지 연속 관측된 일수 / 14, 최대 1. 검색과 쇼핑에 각각 적용합니다.

가중치는 검색 7일 상승 40%, 검색 3일 상승 25%, 쇼핑 momentum 25%, 검색 상승 지속성 10%입니다.
각 변화율 항목은 음수일 때 0점, +100% 이상일 때 해당 항목 만점으로 포화합니다.
항목별 가중치와 해당 소스의 신뢰도 계수를 곱해 합산하며 최종 범위는 0~100입니다.
누락 항목은 점수 기여가 0이며 **다른 항목으로 가중치를 재분배하지 않습니다.**
따라서 검색만 있으면 최대 75점, 쇼핑만 있으면 최대 25점입니다.

이미 오래전부터 100 근처에서 평탄한 키워드는 상승 점수가 0입니다. 극단적인 0→급등은 제한된 점수만 받습니다.
30일 이력이 없어도 가능한 항목을 계산하고 불가능한 항목은 `N/A`입니다. 리포트 변화율은 위의 안정화된 지표이므로
순수한 percentage change와 구분해야 합니다. 표시용 `momentum`은 사용 가능한 검색/쇼핑 momentum의 평균이며
최종 가중합 공식에는 소스별 값을 사용합니다.

상수는 `app/config.py`, 공식은 `app/services/trend_calculator.py`에 있습니다.
점수는 설명 가능한 초기 탐지 휴리스틱이며 네이버 제공 지표·매출 예측·확률이 아닙니다.
실제 거래량을 알 수 없어 저빈도 키워드의 노이즈를 완전히 걸러 낼 수 없습니다.

## 공식 API 계약 확인 기록 (2026-09-08)

| 항목 | HUB 기본 | 기존 키용 legacy |
|---|---|---|
| base URL | `https://naverapihub.apigw.ntruss.com` | `https://openapi.naver.com` |
| 검색 | `POST /search-trend/v1/search` | `POST /v1/datalab/search` |
| 쇼핑 키워드 | `POST /shopping/v1/category/keywords` | `POST /v1/datalab/shopping/category/keywords` |
| ID 헤더 | `X-NCP-APIGW-API-KEY-ID` | `X-Naver-Client-Id` |
| Secret 헤더 | `X-NCP-APIGW-API-KEY` | `X-Naver-Client-Secret` |

공통 `Content-Type: application/json`, `startDate`, `endDate`, `timeUnit=date`를 사용합니다.
검색 body의 `keywordGroups`에 `groupName`과 `keywords`를 넣고, 쇼핑은 `category`와
`keyword` 배열의 `name`/`param`을 사용합니다. 응답의 `results[].title`, `data[].period`, `data[].ratio`를 검증합니다.
상위 응답의 날짜와 timeUnit도 요청과 일치해야 합니다.

검색은 2016-01-01부터, 쇼핑은 2017-08-01부터 조회합니다. 두 API 모두 한 번에 최대 5개 그룹입니다.
검색 상세 명세는 그룹당 최대 20개를 허용하나 HUB 개요 FAQ는 5개로 다르게 안내합니다.
V1은 한 그룹당 한 검색어만 사용하므로 양쪽 제한을 만족합니다. 쇼핑의 `param`은 하나만 사용합니다.
검색은 ID 순으로 5개씩, 쇼핑은 동일 category_id 내에서 5개씩 묶습니다.
참조 명세에서 별도의 최대 조회 일수나 일별 데이터 확정 시각은 확인되지 않았으므로 임의 제한을 공식 사실처럼 두지 않습니다.
V1은 자체 정책으로 90일/어제까지의 조회만 제공합니다.

호출 제한은 [HUB 서비스 개요](https://guide.ncloud-docs.com/docs/en/apihub-overview)의 FAQ 기준
검색 트렌드와 쇼핑인사이트 각각 월 50,000회, 키당 최대 50 RPS입니다.
HUB 공통 상태 코드 표의 429 설명에는 일일 한도라는 표현이 남아 있어 실제 계약/콘솔 사용량도 확인해야 합니다.
legacy 문서는 각 API 하루 1,000회를 안내합니다. 다른 프로그램이 같은 키로 호출한 사용량은 합산될 수 있습니다.

출처:

- [HUB 검색어 트렌드 상세 명세](https://api.ncloud-docs.com/docs/naver-api-hub-search-trend)
- [HUB 쇼핑 키워드 상세 명세](https://api.ncloud-docs.com/docs/naver-api-hub-shopping-insight-keywords)
- [HUB 인증·오류 공통 명세](https://api.ncloud-docs.com/docs/naver-api-hub-overview)
- [legacy 검색어 트렌드](https://developers.naver.com/docs/serviceapi/datalab/search/search.md)
- [legacy 쇼핑인사이트](https://developers.naver.com/docs/serviceapi/datalab/shopping/shopping.md)

## API 안정성과 운영

연결 timeout 5초, read timeout 30초, 최대 3회 시도입니다. 연결/timeout, 429와 일부 5xx만 재시도합니다.
인증 실패와 잘못된 요청은 반복하지 않습니다. backoff는 1/2초이며 숫자형 Retry-After도 반영하고 최대 60초로 제한합니다.
API 오류의 세 가지 body 형태를 감지하며 민감정보 노출을 피하도록 오류 원문은 출력하지 않습니다.
redirect는 따라가지 않습니다. API URL과 헤더는 `app/clients/naver_datalab.py`에서 관리합니다.

호출 사이 0.25초를 두고 재시도 포함 실행당 900회를 상한으로 둡니다. 이는 API의 계정 전체 한도를 대신 관리하지 않습니다.
한 실행 내 중복 요청은 메모리 캐시, 성공한 최신 동일 수집은 DB fingerprint로 방지합니다.
실패한 수집은 저장하지 않아 다시 실행할 때 이미 성공했던 배치도 재호출될 수 있습니다.
데이터가 뒤늦게 보완되면 `--force`가 필요합니다.

실제 cron/작업 스케줄러는 등록하지 않았습니다. 추후 프로젝트를 작업 디렉터리로 설정하고
Conda 환경의 `python -m app daily`를 호출하면 됩니다. **동시에 두 수집/설정 변경 작업을 실행하지 마세요.**
V1은 단일 프로세스의 일일 실행을 전제로 하며 분산 잠금·전역 쿼터 추적은 없습니다.

| 메시지/증상 | 확인할 내용 |
|---|---|
| 인증 값 필요 | 프로젝트 `.env`, placeholder, 시스템 환경변수 확인 |
| HTTP 401/403 | provider와 키 발급처 일치, Application의 API 권한 확인 |
| HTTP 400 | 카테고리와 날짜, 요청 조건 확인 |
| HTTP 429 | 콘솔 사용량/한도 및 다른 프로그램의 호출 확인 |
| Shopping N/A | category_id 미설정 또는 해당 날짜의 클릭 데이터 미제공 |
| 점수 없음 | calculate 실행 여부, 기준일 데이터 유무 확인 |
| DB 처리 실패 | 다른 수집 프로세스 종료, data 폴더 쓰기 권한 확인 |

## 구조와 책임

```text
naver-trend-v1/
├── app/
│   ├── __init__.py
│   ├── __main__.py             # 단일 CLI
│   ├── config.py               # 키 로딩, 기간, 가중치/임계값
│   ├── db.py                   # SQLite 연결과 upsert
│   ├── models.py               # keywords/daily_trends/trend_scores/collection_runs
│   ├── clients/
│   │   ├── __init__.py
│   │   └── naver_datalab.py     # 공식 API 전송·검증·재시도
│   └── services/
│       ├── __init__.py
│       ├── keywords.py
│       ├── collector.py
│       ├── sample.py
│       ├── trend_calculator.py
│       └── reporter.py
├── data/.gitkeep               # DB는 Git 제외
├── scripts/cached_conda_specs.py
├── tests/
│   ├── conftest.py
│   ├── test_calculator.py
│   ├── test_naver_client.py
│   ├── test_pipeline.py
│   └── test_cli.py
├── docs/verification.md
├── .env.example
├── .gitignore
├── environment.yml
├── conda-win64-specs.txt
├── requirements.txt
├── pytest.ini
└── README.md
```

DB의 필수 키워드 필드·일별 지수·변화율·모멘텀·점수·생성/갱신 시각에 더해
run_id와 상승 지속성을 저장합니다. 시각은 UTC, 조회 날짜는 한국시간 기준입니다.
별도의 ORM repository 계층이나 웹서버 없이 SQLAlchemy 모델과 작은 서비스 함수로 구성했습니다.

## 테스트와 Git

```bash
pytest
python -m app --help
python -m app sample --top 5
```

일반 pytest는 실제 네이버에 접속하지 않습니다. mock 요청·임시 SQLite·인공 시계열을 사용합니다.
설치와 실행 검증 기록은 `docs/verification.md`에 정리합니다.

현재 작업 공간은 상위 Git 저장소이므로 중첩 `.git`을 만들지 않았습니다.
`.env`, Conda/venv 환경, DB와 DB 보조 파일, 캐시, IDE 파일을 프로젝트 `.gitignore`로 제외합니다.
`README.md`, `.env.example`, 환경 명세, 소스와 테스트는 버전 관리 대상입니다.
원격 저장소 생성·push·credential 변경은 하지 않습니다.

```bash
git status --short -- .
git check-ignore .env data/sample.db data/naver_trends.db .conda-env/python.exe
```

## 한계와 V2

현재 V1의 목적은 추적 키워드의 트렌드 탐지입니다. 실제 검색량이 아닌 상대지수이며
조회 기간에 따라 재정규화됩니다. 쿠팡 데이터, 상품 단위 검색 순위, 가격, 리뷰 데이터,
경쟁상품 수는 없습니다. 전국의 모든 키워드를 자동 발굴하는 기능도 없습니다.
raw index가 높은 키워드가 판매 가능성이 높다는 의미는 아닙니다.

카테고리 미설정 키워드는 쇼핑 점수가 빠지므로 두 소스가 있는 키워드와 정보량이 다릅니다.
상대지수만으로 저빈도 노이즈를 정확히 판단할 수 없고 계절성 보정/실제 사업 성과 검증도 아직 없습니다.
snapshot, 과거 점수 추적, 동시 실행 조율, DB 스키마 마이그레이션 도구는 포함하지 않았습니다.

V2에서는 적절한 공식/허가된 소스를 확보한 뒤 상품 가격·리뷰·경쟁상품 수·신규 상품,
네이버/쿠팡 교차 분석, Opportunity Score, 상품 후보 발굴, 웹 대시보드, PostgreSQL,
Slack/Telegram/이메일 알림을 추가할 수 있습니다. 이 기능들은 지금 구현하지 않았습니다.
