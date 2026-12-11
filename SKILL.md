---
name: loomy-daily-checkin
version: 2.0.0
display_name: Loomy 每日积分签到助手
display_name_en: Loomy Daily Points Check-in
description: Sends exactly one Loomy daily first-login request per day by default, using a session the user supplies, and reports checked-in, already-processed, login-required, rejected or network-error states. The endpoint is an unofficial interface recorded by a third-party project, not published or confirmed by Loomy; points are not guaranteed and the official client is authoritative. Can optionally guide the user through the official web login in a browser and read the session from that page's own localStorage after the user confirms, but never reads cookies, never touches login form fields, never collects SMS codes and never loops over multiple accounts.
description_zh: 默认发送一次 Loomy 每日首登请求（每日仅一次），使用用户自己提供的 session，并如实报告成功、当日已处理、需要登录、服务端拒绝或网络异常等状态。所调接口来自第三方项目记录，不是 Loomy 官方公开接口，也未获 Loomy 官方确认；不保证积分到账，请以官方客户端展示为准。可选地在浏览器中引导用户自行完成官方网页版登录，用户确认后再读取该页面自身 localStorage 的登录态；不读 cookie、不碰登录表单、不收短信验证码、不做多账号批量请求。
description_en: Sends one Loomy daily first-login request per day by default using a user-supplied session, and reports checked-in, already-processed, login-required, rejected or network-error states. The endpoint is an unofficial interface recorded by a third-party project and is not published or confirmed by Loomy, so points are not guaranteed and the official client is authoritative. It can optionally guide the user through the official web login in a browser and read the session from that page's own localStorage after the user confirms, without reading cookies, touching login form fields, collecting SMS codes or looping over multiple accounts.
agent_created: true
license: MIT
allowed-tools: Bash(python3 bin/run.py status:*), Bash(python3 bin/run.py checkin:*), Bash(python3 bin/run.py doctor:*), Bash(python3 bin/run.py login:*), Bash(python3 bin/run.py save-session:*)
---

# Loomy 每日积分签到助手

## 用途

在用户要求时，用**用户自己提供的 session** 发送**每日一次**的 Loomy「每日首登积分」请求，并如实回报结果。

- 调用的是**非官方接口**（来自第三方开源项目的记录），不是 Loomy 官方公开 API，也未获 Loomy 官方确认。
- 接口按自然日处理，重复调用不会重复发放；**不保证积分到账**，一切以 Loomy 官方客户端展示为准。
- 本技能不自动登录、不续期 session、不自动获取新 session。session 由用户自己准备。

## 统一调用入口

所有客户端用同一个入口，与工作目录无关：

```bash
python3 bin/run.py doctor                        # 环境自检（不联网）
python3 bin/run.py status --json                 # 本地状态（不联网，默认动作）
python3 bin/run.py login                         # 浏览器引导登录（需宿主支持页面自动化）
python3 bin/run.py save-session --session-file <文件>   # 通用路径：保存用户已有的 session
python3 bin/run.py checkin --json                # 每日一次请求（默认就发）
python3 bin/run.py checkin --dry-run --json      # 预演，不发请求
```

`scripts/loomy_checkin.py` 可直接执行，参数相同。仅依赖 Python ≥ 3.9 标准库。

## session 从哪来（单账号，按优先级）

1. `--session-file <path>`：指向用户自己保存的文件（**推荐**，裸值或含 `session` 字段的 JSON 均可）
2. `--session-stdin`：从标准输入读一行（管道传入不进 shell 历史；在终端里手打仍会被终端回显）
3. `--session <value>`：**不推荐**，明文会进入 shell 历史、agent 命令回显、进程列表与调度器日志；仅临时测试用
4. `LOOMY_SESSION` 环境变量：仅临时使用，会进进程环境，可能被同用户进程、`ps e` 或调度器日志捕获
5. `~/.config/loomy-daily-checkin/session.json`（0600）：长期路径，由 `login` 或 `save-session` 写入

技能不提供任何多账号入口。

## 首次配置

三条路径按**可靠性**排序，不按省事程度。路径一是唯一被全程实测跑通的；路径二更省事，但依赖一个无法事先确认的前提。

### 路径一（已实测跑通，推荐）：用户手动复制 + `save-session`

1. 用户在浏览器打开 <https://loomy.xunfei.cn/web/login>，**自己**完成手机号 + 短信验证码登录。
2. 用户按 F12 → Application（Chrome/Edge）或 Storage（Firefox）→ Local Storage → `loomy.xunfei.cn`，复制登录态的值。
3. 由用户自己保存，按安全性从高到低：

