---
name: loomy-daily-checkin
version: 4.0.0
display_name: Loomy 每日积分打卡
display_name_en: Loomy Daily Check-in
description: "Two capabilities in one skill. Offline: a local ledger that records a date after the user checks in, reports whether today is marked and counts consecutive days. Online: claims the day's 5,000 points through the same workspace endpoint the desktop app's claim-now button uses, then optionally pushes the result to Feishu. The session is supplied by the user; no cookies are ever read."
description_zh: "一个技能两件事。离线部分：本地打卡台账，用户完成打卡后记一笔日期，查询今日是否已记录与连续天数。在线部分：通过桌面端「立即领取」所用的同一 workspace 接口领取当日 5,000 积分，并可选把结果推送到飞书。会话由用户自行提供，全程不读取任何 cookie。"
description_en: "Two capabilities in one skill. Offline: a local ledger that records a date after the user checks in, reports whether today is marked and counts consecutive days. Online: claims the day's 5,000 points through the same workspace endpoint the desktop app's claim-now button uses, and can optionally push the result to Feishu. The session is user-supplied; no cookies are ever read."
agent_created: true
license: MIT
allowed-tools: Bash(python3 bin/run.py status:*), Bash(python3 bin/run.py mark:*), Bash(python3 bin/run.py doctor:*), Bash(python3 bin/run.py summary:*), Bash(python3 bin/run.py claim:*), Bash(python3 bin/run.py notify:*)
---

# Loomy 每日积分打卡

## 用途

两件事，同一个入口：

1. **本地台账（离线）**：用户完成打卡后记一笔日期，查询今天记了没、连续记了多少天。
2. **自动领取（在线）**：真正调用桌面端「立即领取」所用的接口，领取当日 5,000 积分，并可把结果推送到飞书。

## 统一入口

```bash
python3 bin/run.py status          # 今天是否已记录 + 连续天数（默认动作，离线）
python3 bin/run.py mark            # 记录今天已打卡（离线，重复执行幂等）
python3 bin/run.py doctor          # Python 版本与状态目录可写性

python3 bin/run.py summary         # 读取积分概览（在线，需要会话）
python3 bin/run.py claim           # 领取当日积分（在线，需要会话）
python3 bin/run.py notify --result-file claim.json   # 推送飞书（可选）
```

加 `--json` 得到机器可读输出。`bin/run.py` 与工作目录无关；`scripts/loomy_checkin_log.py`、`scripts/loomy_checkin_claim.py` 也可直接执行，参数相同。仅依赖 Python ≥ 3.9 标准库。

## 在线部分：会话从哪来

领取走的是桌面端同款 workspace 接口，鉴权用**用户自己提供的登录会话**：

```
GET  https://loomy.xunfei.cn/api/workspace/auth/points-summary
POST https://loomy.xunfei.cn/api/workspace/points/daily-check-in   body: {"businessDate": "YYYY-MM-DD"}
```

会话来源按优先级：

1. `--session-file <文件>`：指向用户自己保存的文件（裸值或含 `session` 字段的 JSON 均可，**推荐**）
2. `--session-stdin`：从标准输入读一行（管道传入不进 shell 历史）
3. `--session <值>`：**不推荐**，明文会进 shell 历史、进程列表与调度器日志，仅临时测试
4. `LOOMY_SESSION` 环境变量：仅临时使用
5. `~/.config/loomy-daily-checkin/session.json`（0600）：长期路径

**不得代读、代转述、代输入会话值**，也不得写进 argv、对话或日志；输出与结果 JSON 中永不出现会话的任何片段。

## 状态与退出码

| 状态 | 含义 | 退出码 |
|---|---|---|
| `claimed` | 本次领取成功，当日额度已到账 | 0 |
| `already_claimed_today` | 今日已领取，未重复发送请求 | 0 |
| `dry_run` / `notify_sent` / `notify_skipped` | 预演 / 已推送 / 无 lark-cli 跳过 | 0 |
| `client_login_required` / `session_expired` | 没有会话 / 会话已失效 | 2 |
| `verification_required` | 服务端要求人机校验，需在客户端手动点「立即领取」 | 2 |
| `network_error` | 网络异常，未确认结果，不自动重放 | 3 |
| `service_rejected` / `daily_attempt_limit` | 服务端拒绝 / 当日尝试达上限 | 4 |
| `unknown_result` | 响应无法解析 | 5 |
| `config_error` | 参数或配置错误 | 6 |

## 频率约束

1. 每日**成功**领取 ≤ 1 次：先读概览，状态已是 `claimed` 就直接返回，不发请求。
2. 每日**网络尝试**硬上限 3 次，由调用方通过 `--attempt` 传入当前次数；达到上限后当日不再发送。
3. 429 / 5xx / 超时 → 当日终止，技能内不重试写请求。
4. 本技能不安装常驻进程、不写 cron/launchd/systemd，定时由用户自己在调度器里配置。

## 积分口径（容易误解，务必如实说明）

- 领取补的是**当日有效额度**（`daily`，通常 5,000），额度按自然日重置（接口返回的 `resetsAt` 为 UTC 16:00，即北京时间次日 00:00）。
- **永久积分（`permanent`）不会因每日领取增加**。看到它没变化不是失败。
- 该接口是客户端内部接口，非官方公开 API，可能随版本变更，积分以官方客户端展示为准。

## 离线部分

- 状态目录：`~/.local/state/loomy-checkin-log/`
- 台账文件：`ledger.json`，内容只有一段 `YYYY-MM-DD` 日期列表，只保留最近 400 条
- 连续天数从今天往回数；今天还没记时从昨天往回数
- 台账损坏按空台账处理，不删除用户文件；只写日期，不写任何账号信息

## 硬性约束

1. 不得声称能代替用户完成客户端内的任何操作，或能影响客户端状态。
2. 不得读取浏览器 cookie、Cookies 数据库、密钥库，也不得绕过任何访问控制。
3. 不得把网络异常、`verification_required`、`unknown_result` 描述成领取成功。
4. 不得虚报积分到账；额度未变化要如实说明原因。
5. 会话值不得进入 stdout、stderr、结果 JSON、日志或任何持久化副本。

## 目录结构

| 文件 | 用途 |
|---|---|
| `SKILL.md` | Skill 协议客户端入口 |
| `AGENTS.md` | 通用 Agent 客户端入口 |
| `manifest.json` | 机器可读元数据 |
| `README.md` | 安装与用法说明 |
| `bin/run.py` | 跨平台启动器，路由离线/在线两组子命令 |
| `scripts/loomy_checkin_log.py` | 离线台账实现（纯标准库） |
| `scripts/loomy_checkin_claim.py` | 在线领取 + 飞书推送实现（纯标准库） |
| `tests/` | 台账、元数据与领取链路的离线测试 |
| `assets/icon.png` | 512×512 上架头像 |
