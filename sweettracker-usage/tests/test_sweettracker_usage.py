"""실제 API를 호출하지 않는 사용량 조회 테스트."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sweettracker_usage as client


FAKE_KEY = "test-key-not-a-real-credential"


def response_bytes(**overrides):
    payload = {
        "key": FAKE_KEY,
        "totalAmount": 10000,
        "leftAmount": 7500,
        "startDate": "2026-10-01 00:00:00",
        "endDate": "2026-10-31 23:59:59",
    }
    payload.update(overrides)
    return json.dumps(payload).encode("utf-8")


class UsageTests(unittest.TestCase):
    def test_post_json_contract_and_usage_calculation(self):
        with patch.object(client, "urlopen", return_value=io.BytesIO(response_bytes())) as request:
            usage = client.get_usage(FAKE_KEY)
        sent = request.call_args.args[0]
        self.assertEqual(sent.full_url, "https://info.sweettracker.co.kr/api/v1/key/usage")
        self.assertEqual(sent.get_method(), "POST")
        self.assertEqual(sent.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(sent.data), {"t_key": FAKE_KEY})
        self.assertEqual(request.call_args.kwargs["timeout"], 15)
        self.assertEqual(usage["usedAmount"], 2500)
        self.assertEqual(usage["usagePercent"], 25.0)
        self.assertNotIn("key", usage)
        self.assertNotIn(FAKE_KEY, json.dumps(usage))

    def test_empty_key_does_not_send_request(self):
        with patch.object(client, "urlopen") as request:
            with self.assertRaises(client.SweetTrackerError):
                client.get_usage("  ")
        request.assert_not_called()

    def test_zero_allowance_and_fully_used_allowance(self):
        for total, remaining, used, percent in [(0, 0, 0, None), (100, 0, 100, 100.0)]:
            with self.subTest(total=total):
                with patch.object(client, "urlopen", return_value=io.BytesIO(
                    response_bytes(totalAmount=total, leftAmount=remaining)
                )):
                    usage = client.get_usage(FAKE_KEY)
                self.assertEqual(usage["usedAmount"], used)
                self.assertEqual(usage["usagePercent"], percent)

    def test_missing_or_invalid_counts_are_not_reported_as_usage(self):
        for fields in [
            {"totalAmount": None}, {"leftAmount": None},
            {"totalAmount": True}, {"leftAmount": "7500"},
            {"leftAmount": 1.5}, {"leftAmount": -1},
            {"leftAmount": 10001}, {"totalAmount": -1},
            {"status": False},
        ]:
            with self.subTest(fields=fields):
                with patch.object(client, "urlopen", return_value=io.BytesIO(response_bytes(**fields))):
                    with self.assertRaises(client.SweetTrackerError):
                        client.get_usage(FAKE_KEY)

    def test_http_errors_do_not_expose_key_in_body_or_reason(self):
        for status in [400, 401, 403, 404, 429, 500, 503]:
            with self.subTest(status=status):
                error = HTTPError(client.USAGE_URL, status, FAKE_KEY, {}, io.BytesIO(FAKE_KEY.encode()))
                with patch.object(client, "urlopen", side_effect=error):
                    with self.assertRaises(client.SweetTrackerError) as caught:
                        client.get_usage(FAKE_KEY)
                self.assertIn(f"HTTP {status}", str(caught.exception))
                self.assertNotIn(FAKE_KEY, str(caught.exception))

    def test_network_errors_and_timeouts(self):
        for error in [URLError(FAKE_KEY), TimeoutError(FAKE_KEY)]:
            with self.subTest(error=type(error).__name__):
                with patch.object(client, "urlopen", side_effect=error):
                    with self.assertRaises(client.SweetTrackerError) as caught:
                        client.get_usage(FAKE_KEY)
                self.assertNotIn(FAKE_KEY, str(caught.exception))

    def test_malformed_responses(self):
        for raw in [b"<html>error</html>", b"\xff", b"[]", b"null", b"{}"]:
            with self.subTest(raw=raw):
                with patch.object(client, "urlopen", return_value=io.BytesIO(raw)):
                    with self.assertRaises(client.SweetTrackerError):
                        client.get_usage(FAKE_KEY)

    def test_cli_json_excludes_api_key(self):
        output = io.StringIO()
        with patch.dict(os.environ, {"SWEETTRACKER_API_KEY": FAKE_KEY}):
            with patch.object(client, "urlopen", return_value=io.BytesIO(response_bytes())):
                with contextlib.redirect_stdout(output):
                    exit_code = client.main(["--json"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(json.loads(output.getvalue())["usedAmount"], 2500)
        self.assertNotIn(FAKE_KEY, output.getvalue())

    def test_cli_failure_sets_exit_code_and_stderr(self):
        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, {"SWEETTRACKER_API_KEY": FAKE_KEY}):
            with patch.object(client, "urlopen", side_effect=TimeoutError(FAKE_KEY)):
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    exit_code = client.main([])
        self.assertEqual(exit_code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("조회 실패", errors.getvalue())
        self.assertNotIn(FAKE_KEY, errors.getvalue())


if __name__ == "__main__":
    unittest.main()
