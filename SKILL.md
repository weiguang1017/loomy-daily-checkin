---
name: loomy-checkin-log
version: 1.0.0
display_name: Loomy 打卡记录本
display_name_en: Loomy Check-in Log
description: "A small offline local ledger for recording daily Loomy check-ins after the user has completed them in the official client. It records a date, reports whether today is marked, and counts consecutive days. It makes no network calls, creates no background jobs, and does not perform the check-in itself."
description_zh: "纯离线的本地打卡台账：用户在官方客户端自行完成当天打卡之后，用它记一笔日期，并查询今天是否已记录、连续记录了多少天。不联网、不代替用户打卡、不创建后台任务。"
description_en: "An offline local ledger for daily check-ins. After completing the check-in in the official client, the user records the date here and can query the status for today and the consecutive-day count. No network access and no background jobs."
agent_created: true
license: MIT
allowed-tools: Bash(python3 bin/run.py status:*), Bash(python3 bin/run.py mark:*), Bash(python3 bin/run.py doctor:*)
---

# Loomy 打卡记录本

## 用途

本地记录每日打卡状态与连续天数的纯离线小工具。用户自己在官方客户端完成当天打卡后，运行 `mark` 记一笔；运行 `status` 查看今天是否已记录、连续记了多少天。

这是一个**记账本**，不是打卡的执行器：它不代替用户完成任何客户端操作，也不向任何地方发送数据。

## 统一入口

所有客户端用同一个入口，与当前工作目录无关：

```bash
python3 bin/run.py status          # 今天是否已记录 + 连续天数（默认动作）
python3 bin/run.py mark            # 记录今天已打卡（重复执行不会重复写）
python3 bin/run.py doctor          # Python 版本与状态目录可写性
```

加 `--json` 可得到机器可读输出。`scripts/loomy_checkin_log.py` 也可直接执行，参数相同。仅依赖 Python ≥ 3.9 标准库。

## 数据放在哪里

- 状态目录：`~/.local/state/loomy-checkin-log/`
- 台账文件：`ledger.json`，内容只有一段日期列表，例如 `{"version": 1, "days": ["2026-12-10", "2026-12-11"]}`
- 记录格式为 `YYYY-MM-DD`，按自然日计。重复记同一天不会新增条目。
- 台账只保留最近 400 条，用系统默认权限创建。

调试时可用 `--state-dir <目录>` 指向临时目录，不碰真实台账。

## 连续天数怎么算

从今天往回数连续的记录；如果今天还没记，就从昨天往回数。这样上午先看一眼连续天数、晚上再补记也不会断。

## 约束

- 不发起任何网络访问，模块内没有任何网络能力引入。
- 只写日期：不读写任何账号相关信息，没有相关参数，也没有相关文件。
- 不创建计划任务、不常驻后台、不改动任何已有文件的权限。
- 只读取自己的那一个台账文件，不看本机任何其它位置。
- 台账里只有日期，没有账号信息、没有客户端数据。

## 目录结构

| 文件 | 用途 |
|---|---|
| `SKILL.md` | Skill 协议客户端入口 |
| `AGENTS.md` | 通用 Agent 客户端入口 |
| `manifest.json` | 机器可读元数据 |
| `README.md` | 安装与用法说明 |
| `bin/run.py` | 跨平台启动器 |
| `scripts/loomy_checkin_log.py` | 全部实现（单文件，纯标准库） |
| `tests/` | 台账与元数据离线测试 |
| `assets/icon.png` | 512×512 上架头像 |
