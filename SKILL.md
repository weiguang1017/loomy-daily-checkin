---
name: loomy-daily-checkin
version: 1.0.0
display_name: Loomy 每日积分签到助手
display_name_en: Loomy Daily Points Check-in
description: This skill should be used when a user explicitly asks to check Loomy daily points, inspect whether the official Loomy client is installed or logged in, or complete the once-per-day first-login points action. It performs a single user-authorized check and reports confirmed, already-claimed, login-required, unsupported, or network-error states without collecting SMS codes or storing credentials.
description_zh: 用户主动触发时检查本机 Loomy 客户端是否可用，并处理每日积分签到状态。默认仅做本地安全检查，不收集短信验证码、不保存会话凭证；登录态缺失时引导用户在官方客户端登录，实际签到请求需用户显式同意后才会发出。
description_en: Checks whether the local Loomy client is available and handles the daily points check-in state only when the user explicitly asks. Runs in a local safe mode by default, never collects SMS codes or stores session credentials, and guides users to sign in with the official client; the actual request is sent only after explicit user consent.
agent_created: true
license: MIT
---

# Loomy 每日积分签到助手

## 用途

在用户**明确要求**时，检查本机 Loomy 客户端与登录态，并按用户确认执行一次"每日首登积分"请求。

这不是 Loomy 或讯飞官方功能，也不保证积分到账。接口按自然日幂等，重复调用不会重复发放。

## 统一调用入口

所有客户端使用同一个入口，不依赖工作目录：

```bash
python3 bin/run.py status --json    # 本地检测，不联网（默认动作）
python3 bin/run.py doctor --json    # 环境自检
python3 bin/run.py checkin --json --consent-unofficial-api
```

`scripts/loomy_checkin.py` 可直接执行，参数相同。仅依赖 Python ≥ 3.9 标准库，无需安装任何第三方包。

## 执行流程

1. **确认意图**。用户本轮明确要求签到或查询状态时才执行。不得定时、后台、多账号批量运行。
2. **先跑 `status`**。它只做本地检测，绝不联网。把客户端是否发现、登录态是否可用、今日本地记录如实告知用户。
3. **需要实际领取时，先取得显式同意**。向用户说明：该端点不是官方公开 API，存在服务端调整或不可用风险；得到同意后才加 `--consent-unofficial-api`。
4. **登录态缺失时停止**。返回 `client_login_required`，引导用户在 Loomy 官方客户端自行登录，或由用户用 `--session-file` 指向自己的会话文件。绝不向用户索取手机号、短信验证码、cookie 或 token。
5. **单次请求，不重放**。一次 POST 后按服务端响应分类，绝不自动重试写请求。

## 退出码契约

| 码 | 状态 | 客户端应如何反应 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `safe_mode_only` | 展示结果 |
| 2 | `client_login_required` / `session_invalid` | 引导用户在官方客户端登录 |
| 3 | `network_error` | 报告未确认，不自动重放 |
| 4 | `service_rejected` | 限流或服务端不可用，停止 |
| 5 | `unknown_result` | 建议用户到官方客户端核实 |
| 6 | `config_error` | 修正调用参数 |

## 登录态来源（按优先级）

1. `--session-file <path>` 显式指定
2. 环境变量 `LOOMY_SESSION`
3. 环境变量 `LOOMY_SESSION_FILE`
4. 各系统固定默认路径（不扫描用户目录）：

| 系统 | 路径 |
|---|---|
| macOS | `~/Library/Application Support/loomy/auth-session.json`、`~/.loomy/auth-session.json` |
| Windows | `%APPDATA%\loomy\auth-session.json`、`%LOCALAPPDATA%\loomy\auth-session.json` |
| Linux | `~/.config/loomy/auth-session.json`、`~/.loomy/auth-session.json` |

本机实测（macOS）：上述路径均不存在，因此会如实返回 `client_login_required`，不会伪造成功。

## 安全边界

- 默认 `network_default: disabled`，无 `--consent-unofficial-api` 则不发请求。
- 强制 TLS 证书校验；跨主机重定向直接拒绝；15 秒超时；响应体上限 64 KB。
- 只写日期到 `~/.cache/loomy-daily-checkin/last-success.json`（权限 0600），不写凭证、不写响应副本。
- 输出不含 token、cookie、手机号、用户 ID、原始响应。
- 不读取新手任务、余额、邀请奖励；不修改账户资料。

## 范围外能力

余额查询、8 项新手任务领取、邀请码兑换、多账号管理、推送通知、定时调度均**不实现**。需要时由用户自行在官方客户端操作。

## 适配文件

| 文件 | 用途 |
|---|---|
| `SKILL.md` | Skill 协议客户端（WorkBuddy 等） |
| `AGENTS.md` | 通用 Agent（Codex CLI、Cursor、Gemini CLI 等） |
| `manifest.json` | 机器可读元数据、入口与兼容性声明 |
| `.claude/settings.json` | Claude Code 权限白名单与凭证路径拒绝规则 |
| `bin/run.py` | 跨平台启动器，与工作目录无关 |

## 触发示例

- "帮我看看 Loomy 今天的积分签到状态。"
- "我已经在 Loomy 客户端登录了，帮我领取今日积分。"
- "Loomy 签到提示登录失效怎么办？"

## 禁止事项

不得绕过验证码、风控或访问控制；不得自动化注册或代收短信；不得上传会话凭证；不得把失败、未知或未执行状态描述为成功；不得声称与 Loomy、讯飞或开源项目作者存在官方合作。
