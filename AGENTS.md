# AGENTS.md — Loomy 每日积分签到（v3.0.0）

面向**通用 Agent 客户端**（Codex CLI、Cursor、Gemini CLI、Claude Code，以及任何读取 `AGENTS.md` 的宿主）。WorkBuddy 等支持 Skill 协议的客户端请优先读 `SKILL.md`。

## 能力

`checkin` **默认就发送一次网络请求**（每日仅一次），不需要任何"同意开关"。

调用的是**非官方接口**，来自第三方开源项目记录，不是 Loomy 官方公开 API，也未获 Loomy 官方确认。不保证积分到账，以官方客户端展示为准。

**v3.0.0 的实质变化**：技能不再获取凭证。不读浏览器存储与 cookie、不启动子进程、不解密系统密钥库、不保存凭证文件。session 只从用户自己给的文件 / stdin / 环境变量读一次。

## 唯一入口

```bash
python3 bin/run.py <status|checkin|doctor> [--json]
```

- `status`：只做本地检测，不联网（默认动作）。
- `checkin`：每日一次请求；命中当日本地标记则直接返回 `already_processed_today`。
- `doctor`：自检 Python 版本、客户端、session 来源、目录可写性。

三个子命令对所有宿主一致，**没有需要宿主特殊能力的分支**。

## 首次使用（引导用户做这三步）

1. 用户在浏览器打开 <https://loomy.xunfei.cn/web/login>，**自己**完成手机号 + 短信验证码登录。
2. 用户按 F12 → Application → Local Storage → `loomy.xunfei.cn`，复制登录态的值。
3. 用户把它存进自己建的文件，例如 `~/loomy-session.txt`（`chmod 600`），然后：

```bash
python3 bin/run.py checkin --session-file ~/loomy-session.txt
```

**agent 不得代读、代转述、代输入这个值，也不得把它写进对话、日志或代码。**

## session 来源（单账号，按优先级）

1. `--session-file <path>`：用户自己保存的文件（纯文本一行，或含 `session` 字段的 JSON）
2. `--session-stdin`：从 stdin 读一行（管道传入不进 shell 历史；终端手打仍会被终端回显）
3. `--session <value>`：**不推荐**（明文进 shell 历史、命令回显、进程列表、调度日志），仅临时测试
4. `LOOMY_SESSION`：仅临时使用

**不存在固定路径的凭证文件**，也没有多账号入口。任何"把多个 session 拼起来批量跑"的写法都属于禁止行为。

## 退出码契约

| 码 | 状态 | 客户端应如何反应 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` | 展示结果 |
| 0 | `ok` | `status` / `doctor` 的本地报告 |
| 2 | `client_login_required` | 提示用户准备 session 文件后重跑；不要索要手机号或验证码，也不要反复重试同一调用 |
| 2 | `session_expired` | 提示用户重新登录并更新 session 文件；技能不自动续期 |
| 3 | `network_error` | 报告未确认，不自动重放 |
| 4 | `rate_limited` / `service_rejected` / `daily_attempt_limit` | 报告并停止 |
| 5 | `unknown_result` | 建议到官方客户端核实 |
| 6 | `config_error` | 修正调用方式 |

## 硬性约束

1. 不得向用户索取手机号、短信验证码、session、cookie 或 token；用户主动提供时也不得在对话中转述该值。
2. 不得代替用户登录任何网站，不得自动化填表、输验证码或点击登录按钮。
3. 不得读取浏览器存储（localStorage / IndexedDB）、cookie，或 `Cookies` / `Login Data` / `History` / `Web Data` / `Bookmarks`；不得解 Keychain / DPAPI / libsecret；不得启动子进程去获取凭证。
4. 不得实现多账号循环；不得对同一账号每日发起超过 3 次网络尝试（技能内已强制）。
5. 不得在定时任务里加 `--force`；不得安装常驻进程或写 cron/launchd/systemd。
6. 不得自动重试 POST；重试策略交给调度器（按退出码决定）。
7. 不得把 `network_error` / `unknown_result` / `client_login_required` 描述成"领取成功"。
8. 输出中不得包含 session 的任何片段（包括长度与前 4 位）、cookie、手机号、用户 ID 或原始响应。
9. 不得用 `--session <值>` 作为常规用法；常规只用 `--session-file`。
10. `--consent-unofficial-api` 自 2.0 起是**接受即忽略**的废弃参数，仅为兼容用户已配好的定时任务；不要用它当门槛。

## 每日节流（技能内已实现）

| 机制 | 值 |
|---|---|
| 每日成功请求 | ≤ 1 次（`~/.cache/loomy-daily-checkin/last-success.json`） |
| 每日网络尝试 | 硬上限 3 次（`~/.cache/loomy-daily-checkin/daily-attempts.json`） |
| 429 / 5xx / 超时 | 当日终止，不内建重试 |
| 频率策略 | 每日一次、固定低频 |

技能只写这三个文件：`ack.json`（免责声明版本）、`daily-attempts.json`（日期 + 次数）、`last-success.json`（日期）。**都不含凭证。**

## 兼容性

- Python ≥ 3.9，仅标准库，无需 `pip install`。
- 路径用 `pathlib`，兼容 Windows 反斜杠与中文路径。
- 网络层 `urllib` + `ssl.create_default_context()`，强制证书校验，跨主机重定向被拒绝，请求前校验主机白名单。
- 无子进程、无 ANSI 颜色、无交互提示，无 TTY 时也能跑完。
- 不需要管理员权限，不需要浏览器，不需要宿主提供任何额外能力。

## 已知限制

- 接口非官方公开 API，可能随时变更或失效；不保证积分到账。
- `status` 只报告「已提供（有效性未验证）」：`_valid_session` 只能检查长度与是否含空白，无法判断 session 是否仍然有效。**唯一证明生效的是 `checkin` 返回 `checked_in`**，不得把 `status` 的「已提供」说成「可用」或「已登录成功」。
- `--json` 里只有一个计数：`attempts_today`（本日已记录的网络尝试次数，发请求后为该次的值）。不存在 `daily_attempts_today`。
- session 有效期约 14 天，过期后需用户重新从浏览器复制一次并更新文件。
- 每次成功只记录日期，不存凭证、不存响应副本。
- 不覆盖登录自动化、新手任务、邀请奖励、余额查询、邀请码兑换。
