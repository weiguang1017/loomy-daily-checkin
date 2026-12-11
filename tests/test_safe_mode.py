"""Offline tests for the Loomy check-in skill.

A local HTTP server stands in for the Loomy endpoint so every branch is
exercised for real (status codes, headers, timeouts) without touching the
production service or any real credential.
"""
import contextlib
import http.server
import importlib.util
import io
import json
import os
import pathlib
import socketserver
import tempfile
import threading
import unittest
import urllib.request

ROOT = pathlib.Path(__file__).parents[1]
SCRIPT = ROOT / "scripts" / "loomy_checkin.py"
SPEC = importlib.util.spec_from_file_location("loomy_checkin", SCRIPT)
lc = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(lc)

ORIGINAL_URL = lc.FIRST_LOGIN_URL


class _FailingOpener(urllib.request.OpenerDirector):
    """Minimal opener that always raises a given exception."""

    def __init__(self, error):
        super().__init__()
        self._error = error

    def open(self, fullurl, data=None, timeout=None):
        raise self._error


class _Handler(http.server.BaseHTTPRequestHandler):
    route = {}
    seen_headers = {}

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        _Handler.seen_headers = {k.lower(): v for k, v in self.headers.items()}
        status, body, extra = _Handler.route.get(self.path, (404, {"code": "not_found"}, {}))
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for key, value in extra.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = socketserver.TCPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _Handler.route = {}
        _Handler.seen_headers = {}
        self.url = "http://127.0.0.1:%d/api/v1/points/first-login" % self.port
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LOOMY_CHECKIN_STATE_DIR"] = self.tmp.name
        # Force every command-level call onto the local test server so the
        # suite can never reach the real Loomy endpoint.
        self._saved_url = lc.FIRST_LOGIN_URL
        lc.FIRST_LOGIN_URL = self.url

    def tearDown(self):
        lc.FIRST_LOGIN_URL = self._saved_url
        self.tmp.cleanup()
        for key in ("LOOMY_CHECKIN_STATE_DIR", "LOOMY_SESSION", "LOOMY_SESSION_FILE"):
            os.environ.pop(key, None)

    def post(self, timeout=5.0, token="dummy-session-value-123456"):
        return lc.request_first_login(url=self.url, token=token, timeout=timeout)


class TransportTests(ServerCase):
    def test_success_payload_and_headers(self):
        _Handler.route["/api/v1/points/first-login"] = (
            200, {"code": "000000", "data": {"dailyBalance": 5000}}, {})
        status, payload = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(payload["code"], "000000")
        self.assertEqual(_Handler.seen_headers.get("token"), "dummy-session-value-123456")
        self.assertEqual(_Handler.seen_headers.get("authorization"),
                         "Bearer dummy-session-value-123456")
        self.assertEqual(_Handler.seen_headers.get("content-type"), "application/json")

    def test_empty_body_is_parsed_as_empty_dict(self):
        _Handler.route["/api/v1/points/first-login"] = (200, {}, {})
        status, payload = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(payload, {})

    def test_network_error_propagates(self):
        with self.assertRaises(lc.urllib.error.URLError):
            lc.request_first_login(url=self.url, token="x" * 20, timeout=2,
                                   opener=_FailingOpener(lc.urllib.error.URLError("boom")))


class ClassifyTests(unittest.TestCase):
    def test_success(self):
        result = lc.classify(200, {"code": "000000", "data": {"dailyBalance": 4895}})
        self.assertEqual(result["status"], "checked_in")
        self.assertEqual(result["daily_balance"], 4895)

    def test_nested_balance(self):
        result = lc.classify(200, {"code": "000000", "data": {"data": {"dailyBalance": 12}}})
        self.assertEqual(result["daily_balance"], 12)

    def test_success_without_balance(self):
        result = lc.classify(200, {"code": "000000"})
        self.assertEqual(result["status"], "checked_in")
        self.assertNotIn("daily_balance", result)

    def test_auth_by_status(self):
        self.assertEqual(lc.classify(401, {})["status"], "session_invalid")
        self.assertEqual(lc.classify(403, {})["status"], "session_invalid")

    def test_auth_by_business_code(self):
        self.assertEqual(lc.classify(200, {"code": "020002"})["status"], "session_invalid")
        self.assertEqual(lc.classify(200, {"code": "100002"})["status"], "session_invalid")

    def test_rate_limited(self):
        self.assertEqual(lc.classify(429, {})["status"], "service_rejected")

    def test_server_error(self):
        self.assertEqual(lc.classify(500, {})["status"], "service_rejected")
        self.assertEqual(lc.classify(503, {})["status"], "service_rejected")

    def test_unknown_code(self):
        result = lc.classify(200, {"code": "999999"})
        self.assertEqual(result["status"], "unknown_result")
        self.assertEqual(result["code"], "999999")

    def test_empty_payload(self):
        self.assertEqual(lc.classify(200, {})["status"], "unknown_result")


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LOOMY_CHECKIN_STATE_DIR"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()
        for key in ("LOOMY_CHECKIN_STATE_DIR", "LOOMY_SESSION", "LOOMY_SESSION_FILE"):
            os.environ.pop(key, None)

    def test_explicit_file_with_session_field(self):
        path = pathlib.Path(self.tmp.name) / "auth-session.json"
        path.write_text(json.dumps({"session": "abcdefghijklmnop", "phone": "1"}))
        token, source = lc.resolve_session(str(path))
        self.assertEqual(token, "abcdefghijklmnop")
        self.assertEqual(source, "explicit file")

    def test_explicit_file_missing(self):
        token, reason = lc.resolve_session(str(pathlib.Path(self.tmp.name) / "nope.json"))
        self.assertIsNone(token)
        self.assertIn("not found", reason)

    def test_file_without_session_field(self):
        path = pathlib.Path(self.tmp.name) / "x.json"
        path.write_text(json.dumps({"updatedAt": 1}))
        token, reason = lc.resolve_session(str(path))
        self.assertIsNone(token)
        self.assertIn("no session field", reason)

    def test_env_session_wins_over_defaults(self):
        os.environ["LOOMY_SESSION"] = "env-session-value-123"
        token, source = lc.resolve_session()
        self.assertEqual(token, "env-session-value-123")
        self.assertEqual(source, "environment variable")

    def test_marker_roundtrip_stores_date_only(self):
        lc.write_marker("2026-12-11")
        data = json.loads((pathlib.Path(self.tmp.name) / "last-success.json").read_text())
        self.assertEqual(data, {"date": "2026-12-11"})


