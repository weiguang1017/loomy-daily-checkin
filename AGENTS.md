# AGENTS.md — Loomy 每日积分签到（v2.0.0）

面向**通用 Agent 客户端**（Codex CLI、Cursor、Gemini CLI、Claude Code，以及任何读取 `AGENTS.md` 的宿主）。WorkBuddy 等支持 Skill 协议的客户端请优先读 `SKILL.md`。

## 能力（v2 行为变更）

`checkin` **默认就发送一次网络请求**（每日仅一次）。v1 里"必须加 `--consent-unofficial-api` 才会发请求"的门槛已取消。

调用的是**非官方接口**，来自第三方开源项目记录，不是 Loomy 官方公开 API，也未获 Loomy 官方确认。不保证积分到账，以官方客户端展示为准。

## 唯一入口

```bash
python3 bin/run.py <status|checkin|doctor|login|from-browser> [--json]
```

- `status`：只做本地检测，不联网（默认动作）。
- `checkin`：每日一次请求；命中当日本地标记则直接返回 `already_processed_today`。
- `doctor`：自检 Python 版本、客户端、session、配置/状态目录可写性。
- `login`：把用户给的 session 存到 `~/.config/loomy-daily-checkin/session.json`（0600）。
- `from-browser`：**仅当用户明确要求**时，从白名单浏览器的 localStorage 取 session。

统一加 `--json` 获取机器可读输出。

## 退出码契约

| 码 | 状态 | 客户端应如何反应 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` | 展示结果 |
| 2 | `session_missing` / `session_expired` / `browser_session_not_found` | 引导用户在网页版自行登录后运行 `login`；不要索要手机号或验证码 |
| 3 | `network_error` | 报告未确认，不自动重放 |
| 4 | `rate_limited` / `service_rejected` / `daily_attempt_limit` | 报告并停止 |
| 5 | `unknown_result` | 建议到官方客户端核实 |
| 6 | `config_error` | 修正调用方式 |

## session 来源（单账号，只有三条）

1. `--session <值>`：一次性使用，不落盘
2. 环境变量 `LOOMY_SESSION`：仅临时使用（会进进程环境，可能被 `ps e` 或调度日志捕获）
3. `~/.config/loomy-daily-checkin/session.json`（0600）：长期推荐路径

三条都拿不到就返回 `session_missing`（exit 2）。技能**不会**自动登录、不会自动续期、不会自行获取新 session。

**不存在多账号入口。** 任何"把多个 session 拼起来批量跑"的写法都属于禁止行为。

## 硬性约束

1. 不得向用户索取手机号、短信验证码、session、cookie 或 token（用户已在别处拿到 session 并主动给出时，用 `login` 存入即可）。
2. 不得实现多账号循环；不得对同一账号每日发起超过 3 次网络尝试（技能内已强制）。
3. 不得在定时任务里加 `--force`；不得安装常驻进程或写 cron/launchd/systemd。
4. 不得自动重试 POST；重试策略交给调度器（按退出码决定）。
5. 不得把 `network_error` / `unknown_result` / `session_missing` / `already_processed_today` 描述成"领取成功"。
6. 输出中不得包含 session 的任何片段（包括长度与前 4 位）、cookie、手机号、用户 ID 或原始响应。
7. 不得读取浏览器 `Cookies` / `Login Data` / `History` / `Web Data` / `Bookmarks`；不得解 Keychain / DPAPI / libsecret。
8. `--consent-unofficial-api` 自 2.0 起是**接受即忽略**的废弃参数，仅为兼容用户已配好的定时任务；不要用它当门槛。

## 每日节流（技能内已实现）

| 机制 | 值 |
|---|---|
| 每日成功请求 | ≤ 1 次（`~/.cache/loomy-daily-checkin/last-success.json`） |
| 每日网络尝试 | 硬上限 3 次（`~/.cache/loomy-daily-checkin/daily-attempts.json`） |
| 429 / 5xx / 超时 | 当日终止，不内建重试 |
| 频率策略 | 每日一次、固定低频 |

## from-browser 禁令

**agent 不得在用户未要求时调用 `from-browser`**，不得把它接成 `checkin` 的自动回退。用户没提"从浏览器取"，就不要用。使用时只读、只认 `loomy.xunfei.cn` 一个 origin、只探白名单浏览器与固定 profile 路径、不递归扫描用户目录、不解密、不写 profile、输出不含 session 任何片段（含长度与前 4 位）。

## 兼容性

- Python ≥ 3.9，仅标准库，无需 `pip install`。
- 路径用 `pathlib`，兼容 Windows 反斜杠与中文路径。
- 网络层 `urllib` + `ssl.create_default_context()`，强制证书校验，跨主机重定向被拒绝。
- 无 ANSI 颜色、无交互提示，适合管道与非 TTY 环境。
- 不使用 `subprocess`、不使用 `shell=True`、不需要管理员权限。

## 已知限制

- 接口非官方公开 API，可能随时变更或失效；不保证积分到账。
- Windows 下 `session.json` 的 0600 不等同于 ACL：该文件仅受用户目录继承 ACL 保护。
- 每次成功只记录日期，不存凭证、不存响应副本。
- 不覆盖新手任务、邀请奖励、余额查询、邀请码兑换。
