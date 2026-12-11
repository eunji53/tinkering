# 이미지 병합 도구 · image-merge

입점업체와 상품코드를 지정해 상품별 `상세` 폴더의 이미지를 자연 정렬(1, 2, 10) 순서대로 세로 병합하는 Windows용 도구입니다. 원본 이미지는 수정하지 않고 `상세/병합결과`에 결과를 만듭니다. GIF는 원본 그대로 복사해 애니메이션을 유지합니다.

## 보관 파일

| 파일 | 용도 |
|---|---|
| `merge_vendor_images.py` | 병합 코드. 원본과 동일 |
| `requirements.txt` | 의존성: `Pillow>=10.0,<13` |
| `setup_python.bat` | 프로젝트 전용 Python 환경 생성 및 의존성 설치 |
| `이미지합치기_대상_JSON_실행.bat` | 설정한 업체·상품의 이미지 병합 실행 |
| `image_merge_targets.example.json` | 실제 업체 정보가 없는 설정 예시 |
| `.gitignore` | 실제 작업 설정·이미지·로그·캐시를 Git에서 제외 |
| `README.md` | 설치, 설정, 실행, 결과 확인 방법 |

## 처음 한 번 준비

1. Windows에 Python **3.10 이상**을 설치합니다. 설치 시 `Add Python to PATH`를 선택합니다.
2. `setup_python.bat`을 실행합니다. 이 폴더 안에 `.venv`를 만들고 Pillow를 설치합니다. 최초 설치에는 인터넷 연결이 필요합니다.
3. `image_merge_targets.example.json`을 복사해 **`image_merge_targets.json`**으로 이름을 바꿉니다.
4. 복사한 파일의 `root_folder`, `suppliers`, `product_codes`를 실제 작업 대상에 맞게 수정합니다.

실제 작업 설정은 `.gitignore`로 제외됩니다. 기존 설정을 그대로 사용하려면 원본 폴더의 `image_merge_targets.json`을 이 폴더로 복사해 경로와 대상을 확인하세요.

## 입력 폴더와 설정

```text
C:/상품이미지/입점업체별/       ← root_folder
└─ 예시업체/                   ← suppliers
   └─ SAMPLE001/               ← product_codes
      └─ 상세/
         ├─ 1.jpg
         ├─ 2.jpg
         ├─ 3.gif
         └─ 4.png
```

```json
{
  "root_folder": "C:/상품이미지/입점업체별",
  "suppliers": ["예시업체"],
  "product_codes": ["SAMPLE001"]
}
```

- `root_folder`에는 업체 폴더들을 담은 상위 폴더를 입력합니다. 항상 명시하는 것을 권장합니다.
- 업체명과 상품코드는 실제 폴더 이름과 맞춥니다. 배열에 여러 업체·상품코드를 넣을 수 있습니다.
- `product_codes`를 **완전히 삭제하면 지정 업체의 모든 상품**을 처리합니다. 빈 배열 `[]`은 오류입니다.
- 네트워크 공유 경로는 JSON에서 역슬래시를 두 번 적습니다. 예: `"\\\\SERVER\\공유폴더\\상품이미지"`. 실행 PC에서 해당 공유 폴더에 접근할 수 있어야 합니다.
- 병합 코드에는 예전 사내 공유 경로가 기본값으로 남아 있습니다. `root_folder`를 생략하거나 빈 문자열로 두면 그 기본값을 사용하므로, 새 환경에서는 실제 경로를 반드시 지정하세요.

## 실행

`이미지합치기_대상_JSON_실행.bat`을 더블클릭합니다. 설정 파일이 없으면 작업을 시작하지 않고 준비 방법을 안내합니다.

PowerShell에서는 이 프로젝트 폴더로 이동한 뒤 다음과 같이 실행할 수 있습니다.

```powershell
# 일반 실행: 기존 결과는 건너뜀
.\.venv\Scripts\python.exe merge_vendor_images.py --config image_merge_targets.json

# 기존 병합결과를 새 결과로 교체 (원본 이미지는 유지)
.\.venv\Scripts\python.exe merge_vendor_images.py --config image_merge_targets.json --overwrite

# JPEG 품질 지정 (1~100, 기본값 95)
.\.venv\Scripts\python.exe merge_vendor_images.py --config image_merge_targets.json --quality 90
```

## 결과와 처리 규칙

위 입력 예시의 결과는 `예시업체/SAMPLE001/상세/병합결과/`에 생성됩니다.

| 결과 | 내용 |
|---|---|
| `001.jpg` | 1.jpg와 2.jpg를 세로 병합 |
| `002.gif` | 3.gif를 변경 없이 복사 |
| `003.jpg` | 4.png를 JPG로 저장 |

- JPG/JPEG/PNG/BMP/TIF/TIFF/WEBP를 정지 이미지로 처리합니다.
- GIF가 나오면 앞의 정지 이미지 구간을 저장하고, GIF 다음부터 새 구간을 시작합니다.
- 구간 안에서 가장 넓은 이미지에 가로폭을 맞추고 비율을 유지합니다. 투명 영역은 흰 배경으로 합성합니다.
- 합산 높이가 65,000픽셀을 넘으면 비율을 유지해 축소합니다.
- 이미지가 한 장뿐이면 `PASS`, 기존 `병합결과`가 있으면 기본적으로 건너뜁니다.
- 실행 기록은 프로그램 폴더의 `logs/대상업체_이미지합치기_날짜.csv`에 저장됩니다. 실패가 있으면 종료 코드 1을 반환합니다.
- 공유 폴더 연결 실패나 개별 상품 오류는 실행 기록에서 확인합니다.

## Git 보관 범위와 원본

2026-11-05 보관용 사본을 정리했습니다. 원본 폴더는 그대로 보존합니다.

- 병합 코드와 의존성 목록은 원본 그대로 보관했습니다.
- 설치·실행 배치 파일은 같은 `.venv`를 사용하도록 정리했습니다. 기존 실행 파일의 Codex 전용 Python 경로 의존을 없앴습니다.
- 실제 설정 대신 예시 설정을 보관합니다. 필요하면 원본의 실제 설정을 별도로 복사합니다.
- 원본의 `logs`, `__pycache__`, `제거이미지` 및 실제 상품 이미지는 복사하지 않았습니다.
- 보관 과정에서는 실제 상품 이미지 병합을 실행하지 않았습니다.
