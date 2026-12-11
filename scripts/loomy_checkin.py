#!/usr/bin/env python3
"""Loomy daily points check-in - cross-client Agent Skill entry point (v2).

The ``checkin`` sub-command sends exactly one request per day by default. The
endpoint is *not* an official Loomy public API; it comes from third-party project
records. Every human-readable output ends with a fixed notice saying so, and
every ``--json`` payload carries ``unofficial_api: true``.

Session sources, in priority order (single account only):
    1. ``--session-file <path>``   a file the user keeps themselves
    2. ``--session-stdin``        read one line from stdin (no echo, no history)
    3. ``--session <value>``      discouraged: lands in shell history and ``ps``
    4. ``LOOMY_SESSION``          environment variable, temporary use only
    5. ``~/.config/loomy-daily-checkin/session.json``  long-term path (0600)

``login`` is the browser-guided helper: it opens the official web login page
through the host's page-automation runner (ego-browser), the **user** types their
own phone number and SMS code in that window, and only after the user explicitly
confirms does the skill read the session from the page's own localStorage. It
never reads cookies, never touches login form fields, never polls for login
state, never builds its own login page, and never calls ``checkin``.

``save-session`` is the universal fallback for hosts without page automation:
it takes a bare session value from a file or stdin and stores it at 0600.

Exit codes:
    0  checked_in / already_processed_today / dry_run / session_saved / local report
    2  client_login_required / session_expired / session_key_not_found /
       login_flow_unavailable
    3  network_error
    4  rate_limited / service_rejected / daily_attempt_limit
    5  unknown_result
    6  config_error

Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import getpass
import json
import os
import platform
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SKILL_VERSION = "2.0.0"

# Bump this whenever the disclaimer text changes; older acks stop matching and
# the full text is shown again.
DISCLAIMER_VERSION = 1

API_HOST = "loomyad.xunfei.cn"
FIRST_LOGIN_URL = "https://%s/api/v1/points/first-login" % API_HOST
WEB_LOGIN_URL = "https://loomy.xunfei.cn/web/login"
SUCCESS_CODE = "000000"
AUTH_ERROR_CODES = frozenset({"020002", "100002"})
DEFAULT_TIMEOUT = 15.0
MAX_BODY_BYTES = 64 * 1024
ALLOWED_HOSTS = frozenset({API_HOST, "127.0.0.1", "localhost"})
MAX_DAILY_ATTEMPTS = 3
SESSION_MIN_LEN = 8
EXPIRE_HINT_DAYS = 14

# Page-automation runner used by `login`. Overridable only through PATH, not
# through a shell string.
BROWSER_RUNNER = "ego-browser"
BROWSER_SCRIPT = Path(__file__).with_name("browser_login.js")
BROWSER_SESSION_ID = "loomy-login"
BROWSER_TIMEOUT_MS = 60000
BROWSER_PHASE_TIMEOUT = 90.0
MAX_KEYS_REPORTED = 20

EXIT_OK = 0
EXIT_LOGIN = 2
EXIT_NETWORK = 3
EXIT_REJECTED = 4
EXIT_UNKNOWN = 5
EXIT_USAGE = 6

STATUS_EXIT = {
    "checked_in": EXIT_OK,
    "already_processed_today": EXIT_OK,
    "dry_run": EXIT_OK,
    "session_saved": EXIT_OK,
    "ok": EXIT_OK,
    "client_login_required": EXIT_LOGIN,
    "session_missing": EXIT_LOGIN,  # accepted alias, same meaning
    "session_expired": EXIT_LOGIN,
    "session_key_not_found": EXIT_LOGIN,
    "login_flow_unavailable": EXIT_LOGIN,
    "login_confirmation_required": EXIT_LOGIN,
    "network_error": EXIT_NETWORK,
    "rate_limited": EXIT_REJECTED,
    "service_rejected": EXIT_REJECTED,
    "daily_attempt_limit": EXIT_REJECTED,
    "unknown_result": EXIT_UNKNOWN,
    "config_error": EXIT_USAGE,
}

DISCLAIMER_LINES = (
    "免责声明（版本 %d，首次运行展示一次）：" % DISCLAIMER_VERSION,
    "1. 本技能调用的接口来自第三方项目记录，不是 Loomy 官方公开接口，也未获 Loomy 官方确认。",
    "2. 接口可能随时变更、限流或失效，不保证积分到账；一切以 Loomy 官方客户端展示为准。",
    "3. 登录 session 会以明文保存在本机用户目录（文件权限 0600），不会上传给任何第三方；"
    "若怀疑泄露，请到网页版重新登录使旧 session 失效。",
)

TAIL_NOTE = (
    "提示：本次调用的不是 Loomy 官方公开接口，可能随时失效，不保证积分到账，"
    "请以官方客户端展示为准。"
)

NOTE_LOCAL = (
    "提示：本技能所调用的接口为非官方公开接口，可能随时失效，不保证积分到账，"
    "请以官方客户端展示为准。"
)

DISCLAIMER_SHORT = "非官方接口，可能随时失效，不保证积分到账，以官方客户端展示为准。"

CREDENTIAL_WARNINGS = (
    "1) 这是明文保存的登录态，等同密码：不要放入同步盘/网盘，不要提交到代码仓库。",
    "2) session 有效期约 %d 天，过期后请重新登录再更新。" % EXPIRE_HINT_DAYS,
    "3) 若怀疑泄露，请到 %s 重新登录，使旧 session 立即失效。" % WEB_LOGIN_URL,
)


# --------------------------------------------------------------------------
# Paths and private file handling
# --------------------------------------------------------------------------

def config_dir() -> Path:
    raw = os.environ.get("LOOMY_CHECKIN_CONFIG_DIR")
    return Path(raw).expanduser() if raw else Path.home() / ".config" / "loomy-daily-checkin"


def state_dir() -> Path:
    raw = os.environ.get("LOOMY_CHECKIN_STATE_DIR")
    return Path(raw).expanduser() if raw else Path.home() / ".cache" / "loomy-daily-checkin"


def session_path() -> Path:
    return config_dir() / "session.json"


def ack_path() -> Path:
    return config_dir() / "ack.json"


def attempts_path() -> Path:
    return state_dir() / "daily-attempts.json"


def marker_path() -> Path:
    return state_dir() / "last-success.json"


def _mkdir_private(directory: Path) -> None:
    """Create a directory with owner-only permissions (0700 on POSIX)."""
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        return
    try:
        os.chmod(str(directory), 0o700)
    except OSError:
        pass


def secure_write_json(path: Path, payload: Dict[str, Any]) -> None:
    """Write JSON so the file is never briefly world-readable.

    The file is created with mode 0600 *at open time* (``os.open`` mode
    argument) instead of writing first and chmod-ing afterwards, which would
    leave a readable window. If the file already existed, its mode is tightened
    after the rewrite.

    Honest limitation: on Windows ``os.chmod`` only toggles the read-only bit
    and does not change the ACL. On Windows this file is protected only by the
    inherited ACL of the user profile directory - that is *not* equivalent to
    0600.
    """
    _mkdir_private(path.parent)
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    existed = path.exists()
    handle = os.fdopen(
        os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
        "w",
        encoding="utf-8",
        newline="\n",
    )
    with handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    if existed and os.name != "nt":
        try:
            os.chmod(str(path), 0o600)
        except OSError:
            pass


def read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _warn_if_loose(path: Path) -> None:
    """Warn and tighten when a credential file is wider than 0600."""
    if os.name == "nt":
        return
    try:
        info = path.stat()
    except OSError:
        return
    try:
        if info.st_uid != os.getuid():
            return
    except AttributeError:
        return
    if info.st_mode & 0o077:
        print(
            "警告：%s 权限宽于 0600（当前 %o），已自动收紧为 0600。"
            % (path, info.st_mode & 0o777),
            file=sys.stderr,
        )
        try:
            os.chmod(str(path), 0o600)
        except OSError:
            pass


# --------------------------------------------------------------------------
# Disclaimer acknowledgement
# --------------------------------------------------------------------------

def read_ack() -> Dict[str, Any]:
    return read_json(ack_path())


def ack_is_current() -> bool:
    return read_ack().get("disclaimer_version") == DISCLAIMER_VERSION


def write_ack() -> None:
    """Store only the version and the timestamp - nothing else."""
    secure_write_json(
        ack_path(),
        {
            "disclaimer_version": DISCLAIMER_VERSION,
            "acknowledged_at": _now_iso(),
        },
    )


def ensure_disclaimer(as_json: bool) -> bool:
    """Show the full disclaimer once per DISCLAIMER_VERSION.

    Returns True when it was displayed this run. Under ``--json`` the lines go
    to stderr so stdout stays a single parseable JSON document.
    """
    if ack_is_current():
        return False
    stream = sys.stderr if as_json else sys.stdout
    for line in DISCLAIMER_LINES:
        print(line, file=stream)
    write_ack()
    return True


# --------------------------------------------------------------------------
# Session handling (single account)
# --------------------------------------------------------------------------

def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def _today() -> str:
    return _dt.date.today().isoformat()


def _valid_session(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if len(candidate) < SESSION_MIN_LEN:
        return None
    # A bare session never contains whitespace or newlines.
    if any(ch.isspace() for ch in candidate):
        return None
    return candidate


def _session_from_blob(raw: str) -> Optional[str]:
    """Accept either a bare value or a JSON object holding a session field."""
    text = (raw or "").strip()
    if not text:
        return None
    direct = _valid_session(text)
    if direct:
        return direct
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            return None
        if isinstance(data, dict):
            for key in ("session", "token", "access_token", "sessionToken"):
                candidate = _valid_session(data.get(key))
                if candidate:
                    return candidate
    return None


def _read_stdin_line() -> Optional[str]:
    try:
        return _valid_session(sys.stdin.readline())
    except (OSError, ValueError):
        return None


def _from_session_file(path: str) -> Tuple[Optional[str], str]:
    candidate_path = Path(path).expanduser()
    if not candidate_path.is_file():
        return None, "session file not found"
    # Refuse a file owned by somebody else: an agent could otherwise be talked
    # into reading an unrelated (or another user's) credential file.
    try:
        info = candidate_path.stat()
        owner = getattr(os, "getuid", None)
        if owner is not None and info.st_uid != owner():
            return None, "session file is not owned by the current user"
    except OSError:
        return None, "session file unreadable"
    _warn_if_loose(candidate_path)
    try:
        raw = candidate_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None, "session file unreadable"
    value = _session_from_blob(raw)
    if value:
        return value, "session file"
    return None, "session file has no usable session value"


def resolve_session(
    explicit: Optional[str] = None,
    session_file: Optional[str] = None,
    from_stdin: bool = False,
) -> Tuple[Optional[str], str]:
    """Resolve one session value and a non-sensitive source label.

    Priority matches the documented order. The token is never logged, echoed or
    written anywhere by this module.
    """
    if session_file:
        return _from_session_file(session_file)

    if from_stdin:
        value = _read_stdin_line()
        if value:
            return value, "stdin"
        return None, "stdin did not provide a usable session value"

    if explicit:
        value = _valid_session(explicit)
        if value:
            return value, "command line argument"
        return None, "command line argument is too short to be a session"

    value = _valid_session(os.environ.get("LOOMY_SESSION"))
    if value:
        return value, "environment variable"

    path = session_path()
    if not path.is_file():
        return None, "no local session file"
    _warn_if_loose(path)
    stored = _valid_session(read_json(path).get("session"))
    if stored:
        return stored, "local session file"
    return None, "local session file has no usable session field"


def save_session(value: Any, label: Optional[str] = None) -> Path:
    """Persist a session for long-term use.

    Only these fields are stored: ``session``, optional ``label``, ``saved_at``
    and ``expire_hint``. No phone number, uid, cookie, SMS code, raw response or
    full Authorization header is ever written.
    """
    token = _valid_session(value)
    if not token:
        raise ValueError("session value is missing or too short")
    now = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
    payload: Dict[str, Any] = {
        "session": token,
        "saved_at": now.isoformat(),
        "expire_hint": (now + _dt.timedelta(days=EXPIRE_HINT_DAYS)).date().isoformat(),
    }
    if label:
        payload["label"] = str(label)[:64]
    path = session_path()
    secure_write_json(path, payload)
    return path


# --------------------------------------------------------------------------
# Local state: same-day marker and daily attempt counter
# --------------------------------------------------------------------------

def read_marker() -> Dict[str, Any]:
    return read_json(marker_path())


def write_marker(day: str) -> None:
    secure_write_json(marker_path(), {"date": day})


def read_attempts(today: Optional[str] = None) -> int:
    today = today or _today()
    data = read_json(attempts_path())
    if data.get("date") != today:
        return 0
    count = data.get("count")
    return int(count) if isinstance(count, int) else 0


def record_attempt(today: Optional[str] = None) -> int:
    today = today or _today()
    count = read_attempts(today) + 1
    secure_write_json(attempts_path(), {"date": today, "count": count})
    return count


# --------------------------------------------------------------------------
# Client detection (local only, fixed locations, no directory walking)
# --------------------------------------------------------------------------

def detect_client() -> Dict[str, Any]:
    system = platform.system()
    found = False
    checked = 0
    try:
        if system == "Darwin":
            for candidate in (
                Path("/Applications/Loomy.app"),
                Path.home() / "Applications" / "Loomy.app",
            ):
                checked += 1
                if candidate.exists():
                    found = True
        elif system == "Windows":
            for env in ("PROGRAMFILES", "LOCALAPPDATA", "PROGRAMFILES(X86)"):
                base = os.environ.get(env)
                if base:
                    checked += 1
                    if (Path(base) / "Loomy" / "Loomy.exe").exists():
                        found = True
            if shutil.which("Loomy.exe"):
                found = True
                checked += 1
        else:
            if shutil.which("loomy"):
                found = True
                checked += 1
            for candidate in (Path("/opt/Loomy/loomy"), Path.home() / ".local" / "bin" / "loomy"):
                checked += 1
                if candidate.exists():
                    found = True
    except OSError:
        pass
    return {
        "system": system,
        "detected": found,
        "detection_scope": "fixed install locations and PATH only",
        "locations_checked": checked,
    }


# --------------------------------------------------------------------------
# Browser-guided login (page automation, opt-in, single origin)
# --------------------------------------------------------------------------

def browser_runner_available() -> bool:
    """True only when the host provides the page-automation runner."""
    return bool(shutil.which(BROWSER_RUNNER)) and BROWSER_SCRIPT.is_file()


def _render_script(phase: str, key: Optional[str] = None,
                   out_path: Optional[Path] = None,
                   report_path: Optional[Path] = None,
                   runtime_id: Optional[str] = None) -> str:
    """Fill the script template.

    ``ego-browser nodejs`` does not accept a script path: it evaluates ``-e`` or
    stdin. Piped stdin is evaluated as a classic script (no top-level await), so
    ``-e`` is used. Everything volatile is embedded as a JSON literal; the
    session value never appears in the script, so the visible ``-e`` argument
    carries no credential.
    """
    template = BROWSER_SCRIPT.read_text(encoding="utf-8")
    config = {
        "phase": phase,
        "url": WEB_LOGIN_URL,
        "key": key or "",
        "out": str(out_path or ""),
        "report": str(report_path or ""),
        "maxKeys": MAX_KEYS_REPORTED,
        "sessionId": runtime_id or BROWSER_SESSION_ID,
    }
    return template.replace("__CFG__", json.dumps(config, ensure_ascii=False))


def _run_phase(phase: str, key: Optional[str] = None,
               runtime_id: Optional[str] = None) -> Dict[str, Any]:
    """Run one phase of the page script and normalise its JSON report."""
    runner = shutil.which(BROWSER_RUNNER)
    if not runner or not BROWSER_SCRIPT.is_file():
        return {"ok": False, "reason": "runner_missing"}

    workdir = Path(tempfile.mkdtemp(prefix="loomy-login-"))
    out_path = workdir / "session.out"
    report_path = workdir / "report.json"
    try:
        completed = subprocess.run(
            [runner, "nodejs", "--session", runtime_id or BROWSER_SESSION_ID,
             "--timeout-ms", str(BROWSER_TIMEOUT_MS),
             "-e", _render_script(phase, key, out_path, report_path, runtime_id)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=BROWSER_PHASE_TIMEOUT,
            shell=False,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        _cleanup_workdir(workdir)
        return {"ok": False, "reason": "runner_failed"}

    # ego-browser 的求值上下文在 await 之后会吞掉 stdout 输出，
    # 所以报告走文件回传，只把文件当唯一事实来源。
    report: Dict[str, Any] = {}
    try:
        parsed = json.loads(report_path.read_text(encoding="utf-8")[:8192])
        if isinstance(parsed, dict):
            report = parsed
    except (OSError, ValueError):
        report = {}

    token: Optional[str] = None
    try:
        if out_path.is_file():
            if os.name != "nt":
                try:
                    os.chmod(str(out_path), 0o600)
                except OSError:
                    pass
            token = _valid_session(out_path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        token = None
    finally:
        _cleanup_workdir(workdir)

    if token:
        return {"ok": True, "phase": phase, "session": token}

    keys: List[str] = []
    raw_keys = report.get("keys")
    if isinstance(raw_keys, list):
        keys = [str(item)[:64] for item in raw_keys[:MAX_KEYS_REPORTED]]
    if not report:
        # 没拿到可解析的报告说明脚本本身没跑起来（语法/运行时/连接问题）。
        return {"ok": False, "reason": "runner_failed",
                "keys": [], "phase": phase, "returncode": completed.returncode}
    ok = bool(report.get("ok"))
    return {
        "ok": ok,
        "reason": "" if ok else str(report.get("reason") or "key_not_found"),
        "keys": keys,
        "phase": phase,
    }


def new_runtime_id() -> str:
    """A fresh ego-browser session id for one login attempt.

    Reusing one id across attempts is unsafe: a Page closed by the previous
    attempt keeps its label, and ``task.page(label)`` refuses to recreate it.
    A fresh id gives a virgin TaskSpace whose ``p1`` always exists.
    """
    return "%s-%s" % (BROWSER_SESSION_ID, os.urandom(4).hex())


def _pending_login_path() -> Path:
    return state_dir() / "pending-login.json"


def remember_pending_runtime(runtime_id: str) -> None:
    """Record the runtime a not-yet-confirmed login is holding open.

    ``open`` deliberately keeps the page alive so the user can log in, which
    means an aborted run would otherwise leave an ego TaskSpace registered
    forever. The record holds nothing but a random session id and a timestamp.
    """
    try:
        secure_write_json(_pending_login_path(),
                          {"runtime_id": runtime_id, "opened_at": _now_iso()})
    except (OSError, ValueError):
        pass


def forget_pending_runtime() -> None:
    try:
        _pending_login_path().unlink()
    except (OSError, ValueError):
        pass


def reclaim_pending_runtime() -> bool:
    """Best-effort cleanup of a TaskSpace left by an aborted `login`.

    Called before a new attempt starts, so the leftover page is closed and its
    space released. Returns True when something was reclaimed. Any failure is
    swallowed: cleanup must never block a login.
    """
    try:
        raw = _pending_login_path().read_text(encoding="utf-8")
        data = json.loads(raw[:4096])
    except (OSError, ValueError):
        return False
    runtime_id = data.get("runtime_id") if isinstance(data, dict) else None
    if not isinstance(runtime_id, str) or not runtime_id.startswith(BROWSER_SESSION_ID + "-"):
        forget_pending_runtime()
        return False
    _run_phase("close", None, runtime_id)
    forget_pending_runtime()
    return True


def start_browser_login(runtime_id: Optional[str] = None) -> Dict[str, Any]:
    """Phase 1: open the official login page and keep the runtime alive."""
    return _run_phase("open", None, runtime_id)


def finish_browser_login(key: Optional[str],
                         runtime_id: Optional[str] = None) -> Dict[str, Any]:
    """Phase 2: read the page's own localStorage, then close the runtime."""
    outcome = _run_phase("read", key, runtime_id)
    _run_phase("close", None, runtime_id)
    return outcome