class CommandTests(ServerCase):
    def test_status_never_sends_request(self):
        _Handler.route["/api/v1/points/first-login"] = (200, {"code": "000000"}, {})
        self.assertEqual(lc.main(["status", "--json"]), 0)
        self.assertEqual(_Handler.seen_headers, {})

    def test_checkin_without_consent_is_noop(self):
        _Handler.route["/api/v1/points/first-login"] = (200, {"code": "000000"}, {})
        os.environ["LOOMY_SESSION"] = "consent-test-session-123"
        self.assertEqual(lc.main(["checkin", "--json"]), 0)
        self.assertEqual(_Handler.seen_headers, {})

    def test_checkin_without_session_returns_login_required(self):
        os.environ["HOME"] = self.tmp.name
        self.assertEqual(lc.main(["checkin", "--json", "--consent-unofficial-api"]), 2)

    def _session_file(self):
        path = pathlib.Path(self.tmp.name) / "s.json"
        path.write_text(json.dumps({"session": "unit-test-session-abcdef"}))
        return str(path)

    def test_checkin_success_writes_marker(self):
        _Handler.route["/api/v1/points/first-login"] = (
            200, {"code": "000000", "data": {"dailyBalance": 5000}}, {})
        code = lc.main(["checkin", "--json", "--consent-unofficial-api",
                        "--session-file", self._session_file()])
        self.assertEqual(code, 0)
        marker = json.loads((pathlib.Path(self.tmp.name) / "last-success.json").read_text())
        self.assertIn("date", marker)

    def test_second_run_same_day_is_idempotent(self):
        _Handler.route["/api/v1/points/first-login"] = (200, {"code": "000000"}, {})
        session = self._session_file()
        lc.main(["checkin", "--json", "--consent-unofficial-api", "--session-file", session])
        _Handler.seen_headers = {}
        self.assertEqual(
            lc.main(["checkin", "--json", "--consent-unofficial-api", "--session-file", session]), 0)
        self.assertEqual(_Handler.seen_headers, {}, "second run must not hit the network")

    def test_force_bypasses_marker(self):
        _Handler.route["/api/v1/points/first-login"] = (200, {"code": "000000"}, {})
        session = self._session_file()
        lc.main(["checkin", "--json", "--consent-unofficial-api", "--session-file", session])
        _Handler.seen_headers = {}
        lc.main(["checkin", "--json", "--consent-unofficial-api", "--force",
                 "--session-file", session])
        self.assertTrue(_Handler.seen_headers, "--force must reach the network")

    def test_checkin_auth_failure_exit_code(self):
        _Handler.route["/api/v1/points/first-login"] = (200, {"code": "020002"}, {})
        code = lc.main(["checkin", "--json", "--consent-unofficial-api",
                        "--session-file", self._session_file()])
        self.assertEqual(code, 2)

    def test_checkin_rate_limited_exit_code(self):
        _Handler.route["/api/v1/points/first-login"] = (429, {}, {})
        code = lc.main(["checkin", "--json", "--consent-unofficial-api",
                        "--session-file", self._session_file()])
        self.assertEqual(code, 4)

    def test_checkin_unknown_exit_code(self):
        _Handler.route["/api/v1/points/first-login"] = (200, {"code": "123456"}, {})
        code = lc.main(["checkin", "--json", "--consent-unofficial-api",
                        "--session-file", self._session_file()])
        self.assertEqual(code, 5)

    def test_invalid_timeout_is_usage_error(self):
        code = lc.main(["checkin", "--json", "--consent-unofficial-api",
                        "--timeout", "0", "--session-file", self._session_file()])
        self.assertEqual(code, 6)

    def test_doctor_reports_ok(self):
        self.assertEqual(lc.main(["doctor", "--json"]), 0)


class SecurityTests(ServerCase):
    def test_output_never_contains_token(self):
        secret = "super-secret-session-value-should-never-print"
        _Handler.route["/api/v1/points/first-login"] = (200, {"code": "000000"}, {})
        session = pathlib.Path(self.tmp.name) / "s.json"
        session.write_text(json.dumps({"session": secret}))
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            lc.main(["checkin", "--json", "--consent-unofficial-api",
                     "--session-file", str(session)])
        self.assertNotIn(secret, buffer.getvalue())

    def test_cross_host_redirect_is_blocked(self):
        handler = lc._SameHostRedirect("loomyad.xunfei.cn")
        with self.assertRaises(lc.urllib.error.HTTPError):
            handler.redirect_request(
                None, None, 302, "Found", {}, "https://evil.example.com/steal")

    def test_default_host_is_pinned_and_https(self):
        self.assertEqual(lc.API_HOST, "loomyad.xunfei.cn")
        self.assertTrue(ORIGINAL_URL.startswith("https://loomyad.xunfei.cn/"))


if __name__ == "__main__":
    unittest.main()
