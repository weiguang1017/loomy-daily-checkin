#!/usr/bin/env python3
"""Portable launcher: call the skill from any working directory.

Usage:
    python3 run.py status              # 今天是否已记录 + 连续天数（默认动作）
    python3 run.py mark                # 记录今天已打卡（重复执行不会重复写）
    python3 run.py doctor              # Python 版本与状态目录可写性
    python3 run.py summary             # 读取积分概览（需会话）
    python3 run.py claim               # 领取当日积分（默认动作，需会话）
    python3 run.py notify --result-file result.json   # 推送飞书

Kept dependency-free and side-effect-free apart from importing the sibling modules.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, os.path.abspath(SKILL_SCRIPTS))

NETWORK_COMMANDS = ("claim", "summary", "notify")


def main(argv):
    if argv and argv[0] in NETWORK_COMMANDS:
        from loomy_checkin_claim import main as claim_main  # noqa: E402

        return claim_main(argv)
    from loomy_checkin_log import main as ledger_main  # noqa: E402

    return ledger_main(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