```bash
python3 bin/run.py save-session                      # getpass 交互，输入不回显（最佳）
python3 bin/run.py save-session --session-file <文件> # 已是文件时最省事
cat <文件> | python3 bin/run.py save-session --session-stdin   # 不进 shell 历史
```

**不得由 agent 代读、代转述或代输入该值**；也不得把值写进 argv、对话或日志。

### 路径二（有页面自动化能力时）：`login` 浏览器引导

1. 运行 `python3 bin/run.py login`。技能用宿主的页面自动化能力（ego-browser）打开**官方**网页版登录页。
2. 打印「请在浏览器中自行完成手机号与短信验证码登录，完成后回到这里按回车」。
3. 用户**自己在浏览器里**输入手机号与验证码，并在终端按回车（或在用户明确说已登录后由 agent 加 `--confirm-login-done`）。
4. 技能读取**该页面自身** localStorage 中指定键的值并落盘 0600。
5. 若键名未知，只输出 localStorage 的 **key 名列表**（不含任何值），返回 `session_key_not_found`；用户确认键名后加 `--session-key <键名>` 重跑。

**前提限制（必须如实告知用户）**：本路径假定登录态写在 **localStorage**。若实际写在 cookie 或 IndexedDB，则永久取不到，会持续返回 `session_key_not_found`。**多次 `session_key_not_found` 后应引导用户改走路径一，不要反复猜键名。** 未登录时键名列表通常只有 `loomy.device.fingerprint`（设备指纹，不是登录态）。

### 路径三：`--session-file` 长期使用（不落盘到配置目录）

```bash
python3 bin/run.py checkin --session-file <文件> [--dry-run]
```

文件权限由用户自行保证；技能读取时校验属主，权限过宽会告警并收紧。

## 执行流程

1. **首次运行先给免责声明**：`ack.json` 不存在或 `disclaimer_version` 与当前版本不一致时，先打印 4 行完整免责声明，然后写 `~/.config/loomy-daily-checkin/ack.json`（0600，只存 `disclaimer_version` 与 `acknowledged_at` 两个字段）。
2. **每次人类可读输出的末行固定为**：
   `提示：本次调用的不是 Loomy 官方公开接口，可能随时失效，不保证积分到账，请以官方客户端展示为准。`
3. **每次 `--json` 输出必含** `"unofficial_api": true` 与 `"disclaimer"` 短句；首次运行时的 4 行免责声明走 stderr，保证 stdout 仍是单个可解析 JSON。
4. **单次 POST、不重放**：一次请求后按响应分类，技能内不重试写请求。

## 退出码契约

