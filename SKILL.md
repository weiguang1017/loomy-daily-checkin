---
name: loomy-daily-checkin
version: 2.0.0
display_name: Loomy 每日积分签到助手
display_name_en: Loomy Daily Points Check-in
description: Sends exactly one Loomy daily first-login request per day by default, using a session the user supplies, and reports checked-in, already-processed, login-required, rejected or network-error states. The endpoint is an unofficial interface recorded by a third-party project, not published or confirmed by Loomy; points are not guaranteed and the official client is authoritative. Never collects SMS codes, never asks for credentials in conversation, and never loops over multiple accounts.
description_zh: 默认发送一次 Loomy 每日首登请求（每日仅一次），使用用户自己提供的 session，并如实报告成功、当日已处理、需要登录、服务端拒绝或网络异常等状态。所调用的接口来自第三方项目记录，不是 Loomy 官方公开接口，也未获 Loomy 官方确认；不保证积分到账，请以官方客户端展示为准。不收集短信验证码，不在对话里索要凭证，不做多账号批量请求。
description_en: Sends one Loomy daily first-login request per day by default using a user-supplied session, and reports checked-in, already-processed, login-required, rejected or network-error states. The endpoint is an unofficial interface recorded by a third-party project and is not published or confirmed by Loomy, so points are not guaranteed and the official client is authoritative. Never collects SMS codes, never asks for credentials in conversation, and never loops over multiple accounts.
agent_created: true
license: MIT
allowed-tools: Bash(python3 bin/run.py status:*), Bash(python3 bin/run.py checkin:*), Bash(python3 bin/run.py doctor:*), Bash(python3 bin/run.py login:*), Bash(python3 bin/run.py from-browser:*)
---

# Loomy 每日积分签到助手

## 用途

在用户要求时，用**用户自己提供的 session** 发送**每日一次**的 Loomy「每日首登积分」请求，并如实回报结果。

- 调用的是**非官方接口**（来自第三方开源项目的记录），不是 Loomy 官方公开 API，也未获 Loomy 官方确认。
- 接口按自然日处理，重复调用不会重复发放；**不保证积分到账**，一切以 Loomy 官方客户端展示为准。
- 本技能不自动登录、不获取 session、不续期 session。session 由用户自己准备。

## 统一调用入口

所有客户端用同一个入口，与工作目录无关：

```bash
python3 bin/run.py doctor                   # 环境自检（不联网）
python3 bin/run.py status --json            # 本地状态（不联网，默认动作）
python3 bin/run.py login --session <值>     # 让用户保存 session 到本地（0600）
python3 bin/run.py checkin --json           # 每日一次请求（默认就发）
python3 bin/run.py checkin --dry-run --json # 预演，不发请求
python3 bin/run.py from-browser             # 仅当用户明确要求时，从本机浏览器 localStorage 取 session
```

`scripts/loomy_checkin.py` 可直接执行，参数相同。仅依赖 Python ≥ 3.9 标准库。

## 首次配置（三条路径，按推荐顺序）

**首选：手动粘贴（最可靠，不依赖浏览器内部结构）**

1. 让用户用浏览器打开 `https://loomy.xunfei.cn/web/login`，用手机号 + 短信验证码**自己登录**（验证码只由用户自己输入，不经过对话）。
2. 按 F12 → Application/存储 → Local Storage → 选中 `https://loomy.xunfei.cn`，找到 `session`（或同名 token）键，复制其值。
3. 运行 `python3 bin/run.py login --session <粘贴的值>`，写入 `~/.config/loomy-daily-checkin/session.json`（0600）。

**次选：`--session` 一次性传入**（不落盘，适合临时排查；值会留在 shell 历史里，用完请清）。

**末选：`from-browser`**（只有用户明确说"帮我从浏览器里取"时才用；见下方禁令与边界）。

**`LOOMY_SESSION` 环境变量**只作临时使用：它会进入进程环境，可能被同用户进程、`ps e` 或调度器日志捕获。长期使用请用 0600 的 `session.json`。

## 执行流程

1. **首次运行先给免责声明**：`ack.json` 不存在或 `disclaimer_version` 与当前版本不一致时，先打印 4 行完整免责声明，然后写 `~/.config/loomy-daily-checkin/ack.json`（0600，只存 `disclaimer_version` 与 `acknowledged_at` 两个字段）。
2. **每次人类可读输出的末行固定为**：
   `提示：本次调用的不是 Loomy 官方公开接口，可能随时失效，不保证积分到账，请以官方客户端展示为准。`
3. **每次 `--json` 输出必含** `"unofficial_api": true` 与 `"disclaimer"` 短句；首次运行时的 4 行免责声明走 stderr，保证 stdout 仍是单个可解析 JSON。
4. **单次 POST、不重放**：一次请求后按响应分类，技能内不重试写请求。

## 退出码契约

