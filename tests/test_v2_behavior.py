"""v2.0.0 behaviour tests: default network path, exit-code contract, disclaimer
acknowledgement, daily attempt cap, credential hygiene, browser-guided `login`
and the universal `save-session` fallback.

Everything is offline: the local mock server stands in for the Loomy endpoint and
a fake `ego-browser` stands in for the host's page-automation runner. No real
browser is opened and no cookie database is ever touched.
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
        _, out, _ = run(["checkin", "--json"])
        message = json.loads(out)["message"]
        self.assertIn("不会自动串起登录流程", message)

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

    def test_session_file_created_0600(self):
        if os.name == "nt":
            self.skipTest("POSIX mode bits are not meaningful on Windows")
        path = lc.save_session(SECRET)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_ack_and_attempt_files_created_0600(self):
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


class LoginFlowTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    BROWSER_SESSION = "FakeBrowserSession0123456789"

    def test_runner_missing_returns_login_flow_unavailable(self):
        self.hide_runner()
        code, out, _ = run(["login", "--json", "--confirm-login-done"])
        payload = json.loads(out)
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "login_flow_unavailable")
        self.assertFalse(payload["runner_found"])

    def test_open_phase_failure_returns_login_flow_unavailable(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        with mock.patch.dict(os.environ, {"FAKE_RUNNER_FAIL": "1"}):
            code, out, _ = run(["login", "--json", "--confirm-login-done"])
        payload = json.loads(out)
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "login_flow_unavailable")
        self.assertIn("sdk_missing", payload["message"])

    def test_runner_missing_guides_to_save_session(self):
        self.hide_runner()
        _, out, _ = run(["login", "--json", "--confirm-login-done"])
        self.assertIn("save-session", json.loads(out)["message"])

    def test_no_confirmation_in_non_tty_is_login_confirmation_required(self):
        """A missing confirmation is "waiting for the user", not a bad argument.

        exit 2 tells the host to stop and ask the user; exit 6 would read as
        "wrong flags" and invite an agent to retry with tweaked arguments.
        """
        self.install_fake_runner(self.BROWSER_SESSION)
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            code, out, _ = run(["login", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "login_confirmation_required")

    def test_unconfirmed_login_leaves_a_reclaimable_pending_record(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            run(["login", "--json"])
        pending = self.state_dir / "pending-login.json"
        self.assertTrue(pending.is_file(), "an open page must be reclaimable later")
        record = json.loads(pending.read_text())
        self.assertTrue(record["runtime_id"].startswith("loomy-login-"))
        # nothing credential-shaped may end up in the state directory
        assert_no_secret(self, pending.read_text(), "pending record")

    def test_next_login_run_reclaims_the_previous_space(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            run(["login", "--json"])
        pending = self.state_dir / "pending-login.json"
        self.assertTrue(pending.is_file())
        # a confirmed run starts by reclaiming, then ends clean
        code, _, _ = run(["login", "--json", "--confirm-login-done",
                          "--session-key", "session"])
        self.assertEqual(code, 0)
        self.assertFalse(pending.is_file(), "the pending record must be cleared")

    def test_unknown_key_reports_key_names_only(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        code, out, _ = run(["login", "--json", "--confirm-login-done"])
        payload = json.loads(out)
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "session_key_not_found")
        self.assertIn("session", payload["key_names"])
        self.assertIn("loomy.device.fingerprint", payload["key_names"])
        assert_no_secret(self, out, "key listing")
        self.assertNotIn(self.BROWSER_SESSION[:4], out)

    def test_key_flow_saves_session_at_0600(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        code, out, err = run(["login", "--json", "--confirm-login-done",
                              "--session-key", "session"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "session_saved")
        self.assertFalse(payload["network_request_sent"])
        stored = json.loads((self.config_dir / "session.json").read_text())
        self.assertEqual(stored["session"], self.BROWSER_SESSION)
        for text in (out, err):
            self.assertNotIn(self.BROWSER_SESSION, text)
            self.assertNotIn(self.BROWSER_SESSION[:4], text)
        if os.name != "nt":
            mode = stat.S_IMODE((self.config_dir / "session.json").stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_human_login_output_carries_three_warnings(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        code, out, _ = run(["login", "--confirm-login-done", "--session-key", "session"])
        self.assertEqual(code, 0)
        for warning in lc.CREDENTIAL_WARNINGS:
            self.assertIn(warning, out)
        self.assertIn(lc.NOTE_LOCAL, out, "login sends no request, so the neutral notice is used")

    def test_login_never_sends_a_checkin_request(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        self.respond(200, {"code": "000000"})
        run(["login", "--json", "--confirm-login-done", "--session-key", "session"])
        self.assertEqual(support.Handler.posts, [], "login must not call the check-in endpoint")

    def test_login_does_not_touch_login_form_fields(self):
        source = (support.ROOT / "scripts" / "browser_login.js").read_text(encoding="utf-8")
        for forbidden in ("document.cookie", "page.cdp(", "getAllCookies",
                          "input[name", "querySelector('input", "fetch(", "XMLHttpRequest"):
            self.assertNotIn(forbidden, source, "browser_login.js must not use %r" % forbidden)

    def test_browser_script_opens_official_login_page_only(self):
        source = (support.ROOT / "scripts" / "browser_login.js").read_text(encoding="utf-8")
        self.assertIn("localStorage", source)
        self.assertIn("Object.keys", source)
        self.assertIn("0o600", source)
        # ego-browser runs scripts in an ESM Node runtime: no `require`.
        self.assertNotIn("require(", source)
        self.assertNotIn("page.cdp", source)

    def test_browser_script_shape_matches_ego_runtime(self):
        """Three constraints discovered against the real ego-browser CLI."""
        source = (support.ROOT / "scripts" / "browser_login.js").read_text(encoding="utf-8")
        # A leading shebang makes the -e payload evaluate as a classic script,
        # so `await` degrades to an identifier ("await is not defined").
        self.assertFalse(source.lstrip().startswith("#!"))
        # Top-level await is the only thing ego waits for; bare IIFE exits early.
        self.assertIn("await (async () => {", source)
        # ego swallows stdout after an await, so the report must be a file.
        self.assertIn('CFG.report', source)
        self.assertIn("node:fs/promises", source)

    def test_browser_script_releases_its_task_space(self):
        """``close``/``read`` must call ``space.finish({ keep: [] })``.

        ego keeps the TaskSpace name after its pages are closed, so a run that
        never finishes the space leaks one registration per attempt.
        """
        source = (support.ROOT / "scripts" / "browser_login.js").read_text(encoding="utf-8")
        self.assertIn("space.finish", source)
        self.assertIn("keep: []", source)
        self.assertEqual(source.count("await finishSpace();"), 4,
                         "close phase + the three exits of `read` "
                         "(no key / key has no value / value written)")

    def test_open_phase_does_not_release_the_space(self):
        """The page opened by `open` must survive: the user logs in there."""
        source = (support.ROOT / "scripts" / "browser_login.js").read_text(encoding="utf-8")
        open_branch = source.split('if (CFG.phase === "open")')[1].split("if (!CFG.key)")[0]
        self.assertNotIn("finishSpace", open_branch)

    def test_rendered_script_carries_paths_but_no_secret(self):
        rendered = lc._render_script("open", "session", pathlib.Path("/tmp/x.out"),
                                     pathlib.Path("/tmp/x.json"), "loomy-login-test")
        self.assertIn("/tmp/x.out", rendered)
        self.assertIn("/tmp/x.json", rendered)
        self.assertIn("loomy-login-test", rendered)
        self.assertNotIn(SECRET, rendered)

    def test_runtime_id_is_unique_per_attempt(self):
        first, second = lc.new_runtime_id(), lc.new_runtime_id()
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("loomy-login-"))

    def test_login_writes_no_temporary_session_files(self):
        self.install_fake_runner(self.BROWSER_SESSION)
        run(["login", "--json", "--confirm-login-done", "--session-key", "session"])
        leftovers = list(pathlib.Path(self.tmp.name).glob("loomy-login-*"))
        self.assertEqual(leftovers, [], "the 0600 temp file must be removed")


class SaveSessionTests(support.ServerCase):
    module_name = "loomy_checkin_v2"

    def test_save_session_from_stdin(self):
        with mock.patch.object(sys, "stdin", io.StringIO(SECRET + "\n")):
            code, out, err = run(["save-session", "--json", "--session-stdin"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "session_saved")
        stored = json.loads((self.config_dir / "session.json").read_text())
        self.assertEqual(stored["session"], SECRET)
        for text in (out, err):
            assert_no_secret(self, text, "save-session output")
        if os.name != "nt":
            mode = stat.S_IMODE((self.config_dir / "session.json").stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_save_session_from_file(self):
        path = pathlib.Path(self.tmp.name) / "mine.txt"
        path.write_text(SECRET + "\n", encoding="utf-8")
        code, out, _ = run(["save-session", "--json", "--session-file", str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["session_origin"], "session file")
        stored = json.loads((self.config_dir / "session.json").read_text())
        self.assertEqual(stored["session"], SECRET)

    def test_save_session_without_input_is_config_error(self):
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            code, out, _ = run(["save-session", "--json"])
        self.assertEqual(code, 6)
        self.assertEqual(json.loads(out)["status"], "config_error")

    def test_save_session_never_reads_stdin_implicitly(self):
        # The v2.0.1 bug: leftover pipe content was stored and reported as
        # session_saved. Without --session-stdin nothing may be read at all.
        code, out, _ = run(["save-session", "--json"]) if False else (None, None, None)
        with mock.patch.object(sys, "stdin", io.StringIO("leftover-garbage-from-previous-command\n")):
            code, out, _ = run(["save-session", "--json"])
        self.assertEqual(code, 6)
        self.assertEqual(json.loads(out)["status"], "config_error")
        self.assertFalse((self.config_dir / "session.json").exists(), "must not write a session")

    def test_save_session_interactive_prompt_still_works(self):
        with mock.patch.object(sys.stdin, "isatty", return_value=True), \
                mock.patch.object(lc.getpass, "getpass", return_value=SECRET):
            code, out, _ = run(["save-session", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["session_origin"], "interactive prompt")
        stored = json.loads((self.config_dir / "session.json").read_text())
        self.assertEqual(stored["session"], SECRET)
        for text in (out,):
            assert_no_secret(self, text, "interactive save output")

    def test_session_file_of_another_owner_is_refused(self):
        if os.name == "nt":
            self.skipTest("os.getuid does not exist on Windows")
        path = pathlib.Path(self.tmp.name) / "foreign.txt"
        path.write_text(SECRET, encoding="utf-8")
        with mock.patch.object(lc.os, "getuid", return_value=os.getuid() + 1):
            token, reason = lc._from_session_file(str(path))
        self.assertIsNone(token)
        self.assertIn("not owned by the current user", reason)

    def test_save_session_missing_file_is_config_error(self):
        code, out, _ = run(["save-session", "--json",
                            "--session-file", str(pathlib.Path(self.tmp.name) / "nope")])
        self.assertEqual(code, 6)
        self.assertIn("not found", json.loads(out)["message"])

    def test_save_session_accepts_discouraged_flag(self):
        code, _, _ = run(["save-session", "--json", "--session", SECRET])
        self.assertEqual(code, 0)
        stored = json.loads((self.config_dir / "session.json").read_text())
        self.assertEqual(stored["session"], SECRET)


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

    def test_status_reports_browser_login_availability(self):
        self.hide_runner()
        _, out, _ = run(["status", "--json"])
        self.assertFalse(json.loads(out)["browser_login_available"])
        self.install_fake_runner()
        _, out, _ = run(["status", "--json"])
        self.assertTrue(json.loads(out)["browser_login_available"])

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
