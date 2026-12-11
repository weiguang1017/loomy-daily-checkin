# AGENTS.md — Loomy 每日积分签到（v2.0.0）

面向**通用 Agent 客户端**（Codex CLI、Cursor、Gemini CLI、Claude Code，以及任何读取 `AGENTS.md` 的宿主）。WorkBuddy 等支持 Skill 协议的客户端请优先读 `SKILL.md`。

## 能力（v2 行为变更）

`checkin` **默认就发送一次网络请求**（每日仅一次）。v1 里"必须加 `--consent-unofficial-api` 才会发请求"的门槛已取消。

调用的是**非官方接口**，来自第三方开源项目记录，不是 Loomy 官方公开 API，也未获 Loomy 官方确认。不保证积分到账，以官方客户端展示为准。

## 唯一入口

```bash
python3 bin/run.py <status|checkin|doctor|login|save-session> [--json]
```

- `status`：只做本地检测，不联网（默认动作）。
- `checkin`：每日一次请求；命中当日本地标记则直接返回 `already_processed_today`。
- `doctor`：自检 Python 版本、客户端、session、浏览器引导登录可用性、目录可写性。
- `login`：**浏览器引导登录**（需宿主提供页面自动化能力）。
- `save-session`：把用户已有的 session 从文件 / stdin 存到 0600 本地文件（通用路径）。

## 宿主能力差异（必读，M13）

| 宿主能力 | 可用路径 |
|---|---|
| 任意宿主（**已实测跑通，默认推荐**） | 用户手动复制 → `save-session`（不带参数走 `getpass` 最安全）/ `--session-file` |
| 有页面自动化（ego-browser）且登录态确实写在 localStorage | `login` |
| **无页面自动化**（Codex CLI / Cursor / Gemini CLI 等） | **必须降级到** `save-session --session-file` / `save-session --session-stdin` |

无能力时 `login` 会返回 `login_flow_unavailable`（exit 2）并给出降级指引。**不得假装跨宿主都支持 `login`。**

`login` 有一个无法事先确认的前提：它只读页面自身 **localStorage**。若 Loomy 把登录态写在 cookie 或 IndexedDB，`login` 会一直返回 `session_key_not_found`。**连续两次 `session_key_not_found` 就应引导用户走手动复制路径，不得反复猜测键名。**

## session 来源（单账号，按优先级）

1. `--session-file <path>`：用户自己保存的文件（裸值或含 `session` 字段的 JSON）
2. `--session-stdin`：从 stdin 读一行（管道传入不进 shell 历史；终端手打仍会被终端回显）
3. `--session <value>`：**不推荐**（明文进 shell 历史、命令回显、进程列表、调度日志），仅临时测试
4. `LOOMY_SESSION`：仅临时使用
5. `~/.config/loomy-daily-checkin/session.json`（0600）

**不存在多账号入口。** 任何"把多个 session 拼起来批量跑"的写法都属于禁止行为。

## 退出码契约