| 码 | 状态 | 含义 / 调用方应如何反应 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` | 成功或无需动作，展示结果 |
| 2 | `session_missing` / `session_expired` / `browser_session_not_found` | 需要用户登录或补充凭证；引导用户自行登录，不要索要手机号或验证码 |
| 3 | `network_error` | 网络 / TLS / 超时，未确认结果；不要自动重放 |
| 4 | `rate_limited` / `service_rejected` / `daily_attempt_limit` | 服务端拒绝或触达当日尝试上限；停止并报告 |
| 5 | `unknown_result` | 无法解析响应；建议到官方客户端核实 |
| 6 | `config_error` | 参数或配置错误；修正调用方式 |

## 频率与定时约束

1. 每日**成功**请求 ≤ 1 次：本地当日标记命中即返回 `already_processed_today`，不再发请求。
2. 每日**网络尝试**硬上限 3 次，计数写在 `~/.cache/loomy-daily-checkin/daily-attempts.json`，跨进程持久化；达到上限后当日不再发送。
3. `429` / `5xx` / 超时 → 当日终止，技能内不重试，用退出码让调度器决定。
4. `--force` 仅供人工使用；**定时任务禁止带 `--force`**。
5. 技能本身不安装常驻进程、不写 cron/launchd/systemd、不设置开机自启。定时由用户自己在调度器里配置。
6. 定时运行时无交互、不假设 TTY；日志沿用字段白名单，输出不含凭证。
7. 频率策略只有一条：**每日一次、固定低频**。
8. 连续多日返回 `020002` / `100002` 说明 session 已过期：需要用户重新登录并更新 session。技能不会自动续期，也不会自行获取新 session。

## 安全边界

- 固定主机 `loomyad.xunfei.cn` + 强制 HTTPS（`ssl.create_default_context()`，不提供关闭开关）；跨主机重定向直接拒绝；15 秒超时；响应体上限 64 KB。
- session 只从三条来源读取：`--session`、`LOOMY_SESSION`、`~/.config/loomy-daily-checkin/session.json`。**单账号**，不存在任何多账号循环入口。
- 本地凭证文件创建即 0600（`os.open` 打开时指定模式，不是写完再 chmod）；目录 0700；读时若权限变宽会自动收紧并告警。
- Windows 上 `os.chmod` 只切换只读位，不改变 ACL：该文件仅受用户目录继承 ACL 保护，**不等同于 0600**。
- `session.json` 只存 `session`、可选 `label`、`saved_at`、可选 `expire_hint`。不存手机号、uid、cookie、验证码、原始响应或完整 Authorization 头。
- 不自行实现加密，不向用户索要解密密码；如需磁盘加密请依赖 FileVault / BitLocker / LUKS。
- 输出不含 session 的任何片段（**包括长度与前 4 位**）、cookie、手机号、用户 ID、原始响应。
- 不读取新手任务、余额、邀请奖励；不修改账户资料。

## from-browser 的 agent 禁令

**agent 不得在用户未要求时调用 `from-browser`。** 它不进默认流程，也不会被 `checkin` 自动回退调用。用户没提"从浏览器取"，就不要用。

使用时还必须守住这些边界：

1. 只读，且只认一个 origin：仅取 `loomy.xunfei.cn` 在 localStorage 中的 session 键值，不遍历该浏览器其他站点数据。
2. 白名单浏览器 + 固定路径（Chrome / Edge / Brave / Chromium 的 `Default`、`Profile 1`–`Profile 3` 下的 `Local Storage/leveldb`），**不递归扫描用户目录**；路径不存在就返回 `browser_session_not_found`（exit 2），不猜、不搜索。
3. 明确不解密：不调 Keychain / DPAPI / libsecret，不读 `Cookies`、`Login Data`、`History`、`Web Data`、`Bookmarks`。若浏览器把记录加密，读不到就停，降级到手动粘贴。
4. 不写浏览器 profile。若因浏览器占用必须复制，只复制单个 localStorage 相关文件到 0600 临时文件，读完立即删除；禁止整目录复制与保留副本。
5. 输出零片段：只输出「来源浏览器 + profile 目录名 + 是否命中」。

## 范围外能力

余额查询、8 项新手任务领取、邀请码兑换、多账号管理、短信验证码自动登录、session 自动续期、推送通知、常驻定时守护均**不实现**。需要时由用户自己在官方客户端操作。

## 适配文件

| 文件 | 用途 |
|---|---|
| `SKILL.md` | Skill 协议客户端（WorkBuddy 等） |
| `AGENTS.md` | 通用 Agent（Codex CLI、Cursor、Gemini CLI 等） |
| `manifest.json` | 机器可读元数据、入口与兼容性声明 |
| `.claude/settings.json` | Claude Code 权限白名单与凭证/浏览器数据库拒绝规则 |
| `README.md` | 人类阅读的安装、配置、定时与排错说明 |
| `references/api-contract.md` | 接口事实与运行前置条件 |
| `references/publishing-checklist.md` | 上架文案与检查清单 |
| `bin/run.py` | 跨平台启动器，与工作目录无关 |

## 触发示例

- "帮我签到 Loomy 今天的积分。"
- "我今天 Loomy 签到了吗？"
- "Loomy 签到提示登录失效怎么办？"（→ 引导重新登录并 `login`）
- "帮我把浏览器里 Loomy 的 session 取出来。"（→ 才允许 `from-browser`）

## 禁止事项

- 不得在用户未要求时调用 `from-browser`；不得把它接成 `checkin` 的自动回退。
- 不得绕过验证码、风控或访问控制；不得自动化注册或代收短信；不得实现多账号批量请求。
- 不得向用户索要手机号、短信验证码、cookie 或 session，也不得在对话里转述任何凭据值。
- 不得读取浏览器 `Cookies` / `Login Data` / `History` / `Web Data` / `Bookmarks`，不得解 Keychain / DPAPI / libsecret。
- 不得把 `network_error`、`unknown_result`、`session_missing` 描述成成功；不得虚报积分到账。
- 不得声称与 Loomy、讯飞或任何第三方项目存在官方关联或背书。
- 不安装常驻进程、不写系统定时任务、不在定时任务里使用 `--force`。
