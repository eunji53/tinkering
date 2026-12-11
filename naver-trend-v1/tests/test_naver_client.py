from datetime import date
from unittest.mock import Mock

import pytest
import requests

from app.clients.naver_datalab import NaverClient, NaverError, batches, parse_response

START, END = date(2026, 8, 1), date(2026, 8, 3)


def payload(names=("테스트",)):
    return dict(startDate=str(START), endDate=str(END), timeUnit="date", results=[
        dict(title=n, keywords=[n], data=[{"period": str(START), "ratio": 0},
                                        {"period": str(END), "ratio": 100}]) for n in names])


def response(status=200, body=None):
    result = Mock(status_code=status, headers={})
    result.json.return_value = payload() if body is None else body
    return result


def client_with(*responses, provider="hub"):
    http = Mock()
    http.post.side_effect = responses
    return NaverClient("test-client", "sensitive-test-value", provider, http, sleep=Mock()), http


def test_parsing_missing_day_is_not_zero():
    points = parse_response(payload(), ["테스트"], START, END)["테스트"]
    assert points[START] == 0
    assert date(2026, 8, 2) not in points


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, 101, None, "10", True])
def test_invalid_ratio(bad):
    body = payload()
    body["results"][0]["data"][0]["ratio"] = bad
    with pytest.raises(NaverError):
        parse_response(body, ["테스트"], START, END)


@pytest.mark.parametrize("body", [{}, {"errorCode": "bad"}, {"error": {}}, {"errMsg": "bad"}])
def test_bad_schema_and_api_error(body):
    with pytest.raises(NaverError):
        parse_response(body, ["테스트"], START, END)


def test_batching():
    assert list(batches(list(range(12)))) == [list(range(5)), list(range(5, 10)), [10, 11]]


@pytest.mark.parametrize("provider,path,header", [
    ("hub", "/search-trend/v1/search", "X-NCP-APIGW-API-KEY"),
    ("legacy", "/v1/datalab/search", "X-Naver-Client-Secret")])
def test_search_request_and_cache(provider, path, header):
    client, http = client_with(response(), provider=provider)
    for _ in range(2):
        client.fetch("search", ["테스트"], START, END)
    assert http.post.call_count == 1
    args, kwargs = http.post.call_args
    assert args[0].endswith(path)
    assert kwargs["headers"][header] == "sensitive-test-value"
    assert kwargs["json"]["keywordGroups"] == [{"groupName": "테스트", "keywords": ["테스트"]}]
    assert kwargs["timeout"] == (5, 30)
    assert kwargs["allow_redirects"] is False


def test_shopping_contract():
    body = payload()
    body["results"][0]["keyword"] = body["results"][0].pop("keywords")
    client, http = client_with(response(body=body))
    client.fetch("shopping", ["테스트"], START, END, "50000000")
    args, kwargs = http.post.call_args
    assert args[0].endswith("/shopping/v1/category/keywords")
    assert kwargs["json"]["category"] == "50000000"
    assert kwargs["json"]["keyword"] == [{"name": "테스트", "param": ["테스트"]}]


@pytest.mark.parametrize("status", [400, 401, 403, 302])
def test_no_retry_permanent_error_and_no_secret(status, caplog):
    client, http = client_with(response(status))
    with pytest.raises(NaverError) as exc:
        client.fetch("search", ["테스트"], START, END)
    assert http.post.call_count == 1
    assert "sensitive-test-value" not in str(exc.value) + caplog.text


def test_retry_transient_and_timeout():
    client, http = client_with(requests.Timeout(), response(503), response())
    client.fetch("search", ["테스트"], START, END)
    assert client.call_count == 3


def test_rate_limit_retry_bounded():
    client, http = client_with(response(429), response(429), response(429))
    with pytest.raises(NaverError):
        client.fetch("search", ["테스트"], START, END)
    assert http.post.call_count == 3


def test_missing_category_and_invalid_dates_do_not_call():
    client, http = client_with()
    with pytest.raises(ValueError):
        client.fetch("shopping", ["테스트"], START, END)
    with pytest.raises(ValueError):
        client.fetch("search", ["테스트"], END, START)
    http.post.assert_not_called()