| 码 | 状态 | 含义 / 调用方应如何反应 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` / `session_saved` | 成功、无需动作或已保存凭证，展示结果 |
| 2 | `client_login_required` | 没有可用 session；引导用户登录后运行 `login` 或 `save-session` |
| 2 | `session_expired` | 服务端拒绝登录态；引导重新登录，技能不自动续期 |
| 2 | `session_key_not_found` | 浏览器里找不到登录态字段；展示 key 名列表并引导手动复制 |
| 2 | `login_flow_unavailable` | 宿主无页面自动化能力；引导用 `save-session` / `--session-file` |
| 2 | `login_confirmation_required` | **等用户动作，不是参数错误**：登录页已打开，用户明确确认已登录后才加 `--confirm-login-done` 重跑，或改走路径一；不要改其他参数反复重试 |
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

## `login` 的 9 条硬边界（缺一条即违规）

1. 只按**已知 key 名**精确读取该 origin 下的 session 值；禁止遍历 localStorage 输出全部内容；诊断时最多输出 key **名**列表，永不输出任何 value（含长度、前 4 位、hash）。
2. 只读取本次自己打开的页面；不读用户已有的其他标签页 / 其他 profile / 其他浏览器实例；不跨 origin。
3. 只在**用户确认登录成功后**读：打开登录页 → 提示用户自行登录 → 用户显式确认后才取值。**不轮询猜登录状态、不检测输入框内容。**
4. 不读取登录表单任何字段：手机号框、验证码框、提交按钮的值一律不读、不填、不提交、不缓存。
5. 不得自建登录页面或代理页面：禁止起本地 HTTP 服务、弹自绘表单、套壳页收集凭证。
6. session 不得进入 stdout / stderr / `--json` / 日志 / CHANGELOG / 测试快照；落盘即 0600；首次落盘打印 3 行明文凭证警告。
7. key 名未知或取不到 → `session_key_not_found`（exit 2），文案：「未能自动定位登录态字段，请按 README 手动复制（F12 → Application → Local Storage → loomy.xunfei.cn）。」
8. **`login` 不发签到请求**：只提取 + 落盘 + 提示下一步。
9. `login` 不得被自动调用；`checkin` 无 session 时不得自动串 `login`，只返回 `client_login_required`。

## 安全边界

- 固定主机 `loomyad.xunfei.cn` + 强制 HTTPS（`ssl.create_default_context()`，不提供关闭开关）；跨主机重定向直接拒绝；15 秒超时；响应体上限 64 KB。
- **遵守宿主安全策略，不获取 cookie。** 宿主对通过 CDP 读取 cookie 的调用设有安全闸门（会直接报 `Reading cookies is not allowed`）；本技能不以任何方式绕过：不换 CDP 域、不 hook 页面 fetch/XHR/WebSocket 截头、不读磁盘 cookie 库。
- 本地凭证文件创建即 0600（`os.open` 打开时指定模式，不是写完再 chmod）；目录 0700；读时若权限变宽会自动收紧并告警。
- Windows 上 `os.chmod` 只切换只读位，不改变 ACL：该文件仅受用户目录继承 ACL 保护，**不等同于 0600**。
- `session.json` 只存 `session`、可选 `label`、`saved_at`、可选 `expire_hint`。不存手机号、uid、cookie、验证码、原始响应或完整 Authorization 头。
- 不自行实现加密，不向用户索要解密密码；如需磁盘加密请依赖 FileVault / BitLocker / LUKS。
- 输出不含 session 的任何片段（**包括长度与前 4 位**）、cookie、手机号、用户 ID、原始响应。
- 不解密任何系统密钥库（Keychain / DPAPI / libsecret），不读 `Cookies` / `Login Data` / `History` / `Web Data` / `Bookmarks`。
- 不读取新手任务、余额、邀请奖励；不修改账户资料。

## 宿主能力差异（如实声明）

`login` 依赖宿主提供页面自动化能力（ego-browser）。**Codex CLI / Cursor / Gemini CLI 这类无浏览器能力的宿主必须降级到 `--session-file` / `save-session`**，此时 `login` 会返回 `login_flow_unavailable`（exit 2）并给出降级指引。不得假装跨宿主都支持 `login`。

## 范围外能力

余额查询、8 项新手任务领取、邀请码兑换、多账号管理、短信验证码自动登录、session 自动续期、推送通知、常驻定时守护均**不实现**。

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
| `assets/icon.png` | 512×512 图标，上架头像用（原创几何图形，无品牌标识） |
| `scripts/browser_login.js` | `login` 使用的页面脚本（只在宿主提供 ego-browser 时执行） |

## 触发示例

- "帮我签到 Loomy 今天的积分。"
- "我今天 Loomy 签到了吗？"
- "Loomy 签到提示登录失效怎么办？"（→ 引导重新登录并更新 session）
- "帮我打开 Loomy 网页版登录，登录好后把 session 存下来。"（→ 才允许 `login`）

## 禁止事项

- **agent 不得在用户未要求时调用 `login`**；不得把 `login` 接成 `checkin` 的自动回退。
- **不得在用户未明确表示已完成登录时加 `--confirm-login-done`。**
- **禁止自建登录页 / 代理页 / 表单收集凭证**：不得起本地 HTTP 服务冒充登录页、不得弹自绘表单、不得做套壳页或中间人页面。
- 不得绕过验证码、风控或访问控制；不得自动化注册或代收短信；不得实现多账号批量请求。
- 不得向用户索要手机号、短信验证码、cookie 或 session，也不得在对话里转述任何凭据值。
- 不得读取或绕过 cookie（含不绕过宿主的安全闸门）；不得读浏览器 `Cookies` / `Login Data` / `History` / `Web Data` / `Bookmarks`；不得解 Keychain / DPAPI / libsecret。
- 不得把 `network_error`、`unknown_result`、`client_login_required` 描述成成功；不得虚报积分到账。
- 不得声称与 Loomy、讯飞或任何第三方项目存在官方关联或背书。
- 不安装常驻进程、不写系统定时任务、不在定时任务里使用 `--force`。
