"""Official DataLab endpoints only. Ratios are NOT search/click counts."""
import logging
import math
import time
from datetime import date

import requests

from app.config import MAX_ATTEMPTS, MAX_CALLS_PER_RUN, REQUEST_INTERVAL, TIMEOUT, yesterday

log = logging.getLogger(__name__)
ENDPOINTS = {
    "hub": ("https://naverapihub.apigw.ntruss.com", "/search-trend/v1/search",
            "/shopping/v1/category/keywords"),
    "legacy": ("https://openapi.naver.com", "/v1/datalab/search",
               "/v1/datalab/shopping/category/keywords"),
}


class NaverError(RuntimeError):
    pass


def batches(items, size=5):
    if not 1 <= size <= 5:
        raise ValueError("배치 크기는 1~5입니다.")
    for offset in range(0, len(items), size):
        yield items[offset:offset + size]


def parse_response(payload, names, start, end):
    """Validate identity, date range and finite ratios; missing days stay missing."""
    try:
        if any(k in payload for k in ("error", "errorCode", "errMsg")):
            raise NaverError("네이버 API 오류 응답: 인증, 요청 조건 및 콘솔 사용량을 확인하세요.")
        if (payload["startDate"] != start.isoformat()
                or payload["endDate"] != end.isoformat() or payload["timeUnit"] != "date"):
            raise ValueError("window")
        result = {}
        for group in payload["results"]:
            name = group["title"]
            if name not in names or name in result:
                raise ValueError("group")
            points = {}
            for point in group["data"]:
                day = date.fromisoformat(point["period"])
                value = point["ratio"]
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or not 0 <= value <= 100
                        or not start <= day <= end or day in points):
                    raise ValueError("point")
                points[day] = float(value)
            result[name] = points
        if set(result) != set(names):
            raise ValueError("missing group")
        return result
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise NaverError("네이버 응답 형식/기간/키워드가 요청과 맞지 않습니다.") from exc


class NaverClient:
    def __init__(self, client_id, secret, provider="hub", session=None, sleep=time.sleep):
        if provider not in ENDPOINTS:
            raise ValueError("알 수 없는 API provider")
        self.provider = provider
        self.http = session or requests.Session()
        self.sleep = sleep
        self.call_count = 0
        self.cache = {}
        self.headers = {"Content-Type": "application/json"}
        if provider == "hub":
            self.headers.update({"X-NCP-APIGW-API-KEY-ID": client_id,
                                 "X-NCP-APIGW-API-KEY": secret})
        else:
            self.headers.update({"X-Naver-Client-Id": client_id,
                                 "X-Naver-Client-Secret": secret})

    def close(self):
        self.http.close()

    def fetch(self, kind, names, start, end, category_id=None):
        if kind not in {"search", "shopping"}:
            raise ValueError("지원하지 않는 데이터 종류")
        lower = date(2016, 1, 1) if kind == "search" else date(2017, 8, 1)
        if not lower <= start <= end <= yesterday():
            raise ValueError("조회 기간을 확인하세요. V1은 한국시간 어제까지 조회합니다.")
        if not 1 <= len(names) <= 5 or len(set(names)) != len(names):
            raise ValueError("서로 다른 키워드 1~5개가 필요합니다.")
        if any(not name.strip() for name in names):
            raise ValueError("빈 키워드는 사용할 수 없습니다.")
        body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "timeUnit": "date"}
        if kind == "search":
            body["keywordGroups"] = [{"groupName": n, "keywords": [n]} for n in names]
        else:
            if not category_id or not category_id.isascii() or not category_id.isdigit():
                raise ValueError("쇼핑 조회에는 공식 category_id가 필요합니다.")
            body.update(category=category_id, keyword=[{"name": n, "param": [n]} for n in names])
        key = (kind, tuple(names), start, end, category_id)
        if key not in self.cache:
            base, search, shopping = ENDPOINTS[self.provider]
            payload = self._post(base + (search if kind == "search" else shopping), body)
            self.cache[key] = parse_response(payload, names, start, end)
        return self.cache[key]

    def _post(self, url, body):
        for attempt in range(MAX_ATTEMPTS):
            if self.call_count >= MAX_CALLS_PER_RUN:
                raise NaverError("실행당 호출 상한에 도달했습니다. 콘솔 사용량을 확인하세요.")
            if self.call_count:
                self.sleep(REQUEST_INTERVAL)
            self.call_count += 1
            log.info("API call %s (attempt %s)", self.call_count, attempt + 1)
            try:
                response = self.http.post(url, json=body, headers=self.headers,
                                          timeout=TIMEOUT, allow_redirects=False)
            except (requests.Timeout, requests.ConnectionError):
                if attempt + 1 == MAX_ATTEMPTS:
                    raise NaverError("네이버 연결/응답 시간이 초과되었습니다. 네트워크를 확인하세요.") from None
                self.sleep(2 ** attempt)
                continue
            except requests.RequestException:
                raise NaverError("네이버 요청을 전송하지 못했습니다. 네트워크 설정을 확인하세요.") from None
            status = response.status_code
            if status in {429, 500, 502, 503, 504}:
                if attempt + 1 < MAX_ATTEMPTS:
                    try:
                        delay = min(60, max(2 ** attempt, float(response.headers.get("Retry-After", 0))))
                    except ValueError:
                        delay = 2 ** attempt
                    self.sleep(delay)
                    continue
                raise NaverError(f"네이버 HTTP {status}: 호출 한도 또는 서버 상태를 확인하세요.")
            if status != 200:
                # Never echo a response body: it may contain request/credential data.
                hint = "키 종류, 인증 값 및 API 이용 권한" if status in {401, 403} else "요청 조건 및 API 설정"
                raise NaverError(f"네이버 HTTP {status}: {hint}을 확인하세요.")
            try:
                return response.json()
            except ValueError:
                raise NaverError("네이버 응답이 유효한 JSON이 아닙니다.") from None
