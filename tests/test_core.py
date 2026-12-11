"""Core offline tests: transport, classification, session resolution, local state.

Ported from the v1.0.0 suite (31 checks) and updated where the v2.0.0 exit-code
contract renamed statuses (``session_invalid`` -> ``session_expired``, plus the
new ``session_missing`` / ``rate_limited`` names).

No test touches the real Loomy service.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

lc = support.load_module("loomy_checkin_core")
ORIGINAL_URL = lc.FIRST_LOGIN_URL


class TransportTests(support.ServerCase):
    module_name = "loomy_checkin_core"

    def post(self, timeout=5.0, token="dummy-session-value-123456"):
        return lc.request_first_login(url=self.url, token=token, timeout=timeout)

    def test_success_payload_and_headers(self):
        self.respond(200, {"code": "000000", "data": {"dailyBalance": 5000}})
        status, payload = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(payload["code"], "000000")
        self.assertEqual(support.Handler.seen_headers.get("token"),
                         "dummy-session-value-123456")
        self.assertEqual(support.Handler.seen_headers.get("authorization"),
                         "Bearer dummy-session-value-123456")
        self.assertEqual(support.Handler.seen_headers.get("content-type"),
                         "application/json")

    def test_empty_body_is_parsed_as_empty_dict(self):
        self.respond(200, {})
        status, payload = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(payload, {})

    def test_network_error_propagates(self):
        with self.assertRaises(lc.urllib.error.URLError):
            lc.request_first_login(
                url=self.url,
                token="x" * 20,
                timeout=2,
                opener=support.FailingOpener(lc.urllib.error.URLError("boom")),
            )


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
        self.assertEqual(lc.classify(401, {})["status"], "session_expired")
        self.assertEqual(lc.classify(403, {})["status"], "session_expired")

    def test_auth_by_business_code(self):
        self.assertEqual(lc.classify(200, {"code": "020002"})["status"], "session_expired")
        self.assertEqual(lc.classify(200, {"code": "100002"})["status"], "session_expired")

    def test_auth_message_mentions_no_auto_renew(self):
        message = lc.classify(200, {"code": "100002"})["message"]
        self.assertIn("不会自动续期", message)

    def test_rate_limited(self):
        self.assertEqual(lc.classify(429, {})["status"], "rate_limited")

    def test_server_error(self):
        self.assertEqual(lc.classify(500, {})["status"], "service_rejected")
        self.assertEqual(lc.classify(503, {})["status"], "service_rejected")

    def test_unknown_code(self):
        result = lc.classify(200, {"code": "999999"})
        self.assertEqual(result["status"], "unknown_result")
        self.assertEqual(result["code"], "999999")

    def test_empty_payload(self):
        self.assertEqual(lc.classify(200, {})["status"], "unknown_result")

    def test_exit_code_map_covers_every_status(self):
        for status in (
            "checked_in", "already_processed_today", "dry_run", "session_saved",
            "client_login_required", "session_missing", "session_expired",
            "session_key_not_found", "login_flow_unavailable", "network_error",
            "rate_limited", "service_rejected", "daily_attempt_limit",
            "unknown_result", "config_error",
        ):
            self.assertIn(status, lc.STATUS_EXIT, status)


class SessionTests(support.ServerCase):
    module_name = "loomy_checkin_core"

    def test_explicit_argument_session(self):
        token, source = lc.resolve_session("abcdefghijklmnop")
        self.assertEqual(token, "abcdefghijklmnop")
        self.assertEqual(source, "command line argument")

    def test_too_short_argument_is_rejected(self):
        token, source = lc.resolve_session("abc")
        self.assertIsNone(token)
        self.assertIn("too short", source)

    def test_env_session_used(self):
        os.environ["LOOMY_SESSION"] = "env-session-value-123"
        token, source = lc.resolve_session()
        self.assertEqual(token, "env-session-value-123")
        self.assertEqual(source, "environment variable")

    def test_argument_wins_over_env(self):
        os.environ["LOOMY_SESSION"] = "env-session-value-123"
        token, source = lc.resolve_session("argument-session-value")
        self.assertEqual(token, "argument-session-value")
        self.assertEqual(source, "command line argument")

    def test_local_session_file(self):
        self.session_file("file-session-value-abc")
        token, source = lc.resolve_session()
        self.assertEqual(token, "file-session-value-abc")
        self.assertEqual(source, "local session file")

    def test_explicit_session_file_argument(self):
        path = pathlib.Path(self.tmp.name) / "mine.txt"
        path.write_text("file-source-session-value\n", encoding="utf-8")
        token, source = lc.resolve_session(session_file=str(path))
        self.assertEqual(token, "file-source-session-value")
        self.assertEqual(source, "session file")

    def test_session_file_accepts_json_object(self):
        path = pathlib.Path(self.tmp.name) / "mine.json"
        path.write_text(json.dumps({"session": "json-file-session-value"}), encoding="utf-8")
        token, _ = lc.resolve_session(session_file=str(path))
        self.assertEqual(token, "json-file-session-value")

    def test_missing_explicit_session_file(self):
        token, reason = lc.resolve_session(session_file=str(pathlib.Path(self.tmp.name) / "nope"))
        self.assertIsNone(token)
        self.assertIn("not found", reason)

    def test_missing_session_file(self):
        token, reason = lc.resolve_session()
        self.assertIsNone(token)
        self.assertIn("no local session file", reason)

    def test_file_without_session_field(self):
        self.config_dir.mkdir(parents=True, exist_ok=True)
        (self.config_dir / "session.json").write_text(json.dumps({"saved_at": "x"}))
        token, reason = lc.resolve_session()
        self.assertIsNone(token)
        self.assertIn("no usable session field", reason)

    def test_loose_permissions_are_tightened(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        path = self.session_file("file-session-value-abc")
        os.chmod(path, 0o644)
        lc.resolve_session()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_marker_roundtrip_stores_date_only(self):
        lc.write_marker("2026-12-11")
        data = json.loads((self.state_dir / "last-success.json").read_text())
        self.assertEqual(data, {"date": "2026-12-11"})

    def test_attempt_counter_roundtrip(self):
        self.assertEqual(lc.read_attempts("2026-12-11"), 0)
        self.assertEqual(lc.record_attempt("2026-12-11"), 1)
        self.assertEqual(lc.record_attempt("2026-12-11"), 2)
        self.assertEqual(lc.read_attempts("2026-12-11"), 2)
        self.assertEqual(lc.read_attempts("2026-12-12"), 0, "a new day resets the counter")

    def test_attempt_file_only_stores_date_and_count(self):
        lc.record_attempt("2026-12-11")
        data = json.loads((self.state_dir / "daily-attempts.json").read_text())
        self.assertEqual(sorted(data), ["count", "date"])


class CommandTests(support.ServerCase):
    module_name = "loomy_checkin_core"

    def test_status_never_sends_request(self):
        self.respond(200, {"code": "000000"})
        self.assertEqual(lc.main(["status", "--json"]), 0)
        self.assertEqual(support.Handler.seen_headers, {})
        self.assertEqual(support.Handler.posts, [])

    def test_status_exit_zero_without_session(self):
        self.assertEqual(lc.main(["status"]), 0)

    def test_checkin_without_session_returns_exit_two(self):
        self.assertEqual(lc.main(["checkin", "--json"]), 2)
        self.assertEqual(support.Handler.posts, [])

    def test_checkin_success_writes_marker(self):
        self.respond(200, {"code": "000000", "data": {"dailyBalance": 5000}})
        self.session_file()
        self.assertEqual(lc.main(["checkin", "--json"]), 0)
        marker = json.loads((self.state_dir / "last-success.json").read_text())
        self.assertEqual(marker, {"date": lc._today()})

    def test_second_run_same_day_is_idempotent(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        lc.main(["checkin", "--json"])
        support.Handler.posts = []
        self.assertEqual(lc.main(["checkin", "--json"]), 0)
        self.assertEqual(support.Handler.posts, [], "second run must not hit the network")

    def test_force_bypasses_marker(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        lc.main(["checkin", "--json"])
        support.Handler.posts = []
        lc.main(["checkin", "--json", "--force"])
        self.assertEqual(len(support.Handler.posts), 1, "--force must reach the network")

    def test_checkin_auth_failure_exit_code(self):
        self.respond(200, {"code": "020002"})
        self.session_file()
        self.assertEqual(lc.main(["checkin", "--json"]), 2)

    def test_checkin_rate_limited_exit_code(self):
        self.respond(429, {})
        self.session_file()
        self.assertEqual(lc.main(["checkin", "--json"]), 4)

    def test_checkin_server_error_exit_code(self):
        self.respond(503, {})
        self.session_file()
        self.assertEqual(lc.main(["checkin", "--json"]), 4)

    def test_checkin_unknown_exit_code(self):
        self.respond(200, {"code": "123456"})
        self.session_file()
        self.assertEqual(lc.main(["checkin", "--json"]), 5)

    def test_network_error_exit_code(self):
        self.session_file()
        lc.FIRST_LOGIN_URL = "http://127.0.0.1:1/api/v1/points/first-login"
        self.assertEqual(lc.main(["checkin", "--json", "--timeout", "2"]), 3)

    def test_invalid_timeout_is_usage_error(self):
        self.session_file()
        self.assertEqual(lc.main(["checkin", "--json", "--timeout", "0"]), 6)
        self.assertEqual(lc.main(["checkin", "--json", "--timeout", "999"]), 6)

    def test_doctor_reports_ok(self):
        self.assertEqual(lc.main(["doctor", "--json"]), 0)

    def test_version_flag(self):
        with self.assertRaises(SystemExit) as caught:
            lc.main(["--version"])
        self.assertEqual(caught.exception.code, 0)


class SecurityTests(support.ServerCase):
    module_name = "loomy_checkin_core"

    def test_cross_host_redirect_is_blocked(self):
        handler = lc._SameHostRedirect("loomyad.xunfei.cn")
        with self.assertRaises(lc.urllib.error.HTTPError):
            handler.redirect_request(
                None, None, 302, "Found", {}, "https://evil.example.com/steal")

    def test_default_host_is_pinned_and_https(self):
        self.assertEqual(lc.API_HOST, "loomyad.xunfei.cn")
        self.assertTrue(ORIGINAL_URL.startswith("https://loomyad.xunfei.cn/"))
        self.assertEqual(lc.DEFAULT_TIMEOUT, 15.0)
        self.assertEqual(lc.MAX_BODY_BYTES, 64 * 1024)

    def test_tls_context_is_default_verified(self):
        opener = lc.build_opener()
        handlers = [h.__class__.__name__ for h in opener.handlers]
        self.assertIn("HTTPSHandler", handlers)
        self.assertIn("_SameHostRedirect", handlers)


if __name__ == "__main__":
    unittest.main()
