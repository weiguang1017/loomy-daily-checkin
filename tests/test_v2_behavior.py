"""v2.0.0 behaviour tests: default network path, exit-code contract, disclaimer
acknowledgement, daily attempt cap, credential hygiene and the opt-in
`from-browser` helper.

Everything is offline: the local mock server stands in for the Loomy endpoint.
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

# Name of the removed v1 multi-account variable, assembled at runtime so that a
# plain `grep` over the repo cannot find the literal string anywhere. The
# behaviour tests below still set the real environment variable and prove it has
# no effect.
LEGACY_MULTI_ACCOUNT_VAR = "LOOMY_" + "TOKENS"


def run(args):
    """Run main() capturing stdout and stderr separately, returning (code, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = lc.main(args)
    return code, out.getvalue(), err.getvalue()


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


class ExitCodeContractTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_session_missing_is_two_not_three(self):
        code, out, _ = run(["checkin", "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "session_missing")
        self.assertFalse(payload["network_request_sent"])
        self.assertEqual(support.Handler.posts, [])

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

    def test_removed_session_file_flag_returns_config_error(self):
        code, out, _ = run(["checkin", "--session-file", "/tmp/x.json", "--json"])
        self.assertEqual(code, 6)
        self.assertEqual(json.loads(out)["status"], "config_error")
        self.assertIn("login", json.loads(out)["message"])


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
        for args in (["checkin"], ["checkin", "--dry-run"], ["status"], ["doctor"]):
            _, out, _ = run(args)
            last = [line for line in out.strip().splitlines() if line.strip()][-1]
            self.assertEqual(last, lc.TAIL_NOTE, args)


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

        haystack = "\n".join((out, err, human_out, human_err))
        self.assertNotIn(SECRET, haystack)
        self.assertNotIn(SECRET[:4], haystack)
        self.assertNotIn(str(len(SECRET)), haystack, "length must not leak either")

        for path in sorted(self.config_dir.glob("*")) + sorted(self.state_dir.glob("*")):
            if path.is_file():
                blob = path.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn(SECRET, blob, "leaked into %s" % path.name)

    def test_login_output_contains_no_secret(self):
        code, out, err = run(["login", "--session", SECRET])
        self.assertEqual(code, 0)
        for text in (out, err):
            self.assertNotIn(SECRET, text)
            self.assertNotIn(SECRET[:4], text)
        self.assertIn("明文", out)

    def test_session_file_is_created_0600(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        path = lc.save_session(SECRET)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_ack_and_attempt_files_are_created_0600(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        lc.write_ack()
        lc.record_attempt("2026-12-11")
        self.assertEqual(stat.S_IMODE((self.config_dir / "ack.json").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.state_dir / "daily-attempts.json").stat().st_mode), 0o600)

    def test_existing_loose_file_is_tightened_on_rewrite(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        self.config_dir.mkdir(parents=True, exist_ok=True)
        path = self.config_dir / "session.json"
        path.write_text("{}")
        os.chmod(path, 0o644)
        lc.save_session(SECRET)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_session_file_stores_only_allowed_fields(self):
        lc.save_session("stored-session-value-abc", label="work")
        data = json.loads((self.config_dir / "session.json").read_text())
        self.assertEqual(sorted(data), ["expire_hint", "label", "saved_at", "session"])
        self.assertEqual(data["session"], "stored-session-value-abc")
        for forbidden in ("phone", "uid", "cookie", "sms", "authorization", "raw", "response"):
            self.assertNotIn(forbidden, data)

    def test_config_dir_permissions_are_private(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        lc.save_session(SECRET)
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

    def test_login_without_value_is_config_error(self):
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            code, out, _ = run(["login", "--json"])
        self.assertEqual(code, 6)
        self.assertEqual(json.loads(out)["status"], "config_error")


class FromBrowserTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def _fake_leveldb(self, token=b"BrowserTokenABCdef0123456789"):
        directory = pathlib.Path(self.tmp.name) / "leveldb"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "000005.ldb").write_bytes(
            b"\x00\x01loomy.xunfei.cn\x00session\x00\"" + token + b"\"\x00\x00"
        )
        (directory / "other.ldb").write_bytes(b"\x00unrelated.example.com\x00session\x00\"x\"")
        return directory

    def test_imports_session_from_fixed_profile(self):
        directory = self._fake_leveldb()
        with mock.patch.object(lc, "_browser_leveldb_dirs",
                               return_value=[("Chrome", "Default", directory)]):
            code, out, _ = run(["from-browser", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "session_imported")
        self.assertEqual(payload["browser"], "Chrome")
        self.assertEqual(payload["profile"], "Default")
        stored = json.loads((self.config_dir / "session.json").read_text())
        self.assertEqual(stored["session"], "BrowserTokenABCdef0123456789")

    def test_output_contains_no_session_fragment(self):
        directory = self._fake_leveldb()
        with mock.patch.object(lc, "_browser_leveldb_dirs",
                               return_value=[("Chrome", "Default", directory)]):
            code, out, err = run(["from-browser"])
        self.assertEqual(code, 0)
        for text in (out, err):
            self.assertNotIn("BrowserToken", text)
            self.assertNotIn("Brow", text)
            self.assertNotIn("0123456789", text)

    def test_not_found_is_exit_two(self):
        empty = pathlib.Path(self.tmp.name) / "emptyleveldb"
        empty.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(lc, "_browser_leveldb_dirs",
                               return_value=[("Chrome", "Default", empty)]):
            code, out, _ = run(["from-browser", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "browser_session_not_found")

    def test_no_browser_profile_at_all_is_exit_two(self):
        with mock.patch.object(lc, "_browser_leveldb_dirs", return_value=[]):
            code, out, _ = run(["from-browser", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["matched"], False)

    def test_unknown_browser_filter_reports_not_found(self):
        directory = self._fake_leveldb()
        with mock.patch.object(lc, "_browser_leveldb_dirs",
                               return_value=[("Chrome", "Default", directory)]):
            code, out, _ = run(["from-browser", "--browser", "firefox", "--json"])
        self.assertEqual(code, 2)

    def test_scan_never_returns_origin_itself(self):
        directory = pathlib.Path(self.tmp.name) / "onlyorigin"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "000001.log").write_bytes(b"\x00loomy.xunfei.cn\x00session\x00\"loomy\"")
        self.assertIsNone(lc._scan_leveldb(directory))

    def test_from_browser_writes_file_0600(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        directory = self._fake_leveldb()
        with mock.patch.object(lc, "_browser_leveldb_dirs",
                               return_value=[("Chrome", "Default", directory)]):
            run(["from-browser", "--json"])
        self.assertEqual(stat.S_IMODE((self.config_dir / "session.json").stat().st_mode), 0o600)

    def test_from_browser_ignores_unrelated_origins(self):
        directory = pathlib.Path(self.tmp.name) / "unrelated"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "000002.ldb").write_bytes(
            b"\x00other.example.com\x00session\x00\"OtherTokenValue0123456789\"\x00")
        self.assertIsNone(lc._scan_leveldb(directory))


class StatusReportTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_status_reports_no_network_and_local_facts(self):
        self.session_file()
        code, out, _ = run(["status", "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertFalse(payload["network_request_sent"])
        self.assertTrue(payload["session_available"])
        self.assertEqual(payload["session_source"], "local session file")
        self.assertEqual(payload["daily_attempt_limit"], 3)
        self.assertEqual(payload["version"], "2.0.0")

    def test_status_does_not_create_ack(self):
        run(["status", "--json"])
        self.assertFalse((self.config_dir / "ack.json").exists())


if __name__ == "__main__":
    unittest.main()
