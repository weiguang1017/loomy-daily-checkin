#!/usr/bin/env python3
"""Loomy daily points check-in - cross-client Agent Skill entry point.

Safe by default: performs local detection only and never touches the network
unless the caller passes --consent-unofficial-api. Standard library only.

Exit codes:
    0  ok (checked_in / already_processed_today / safe status report)
    2  login required (no local session, or session rejected)
    3  network error (connect / TLS / timeout)
    4  service rejected (rate limit or 5xx)
    5  unknown result (unparseable or undocumented response)
    6  usage or configuration error
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import platform
import shutil
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

SKILL_VERSION = "1.0.0"
API_HOST = "loomyad.xunfei.cn"
FIRST_LOGIN_URL = "https://%s/api/v1/points/first-login" % API_HOST
SUCCESS_CODE = "000000"
AUTH_ERROR_CODES = frozenset({"020002", "100002"})
DEFAULT_TIMEOUT = 15.0
MAX_BODY_BYTES = 64 * 1024

EXIT_OK = 0
EXIT_LOGIN = 2
EXIT_NETWORK = 3
EXIT_REJECTED = 4
EXIT_UNKNOWN = 5
EXIT_USAGE = 6

STATUS_EXIT = {
    "checked_in": EXIT_OK,
    "already_processed_today": EXIT_OK,
    "safe_mode_only": EXIT_OK,
    "client_login_required": EXIT_LOGIN,
    "session_invalid": EXIT_LOGIN,
    "network_error": EXIT_NETWORK,
    "service_rejected": EXIT_REJECTED,
    "unknown_result": EXIT_UNKNOWN,
    "config_error": EXIT_USAGE,
}


# --------------------------------------------------------------------------
# Local detection (no network, no credential read)
# --------------------------------------------------------------------------

def detect_client() -> Dict[str, Any]:
    """Return whether the official Loomy client looks installed.

    Only fixed, documented locations and PATH lookups are consulted. User
    profile trees are never traversed.
    """
    system = platform.system()
    found = False
    checked = []
    try:
        if system == "Darwin":
            for p in (Path("/Applications/Loomy.app"), Path.home() / "Applications" / "Loomy.app"):
                checked.append(str(p))
                if p.exists():
                    found = True
        elif system == "Windows":
            for env in ("PROGRAMFILES", "LOCALAPPDATA", "PROGRAMFILES(X86)"):
                base = os.environ.get(env)
                if base:
                    p = Path(base) / "Loomy" / "Loomy.exe"
                    checked.append(str(p))
                    if p.exists():
                        found = True
            which = shutil.which("Loomy.exe")
            if which:
                found = True
                checked.append(which)
        else:
            which = shutil.which("loomy")
            if which:
                found = True
                checked.append(which)
            for p in (Path("/opt/Loomy/loomy"), Path.home() / ".local" / "bin" / "loomy"):
                checked.append(str(p))
                if p.exists():
                    found = True
    except OSError:
        pass
    return {
        "system": system,
        "detected": found,
        "detection_scope": "fixed install locations and PATH only",
        "locations_checked": len(checked),
    }


def default_session_paths() -> list:
    home = Path.home()
    system = platform.system()
    paths = []
    if system == "Darwin":
        paths.append(home / "Library" / "Application Support" / "loomy" / "auth-session.json")
        paths.append(home / ".loomy" / "auth-session.json")
    elif system == "Windows":
        for env in ("APPDATA", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                paths.append(Path(base) / "loomy" / "auth-session.json")
    else:
        paths.append(home / ".config" / "loomy" / "auth-session.json")
        paths.append(home / ".loomy" / "auth-session.json")
    return paths


def _extract_token(raw: str) -> Optional[str]:
    raw = (raw or "").strip()
    if not raw:
        return None
    if not raw.startswith("{") and not raw.startswith("["):
        return raw if len(raw) > 8 else None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    for key in ("session", "token", "access_token", "sessionToken"):
        value = data.get(key)
        if isinstance(value, str) and len(value.strip()) > 8:
            return value.strip()
    return None


def resolve_session(explicit_file: Optional[str] = None) -> Tuple[Optional[str], str]:
    """Resolve a session token and a non-sensitive source label.

    Returns (None, reason) when nothing usable is found. The token is never
    logged, echoed, or written anywhere by this module.
    """
    if explicit_file:
        path = Path(explicit_file).expanduser()
        if not path.is_file():
            return None, "explicit session file not found"
        try:
            token = _extract_token(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return None, "explicit session file unreadable"
        return (token, "explicit file") if token else (None, "explicit file has no session field")

    env_token = os.environ.get("LOOMY_SESSION")
    if env_token and len(env_token.strip()) > 8:
        return env_token.strip(), "environment variable"

    env_file = os.environ.get("LOOMY_SESSION_FILE")
    if env_file:
        path = Path(env_file).expanduser()
        if path.is_file():
            try:
                token = _extract_token(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                token = None
            if token:
                return token, "environment variable file"

    for path in default_session_paths():
        if not path.is_file():
            continue
        try:
            token = _extract_token(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if token:
            return token, "default client location"
    return None, "no local session found"


# --------------------------------------------------------------------------
# Local daily marker (date only - never credentials)
# --------------------------------------------------------------------------

def state_dir() -> Path:
    raw = os.environ.get("LOOMY_CHECKIN_STATE_DIR")
    return Path(raw).expanduser() if raw else Path.home() / ".cache" / "loomy-daily-checkin"


def read_marker() -> Dict[str, Any]:
    try:
        data = json.loads((state_dir() / "last-success.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_marker(day: str) -> None:
    directory = state_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "last-success.json"
        path.write_text(json.dumps({"date": day}, ensure_ascii=False), encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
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
            pass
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
            status="session_invalid",
            message="服务端拒绝当前登录态，请在 Loomy 官方客户端重新登录后再试。",
        )
        return result
    if http_status == 429:
        result.update(status="service_rejected", message="请求过于频繁，已被限流。请稍后再由你手动发起。")
        return result
    if http_status >= 500:
        result.update(status="service_rejected", message="服务端暂时不可用，本次未确认到账。")
        return result
    if code == SUCCESS_CODE:
        balance = _daily_balance(payload)
        if balance is not None:
            result["daily_balance"] = balance
        result.update(
            status="checked_in",
            message="每日积分接口已返回成功。接口按自然日幂等，重复调用不会重复发放。",
        )
        return result
    result.update(
        status="unknown_result",
        message="响应未包含可识别的成功标识，请到 Loomy 官方客户端核实。",
    )
    return result


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_status(as_json: bool) -> int:
    client = detect_client()
    token, source = resolve_session()
    marker = read_marker()
    today = _dt.date.today().isoformat()
    result = {
        "status": "safe_mode_only",
        "version": SKILL_VERSION,
        "client": client,
        "session_available": bool(token),
        "session_source": source if token else "none",
        "checked_in_today_locally": marker.get("date") == today,
        "network_request_sent": False,
        "message": (
            "安全模式：仅做本地检测，未发送任何网络请求。"
            "如需实际领取每日积分，请使用 checkin 子命令并显式确认非官方接口风险。"
        ),
    }
    _emit(result, as_json, [
        "Loomy 签到技能 v%s（安全模式）" % SKILL_VERSION,
        "系统：%s" % client["system"],
        "客户端：%s" % ("已发现" if client["detected"] else "未发现"),
        "本机登录态：%s" % ("可用（来源：%s）" % source if token else "未找到"),
        "今日已签到（本地记录）：%s" % ("是" if marker.get("date") == today else "否"),
        "网络请求：未发送",
    ])
    return EXIT_OK


def cmd_checkin(as_json: bool, session_file: Optional[str], force: bool,
                consent: bool, timeout: float) -> int:
    today = _dt.date.today().isoformat()

    if not consent:
        result = {
            "status": "safe_mode_only",
            "network_request_sent": False,
            "message": (
                "未执行签到：该接口不是 Loomy 官方公开 API，调用前需要你的显式确认。"
                "确认后请重跑并加上 --consent-unofficial-api。"
            ),
        }
        _emit(result, as_json, [result["message"]])
        return EXIT_OK

    if not force and read_marker().get("date") == today:
        result = {
            "status": "already_processed_today",
            "network_request_sent": False,
            "date": today,
            "message": "本地记录显示今天已成功领取。如需强制重试请加 --force。",
        }
        _emit(result, as_json, [result["message"]])
        return EXIT_OK

    token, source = resolve_session(session_file)
    if not token:
        result = {
            "status": "client_login_required",
            "network_request_sent": False,
            "reason": source,
            "message": (
                "未找到可用的本机登录态。请打开 Loomy 官方客户端完成登录，"
                "或用 --session-file 指向你自己的会话文件。技能不会向你索要手机号或验证码。"
            ),
        }
        _emit(result, as_json, [result["message"], "原因：%s" % source])
        return EXIT_LOGIN

    try:
        http_status, payload = request_first_login(timeout=timeout, token=token)
    except (urllib.error.URLError, ssl.SSLError, OSError) as error:
        result = {
            "status": "network_error",
            "network_request_sent": True,
            "message": "网络请求失败，本次未确认任何结果。写请求不会自动重放。",
            "error_type": type(error).__name__,
        }
        _emit(result, as_json, [result["message"], "错误类型：%s" % type(error).__name__])
        return EXIT_NETWORK

    result = classify(http_status, payload)
    result["network_request_sent"] = True
    result["session_source"] = source
    if result["status"] == "checked_in":
        write_marker(today)
        result["date"] = today

    lines = [result["message"]]
    if "daily_balance" in result:
        lines.append("当日积分余额：%s" % result["daily_balance"])
    if "code" in result:
        lines.append("业务码：%s" % result["code"])
    _emit(result, as_json, lines)
    return STATUS_EXIT.get(result["status"], EXIT_UNKNOWN)


def cmd_doctor(as_json: bool) -> int:
    client = detect_client()
    token, source = resolve_session()
    writable = False
    try:
        directory = state_dir()
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        writable = True
    except OSError:
        writable = False

    result = {
        "status": "ok",
        "version": SKILL_VERSION,
        "python": platform.python_version(),
        "python_ok": sys.version_info >= (3, 9),
        "platform": platform.system(),
        "client_detected": client["detected"],
        "session_available": bool(token),
        "session_source": source if token else "none",
        "state_dir_writable": writable,
        "dependencies": "standard library only",
        "api_mode": "opt-in via --consent-unofficial-api",
    }
    _emit(result, as_json, [
        "Python：%s（%s）" % (result["python"], "满足 >=3.9" if result["python_ok"] else "需要 >=3.9"),
        "平台：%s" % result["platform"],
        "客户端：%s" % ("已发现" if client["detected"] else "未发现"),
        "登录态：%s" % ("可用" if token else "未找到"),
        "状态目录可写：%s" % ("是" if writable else "否"),
        "依赖：仅标准库",
    ])
    return EXIT_OK


def _emit(result: Dict[str, Any], as_json: bool, lines: list) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        for line in lines:
            print(line)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="loomy-checkin",
        description="Loomy daily points check-in (safe by default, opt-in API mode).",
    )
    parser.add_argument("command", nargs="?", default="status",
                        choices=("status", "checkin", "doctor"), help="action to run")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--session-file", default=None,
                        help="path to your own Loomy session file (never printed)")
    parser.add_argument("--force", action="store_true",
                        help="ignore the local same-day marker")
    parser.add_argument("--consent-unofficial-api", action="store_true",
                        help="explicitly accept that the endpoint is not an official public API")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help="request timeout in seconds (default 15)")
    args = parser.parse_args(argv)

    if args.command == "status":
        return cmd_status(args.json)
    if args.command == "doctor":
        return cmd_doctor(args.json)
    if args.timeout <= 0 or args.timeout > 120:
        print("timeout must be between 0 and 120 seconds", file=sys.stderr)
        return EXIT_USAGE
    return cmd_checkin(args.json, args.session_file, args.force,
                       args.consent_unofficial_api, args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
