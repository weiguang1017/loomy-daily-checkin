#!/usr/bin/env python3
"""Loomy 每日积分领取 —— 真实接口实现（v4.0.0 新增）。

与 ``loomy_checkin_log.py`` 的离线台账互补：本模块**真正执行**当日积分领取，
调用的是桌面端「立即领取」所用的 workspace 接口：

    GET  https://loomy.xunfei.cn/api/workspace/auth/points-summary
         → {"success": true, "data": {"permanent": 10883, "daily": 0,
            "dailyCheckIn": {"status": "available", "amount": 5000,
                             "businessDate": "2026-12-12",
                             "resetsAt": "2026-12-12T16:00:00.000Z"}}}
    POST https://loomy.xunfei.cn/api/workspace/points/daily-check-in
         body {"businessDate": "2026-12-12"}
         → {"success": true, "data": {"dailyCheckIn": {"status": "claimed", ...}}}

鉴权用登录会话（``token: <session>`` 或 ``Authorization: Bearer <session>``），
**不需要浏览器、不读取任何 cookie**。该会话与桌面端同源，由用户自己提供。

设计边界：

    * 凭证只从用户自己准备的来源读取，绝不打印、绝不写日志、绝不写进结果 JSON；
    * 每日最多发一次领取请求；重复执行返回「今日已领取」而不再请求；
    * 不重放写请求，网络异常就如实上报，交给调度器决定；
    * 服务端要求人机校验时如实标「需人工」，不猜测、不绕过；
    * 飞书推送是可选附加动作，找不到 lark-cli 就跳过并说明，不算失败。

会话来源（按优先级，与同作者其它技能一致）：

    1. --session-file <文件>   指向用户自己保存的文件（裸值或含 session 字段的 JSON）
    2. --session-stdin         从标准输入读一行（管道传入不进 shell 历史）
    3. --session <值>          不推荐：明文会进 shell 历史与进程列表，仅临时测试
    4. LOOMY_SESSION 环境变量  仅临时使用，会进进程环境
    5. ~/.config/loomy-daily-checkin/session.json（0600）

子命令：

    summary   读取积分概览（永久积分 / 当日额度 / 签到状态）
    claim     领取当日积分（真实接口；默认动作）
    notify    把一份结果 JSON 推送到飞书

退出码：

    0  领取成功 / 今日已领取 / 跳过
    2  缺少会话、会话失效、需要人机校验
    3  网络异常（未确认结果，不自动重放）
    4  服务端拒绝或触发当日尝试上限
    5  无法解析的响应
    6  参数或配置错误

仅依赖 Python ≥ 3.9 标准库。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SKILL_VERSION = "4.0.0"

WORKSPACE_BASE = "https://loomy.xunfei.cn"
SUMMARY_PATH = "/api/workspace/auth/points-summary"
CLAIM_PATH = "/api/workspace/points/daily-check-in"

CONFIG_DIR = Path.home() / ".config" / "loomy-daily-checkin"
SESSION_FILENAME = "session.json"

DEFAULT_LARK_CLI = "/Users/xiaozhi/.workbuddy/binaries/node/cli-connector-packages/bin/lark-cli"
DEFAULT_LARK_USER_ID = "ou_4a2d0cd6d311cc3a0a371d330074f2f5"

TIMEOUT_SECONDS = 20.0
MAX_DAILY_ATTEMPTS = 3

EXIT_OK = 0
EXIT_LOGIN = 2
EXIT_NETWORK = 3
EXIT_REJECTED = 4
EXIT_UNKNOWN = 5
EXIT_USAGE = 6

STATUS_EXIT = {
    "claimed": EXIT_OK,
    "already_claimed_today": EXIT_OK,
    "dry_run": EXIT_OK,
    "notify_sent": EXIT_OK,
    "notify_skipped": EXIT_OK,
    "client_login_required": EXIT_LOGIN,
    "session_expired": EXIT_LOGIN,
    "verification_required": EXIT_LOGIN,
    "network_error": EXIT_NETWORK,
    "service_rejected": EXIT_REJECTED,
    "daily_attempt_limit": EXIT_REJECTED,
    "unknown_result": EXIT_UNKNOWN,
    "config_error": EXIT_USAGE,
}


def log(msg: str) -> None:
    sys.stderr.write("[%s] %s\n" % (_dt.datetime.now().strftime("%H:%M:%S"), msg))
    sys.stderr.flush()


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def _opener() -> urllib.request.OpenerDirector:
    # 本机常见代理环境变量会拦截本机流量，这里显式禁用代理。
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _headers(token: str) -> Dict[str, str]:
    return {
        "token": token,
        "Authorization": "Bearer %s" % token,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _http_json(method: str, url: str, body: Optional[Dict[str, Any]] = None,
               headers: Optional[Dict[str, str]] = None, timeout: float = TIMEOUT_SECONDS
               ) -> Tuple[int, Dict[str, Any]]:
    data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with _opener().open(req, timeout=timeout) as resp:
            return resp.status, _parse_body(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as error:
        return error.code, _parse_body(error.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError):
        raise


def _parse_body(raw: str) -> Dict[str, Any]:
    try:
        payload = json.loads(raw)
    except ValueError:
        return {"_unparsed": True, "_raw_head": raw[:200]}
    return payload if isinstance(payload, dict) else {"_unparsed": True, "_raw_head": str(payload)[:200]}


# --------------------------------------------------------------------------
# 会话
# --------------------------------------------------------------------------

def session_path() -> Path:
    return CONFIG_DIR / SESSION_FILENAME


def _load_session_from_file(path: Path) -> Optional[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, str):
        return data.strip() or None
    if isinstance(data, dict):
        value = data.get("session")
        return value.strip() if isinstance(value, str) and value.strip() else None
    return None


def resolve_session(session_file: Optional[str] = None, session_stdin: bool = False,
                    session_arg: Optional[str] = None,
                    env: Optional[Dict[str, str]] = None) -> Tuple[Optional[str], str]:
    """按优先级解析会话，返回 (值, 来源名)。**不打印值本身**。"""
    env = os.environ if env is None else env

    if session_file:
        value = _load_session_from_file(Path(session_file).expanduser())
        if value:
            return value, "session-file"
        return None, "session-file"

    if session_stdin:
        try:
            value = sys.stdin.readline().strip()
        except OSError:
            value = ""
        return (value or None), "session-stdin"

    if session_arg:
        return session_arg.strip() or None, "session-arg"

    if env.get("LOOMY_SESSION"):
        return env["LOOMY_SESSION"].strip() or None, "env"

    if session_path().exists():
        value = _load_session_from_file(session_path())
        if value:
            return value, "config-file"

    return None, "none"


def missing_session_message() -> str:
    return (
        "未找到可用的登录会话。请任选其一提供后重试：\n"
        "  python3 bin/run.py login  --session-file <你的会话文件>\n"
        "  python3 bin/run.py login  --session-stdin <（管道传入）\n"
        "  python3 bin/run.py login  --session <值>   （不推荐，会进入 shell 历史）\n"
        "或设置环境变量 LOOMY_SESSION（仅临时使用）。"
    )


# --------------------------------------------------------------------------
# 接口调用
# --------------------------------------------------------------------------

def read_summary(token: str, timeout: float = TIMEOUT_SECONDS) -> Tuple[int, Dict[str, Any]]:
    return _http_json("GET", WORKSPACE_BASE + SUMMARY_PATH, headers=_headers(token), timeout=timeout)


def claim_day(token: str, business_date: str, timeout: float = TIMEOUT_SECONDS) -> Tuple[int, Dict[str, Any]]:
    return _http_json("POST", WORKSPACE_BASE + CLAIM_PATH, body={"businessDate": business_date},
                      headers=_headers(token), timeout=timeout)


def _data_of(payload: Dict[str, Any]) -> Dict[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def _checkin_block(data: Dict[str, Any]) -> Dict[str, Any]:
    block = data.get("dailyCheckIn")
    return block if isinstance(block, dict) else {}


def classify_claim(http_status: int, claim_payload: Dict[str, Any], before: Optional[Dict[str, Any]],
                   after: Optional[Dict[str, Any]]) -> str:
    """把一次领取的结果映射成稳定状态名。"""
    code = str(claim_payload.get("code") or "")
    desc = str(claim_payload.get("desc") or claim_payload.get("error") or "")

    if http_status == 401 or code in ("UNAUTHENTICATED", "010002", "020002"):
        return "session_expired"
    if code == "FREE_REWARD_VERIFICATION_REQUIRED":
        return "verification_required"
    if http_status == 404 or http_status >= 500 or "_unparsed" in claim_payload:
        return "unknown_result" if http_status != 404 else "service_rejected"
    if str(claim_payload.get("success")) != "True" or code not in ("", "000000"):
        # 有明确业务码或 HTTP 错误，都算服务端拒绝；只剩无法解读的情况才判未知。
        return "service_rejected" if (http_status >= 400 or code) else "unknown_result"

    after_block = _checkin_block(after or {})
    before_block = _checkin_block(before or {})
    if after_block.get("status") == "claimed":
        before_status = before_block.get("status")
        if before_status == "claimed":
            return "already_claimed_today"
        return "claimed"
    return "unknown_result"


def build_result(status: str, **fields: Any) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "status": status,
        "version": SKILL_VERSION,
        "unofficial_api": True,
        "disclaimer": "客户端内部接口，非官方公开 API，可能随时变更；积分以官方客户端展示为准。",
        # 仅当真的发出过领取写请求时才为真；「今日已领取」走的是只读概览，不算。
        "network_request_sent": status == "claimed",
    }
    payload.update(fields)
    return payload


# --------------------------------------------------------------------------
# 子命令
# --------------------------------------------------------------------------

def _emit(result: Dict[str, Any], as_json: bool, lines: List[str]) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return
    for line in lines:
        print(line)


def cmd_summary(as_json: bool, session_file: Optional[str], session_stdin: bool,
                session_arg: Optional[str]) -> int:
    token, source = resolve_session(session_file, session_stdin, session_arg)
    if not token:
        result = build_result("client_login_required", message=missing_session_message(), session_source=source)
        _emit(result, as_json, [result["message"]])
        return EXIT_LOGIN

    try:
        http_status, payload = read_summary(token)
    except (urllib.error.URLError, OSError) as error:
        result = build_result("network_error", error_type=type(error).__name__,
                              message="积分概览请求失败，本次未确认结果。")
        _emit(result, as_json, [result["message"], "错误类型：%s" % type(error).__name__])
        return EXIT_NETWORK

    if http_status == 401 or str(payload.get("code") or "") in ("UNAUTHENTICATED", "010002", "020002"):
        result = build_result("session_expired", message="会话已失效，请重新登录后更新会话。", session_source=source)
        _emit(result, as_json, [result["message"]])
        return EXIT_LOGIN

    data = _data_of(payload)
    block = _checkin_block(data)
    result = build_result(
        "ok",
        session_source=source,
        permanent=data.get("permanent"),
        daily=data.get("daily"),
        amount=block.get("amount"),
        checkin_status=block.get("status"),
        business_date=block.get("businessDate"),
        resets_at=block.get("resetsAt"),
        http_status=http_status,
        message="积分概览读取成功。",
    )
    _emit(result, as_json, [
        "Loomy 每日积分 v%s" % SKILL_VERSION,
        "永久积分：%s" % _fmt(data.get("permanent")),
        "当日额度：%s" % _fmt(data.get("daily")),
        "签到状态：%s（%s）" % (block.get("status") or "未知", _fmt(block.get("amount"))),
        "额度重置：%s" % _fmt_reset(block.get("resetsAt")),
        "提示：该接口为客户端内部接口，非官方公开 API，积分以官方客户端展示为准。",
    ])
    return EXIT_OK


def cmd_claim(as_json: bool, session_file: Optional[str], session_stdin: bool, session_arg: Optional[str],
              business_date: Optional[str] = None, dry_run: bool = False,
              attempt: int = 1) -> int:
    token, source = resolve_session(session_file, session_stdin, session_arg)
    if not token:
        result = build_result("client_login_required", message=missing_session_message(), session_source=source)
        _emit(result, as_json, [result["message"]])
        return EXIT_LOGIN

    if attempt > MAX_DAILY_ATTEMPTS:
        result = build_result("daily_attempt_limit", attempts_today=attempt, daily_attempt_limit=MAX_DAILY_ATTEMPTS,
                              message="今日领取尝试已达上限 %d 次，本次不再发送请求。" % MAX_DAILY_ATTEMPTS)
        _emit(result, as_json, [result["message"]])
        return EXIT_REJECTED

    today = _dt.date.today().isoformat()
    business_date = business_date or today
    if not _is_valid_date(business_date):
        result = build_result("config_error", message="日期无效，需要 YYYY-MM-DD 格式。")
        _emit(result, as_json, [result["message"]])
        return EXIT_USAGE

    try:
        _, before_payload = read_summary(token)
        before = _data_of(before_payload)
    except (urllib.error.URLError, OSError) as error:
        result = build_result("network_error", error_type=type(error).__name__,
                              message="积分概览请求失败，本次未确认结果，未发送领取请求。")
        _emit(result, as_json, [result["message"], "错误类型：%s" % type(error).__name__])
        return EXIT_NETWORK

    before_block = _checkin_block(before)
    if before_block.get("status") == "claimed":
        result = build_result(
            "already_claimed_today",
            business_date=business_date,
            amount=before_block.get("amount"),
            daily_before=before.get("daily"),
            daily_after=before.get("daily"),
            checkin_before="claimed",
            checkin_after="claimed",
            permanent=before.get("permanent"),
            resets_at=before_block.get("resetsAt"),
            session_source=source,
            message="今日已领取（%s），本次未重复发送请求。" % business_date,
        )
        _emit(result, as_json, [result["message"], "额度重置：%s" % _fmt_reset(before_block.get("resetsAt"))])
        return EXIT_OK

    if dry_run:
        result = build_result(
            "dry_run",
            business_date=business_date,
            amount=before_block.get("amount"),
            checkin_before=before_block.get("status"),
            daily_before=before.get("daily"),
            permanent=before.get("permanent"),
            session_source=source,
            message="预演：未发送领取请求。当前状态 %s。" % before_block.get("status"),
        )
        _emit(result, as_json, [result["message"]])
        return EXIT_OK

    try:
        http_status, claim_payload = claim_day(token, business_date)
    except (urllib.error.URLError, OSError) as error:
        result = build_result("network_error", error_type=type(error).__name__, attempts_today=attempt,
                              message="领取请求失败，本次未确认结果；写请求不自动重放。")
        _emit(result, as_json, [result["message"], "今日已尝试：%d / %d" % (attempt, MAX_DAILY_ATTEMPTS)])
        return EXIT_NETWORK

    after = before
    if http_status == 200:
        try:
            _, after_payload = read_summary(token)
            after = _data_of(after_payload)
        except (urllib.error.URLError, OSError):
            after = {}

    status = classify_claim(http_status, claim_payload, before, after)
    after_block = _checkin_block(after)
    result = build_result(
        status,
        business_date=business_date,
        amount=after_block.get("amount") or before_block.get("amount"),
        daily_before=before.get("daily"),
        daily_after=after.get("daily") if after else before.get("daily"),
        checkin_before=before_block.get("status"),
        checkin_after=after_block.get("status"),
        permanent=after.get("permanent") if after else before.get("permanent"),
        resets_at=after_block.get("resetsAt") or before_block.get("resetsAt"),
        session_source=source,
        attempts_today=attempt,
        daily_attempt_limit=MAX_DAILY_ATTEMPTS,
        http_status=http_status,
        message=_message_for(status, business_date, after_block.get("amount")),
    )
    _emit(result, as_json, _lines_for(result))
    return STATUS_EXIT.get(status, EXIT_UNKNOWN)


def _message_for(status: str, business_date: str, amount: Any) -> str:
    if status == "claimed":
        return "已领取 %s 的 %s 积分（当日有效）。" % (business_date, _fmt(amount))
    if status == "already_claimed_today":
        return "%s 已经领取过了，本次未重复发放。" % business_date
    if status == "verification_required":
        return "服务端要求人机校验，请在客户端手动点「立即领取」。"
    if status == "session_expired":
        return "会话已失效，请重新登录后更新会话再试。"
    if status == "service_rejected":
        return "服务端拒绝本次请求，已停止，不自动重试。"
    return "无法解析响应，建议到官方客户端核实。"


def _lines_for(result: Dict[str, Any]) -> List[str]:
    lines = [result["message"]]
    if result.get("status") in ("claimed", "already_claimed_today"):
        lines.append("今日额度：%s → %s" % (_fmt(result.get("daily_before")), _fmt(result.get("daily_after"))))
        lines.append("永久积分：%s（签到只补当日额度，不计入永久积分）" % _fmt(result.get("permanent")))
        lines.append("额度重置：%s" % _fmt_reset(result.get("resets_at")))
    if result.get("attempts_today"):
        lines.append("今日尝试：%d / %d" % (result["attempts_today"], result.get("daily_attempt_limit", MAX_DAILY_ATTEMPTS)))
    lines.append("提示：该接口为客户端内部接口，非官方公开 API，可能随时变更；积分以官方客户端展示为准。")
    return lines


def cmd_notify(as_json: bool, result_file: str, user_id: str = DEFAULT_LARK_USER_ID,
               lark_cli: str = DEFAULT_LARK_CLI, idem: Optional[str] = None) -> int:
    """把一份结果 JSON 推送到飞书。找不到 lark-cli 时跳过并说明，不算失败。"""
    try:
        with open(result_file, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError) as error:
        result = build_result("config_error", message="结果文件无法解析：%s" % type(error).__name__)
        _emit(result, as_json, [result["message"]])
        return EXIT_USAGE

    if not Path(lark_cli).exists() and not os.path.exists(lark_cli):
        result = build_result("notify_skipped", message="未找到 lark-cli（%s），已跳过飞书推送。" % lark_cli)
        _emit(result, as_json, [result["message"]])
        return EXIT_OK

    markdown = render_markdown(payload)
    argv = [lark_cli, "im", "+messages-send", "--user-id", user_id, "--markdown", markdown, "--as", "bot"]
    if idem:
        argv += ["--idempotency-key", idem]
    env = dict(os.environ, LARKSUITE_CLI_NO_UPDATE_NOTIFIER="1", LARKSUITE_CLI_NO_SKILLS_NOTIFIER="1")
    try:
        done = subprocess.run(argv, capture_output=True, text=True, env=env)
    except OSError as error:
        result = build_result("notify_skipped", message="调用 lark-cli 失败：%s" % type(error).__name__)
        _emit(result, as_json, [result["message"]])
        return EXIT_OK

    if done.returncode != 0:
        result = build_result("notify_skipped", message="飞书推送失败，详见 lark-cli 输出。")
        _emit(result, as_json, [result["message"], (done.stderr or "")[:400]])
        return EXIT_OK

    result = build_result("notify_sent", message="飞书推送成功。")
    _emit(result, as_json, [result["message"]])
    return EXIT_OK


STATUS_META = {
    "claimed": ("✅", "已领取今日积分"),
    "already_claimed_today": ("🕒", "今日已领取（未重复请求）"),
    "client_login_required": ("🔐", "缺少登录会话"),
    "session_expired": ("🔐", "会话已失效，需要重新登录"),
    "verification_required": ("⚠️", "需要人工点「立即领取」"),
    "network_error": ("📡", "网络异常，结果未确认"),
    "service_rejected": ("❌", "服务端拒绝"),
    "daily_attempt_limit": ("🚧", "今日尝试已达上限"),
    "unknown_result": ("❓", "结果未确认"),
    "config_error": ("⚙️", "参数或配置错误"),
    "dry_run": ("🧪", "预演（未领取）"),
}


def render_markdown(payload: Dict[str, Any]) -> str:
    status = str(payload.get("status", "unknown"))
    icon, label = STATUS_META.get(status, ("•", status))
    stamp = _dt.datetime.now().astimezone().strftime("%m-%d %H:%M")

    def delta(before: Any, after: Any) -> str:
        if isinstance(before, (int, float)) and isinstance(after, (int, float)):
            diff = after - before
            suffix = "±0" if diff == 0 else format(diff, "+,")
            return "%s（%s）" % (format(after, ","), suffix)
        return _fmt(after)

    lines = [
        "**Loomy 每日积分签到 · %s**" % stamp,
        "",
        "**结果**：%s %s" % (icon, label),
    ]
    if status == "claimed":
        lines.append("**本次领取**：+%s 积分（当日有效）" % format(payload.get("amount") or 0, ","))
    lines += [
        "**今日额度**：%s" % delta(payload.get("daily_before"), payload.get("daily_after")),
        "**签到状态**：%s → %s" % (payload.get("checkin_before") or "—", payload.get("checkin_after") or "—"),
        "**永久积分**：%s（签到只补当日额度，不计入永久积分）" % _fmt(payload.get("permanent")),
    ]
    resets = payload.get("resets_at") or (payload.get("resetsAt"))
    if resets:
        lines.append("**额度重置**：%s" % _fmt_reset(resets))
    message = str(payload.get("message") or "").strip()
    if message:
        lines += ["", "**说明**：%s" % message]
    lines += ["", "提示：该接口为客户端内部接口，非官方公开 API，可能随时变更；积分以官方客户端展示为准。"]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------

def _is_valid_date(text: str) -> bool:
    try:
        _dt.datetime.strptime(text.strip(), "%Y-%m-%d")
        return True
    except (ValueError, AttributeError):
        return False


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return format(value, ",")
    return str(value)


def _fmt_reset(value: Any) -> str:
    if not value:
        return "—"
    try:
        parsed = _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%m-%d %H:%M")
    except ValueError:
        return str(value)


# --------------------------------------------------------------------------
# 命令行
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="loomy-checkin-claim",
        description="Loomy 每日积分领取：读取积分概览、领取当日额度、推送飞书。",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="claim",
        choices=("claim", "summary", "notify"),
        help="要执行的动作（默认：claim）",
    )
    parser.add_argument("--json", action="store_true", help="输出机器可读的 JSON")
    parser.add_argument("--session-file", default=None, help="指向你自己保存的会话文件")
    parser.add_argument("--session-stdin", action="store_true", help="从标准输入读取会话（管道传入）")
    parser.add_argument("--session", default=None, help="直接传入会话值（不推荐，会进入 shell 历史）")
    parser.add_argument("--date", default=None, help="指定业务日期 YYYY-MM-DD（默认今天）")
    parser.add_argument("--dry-run", action="store_true", help="只查状态，不发送领取请求")
    parser.add_argument("--attempt", type=int, default=1, help="本次是当日第几次尝试（默认 1）")
    parser.add_argument("--result-file", default=None, help="notify 要读取的结果 JSON 路径")
    parser.add_argument("--user-id", default=DEFAULT_LARK_USER_ID, help="飞书推送目标 open_id")
    parser.add_argument("--lark-cli", default=DEFAULT_LARK_CLI, help="lark-cli 路径")
    parser.add_argument("--idem", default=None, help="飞书幂等键")
    parser.add_argument("--version", action="version", version="loomy-checkin-claim %s" % SKILL_VERSION)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "summary":
        return cmd_summary(args.json, args.session_file, args.session_stdin, args.session)

    if args.command == "notify":
        if not args.result_file:
            result = build_result("config_error", message="notify 需要 --result-file 指定结果 JSON。")
            _emit(result, args.json, [result["message"]])
            return EXIT_USAGE
        return cmd_notify(args.json, args.result_file, args.user_id, args.lark_cli, args.idem)

    return cmd_claim(args.json, args.session_file, args.session_stdin, args.session,
                     business_date=args.date, dry_run=args.dry_run, attempt=args.attempt)


if __name__ == "__main__":
    raise SystemExit(main())