def _cleanup_workdir(workdir: Path) -> None:
    for name in ("session.out", "report.json"):
        try:
            (workdir / name).unlink()
        except OSError:
            pass
    try:
        workdir.rmdir()
    except OSError:
        pass


# --------------------------------------------------------------------------
# Transport
# --------------------------------------------------------------------------

class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects that leave the allowed host."""

    def __init__(self, allowed_host: str) -> None:
        self.allowed_host = allowed_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        host = urllib.parse.urlsplit(newurl).hostname or ""
        if host.lower() != self.allowed_host.lower():
            raise urllib.error.HTTPError(
                newurl, code, "cross-host redirect blocked", headers, fp
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener(allowed_host: str = API_HOST) -> urllib.request.OpenerDirector:
    context = ssl.create_default_context()
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context),
        _SameHostRedirect(allowed_host),
    )


def _url_is_allowed(url: str) -> bool:
    """Only the pinned production host over HTTPS, or a loopback test server.

    The guard lives in production code, not in the test fixture: any future
    entry point (a new command, a refactor, a script some user writes) inherits
    it. Without it a mis-pointed default could send a real credential to a real
    endpoint during a test run.
    """
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("https", "http"):
        return False
    if host not in ALLOWED_HOSTS:
        return False
    if host == API_HOST and parts.scheme != "https":
        return False
    return True


def request_first_login(
    url: Optional[str] = None,
    token: str = "",
    timeout: float = DEFAULT_TIMEOUT,
    opener: Optional[urllib.request.OpenerDirector] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Perform exactly one POST. No retry, no logging of token or body.

    ``url`` is resolved at call time so tests can point the module constant at
    a local server. No CLI flag exposes this, so production stays pinned.
    """
    url = url or FIRST_LOGIN_URL
    if not _url_is_allowed(url):
        raise ValueError("refusing to send a request to a non-allowlisted URL")
    host = urllib.parse.urlsplit(url).hostname or API_HOST
    payload = json.dumps({}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "token": token,
            "Authorization": "Bearer %s" % token,
            "User-Agent": "loomy-daily-checkin/%s" % SKILL_VERSION,
        },
    )
    opener = opener or build_opener(host)
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(MAX_BODY_BYTES)
            status = int(getattr(response, "status", 200))
    except urllib.error.HTTPError as error:
        body = b""
        try:
            body = error.read(MAX_BODY_BYTES)
        except Exception:
            body = b""
        status = int(error.code)
    parsed: Dict[str, Any] = {}
    if body:
        try:
            candidate = json.loads(body.decode("utf-8", errors="replace"))
            if isinstance(candidate, dict):
                parsed = candidate
        except ValueError:
            parsed = {}
    return status, parsed


