"""Shared offline harness for the Loomy check-in test suite.

Every test runs against a local ``http.server`` on 127.0.0.1 so the suite can
never reach the real Loomy endpoint and never needs a real credential.
"""
from __future__ import annotations

import http.server
import importlib.util
import os
import pathlib
import socketserver
import tempfile
import threading
import unittest
import urllib.request

ROOT = pathlib.Path(__file__).parents[1]
SCRIPT = ROOT / "scripts" / "loomy_checkin.py"

ENV_KEYS = (
    "LOOMY_CHECKIN_CONFIG_DIR",
    "LOOMY_CHECKIN_STATE_DIR",
    "LOOMY_SESSION",
    "LOOMY_SESSION_FILE",
    "LOOMY_" + "TOKENS",  # v1 multi-account variable, removed in 2.0
)


_MODULE_CACHE = {}


def load_module(name):
    """Load (and cache) the skill module so every test sees one instance.

    Caching is essential: if a second copy were created, the ``FIRST_LOGIN_URL``
    patch applied in ``ServerCase.setUp`` would not be visible to the copy the
    tests call, and the suite could reach the production host.
    """
    if name not in _MODULE_CACHE:
        spec = importlib.util.spec_from_file_location(name, SCRIPT)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        _MODULE_CACHE[name] = module
    return _MODULE_CACHE[name]


class Handler(http.server.BaseHTTPRequestHandler):
    route = {}
    seen_headers = {}
    posts = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        Handler.posts.append(self.path)
        Handler.seen_headers = {k.lower(): v for k, v in self.headers.items()}
        status, body, extra = Handler.route.get(
            self.path, (404, {"code": "not_found"}, {})
        )
        payload = body if isinstance(body, bytes) else _encode(body)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for key, value in extra.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def _encode(body):
    import json

    if isinstance(body, str):
        return body.encode("utf-8")
    return json.dumps(body).encode("utf-8")


class FailingOpener(urllib.request.OpenerDirector):
    """Minimal opener that always raises a given exception."""

    def __init__(self, error):
        super().__init__()
        self._error = error

    def open(self, fullurl, data=None, timeout=None):
        raise self._error


FAKE_RUNNER_SOURCE = '''#!/usr/bin/env python3
"""Stand-in for the host page-automation runner (ego-browser).

Mirrors the real protocol: the script arrives as the value of ``-e``, the report
is written to ``CFG.report`` (a file - ego swallows stdout after an await), and
the session value lands in ``CFG.out``. No browser is opened.
"""
import json
import os
import re
import sys

argv = sys.argv[1:]
source = ""
for index, token in enumerate(argv[:-1]):
    if token in ("-e", "--eval"):
        source = argv[index + 1]

match = re.search(r"const CFG = (\\{.*?\\});", source, re.S)
cfg = json.loads(match.group(1)) if match else {}
KEYS = ["loomy.device.fingerprint", "session", "theme"]
SESSION = __SESSION__


def report(payload):
    path = cfg.get("report")
    if path:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload))
    print(json.dumps(payload))


if os.environ.get("FAKE_RUNNER_FAIL") == "1":
    report({"ok": False, "reason": "sdk_missing"})
    sys.exit(0)

phase = cfg.get("phase")
if phase == "close":
    report({"ok": True, "phase": "close"})
    sys.exit(0)
if phase == "open":
    report({"ok": True, "phase": "open"})
    sys.exit(0)

key = cfg.get("key") or ""
if not key or key != "session":
    report({"ok": False, "reason": "key_not_found", "keys": KEYS})
    sys.exit(0)

out = cfg.get("out") or ""
if not out:
    report({"ok": False, "reason": "runner_failed"})
    sys.exit(0)

with open(out, "w", encoding="utf-8") as handle:
    handle.write(SESSION)
report({"ok": True, "phase": "read"})
'''


class ServerCase(unittest.TestCase):
    module_name = "loomy_checkin"

    @classmethod
    def setUpClass(cls):
        cls.server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.lc = load_module(cls.module_name)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.route = {}
        Handler.seen_headers = {}
        Handler.posts = []
        self.url = "http://127.0.0.1:%d/api/v1/points/first-login" % self.port
        self.tmp = tempfile.TemporaryDirectory()
        self.config_dir = pathlib.Path(self.tmp.name) / "config"
        self.state_dir = pathlib.Path(self.tmp.name) / "state"
        os.environ["LOOMY_CHECKIN_CONFIG_DIR"] = str(self.config_dir)
        os.environ["LOOMY_CHECKIN_STATE_DIR"] = str(self.state_dir)
        os.environ.pop("LOOMY_SESSION", None)
        os.environ.pop("LOOMY_SESSION_FILE", None)
        self._saved_path = os.environ.get("PATH", "")
        self._saved_url = self.lc.FIRST_LOGIN_URL
        self.lc.FIRST_LOGIN_URL = self.url
        self._saved_build_opener = self.lc.build_opener
        self.lc.build_opener = self._local_only_opener

    def _local_only_opener(self, allowed_host=None, *args, **kwargs):
        """Hard guard: the suite must never open a socket to the real host."""
        if allowed_host not in (None, "127.0.0.1", "localhost"):
            raise AssertionError(
                "refusing to open a connection to %r during tests" % (allowed_host,)
            )
        return self._saved_build_opener(allowed_host or "127.0.0.1")

    def install_fake_runner(self, session_value="FakeBrowserSession0123456789"):
        """Put a fake `ego-browser` first on PATH and return its directory."""
        bin_dir = pathlib.Path(self.tmp.name) / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        runner = bin_dir / "ego-browser"
        runner.write_text(
            FAKE_RUNNER_SOURCE.replace("__SESSION__", repr(session_value)),
            encoding="utf-8",
        )
        runner.chmod(0o755)
        os.environ["PATH"] = str(bin_dir) + os.pathsep + self._saved_path
        return bin_dir

    def hide_runner(self):
        """Point PATH at an empty directory so `shutil.which` finds nothing."""
        empty = pathlib.Path(self.tmp.name) / "emptybin"
        empty.mkdir(parents=True, exist_ok=True)
        os.environ["PATH"] = str(empty)

    def tearDown(self):
        self.lc.FIRST_LOGIN_URL = self._saved_url
        self.lc.build_opener = self._saved_build_opener
        os.environ["PATH"] = self._saved_path
        self.tmp.cleanup()
        for key in ENV_KEYS:
            os.environ.pop(key, None)

    # -- helpers ----------------------------------------------------------
    def respond(self, status=200, body=None, path="/api/v1/points/first-login", extra=None):
        Handler.route[path] = (status, {} if body is None else body, extra or {})

    def session_file(self, token="unit-test-session-abcdef", name="session.json"):
        self.config_dir.mkdir(parents=True, exist_ok=True)
        path = self.config_dir / name
        path.write_text('{"session": "%s"}' % token, encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path

    def state_file(self, name):
        return self.state_dir / name
