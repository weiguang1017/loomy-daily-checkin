# AGENTS.md — Loomy 每日积分签到

本文件面向**通用 Agent 客户端**（Codex CLI、Cursor、Gemini CLI、Claude Code、以及任何读取 `AGENTS.md` 的宿主）。WorkBuddy 等支持 Skill 协议的客户端请优先读取 `SKILL.md`。

## 能力

在用户**明确要求**时，检查本机 Loomy 客户端与登录态，并按用户确认执行一次「每日首登积分」请求。

## 唯一入口

```bash
python3 bin/run.py <status|checkin|doctor> [--json]
```

- `status`：仅本地检测，不联网（默认动作）。
- `checkin`：需要 `--consent-unofficial-api` 才会发出请求。
- `doctor`：自检 Python 版本、客户端、登录态、状态目录可写性。

统一加 `--json` 获取机器可读输出，便于客户端解析。

## 退出码契约

| 码 | 含义 | 客户端应如何反应 |
|---|---|---|
| 0 | 成功 / 已处理 / 安全报告 | 展示结果 |
| 2 | 需要登录 | 引导用户在官方客户端登录，不要索要手机号或验证码 |
| 3 | 网络错误 | 报告未确认，不要自动重放 |
| 4 | 服务端拒绝（限流/5xx） | 报告并停止 |
| 5 | 响应无法识别 | 建议到官方客户端核实 |
| 6 | 参数或配置错误 | 修正调用方式 |

## 硬性约束

1. 不得在未获用户本轮明确同意时加 `--consent-unofficial-api`。
2. 不得向用户索取手机号、短信验证码、session、cookie、token。
3. 不得读取 `--session-file` 之外的任何凭证路径，不得遍历用户目录。
4. 不得自动重试 POST；不得定时/后台/多账号批量执行。
5. 不得把 `network_error` / `unknown_result` / `safe_mode_only` 描述成成功。
6. 输出中不得包含凭证、原始响应或用户 ID。

## 登录态来源（按优先级）

1. `--session-file <path>` 显式指定
2. 环境变量 `LOOMY_SESSION`
3. 环境变量 `LOOMY_SESSION_FILE` 指向的文件
4. 各系统默认客户端位置（仅固定路径，不扫描）：
   - macOS: `~/Library/Application Support/loomy/auth-session.json`、`~/.loomy/auth-session.json`
   - Windows: `%APPDATA%\loomy\auth-session.json`、`%LOCALAPPDATA%\loomy\auth-session.json`
   - Linux: `~/.config/loomy/auth-session.json`、`~/.loomy/auth-session.json`

找不到时返回 `client_login_required`，由用户自行在官方客户端登录。

## 兼容性说明

- Python ≥ 3.9，仅标准库，无需 pip 安装。
- 路径处理使用 `pathlib`，兼容 Windows 反斜杠与中文路径。
- 网络层使用 `urllib` + `ssl.create_default_context()`，强制证书校验，跨主机重定向被拒绝。
- 无 ANSI 颜色、无交互式提示，适合管道与非 TTY 环境。
- 不使用 `subprocess`、不使用 `shell=True`、不需要管理员权限。

## 已知限制

- 该端点**不是 Loomy 官方公开 API**，可能随时变更或不可用。
- 每次成功仅记录日期（`~/.cache/loomy-daily-checkin/last-success.json`），不存凭证。
- 不覆盖新手任务、邀请奖励、余额查询等范围外能力。