| 码 | 状态 | 客户端应如何反应 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` / `session_saved` | 展示结果 |
| 2 | `client_login_required` | 引导用户登录后运行 `login` 或 `save-session`；不要索要手机号或验证码 |
| 2 | `session_expired` | 引导重新登录并更新 session；技能不自动续期 |
| 2 | `session_key_not_found` | 展示 key 名列表，引导用 `--session-key` 重跑或手动复制 |
| 2 | `login_flow_unavailable` | 宿主无页面自动化，改用 `save-session` / `--session-file` |
| 2 | `login_confirmation_required` | **等用户动作，不是参数错误**：登录页已打开；用户明确说已登录后才加 `--confirm-login-done` 重跑，或改走手动复制。不要改其他参数反复重试 |
| 3 | `network_error` | 报告未确认，不自动重放 |
| 4 | `rate_limited` / `service_rejected` / `daily_attempt_limit` | 报告并停止 |
| 5 | `unknown_result` | 建议到官方客户端核实 |
| 6 | `config_error` | 修正调用方式 |

## 硬性约束

1. **不得在用户未要求时调用 `login`**；`checkin` 无 session 时不得自动串 `login`。
2. 不得向用户索取手机号、短信验证码、session、cookie 或 token。
3. 不得实现多账号循环；不得对同一账号每日发起超过 3 次网络尝试（技能内已强制）。
4. 不得在定时任务里加 `--force`；不得安装常驻进程或写 cron/launchd/systemd。
5. 不得自动重试 POST；重试策略交给调度器（按退出码决定）。
6. 不得把 `network_error` / `unknown_result` / `client_login_required` 描述成"领取成功"。
7. 输出中不得包含 session 的任何片段（包括长度与前 4 位）、cookie、手机号、用户 ID 或原始响应。
8. **不得读取或绕过 cookie**：宿主对 CDP 读 cookie 设有安全闸门，遵守它，不换 CDP 域、不 hook 页面 fetch/XHR/WebSocket、不读磁盘 cookie 库。
9. 不得读浏览器 `Cookies` / `Login Data` / `History` / `Web Data` / `Bookmarks`；不得解 Keychain / DPAPI / libsecret。
10. **禁止自建登录页 / 代理页 / 表单收集凭证**（M14）。
11. `--consent-unofficial-api` 自 2.0 起是**接受即忽略**的废弃参数，仅为兼容用户已配好的定时任务；不要用它当门槛。

## `login` 的执行要求（9 条）

1. 只按已知 key 名精确取值；禁止遍历 localStorage 输出全部内容；最多输出 key **名**列表，永不输出 value（含长度与前 4 位）。
2. 只读本次自己打开的页面，不碰用户其他标签页 / profile / 浏览器实例，不跨 origin。
3. 必须等用户**显式确认**已登录后才读（交互终端按回车，或用户明确说已登录后加 `--confirm-login-done`）。不轮询、不检测输入框。
4. 不读、不填、不提交手机号框 / 验证码框 / 提交按钮。
5. 不自建登录页、不起本地 HTTP 服务、不做代理页或套壳页。
6. session 不进 stdout/stderr/`--json`/日志；落盘 0600 并打印 3 行明文警告。
7. key 取不到 → `session_key_not_found`（exit 2）+ 手动复制指引。
8. `login` 不发签到请求。
9. `login` 不被自动调用。

## 每日节流（技能内已实现）

| 机制 | 值 |
|---|---|
| 每日成功请求 | ≤ 1 次（`~/.cache/loomy-daily-checkin/last-success.json`） |
| 每日网络尝试 | 硬上限 3 次（`~/.cache/loomy-daily-checkin/daily-attempts.json`） |
| 429 / 5xx / 超时 | 当日终止，不内建重试 |
| 频率策略 | 每日一次、固定低频 |

## 兼容性

- Python ≥ 3.9，仅标准库，无需 `pip install`。
- 路径用 `pathlib`，兼容 Windows 反斜杠与中文路径。
- 网络层 `urllib` + `ssl.create_default_context()`，强制证书校验，跨主机重定向被拒绝。
- `subprocess` 仅用于以**固定参数列表**（`shell=False`）调用宿主的 `ego-browser`，不拼接 shell 字符串，不传用户输入以外的内容。
- 无 ANSI 颜色、无交互提示（`login` 除外：仅在交互终端等待一次回车），无 TTY 时也能跑完。
- 不需要管理员权限。

## 已知限制

- 接口非官方公开 API，可能随时变更或失效；不保证积分到账。
- `login` 需要宿主提供页面自动化能力；无能力时必须降级。即便有能力，也只有当登录态确实写在 localStorage 时才能取到（见 M13 一节）。
- `status` 只报告「已保存（有效性未验证）」：`_valid_session` 只能检查长度与是否含空白，无法判断 session 是否仍然有效。**唯一证明生效的是 `checkin` 返回 `checked_in`**，不得把 `status` 的「已保存」说成「可用」或「已登录成功」。
- `--json` 里只有一个计数：`attempts_today`（本日已记录的网络尝试次数，发请求后为该次的值）。不存在 `daily_attempts_today`。
- Windows 下 `session.json` 的 0600 不等同于 ACL：该文件仅受用户目录继承 ACL 保护。
- 每次成功只记录日期，不存凭证、不存响应副本。
- 不覆盖新手任务、邀请奖励、余额查询、邀请码兑换。
