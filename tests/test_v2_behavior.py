"""Behaviour tests: default network path, exit-code contract, disclaimer
acknowledgement, daily attempt cap, credential hygiene, and the absence of any
credential-acquisition capability in v3.

Everything is offline: the local mock server stands in for the Loomy endpoint.
No browser is opened, no cookie database is touched, and no credential file is
ever written by the skill.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import stat
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

lc = support.load_module("loomy_checkin_v2")

SECRET = "Zq9" * 21  # 63 chars, deliberately distinctive

# The removed v1 multi-account variable. It is spelled out on purpose: the
# requirement is that the *implementation* has no multi-account path, and a test
# that sets the real variable and still observes exactly one POST is stronger
# evidence than a grep over source code.
LEGACY_MULTI_ACCOUNT_VAR = "LOOMY_TOKENS"


def run(args):
    """Run main() capturing stdout and stderr separately, returning (code, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = lc.main(args)
    return code, out.getvalue(), err.getvalue()


def assert_no_secret(testcase, text, label="text"):
    testcase.assertNotIn(SECRET, text, "secret leaked into %s" % label)
    testcase.assertNotIn(SECRET[:4], text, "secret prefix leaked into %s" % label)
    testcase.assertNotIn(str(len(SECRET)), text, "secret length leaked into %s" % label)


class DefaultNetworkTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_checkin_sends_request_without_consent(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        code, out, _ = run(["checkin", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(len(support.Handler.posts), 1)
        self.assertTrue(json.loads(out)["network_request_sent"])

    def test_consent_flag_is_accepted_and_ignored(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        code, out, err = run(["checkin", "--consent-unofficial-api", "--json"])
        self.assertEqual(code, 0, "deprecated flag must not raise unrecognized arguments")
        self.assertNotIn("unrecognized", err.lower())
        self.assertEqual(len(support.Handler.posts), 1)

    def test_deprecated_consent_flag_keeps_working_in_human_mode(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        code, out, _ = run(["checkin", "--consent-unofficial-api"])
        self.assertEqual(code, 0)
        self.assertIn(lc.TAIL_NOTE, out)

    def test_dry_run_sends_nothing(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        code, out, _ = run(["checkin", "--dry-run", "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "dry_run")
        self.assertFalse(payload["network_request_sent"])
        self.assertTrue(payload["would_send_request"])
        self.assertTrue(payload["unofficial_api"])
        self.assertEqual(support.Handler.posts, [])

    def test_dry_run_exits_zero_without_session(self):
        code, out, _ = run(["checkin", "--dry-run", "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertFalse(payload["would_send_request"])

    def test_second_call_same_day_skips_network(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        run(["checkin", "--json"])
        support.Handler.posts = []
        code, out, _ = run(["checkin", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "already_processed_today")
        self.assertEqual(support.Handler.posts, [])


class AttemptCounterTests(support.ServerCase):
    """One counter, one name.

    A pre-request snapshot published as ``daily_attempts_today`` next to a
    post-request ``attempts_today`` made every integrator off by exactly one.
    """

    module_name = "loomy_checkin_v2"

    def test_checkin_exposes_exactly_one_attempt_counter(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        code, out, _ = run(["checkin", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertIn("attempts_today", payload)
        self.assertNotIn("daily_attempts_today", payload)
        self.assertEqual(payload["attempts_today"], 1)

    def test_status_uses_the_same_counter_name(self):
        _, out, _ = run(["status", "--json"])
        payload = json.loads(out)
        self.assertIn("attempts_today", payload)
        self.assertNotIn("daily_attempts_today", payload)

    def test_counter_never_disagrees_with_the_ledger(self):
        self.respond(503, {})
        self.session_file()
        run(["checkin", "--json", "--force"])
        _, out, _ = run(["status", "--json"])
        ledger = json.loads((self.state_dir / "daily-attempts.json").read_text())
        self.assertEqual(json.loads(out)["attempts_today"], ledger["count"])

    def test_dry_run_reports_the_pre_request_snapshot(self):
        self.session_file()
        _, out, _ = run(["checkin", "--json", "--dry-run"])
        payload = json.loads(out)
        self.assertEqual(payload["attempts_today"], 0)
        self.assertNotIn("daily_attempts_today", payload)


class ExitCodeContractTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_no_session_returns_client_login_required_exit_two(self):
        code, out, _ = run(["checkin", "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "client_login_required")
        self.assertFalse(payload["network_request_sent"])
        self.assertEqual(support.Handler.posts, [])

    def test_no_session_message_does_not_auto_chain_login(self):
        """With no session the skill must stop and explain, never start a login
        flow of its own and never read browser data on the user's behalf."""
        _, out, _ = run(["checkin", "--json"])
        message = json.loads(out)["message"]
        self.assertIn("不读取浏览器登录数据", message)
        self.assertIn("不保存凭证", message)
        self.assertIn("--session-file", message)

    def test_session_expired_is_two(self):
        self.respond(200, {"code": "100002", "desc": "登录已失效"})
        self.session_file()
        code, out, _ = run(["checkin", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "session_expired")

    def test_rate_limited_is_four(self):
        self.respond(429, {})
        self.session_file()
        code, out, _ = run(["checkin", "--json"])
        self.assertEqual(code, 4)
        self.assertEqual(json.loads(out)["status"], "rate_limited")

    def test_unknown_result_is_five(self):
        self.respond(200, {"code": "888888"})
        self.session_file()
        self.assertEqual(run(["checkin", "--json"])[0], 5)

    def test_daily_attempt_limit_is_four(self):
        self.respond(500, {})
        self.session_file()
        for _ in range(lc.MAX_DAILY_ATTEMPTS):
            self.assertEqual(run(["checkin", "--json", "--force"])[0], 4)
        support.Handler.posts = []
        code, out, _ = run(["checkin", "--json", "--force"])
        self.assertEqual(code, 4)
        self.assertEqual(json.loads(out)["status"], "daily_attempt_limit")
        self.assertEqual(support.Handler.posts, [], "attempt cap must stop all requests")

    def test_attempt_counter_persists_across_runs(self):
        self.respond(503, {})
        self.session_file()
        run(["checkin", "--json", "--force"])
        run(["checkin", "--json", "--force"])
        data = json.loads((self.state_dir / "daily-attempts.json").read_text())
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["date"], lc._today())

    def test_force_does_not_bypass_attempt_cap(self):
        self.respond(500, {})
        self.session_file()
        for _ in range(lc.MAX_DAILY_ATTEMPTS):
            run(["checkin", "--json", "--force"])
        support.Handler.posts = []
        run(["checkin", "--json", "--force"])
        self.assertEqual(support.Handler.posts, [])


class DisclaimerTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_first_run_prints_full_disclaimer_and_writes_ack(self):
        code, out, _ = run(["checkin", "--dry-run"])
        self.assertEqual(code, 0)
        for line in lc.DISCLAIMER_LINES:
            self.assertIn(line, out)
        ack = json.loads((self.config_dir / "ack.json").read_text())
        self.assertEqual(sorted(ack), ["acknowledged_at", "disclaimer_version"])
        self.assertEqual(ack["disclaimer_version"], lc.DISCLAIMER_VERSION)

    def test_second_run_hides_disclaimer(self):
        run(["checkin", "--dry-run"])
        code, out, _ = run(["checkin", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertNotIn(lc.DISCLAIMER_LINES[0], out)

    def test_version_mismatch_shows_disclaimer_again(self):
        run(["checkin", "--dry-run"])
        path = self.config_dir / "ack.json"
        path.write_text(json.dumps({"disclaimer_version": 0, "acknowledged_at": "x"}))
        code, out, _ = run(["checkin", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn(lc.DISCLAIMER_LINES[0], out)
        ack = json.loads(path.read_text())
        self.assertEqual(ack["disclaimer_version"], lc.DISCLAIMER_VERSION)

    def test_json_first_run_keeps_stdout_parseable(self):
        code, out, err = run(["checkin", "--dry-run", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(payload["unofficial_api"])
        self.assertIn(lc.DISCLAIMER_LINES[0], err)

    def test_every_json_payload_has_unofficial_api_and_disclaimer(self):
        for args in (["status", "--json"], ["doctor", "--json"],
                     ["checkin", "--dry-run", "--json"], ["checkin", "--json"]):
            code, out, _ = run(args)
            payload = json.loads(out)
            self.assertTrue(payload["unofficial_api"], args)
            self.assertEqual(payload["disclaimer"], lc.DISCLAIMER_SHORT)
            self.assertIn(code, (0, 2, 3, 4, 5, 6))

    def test_human_output_ends_with_fixed_notice(self):
        self.respond(200, {"code": "000000"})
        self.session_file()
        for args in (["checkin"], ["checkin", "--force"]):
            _, out, _ = run(args)
            last = [line for line in out.strip().splitlines() if line.strip()][-1]
            self.assertEqual(last, lc.TAIL_NOTE, args)

    def test_local_only_commands_use_the_neutral_notice(self):
        # A command that sends nothing must not say "this call is unofficial".
        for args in (["status"], ["doctor"], ["checkin", "--dry-run"], ["checkin"]):
            _, out, _ = run(args)
            if not out.strip():
                continue
            last = [line for line in out.strip().splitlines() if line.strip()][-1]
            self.assertEqual(last, lc.NOTE_LOCAL, args)
            self.assertNotIn("本次调用", last)


class SessionSourceTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_session_file_source_is_used_for_checkin(self):
        self.respond(200, {"code": "000000"})
        path = pathlib.Path(self.tmp.name) / "mine.txt"
        path.write_text(SECRET, encoding="utf-8")
        code, out, _ = run(["checkin", "--json", "--session-file", str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["session_source"], "session file")
        self.assertEqual(support.Handler.seen_headers.get("token"), SECRET)

    def test_session_stdin_source_is_used_for_checkin(self):
        self.respond(200, {"code": "000000"})
        with mock.patch.object(sys, "stdin", io.StringIO(SECRET + "\n")):
            code, out, _ = run(["checkin", "--json", "--session-stdin"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["session_source"], "stdin")
        self.assertEqual(support.Handler.seen_headers.get("token"), SECRET)

    def test_empty_stdin_returns_login_required(self):
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            code, out, _ = run(["checkin", "--json", "--session-stdin"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "client_login_required")

    def test_session_flag_help_warns_about_shell_history(self):
        helptext = lc.build_parser().format_help()
        self.assertIn("--session-file", helptext)
        self.assertIn("--session-stdin", helptext)
        self.assertIn("shell history", helptext)
        self.assertIn("discouraged", helptext)

    def test_help_contains_no_realistic_token_example(self):
        helptext = lc.build_parser().format_help()
        self.assertNotIn("eyJ", helptext)


class CredentialHygieneTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_secret_never_appears_in_output_or_state(self):
        self.respond(200, {"code": "000000"})
        code, out, err = run(["checkin", "--json", "--session", SECRET])
        self.assertEqual(code, 0)
        self.assertEqual(len(support.Handler.posts), 1, "mock only asserts a token header arrived")
        self.assertEqual(support.Handler.seen_headers.get("token"), SECRET)

        human_code, human_out, human_err = run(["checkin", "--force", "--session", SECRET])
        self.assertEqual(human_code, 0)

        for label, text in (("json stdout", out), ("json stderr", err),
                            ("human stdout", human_out), ("human stderr", human_err)):
            assert_no_secret(self, text, label)

        for path in sorted(self.config_dir.glob("*")) + sorted(self.state_dir.glob("*")):
            if path.is_file():
                blob = path.read_text(encoding="utf-8", errors="replace")
                assert_no_secret(self, blob, path.name)

    def test_ack_and_attempt_files_created_0600(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        lc.write_ack()
        lc.record_attempt("2026-12-11")
        self.assertEqual(stat.S_IMODE((self.config_dir / "ack.json").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.state_dir / "daily-attempts.json").stat().st_mode), 0o600)

    def test_skill_never_writes_a_credential_file(self):
        """The only file the skill may create in its config dir is ack.json."""
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        self.respond(200, {"code": "000000"})
        run(["checkin", "--session", SECRET])
        created = sorted(p.name for p in self.config_dir.glob("*")) if self.config_dir.exists() else []
        self.assertEqual(created, ["ack.json"], created)
        self.assertEqual(stat.S_IMODE(self.config_dir.stat().st_mode), 0o700)

    def test_loomy_tokens_is_not_a_supported_source(self):
        os.environ[LEGACY_MULTI_ACCOUNT_VAR] = "work|%s&home|second-session-value" % SECRET
        self.respond(200, {"code": "000000"})
        self.session_file()
        code, out, _ = run(["checkin", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(len(support.Handler.posts), 1, "must never loop over multiple accounts")
        self.assertNotIn("tokens", out.lower())

    def test_source_has_no_multi_account_variable(self):
        source = (support.ROOT / "scripts" / "loomy_checkin.py").read_text(encoding="utf-8")
        self.assertNotIn(LEGACY_MULTI_ACCOUNT_VAR, source)
        self.assertNotIn("multi", source.lower())


class ProductionGuardTests(support.ServerCase):
    """The host allowlist must live in production code, not in this fixture."""

    module_name = "loomy_checkin_v2"

    def test_non_allowlisted_host_is_refused(self):
        with self.assertRaises(ValueError):
            lc.request_first_login(url="https://evil.example.com/api", token=SECRET, timeout=2)

    def test_plain_http_to_production_host_is_refused(self):
        with self.assertRaises(ValueError):
            lc.request_first_login(
                url="http://loomyad.xunfei.cn/api/v1/points/first-login", token=SECRET, timeout=2)

    def test_other_xunfei_host_is_refused(self):
        with self.assertRaises(ValueError):
            lc.request_first_login(url="https://evil.xunfei.cn/api", token=SECRET, timeout=2)

    def test_loopback_and_production_https_are_allowed(self):
        self.assertTrue(lc._url_is_allowed("http://127.0.0.1:8080/x"))
        self.assertTrue(lc._url_is_allowed("http://localhost:8080/x"))
        self.assertTrue(lc._url_is_allowed(lc.FIRST_LOGIN_URL))

    def test_guard_runs_before_any_socket_work(self):
        # If the guard were missing this would raise URLError after connecting.
        with self.assertRaises(ValueError):
            lc.request_first_login(url="https://example.invalid/x", token=SECRET, timeout=1)


class StatusReportTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_status_reports_no_network_and_local_facts(self):
        self.session_file()
        code, out, _ = run(["status", "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertFalse(payload["network_request_sent"])
        self.assertTrue(payload["session_available"])
        self.assertEqual(payload["session_source"], "environment variable")
        self.assertEqual(payload["daily_attempt_limit"], 3)
        self.assertEqual(payload["version"], "3.0.0")

    def test_status_exposes_no_browser_or_storage_capability(self):
        """v3 removed every browser/credential capability; status must not
        advertise one, and no such helper may still exist in the module."""
        _, out, _ = run(["status", "--json"])
        payload = json.loads(out)
        for key in payload:
            self.assertNotIn("browser", key.lower(), key)
            self.assertNotIn("login_flow", key.lower(), key)
        for gone in ("browser_runner_available", "cmd_login", "cmd_save_session",
                     "save_session", "_run_phase"):
            self.assertFalse(hasattr(lc, gone), gone)

    def test_status_does_not_create_ack(self):
        run(["status", "--json"])
        self.assertFalse((self.config_dir / "ack.json").exists())

    def test_status_never_claims_the_session_works(self):
        """A stored value passing a shape check is not a working session."""
        self.session_file()
        _, out, err = run(["status"])
        text = out + err
        self.assertIn("有效性未验证", text)
        self.assertNotIn("登录态：可用", text)
        self.assertIn(lc.SESSION_VALIDITY_NOTE, text)

    def test_status_marks_session_validity_in_json(self):
        self.session_file()
        payload = json.loads(run(["status", "--json"])[1])
        self.assertEqual(payload["session_validity"], "unverified")

    def test_status_without_session_reports_no_validity(self):
        payload = json.loads(run(["status", "--json"])[1])
        self.assertEqual(payload["session_validity"], "none")


if __name__ == "__main__":
    unittest.main()
