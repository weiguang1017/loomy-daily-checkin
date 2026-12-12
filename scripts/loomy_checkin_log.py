#!/usr/bin/env python3
"""Loomy 打卡记录本 —— 纯本地的打卡台账（v1.0.0）。

用户在官方客户端自行完成每日打卡后，用这个小工具在本地记一笔，
随时可以查今天有没有记、以及已经连续记了多少天。

设计边界（实现层面同样是这个边界）：

    * 只读写本机状态目录下的一个 JSON 台账文件；
    * 不发起任何网络访问，模块里没有任何网络相关的能力引入；
    * 不处理任何凭据，也不存在凭据相关的参数或文件；
    * 不创建计划任务、不常驻、不修改任何已有文件的权限；
    * 不扫描本机已安装的软件目录。

状态目录：``~/.local/state/loomy-checkin-log/``
台账文件：``ledger.json``，形如 ``{"version": 1, "days": ["2026-01-01", ...]}``

子命令：
    mark    记录今天已打卡（重复执行幂等）
    status  查看今天是否已记录、连续天数（默认动作）
    doctor  环境自检

退出码：
    0  正常
    2  用法或状态目录不可写

仅依赖 Python 标准库。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

SKILL_VERSION = "1.0.0"

LEDGER_FILENAME = "ledger.json"
LEDGER_SCHEMA = 1
# 台账只保留最近这么多天，避免文件无限增长。
MAX_KEPT_DAYS = 400

EXIT_OK = 0
EXIT_USAGE = 2


# --------------------------------------------------------------------------
# 路径
# --------------------------------------------------------------------------

def state_dir(override: Optional[str] = None) -> Path:
    """状态目录：``~/.local/state/loomy-checkin-log/``。

    ``override`` 只给测试用，指向一个临时目录，避免碰到真实台账。
    """
    if override:
        return Path(override).expanduser()
    return Path.home() / ".local" / "state" / "loomy-checkin-log"


def ledger_path(override: Optional[str] = None) -> Path:
    return state_dir(override) / LEDGER_FILENAME


# --------------------------------------------------------------------------
# 日期
# --------------------------------------------------------------------------

def today() -> _dt.date:
    return _dt.date.today()


def parse_day(text: str) -> Optional[_dt.date]:
    """接受 ``YYYY-MM-DD``；其它写法一律视为无效。"""
    try:
        return _dt.datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


# --------------------------------------------------------------------------
# 台账读写
# --------------------------------------------------------------------------

def read_ledger(directory: Optional[str] = None) -> Set[str]:
    """读出已记录的日期集合；文件不存在或损坏都当作空台账。

    文件损坏时返回空集而不是抛错：这是一个可以随时重建的小本子，
    让用户在一次读失败之后彻底打不开工具没有意义。
    """
    path = ledger_path(directory)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return set()
    try:
        data = json.loads(raw)
    except ValueError:
        return set()
    if not isinstance(data, dict):
        return set()
    days = data.get("days")
    if not isinstance(days, list):
        return set()
    return {item for item in days if isinstance(item, str) and parse_day(item)}


def write_ledger(days: Set[str], directory: Optional[str] = None) -> Path:
    """写入台账，用系统默认权限创建，不改动任何权限位。"""
    target_dir = state_dir(directory)
    target_dir.mkdir(parents=True, exist_ok=True)
    kept = sorted(days)[-MAX_KEPT_DAYS:]
    payload: Dict[str, Any] = {"version": LEDGER_SCHEMA, "days": kept}
    path = ledger_path(directory)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


# --------------------------------------------------------------------------
# 统计
# --------------------------------------------------------------------------

def sorted_days(days: Set[str]) -> List[str]:
    return sorted(days)


def streak_days(days: Set[str], reference: Optional[_dt.date] = None) -> int:
    """连续天数。

    从 ``reference``（默认今天）往回数连续记录的天数。今天还没记录时，
    从昨天往回数——上午先看连续天数、晚上才补记，是最常见的用法。
    """
    if not days:
        return 0
    cursor = reference or today()
    if cursor.isoformat() not in days:
        cursor = cursor - _dt.timedelta(days=1)
    count = 0
    while cursor.isoformat() in days:
        count += 1
        cursor = cursor - _dt.timedelta(days=1)
    return count


def last_marked_day(days: Set[str]) -> Optional[str]:
    if not days:
        return None
    return max(days, key=lambda item: parse_day(item) or _dt.date.min)


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------

def _emit(result: Dict[str, Any], as_json: bool, lines: List[str]) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return
    for line in lines:
        print(line)


# --------------------------------------------------------------------------
# 子命令
# --------------------------------------------------------------------------

def cmd_mark(as_json: bool, directory: Optional[str] = None) -> int:
    day = today().isoformat()
    days = read_ledger(directory)
    first_time = day not in days
    if first_time:
        days.add(day)
        path = write_ledger(days, directory)
    else:
        path = ledger_path(directory)

    result = {
        "status": "ok",
        "version": SKILL_VERSION,
        "date": day,
        "marked_today": True,
        "already_marked": not first_time,
        "streak_days": streak_days(days),
        "total_days": len(days),
        "ledger_path": str(path),
        "message": (
            "已记录 %s。" % day if first_time else "%s 之前已经记过了，本次未重复记录。" % day
        ),
    }
    _emit(result, as_json, [
        result["message"],
        "连续天数：%d 天" % result["streak_days"],
        "累计记录：%d 天" % result["total_days"],
    ])
    return EXIT_OK


def cmd_status(as_json: bool, directory: Optional[str] = None) -> int:
    day = today().isoformat()
    days = read_ledger(directory)
    marked = day in days
    streak = streak_days(days)
    path = ledger_path(directory)

    result = {
        "status": "ok",
        "version": SKILL_VERSION,
        "date": day,
        "marked_today": marked,
        "streak_days": streak,
        "total_days": len(days),
        "last_marked_day": last_marked_day(days),
        "state_dir": str(state_dir(directory)),
        "ledger_path": str(path),
        "message": "今日已记录。" if marked else "今日还没有记录。",
    }
    _emit(result, as_json, [
        "Loomy 打卡记录本 v%s" % SKILL_VERSION,
        "今天（%s）：%s" % (day, "已记录" if marked else "还没有记录"),
        "连续天数：%d 天" % streak,
        "累计记录：%d 天" % len(days),
        "最近一次记录：%s" % (result["last_marked_day"] or "无"),
        "台账文件：%s" % path,
    ])
    return EXIT_OK


def _probe_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def cmd_doctor(as_json: bool, directory: Optional[str] = None) -> int:
    target = state_dir(directory)
    writable = _probe_writable(target)
    python_version = "%d.%d.%d" % sys.version_info[:3]
    python_ok = sys.version_info >= (3, 9)

    result = {
        "status": "ok",
        "version": SKILL_VERSION,
        "python": python_version,
        "python_ok": python_ok,
        "state_dir": str(target),
        "state_dir_writable": writable,
        "dependencies": "standard library only",
    }
    _emit(result, as_json, [
        "Python：%s（%s）" % (python_version, "满足 >=3.9" if python_ok else "需要 >=3.9"),
        "状态目录：%s" % target,
        "状态目录可写：%s" % ("是" if writable else "否"),
        "依赖：仅标准库",
    ])
    return EXIT_OK if (python_ok and writable) else EXIT_USAGE


# --------------------------------------------------------------------------
# 命令行
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="loomy-checkin-log",
        description="Loomy 打卡记录本：在本地记录每日打卡状态与连续天数。",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="status",
        choices=("mark", "status", "doctor"),
        help="要执行的动作（默认：status）",
    )
    parser.add_argument("--json", action="store_true", help="输出机器可读的 JSON")
    parser.add_argument(
        "--state-dir",
        default=None,
        help="改用指定的状态目录（默认 ~/.local/state/loomy-checkin-log）",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="loomy-checkin-log %s" % SKILL_VERSION,
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "mark":
        return cmd_mark(args.json, args.state_dir)
    if args.command == "doctor":
        return cmd_doctor(args.json, args.state_dir)
    return cmd_status(args.json, args.state_dir)


if __name__ == "__main__":
    raise SystemExit(main())
