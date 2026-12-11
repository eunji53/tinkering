# 실행 검증 기록

검증일: 2026-09-08. 실제 NAVER 인증정보는 제공되지 않았으므로 외부 API 호출은 하지 않았습니다.

## 작업 전 환경 확인

- 작업 위치: `<작업 폴더>`
- 상위 구조: `.git`, `projects`, `archive`, `docs`, `tmp`.
- 확인한 Python 프로젝트: `api-provider-playground`, `meeting-stt`, `popbill-bank-test`.
- 공통 패턴: 하이픈 이름, 프로젝트별 `requirements.txt`, `.env.example`, `.gitignore`, `.venv`.
- 레이아웃은 `src`, `notebooks`, `scripts`, `tests` 등으로 혼재. 일관된 src 패키징 표준은 없었음.
- `uv.lock`/`poetry.lock`/`pyproject.toml` 기반의 공통 관리 패턴은 발견하지 못함.
- 셸 PATH에 `python`/`py`는 없었으나 `%USERPROFILE%\anaconda3\python.exe`의 Python 3.13.9를 확인.
- 기존 가상환경도 위 Anaconda를 기반으로 생성되어 있었음.
- 사용자 요청에 따라 Conda 방식으로 전환하고 새 프로젝트 `.conda-env`에 독립 환경을 생성함.
- 상위 Git 저장소에 이미 변경/미추적 파일이 있었음. 새 프로젝트 이외 기존 프로젝트 파일은 편집하지 않음.

## 생성한 실행 환경

`.conda-env`에 43개 패키지로 구성한 최소 의존성 환경을 설치했습니다.
기존 Anaconda 환경을 통째로 복제하거나 base 패키지를 변경하지 않았습니다.
캐시에 없던 보조 패키지 3개(29KB)는 사용자가 승인한 Conda 명령으로 내려받았습니다.

| 항목 | 검증 버전 |
|---|---|
| Python | 3.13.9 |
| SQLite | 3.51.0 |
| SQLAlchemy | 2.0.43 |
| requests | 2.32.5 |
| python-dotenv | 1.1.0 |
| pytest | 8.4.2 |

일반 설치용 `environment.yml`과 Windows에서 같은 버전을 재현하는 `conda-win64-specs.txt`를 제공합니다.

## 검증 결과

| 확인 항목 | 결과 |
|---|---|
| Conda 환경 생성 및 필수 라이브러리 import | 성공 |
| DB 초기화 + seed | 성공, 키워드 6개 |
| sample 파이프라인 | 성공, 일별 540행·점수 6행 |
| calculate / report / daily --sample | 성공 |
| 같은 기간 재실행 | 중복 호출/행 방지 확인 |
| pytest | **46 passed**, 최종 실행 3.04초 |
| 인증값 없는 collect | 친절한 오류 메시지, exit code 1 |
| Windows 한글/특수기호 출력 | UTF-8로 수정 후 성공, 회귀 테스트 추가 |
| 실제 DB와 sample DB 분리 | 확인 |
| `.env`·DB·Conda 환경 Git 제외 | 확인 |

일반 테스트는 외부 API 키 없이 작동하며 네이버에 접속하지 않습니다.
변화 계산·0/null/극단값·데이터 부족·배치 크기/카테고리 분리·응답 파싱·헤더·재시도·영구 오류·캐시·upsert·실패 원자성·run 경계·CLI를 검증합니다.

실제 저장 상태:

- `data/naver_trends.db`: keywords 6 / daily_trends 0 / trend_scores 0
- `data/sample.db`: keywords 6 / daily_trends 540 / trend_scores 6
- 샘플 기준일: 2026-09-07, 조회 기간: 2026-06-10 ~ 2026-09-07
- 인공 급등 예시: 휴대용 제빙기 83.93점, 냉감패드 83.82점. 실제 관심도/시장 관측 결과가 아님.

## Git 및 실제 연동 전 남은 작업

중첩 `.git`은 만들지 않았습니다. 상위 저장소에서 `naver-trend-v1/`은 새 미추적 폴더입니다.
프로젝트의 `.env`는 placeholder만 넣어 준비했습니다. 실제 키는 코드/문서에 없고,
`git check-ignore`로 `.env`, DB, `.conda-env`가 제외됨을 확인했습니다.
`git ls-files`에 프로젝트 인증 파일과 DB는 없습니다. 기존 tracked 파일의 작업 전 변경 목록은 유지됩니다.
전역 Git ignore 파일 읽기 권한 경고가 있었지만 프로젝트 `.gitignore` 적용은 정상 확인했습니다.
commit, 원격 저장소 생성, push는 하지 않았습니다.

실제 연동은 `.env`에 HUB 인증정보 입력, Application API 권한 확인,
키워드별 공식 쇼핑 category_id 설정 후 `python -m app daily`를 실행해야 합니다.
네이버가 실제로 반환하는 관측값·데이터 제공 지연·사용자 계정의 권한/쿼터는 인증 후 확인할 수 있습니다.
공식 계약과 이관 현황은 README의 출처를 확인하세요.