# --------------------------------------------------------------------------
# Classification
# --------------------------------------------------------------------------

def _daily_balance(payload: Dict[str, Any]) -> Optional[int]:
    data = payload.get("data")
    while isinstance(data, dict):
        if isinstance(data.get("dailyBalance"), (int, float)):
            return int(data["dailyBalance"])
        data = data.get("data")
    return None


def classify(http_status: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    code = str(payload.get("code") or "").strip()
    result: Dict[str, Any] = {"http_status": http_status}
    if code:
        result["code"] = code

    if http_status in (401, 403) or code in AUTH_ERROR_CODES:
        result.update(
            status="session_expired",
            message=(
                "服务端拒绝当前登录态，说明 session 已过期或失效。"
                "本技能不会自动续期、也不会自行获取新 session：请到 %s 重新登录后更新 session。"
                "若连续多日都是这个结果，同样是 session 过期，不是网络问题。" % WEB_LOGIN_URL
            ),
        )
        return result
    if http_status == 429:
        result.update(
            status="rate_limited",
            message="请求被服务端限流，今日不再重试。请明天再运行，或人工确认服务端状态。",
        )
        return result
    if http_status >= 500:
        result.update(
            status="service_rejected",
            message="服务端暂时不可用，本次未确认到账，今日不再重试。",
        )
        return result
    if code == SUCCESS_CODE:
        balance = _daily_balance(payload)
        if balance is not None:
            result["daily_balance"] = balance
        result.update(
            status="checked_in",
            message=(
                "每日积分接口返回成功。接口按自然日处理，重复调用不会重复发放；"
                "到账情况请以官方客户端展示为准。"
            ),
        )
        return result
    result.update(
        status="unknown_result",
        message="响应未包含可识别的成功标识，请到 Loomy 官方客户端核实。",
    )
    return result


# --------------------------------------------------------------------------
# Output helpers
# --------------------------------------------------------------------------

def _emit(result: Dict[str, Any], as_json: bool, lines: List[str]) -> None:
    """Emit one command result.

    ``--json`` output always carries ``unofficial_api: true`` and a short
    ``disclaimer`` string. Human output always ends with one fixed notice line:
    the "this call" wording only when a request really was sent, otherwise the
    "this skill's endpoint" wording, so a local-only command never implies that
    a request just went out.
    """
    payload = dict(result)
    payload["unofficial_api"] = True
    payload["disclaimer"] = DISCLAIMER_SHORT
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return
    for line in lines:
        print(line)
    print(TAIL_NOTE if payload.get("network_request_sent") else NOTE_LOCAL)


def _session_line(available: bool, source: str) -> str:
    """Never claim the session *works* — only that a value is stored.

    ``_valid_session`` can only check shape (length, no whitespace). A stored
    string that looks fine may still be expired or revoked, so the only honest
    statement is "stored, not verified"; the sole proof is ``checkin`` answering
    ``checked_in``.
    """
    if not available:
        return "登录态：未找到"
    return "登录态：已保存（有效性未验证，来源：%s）" % source


SESSION_VALIDITY_NOTE = "登录态是否真正生效，只有 checkin 返回 checked_in 才算确认。"


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_status(as_json: bool) -> int:
    client = detect_client()
    token, source = resolve_session()
    today = _today()
    marker = read_marker()
    attempts = read_attempts(today)
    result = {
        "status": "ok",
        "version": SKILL_VERSION,
        "client": client,
        "session_available": bool(token),
        "session_source": source if token else "none",
        "session_validity": "unverified" if token else "none",
        "browser_login_available": browser_runner_available(),
        "disclaimer_ack_version": read_ack().get("disclaimer_version"),
        "disclaimer_version_current": DISCLAIMER_VERSION,
        "checked_in_today_locally": marker.get("date") == today,
        "attempts_today": attempts,
        "daily_attempt_limit": MAX_DAILY_ATTEMPTS,
        "config_dir": str(config_dir()),
        "state_dir": str(state_dir()),
        "network_request_sent": False,
        "message": (
            "仅本地检测，未发送任何网络请求。checkin 子命令默认会发送一次每日首登请求。"
        ),
    }
    _emit(result, as_json, [
        "Loomy 签到技能 v%s" % SKILL_VERSION,
        "系统：%s" % client["system"],
        "客户端：%s" % ("已发现" if client["detected"] else "未发现"),
        _session_line(bool(token), source),
        "浏览器引导登录：%s" % ("检测到 ego-browser（可用性以实际 login 结果为准）" if result["browser_login_available"] else "未检测到 ego-browser（请用 save-session）"),
        "今日已成功处理（本地记录）：%s" % ("是" if marker.get("date") == today else "否"),
        "今日网络尝试：%d / %d" % (attempts, MAX_DAILY_ATTEMPTS),
        "网络请求：未发送",
    ] + ([SESSION_VALIDITY_NOTE] if token else []))
    return EXIT_OK


def cmd_checkin(as_json: bool, session_arg: Optional[str], session_file: Optional[str],
                session_stdin: bool, force: bool, dry_run: bool, timeout: float) -> int:
    ensure_disclaimer(as_json)
    today = _today()
    token, source = resolve_session(session_arg, session_file, session_stdin)
    marker = read_marker()
    already = marker.get("date") == today
    attempts = read_attempts(today)

    # Single counter field, by design: `attempts_today` means "network attempts
    # already recorded for today". Before a request it is the pre-request
    # snapshot (dry-run / no-session / limit-reached paths); after one it is
    # overwritten with the post-request value. Two fields with the same meaning
    # would let an integrator read the stale one and be off by exactly one.
    base: Dict[str, Any] = {
        "version": SKILL_VERSION,
        "date": today,
        "session_available": bool(token),
        "session_source": source if token else "none",
        "already_processed_today": already,
        "attempts_today": attempts,
        "daily_attempt_limit": MAX_DAILY_ATTEMPTS,
        "force": bool(force),
    }

    if dry_run:
        would_send = bool(token) and (force or not already) and attempts < MAX_DAILY_ATTEMPTS
        result = dict(base)
        result.update(
            status="dry_run",
            network_request_sent=False,
            would_send_request=would_send,
            message="预演模式：未发送任何网络请求。",
        )
        _emit(result, as_json, [
            "预演模式：不会发送任何网络请求。",
            _session_line(bool(token), source),
            "今天是否已成功处理：%s" % ("是" if already else "否"),
            "今日网络尝试：%d / %d" % (attempts, MAX_DAILY_ATTEMPTS),
            "如果去掉 --dry-run，本次是否会发请求：%s" % ("会" if would_send else "不会"),
        ])
        return EXIT_OK

    if not force and already:
        result = dict(base)
        result.update(
            status="already_processed_today",
            network_request_sent=False,
            message="本地记录显示今天已成功处理，本次不发送请求。定时任务请不要加 --force。",
        )
        _emit(result, as_json, [
            "今天已成功处理过，本次不发送请求。",
            "如需人工强制重试，才使用 --force（定时任务禁止使用）。",
        ])
        return EXIT_OK

    if not token:
        result = dict(base)
        result.update(
            status="client_login_required",
            network_request_sent=False,
            reason=source,
            message=(
                "未找到可用的登录 session，因此没有发送任何网络请求。"
                "请先在浏览器打开 %s 自行登录，然后运行 login（需要宿主提供页面自动化）"
                "或 save-session --session-file <你的文件> 保存 session。"
                "技能不会向你索要手机号或短信验证码，也不会自动串起登录流程。"
                % WEB_LOGIN_URL
            ),
        )
        _emit(result, as_json, [
            "未找到可用的登录 session，未发送任何网络请求。",
            "原因：%s" % source,
            "下一步（任选其一）：",
            "  python3 bin/run.py login            # 需宿主提供页面自动化能力",
            "  python3 bin/run.py save-session --session-file <你的 session 文件>",
        ])
        return EXIT_LOGIN

    if attempts >= MAX_DAILY_ATTEMPTS:
        result = dict(base)
        result.update(
            status="daily_attempt_limit",
            network_request_sent=False,
            message=(
                "今日网络尝试已达上限 %d 次，本次不再发送请求。" % MAX_DAILY_ATTEMPTS
            ),
        )
        _emit(result, as_json, [
            "今日网络尝试已达上限 %d 次，本次不发送请求。" % MAX_DAILY_ATTEMPTS,
            "请明天再运行，或先人工排查网络与服务端状态。",
        ])
        return EXIT_REJECTED

    attempt_no = record_attempt(today)

    try:
        http_status, payload = request_first_login(timeout=timeout, token=token)
    except (urllib.error.URLError, ssl.SSLError, OSError) as error:
        result = dict(base)
        result.update(
            status="network_error",
            network_request_sent=True,
            attempts_today=attempt_no,
            error_type=type(error).__name__,
            message=(
                "网络请求失败，本次未确认任何结果。写请求不会自动重放，"
                "技能内不重试，重试策略交给调度器。"
            ),
        )
        _emit(result, as_json, [
            "网络请求失败，本次未确认任何结果。",
            "错误类型：%s" % type(error).__name__,
            "技能不会自动重放写请求；今日已尝试 %d / %d 次。" % (attempt_no, MAX_DAILY_ATTEMPTS),
        ])
        return EXIT_NETWORK

    result = dict(base)
    result.update(classify(http_status, payload))
    result["network_request_sent"] = True
    result["attempts_today"] = attempt_no
    result["session_source"] = source
    if result["status"] == "checked_in":
        write_marker(today)

    lines = [result["message"]]
    if "daily_balance" in result:
        lines.append("当日积分余额：%s" % result["daily_balance"])
    if "code" in result:
        lines.append("业务码：%s" % result["code"])
    lines.append("今日网络尝试：%d / %d" % (attempt_no, MAX_DAILY_ATTEMPTS))
    _emit(result, as_json, lines)
    return STATUS_EXIT.get(result["status"], EXIT_UNKNOWN)


def _login_unavailable(as_json: bool, detail: str = "") -> int:
    runner = shutil.which(BROWSER_RUNNER)
    message = (
        "当前宿主没有提供可用的页面自动化能力（%s），无法执行浏览器引导登录。"
        "这不是配置错误，而是宿主能力差异。请改用：save-session --session-file <你的 session 文件>，"
        "或按 README 手动复制（F12 → Application → Local Storage → loomy.xunfei.cn）。"
        % ("找不到 %s" % BROWSER_RUNNER if not runner else "页面脚本未能执行")
    )
    if detail:
        message += "（细节：%s）" % detail
    result = {
        "status": "login_flow_unavailable",
        "browser_runner": BROWSER_RUNNER,
        "runner_found": bool(runner),
        "message": message,
    }
    _emit(result, as_json, [
        "当前宿主没有提供可用的页面自动化能力，无法执行浏览器引导登录。",
        "原因：%s" % ("找不到 %s" % BROWSER_RUNNER if not runner else "页面脚本未能执行（%s）" % detail),
        "请改用通用路径：",
        "  python3 bin/run.py save-session --session-file <你的 session 文件>",
        "  或手动复制：浏览器打开 %s → F12 → Application → Local Storage → 复制 session 值。" % WEB_LOGIN_URL,
    ])
    return EXIT_LOGIN


def cmd_login(as_json: bool, session_key: Optional[str], confirmed: bool) -> int:
    """Browser-guided login.

    Two phases against one kept-alive runtime: open the official login page,
    let the **user** log in themselves, wait for explicit confirmation, then read
    the page's own localStorage. Never reads cookies, never touches login form
    fields, never polls login state, and never sends a check-in request.
    """
    ensure_disclaimer(as_json)
    if not browser_runner_available():
        return _login_unavailable(as_json)

    # 上一次没有确认就退出时会留下一个打开着的页面；先收掉再开新的，
    # 否则每中断一次就残留一个 ego 任务空间。
    reclaim_pending_runtime()

    runtime_id = new_runtime_id()
    opened = start_browser_login(runtime_id)
    if not opened.get("ok"):
        _run_phase("close", None, runtime_id)
        forget_pending_runtime()
        return _login_unavailable(as_json, str(opened.get("reason") or "unknown"))

    prompt_lines = [
        "已打开官方网页版登录页：%s" % WEB_LOGIN_URL,
        "请在浏览器中自行完成手机号与短信验证码登录。技能不会读取、填入或提交任何登录表单字段。",
        "完成后回到这里按回车继续。",
    ]
    if not confirmed:
        if sys.stdin.isatty():
            stream = sys.stderr if as_json else sys.stdout
            for line in prompt_lines:
                print(line, file=stream)
            try:
                sys.stdin.readline()
            except (OSError, ValueError):
                pass
        else:
            # 这不是参数写错，而是"等用户动作"：用 exit 2 表达，别让 agent 把它
            # 当成 config_error 反复调参重试。页面故意留着不关，用户还能继续登录。
            remember_pending_runtime(runtime_id)
            result = {
                "status": "login_confirmation_required",
                "network_request_sent": False,
                "session_key_provided": bool(session_key),
                "message": (
                    "登录页已打开，但读取登录态前需要用户显式确认。当前不是交互终端："
                    "请在用户明确说已登录后加 --confirm-login-done 重跑，"
                    "或直接在浏览器里按 README 手动复制（F12 → Application → Local Storage）。"
                    "这不是参数错误，不需要改其他参数。"
                ),
            }
            _emit(result, as_json, [
                "登录页已打开；读取登录态前需要用户显式确认（未读取任何内容）。",
                "当前不是交互终端：请在用户明确说已登录后加 --confirm-login-done 重跑。",
                "这不是参数错误；也可以直接手动复制（F12 → Application → Local Storage）。",
            ])
            return EXIT_LOGIN

    outcome = finish_browser_login(session_key, runtime_id)
    forget_pending_runtime()
    if not outcome.get("ok"):
        reason = str(outcome.get("reason") or "key_not_found")
        if reason in ("runner_missing", "sdk_missing", "runner_failed"):
            return _login_unavailable(as_json, reason)
        keys = outcome.get("keys") or []
        result = {
            "status": "session_key_not_found",
            "session_key_provided": bool(session_key),
            "key_names": keys,
            "message": (
                "未能自动定位登录态字段。请看下方 key 名列表，把正确的键名用 "
                "--session-key 传入重跑；或按 README 手动复制"
                "（F12 → Application → Local Storage → loomy.xunfei.cn）。"
            ),
        }
        _emit(result, as_json, [
            "未能自动定位登录态字段（只列出 key 名，不读取任何值）。",
            "key 名列表：%s" % (", ".join(keys) if keys else "（空）"),
            "确认键名后重跑：python3 bin/run.py login --session-key <键名>",
            "或手动复制：F12 → Application → Local Storage → loomy.xunfei.cn，"
            "再用 save-session --session-file 保存。",
        ])
        return EXIT_LOGIN

    try:
        path = save_session(outcome["session"], label="login:web")
    except (OSError, ValueError) as error:
        _emit(
            {"status": "config_error",
             "message": "已读取到登录态，但写入本地文件失败：%s" % type(error).__name__},
            as_json,
            ["已读取到登录态，但写入本地文件失败：%s" % type(error).__name__],
        )
        return EXIT_USAGE

    result = {
        "status": "session_saved",
        "session_path": str(path),
        "session_origin": "browser-login",
        "expire_hint_days": EXPIRE_HINT_DAYS,
        "network_request_sent": False,
        "message": "已在用户确认登录后从页面 localStorage 读取登录态并保存到本地文件。未发送签到请求。",
    }
    _emit(result, as_json, [
        "已把 session 保存到：%s（文件权限 0600）" % path,
        CREDENTIAL_WARNINGS[0],
        CREDENTIAL_WARNINGS[1],
        CREDENTIAL_WARNINGS[2],
        "login 只做提取+落盘，不发签到请求。下一步可运行：python3 bin/run.py checkin --dry-run",
    ])
    return EXIT_OK


def cmd_save_session(as_json: bool, session_arg: Optional[str], session_file: Optional[str],
                     session_stdin: bool, label: Optional[str]) -> int:
    """Universal fallback: store a session the user already has, at 0600.

    Reads from ``--session-file``, ``--session-stdin``/stdin, or (discouraged)
    ``--session``. Never echoes the value.
    """
    ensure_disclaimer(as_json)
    origin = "stdin"
    token: Optional[str] = None
    if session_file:
        token, reason = _from_session_file(session_file)
        origin = "session file"
        if not token:
            _emit(
                {"status": "config_error", "message": "session 文件不可用：%s" % reason},
                as_json,
                ["session 文件不可用：%s" % reason],
            )
            return EXIT_USAGE
    elif session_stdin:
        token = _read_stdin_line()
        origin = "stdin"
    elif session_arg:
        token = _valid_session(session_arg)
        origin = "command line argument"
    elif sys.stdin.isatty():
        # Explicit interactive path only: prompt on a real terminal and use
        # getpass so the pasted value is genuinely not echoed.
        try:
            typed = getpass.getpass("请粘贴 session 后回车（输入不回显）：")
        except (EOFError, KeyboardInterrupt, OSError):
            typed = ""
        token = _valid_session(typed)
        origin = "interactive prompt"
    else:
        # No flags and no terminal: never read stdin implicitly. Whatever is
        # sitting in the pipe is not a session the user confirmed.
        _emit(
            {
                "status": "config_error",
                "message": (
                    "没有指定 session 来源，未读取标准输入、未保存任何内容。"
                    "请用 save-session --session-file <文件>，或用管道配合 --session-stdin。"
                ),
            },
            as_json,
            [
                "没有指定 session 来源；技能不会隐式读取标准输入，本次未保存任何内容。",
                "用法（任选其一）：",
                "  python3 bin/run.py save-session --session-file <你的 session 文件>",
                "  cat <文件> | python3 bin/run.py save-session --session-stdin",
            ],
        )
        return EXIT_USAGE

    if not token:
        _emit(
            {
                "status": "config_error",
                "message": (
                    "没有拿到可用的 session。请用 save-session --session-file <文件>，"
                    "或通过管道从 stdin 传入。"
                ),
            },
            as_json,
            [
                "没有拿到可用的 session，未保存任何内容。",
                "推荐：python3 bin/run.py save-session --session-file <你的 session 文件>",
                "或：cat <文件> | python3 bin/run.py save-session --session-stdin",
            ],
        )
        return EXIT_USAGE

    try:
        path = save_session(token, label)
    except (OSError, ValueError) as error:
        _emit(
            {"status": "config_error",
             "message": "写入本地 session 文件失败：%s" % type(error).__name__},
            as_json,
            ["写入本地 session 文件失败：%s" % type(error).__name__],
        )
        return EXIT_USAGE

    result = {
        "status": "session_saved",
        "session_path": str(path),
        "session_origin": origin,
        "label": label or "",
        "expire_hint_days": EXPIRE_HINT_DAYS,
        "network_request_sent": False,
        "message": "session 已保存到本地文件。",
    }
    _emit(result, as_json, [
        "已把 session 保存到：%s（文件权限 0600）" % path,
        CREDENTIAL_WARNINGS[0],
        CREDENTIAL_WARNINGS[1],
        CREDENTIAL_WARNINGS[2],
    ])
    return EXIT_OK


def cmd_doctor(as_json: bool) -> int:
    client = detect_client()
    token, source = resolve_session()
    writable_config = _probe_writable(config_dir())
    writable_state = _probe_writable(state_dir())
    result = {
        "status": "ok",
        "version": SKILL_VERSION,
        "python": platform.python_version(),
        "python_ok": sys.version_info >= (3, 9),
        "platform": platform.system(),
        "client_detected": client["detected"],
        "session_available": bool(token),
        "session_source": source if token else "none",
        "browser_login_available": browser_runner_available(),
        "config_dir": str(config_dir()),
        "config_dir_writable": writable_config,
        "state_dir": str(state_dir()),
        "state_dir_writable": writable_state,
        "dependencies": "standard library only",
        "api_mode": "default: one request per day (unofficial endpoint)",
        "daily_attempt_limit": MAX_DAILY_ATTEMPTS,
    }
    _emit(result, as_json, [
        "Python：%s（%s）" % (result["python"], "满足 >=3.9" if result["python_ok"] else "需要 >=3.9"),
        "平台：%s" % result["platform"],
        "客户端：%s" % ("已发现" if client["detected"] else "未发现"),
        _session_line(bool(token), source),
        "浏览器引导登录：%s（%s）" % (
            "检测到 ego-browser" if result["browser_login_available"] else "未检测到 ego-browser",
            "可用性以实际 login 结果为准；无能力时用 save-session",
        ),
        "配置目录可写：%s（%s）" % ("是" if writable_config else "否", config_dir()),
        "状态目录可写：%s（%s）" % ("是" if writable_state else "否", state_dir()),
        "依赖：仅标准库",
        "接口模式：默认每日发送一次请求（非官方接口）",
    ])
    return EXIT_OK


def _probe_writable(directory: Path) -> bool:
    try:
        _mkdir_private(directory)
        probe = directory / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="loomy-checkin",
        description=(
            "Loomy daily points check-in. checkin sends one request per day by "
            "default to an unofficial endpoint; results are not guaranteed."
        ),
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="status",
        choices=("status", "checkin", "doctor", "login", "save-session"),
        help="action to run (default: status)",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument(
        "--session-file", default=None,
        help="path to a file you keep yourself that holds the session (recommended)",
    )
    parser.add_argument(
        "--session-stdin", action="store_true",
        help="read the session from stdin (no echo, keeps it out of shell history)",
    )
    parser.add_argument(
        "--session", default=None,
        help=(
            "raw session value (discouraged: it lands in shell history, agent "
            "command echo and the process list; use --session-file or "
            "save-session instead, temporary testing only)"
        ),
    )
    parser.add_argument(
        "--session-key", default=None,
        help="login: exact localStorage key name to read (see the reported key names)",
    )
    parser.add_argument(
        "--confirm-login-done", action="store_true",
        help=(
            "login: assert the user has explicitly confirmed they finished "
            "logging in; only pass this after the user says so"
        ),
    )
    parser.add_argument("--label", default=None,
                        help="optional non-sensitive label stored with the session")
    parser.add_argument("--force", action="store_true",
                        help="ignore the local same-day marker (manual use only, never in scheduled jobs)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would happen, send no request")
    parser.add_argument(
        "--consent-unofficial-api", action="store_true",
        help="deprecated: since 2.0 the request is sent by default; accepted and ignored",
    )
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help="request timeout in seconds (default 15, max 120)")
    parser.add_argument("--version", action="version",
                        version="loomy-daily-checkin %s" % SKILL_VERSION)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "status":
        return cmd_status(args.json)
    if args.command == "doctor":
        return cmd_doctor(args.json)
    if args.command == "login":
        return cmd_login(args.json, args.session_key, args.confirm_login_done)
    if args.command == "save-session":
        return cmd_save_session(args.json, args.session, args.session_file,
                                args.session_stdin, args.label)

    if args.timeout <= 0 or args.timeout > 120:
        _emit(
            {"status": "config_error",
             "message": "timeout 必须在 0 到 120 秒之间。"},
            args.json,
            ["timeout 必须在 0 到 120 秒之间。"],
        )
        return EXIT_USAGE
    return cmd_checkin(args.json, args.session, args.session_file,
                       args.session_stdin, args.force, args.dry_run, args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
