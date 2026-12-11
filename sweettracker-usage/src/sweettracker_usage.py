"""스마트택배 API의 현재 이용권 사용량 조회. Python 3.10+, 추가 패키지 없음."""

import argparse
import getpass
import json
import os
import sys
import warnings
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


USAGE_URL = "https://info.sweettracker.co.kr/api/v1/key/usage"


class SweetTrackerError(Exception):
    """키나 서버 응답 원문을 포함하지 않는 조회 오류."""


def get_usage(api_key: str, timeout: float = 15) -> dict:
    """이용권 전체·잔여 건수와 차이로 계산한 사용 건수를 반환한다.

    API 원본 응답에는 인증키가 포함될 수 있으므로 필요한 항목만 반환한다.
    날짜별 이력이나 계정 개설 이후의 누적 요청 횟수를 조회하는 API는 아니다.
    """
    api_key = api_key.strip()
    if not api_key:
        raise SweetTrackerError("스윗트래커 API 키를 입력해 주세요.")
    if timeout <= 0:
        raise SweetTrackerError("요청 대기시간은 0보다 커야 합니다.")

    request = Request(
        USAGE_URL,
        data=json.dumps({"t_key": api_key}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8-sig"))
    except HTTPError as error:
        hints = {
            400: "API 키가 전달되지 않았거나 요청 형식이 올바르지 않습니다.",
            401: "API 인증에 실패했습니다. 키를 확인해 주세요.",
            403: "이 API를 사용할 권한이 없습니다.",
            404: "존재하지 않는 API 키입니다. 발급받은 키를 확인해 주세요.",
            429: "요청이 너무 많습니다. 잠시 후 다시 실행해 주세요.",
            500: "스윗트래커 서버 오류입니다. 잠시 후 다시 실행해 주세요.",
        }
        message = hints.get(error.code, "스윗트래커가 요청을 처리하지 못했습니다.")
        status = error.code
        error.close()
        raise SweetTrackerError(f"HTTP {status}: {message}") from None
    except (URLError, OSError):
        raise SweetTrackerError(
            "스윗트래커에 연결하지 못했거나 응답 시간이 초과되었습니다. "
            "인터넷 연결을 확인한 뒤 다시 실행해 주세요."
        ) from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise SweetTrackerError("서버가 올바른 JSON 응답을 반환하지 않았습니다.") from None

    if not isinstance(payload, dict):
        raise SweetTrackerError("서버의 사용량 응답 형식이 올바르지 않습니다.")
    if payload.get("status") is False:
        raise SweetTrackerError("API 조회에 실패했습니다. API 키와 이용권 상태를 확인해 주세요.")

    total = payload.get("totalAmount")
    remaining = payload.get("leftAmount")
    # 누락·문자열·불리언을 0으로 취급하면 사용량을 잘못 표시할 수 있다.
    if type(total) is not int or type(remaining) is not int:
        raise SweetTrackerError("응답에 정수형 totalAmount 또는 leftAmount가 없습니다.")
    if not 0 <= remaining <= total:
        raise SweetTrackerError("전체·잔여 건수가 예상 범위를 벗어나 사용량을 계산할 수 없습니다.")

    def period_value(field: str):
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip():
            return None
        return value.replace(api_key, "[API 키 숨김]")

    used = total - remaining
    return {
        "totalAmount": total,
        "usedAmount": used,
        "leftAmount": remaining,
        "usagePercent": round(used / total * 100, 2) if total else None,
        "startDate": period_value("startDate"),
        "endDate": period_value("endDate"),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="스윗트래커 현재 이용권 사용량 조회")
    parser.add_argument("--json", action="store_true", help="인증키를 제외한 조회 결과를 JSON으로 출력")
    args = parser.parse_args(argv)

    try:
        api_key = os.environ.get("SWEETTRACKER_API_KEY", "").strip()
        if not api_key:
            if not sys.stdin.isatty():
                raise SweetTrackerError("SWEETTRACKER_API_KEY 환경변수를 설정해 주세요.")
            # 숨김 입력이 불가능한 환경에서 키가 화면에 표시되는 것을 방지한다.
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                api_key = getpass.getpass("스윗트래커 API 키 (화면에 표시되지 않음): ")
        usage = get_usage(api_key)
    except SweetTrackerError as error:
        print(f"조회 실패: {error}", file=sys.stderr)
        return 1
    except getpass.GetPassWarning:
        print("숨김 입력을 지원하지 않습니다. 일반 터미널에서 실행하거나 환경변수를 설정해 주세요.", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\n조회가 취소되었습니다.", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(usage, ensure_ascii=False, indent=2))
    else:
        print("스윗트래커 현재 이용권 사용량")
        print(f"전체 건수 : {usage['totalAmount']:,}건")
        print(f"사용 건수 : {usage['usedAmount']:,}건 (전체 - 잔여)")
        print(f"잔여 건수 : {usage['leftAmount']:,}건")
        percent = usage["usagePercent"]
        print(f"사용 비율 : {percent:.2f}%" if percent is not None else "사용 비율 : 계산 불가 (전체 0건)")
        print(f"이용 시작 : {usage['startDate'] or '미제공'}")
        print(f"이용 종료 : {usage['endDate'] or '미제공'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
