"""每日积分领取的离线测试。

覆盖：会话解析优先级、状态映射、领取判定、结果渲染，以及用本地 mock 服务
跑一遍真实的 summary → claim → 复核流程。全程不访问外网，不使用真实会话。
"""
from __future__ import annotations

import io
import json
import pathlib
import sys
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import loomy_checkin_claim as claim  # noqa: E402


class _NoRealConfig:
    """让 resolve_session 找不到真实配置文件，测试只依赖注入的会话来源。"""

    def setUp(self):
        self._original_path = claim.session_path
        claim.session_path = lambda: pathlib.Path("/nonexistent/loomy-session.json")
        self.addCleanup(setattr, claim, "session_path", self._original_path)
        super().setUp()


def run_cli(*args: str) -> tuple:
    """跑一次命令行入口，返回 (退出码, 解析后的 JSON)。"""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = claim.main(list(args) + ["--json"])
    lines = [line for line in buffer.getvalue().splitlines() if line.strip()]
    payload = json.loads(lines[-1]) if lines else {}
    return code, payload


class SessionResolutionTest(_NoRealConfig, unittest.TestCase):
    def test_file_value_wins(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "s.json"
            path.write_text(json.dumps({"session": "file-value"}), encoding="utf-8")
            token, source = claim.resolve_session(str(path), False, None, {})
            self.assertEqual((token, source), ("file-value", "session-file"))

    def test_stdin_before_arg(self):
        token, source = claim.resolve_session(None, True, "arg-value", {})
        self.assertEqual(source, "session-stdin")

    def test_env_and_config_file(self):
        token, source = claim.resolve_session(None, False, None, {"LOOMY_SESSION": "env-value"})
        self.assertEqual((token, source), ("env-value", "env"))

    def test_missing_session(self):
        token, source = claim.resolve_session(None, False, None, {})
        self.assertEqual(token, None)
        self.assertEqual(source, "none")


class ClassifyTest(unittest.TestCase):
    def _summary(self, status):
        return {"permanent": 100, "daily": 0,
                "dailyCheckIn": {"status": status, "amount": 5000, "businessDate": "2026-12-12"}}

    def test_claimed_when_status_flips(self):
        before = self._summary("available")
        after = self._summary("claimed")
        payload = {"success": True, "code": "000000", "desc": "成功"}
        self.assertEqual(claim.classify_claim(200, payload, before, after), "claimed")

    def test_already_claimed_when_no_change(self):
        before = self._summary("claimed")
        after = self._summary("claimed")
        payload = {"success": True, "code": "000000", "desc": "成功"}
        self.assertEqual(claim.classify_claim(200, payload, before, after), "already_claimed_today")

    def test_unauthenticated(self):
        payload = {"success": False, "code": "UNAUTHENTICATED", "error": "请先登录"}
        self.assertEqual(claim.classify_claim(401, payload, None, None), "session_expired")

    def test_verification_required(self):
        payload = {"success": False, "code": "FREE_REWARD_VERIFICATION_REQUIRED"}
        self.assertEqual(claim.classify_claim(200, payload, None, None), "verification_required")

    def test_unparsed_response(self):
        payload = {"_unparsed": True}
        self.assertEqual(claim.classify_claim(500, payload, None, None), "unknown_result")

    def test_rejected(self):
        payload = {"success": False, "code": "100001", "desc": "拒绝"}
        self.assertEqual(claim.classify_claim(200, payload, None, None), "service_rejected")


class MarkdownTest(unittest.TestCase):
    def test_claimed_renders_amount_and_delta(self):
        payload = {
            "status": "claimed", "amount": 5000, "business_date": "2026-12-12",
            "daily_before": 0, "daily_after": 5000, "checkin_before": "available",
            "checkin_after": "claimed", "permanent": 10883,
            "resets_at": "2026-12-12T16:00:00.000Z", "message": "已领取。",
        }
        text = claim.render_markdown(payload)
        self.assertIn("+5,000", text)
        self.assertIn("5,000（+5,000）", text)
        self.assertIn("claimed", text)

    def test_no_token_in_render(self):
        payload = {"status": "claimed", "amount": 5000, "message": "已领取。"}
        text = claim.render_markdown(payload)
        for secret in ("session", "token", "Bearer"):
            self.assertNotIn(secret, text)


class MockServerTest(_NoRealConfig, unittest.TestCase):
    """用本地 mock 服务跑一遍真实请求链路，验证请求路径与判定。"""

    calls = []

    class Handler(BaseHTTPRequestHandler):
        def _send(self, payload, status=200):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            MockServerTest.calls.append(("GET", self.path, self.headers.get("token")))
            if self.path.endswith("/auth/points-summary"):
                status = "claimed" if MockServerTest.claimed else "available"
                self._send({"success": True, "data": {
                    "permanent": 10883, "daily": 0 if not MockServerTest.claimed else 5000,
                    "dailyCheckIn": {"status": status, "amount": 5000,
                                     "businessDate": "2026-12-12",
                                     "resetsAt": "2026-12-12T16:00:00.000Z"}}})
            else:
                self._send({"success": False, "code": "NOT_FOUND"}, 404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8")
            MockServerTest.calls.append(("POST", self.path, raw))
            # 领取成功后，后续的复核请求应看到 claimed
            MockServerTest.claimed = True
            self._send({"success": True, "code": "000000", "desc": "成功",
                        "data": {"dailyCheckIn": {"status": "claimed", "amount": 5000}}})

        def log_message(self, *args):  # 静音
            pass

    @classmethod
    def setUpClass(cls):
        cls.original_base = claim.WORKSPACE_BASE
        cls.claimed = False
        cls.server = HTTPServer(("127.0.0.1", 0), cls.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        super().setUp()
        MockServerTest.calls = []
        MockServerTest.claimed = False
        claim.WORKSPACE_BASE = "http://127.0.0.1:%d" % self.port
        self.addCleanup(setattr, claim, "WORKSPACE_BASE", MockServerTest.original_base)

    def test_claim_sends_post_then_verifies(self):
        code, payload = run_cli("claim", "--session", "test-token", "--date", "2026-12-12")
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "claimed")
        methods = [call[0] for call in MockServerTest.calls]
        self.assertEqual(methods, ["GET", "POST", "GET"])
        self.assertIn("/api/workspace/points/daily-check-in", [call[1] for call in MockServerTest.calls])
        self.assertEqual(MockServerTest.calls[0][2], "test-token")
        self.assertTrue(payload["network_request_sent"])

    def test_claim_skips_post_when_already_claimed(self):
        MockServerTest.claimed = True
        code, payload = run_cli("claim", "--session", "test-token", "--date", "2026-12-12")
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "already_claimed_today")
        self.assertFalse(payload["network_request_sent"])
        self.assertTrue(all(call[0] == "GET" for call in MockServerTest.calls))

    def test_dry_run_never_posts(self):
        code, payload = run_cli("claim", "--session", "test-token", "--date", "2026-12-12", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "dry_run")
        self.assertTrue(all(call[0] == "GET" for call in MockServerTest.calls))

    def test_attempt_limit_blocks_request(self):
        code, payload = run_cli("claim", "--session", "test-token", "--date", "2026-12-12",
                                "--attempt", "4")
        self.assertEqual(code, 4)
        self.assertEqual(payload["status"], "daily_attempt_limit")
        self.assertEqual(MockServerTest.calls, [])

    def test_bad_date_is_config_error(self):
        code, payload = run_cli("claim", "--session", "test-token", "--date", "12-12")
        self.assertEqual(code, 6)
        self.assertEqual(payload["status"], "config_error")

    def test_missing_session_is_login_required(self):
        code, payload = run_cli("claim", "--date", "2026-12-12")
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "client_login_required")


if __name__ == "__main__":
    unittest.main()
