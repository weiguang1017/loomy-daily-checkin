---
name: loomy-daily-checkin
version: 3.0.0
display_name: Loomy 每日积分签到助手
display_name_en: Loomy Daily Points Check-in
description: "Sends exactly one Loomy daily first-login request per day, using a session the user already provides through a file, stdin or an environment variable, and reports checked-in, already-processed, login-required, rejected or network-error states. The endpoint is an unofficial interface recorded by a third-party project, not published or confirmed by Loomy; points are not guaranteed and the official client is authoritative. The skill never obtains or stores credentials itself - it does not read browser storage or cookies, does not spawn any process, does not decrypt any system keychain, and writes no credential file."
description_zh: "默认发送一次 Loomy 每日首登请求（每日仅一次），使用用户自己提供的 session（通过文件、stdin 或环境变量传入），并如实报告成功、当日已处理、未提供登录态、服务端拒绝或网络异常等状态。所调接口来自第三方项目记录，不是 Loomy 官方公开接口，也未获 Loomy 官方确认；不保证积分到账，请以官方客户端展示为准。技能自身不获取、不保存任何凭证：不读浏览器存储与 cookie、不启动任何子进程、不解密系统密钥库、不写凭证文件。"
description_en: "Sends one Loomy daily first-login request per day using a session the user already provides through a file, stdin or an environment variable, and reports checked-in, already-processed, login-required, rejected or network-error states. The endpoint is an unofficial interface recorded by a third-party project and is not published or confirmed by Loomy, so points are not guaranteed and the official client is authoritative. The skill obtains and stores no credentials itself: no browser storage or cookie access, no process spawning, no keychain decryption, no credential file."
agent_created: true
license: MIT
allowed-tools: Bash(python3 bin/run.py status:*), Bash(python3 bin/run.py checkin:*), Bash(python3 bin/run.py doctor:*)
---

# Loomy 每日积分签到助手

## 用途

在用户要求时，用**用户自己提供的 session** 发送**每日一次**的 Loomy「每日首登积分」请求，并如实回报结果。

- 调用的是**非官方接口**（来自第三方开源项目的记录），不是 Loomy 官方公开 API，也未获 Loomy 官方确认。
- 接口按自然日处理，重复调用不会重复发放；**不保证积分到账**，一切以 Loomy 官方客户端展示为准。
- **本技能不获取凭证。** 不自动登录、不读浏览器登录数据、不读 cookie、不碰系统密钥库、不启动子进程、不保存凭证文件。session 由用户自己准备并传入，技能只读一次、用完即弃。

## 统一调用入口

所有客户端用同一个入口，与工作目录无关：

```bash
python3 bin/run.py doctor                                    # 环境自检（不联网）
python3 bin/run.py status --json                             # 本地状态（不联网，默认动作）
python3 bin/run.py checkin --session-file <文件> --json       # 每日一次请求
python3 bin/run.py checkin --session-file <文件> --dry-run    # 预演，不发请求
```

`scripts/loomy_checkin.py` 可直接执行，参数相同。仅依赖 Python ≥ 3.9 标准库。

## session 从哪来（单账号，按优先级）

1. `--session-file <path>`：指向**用户自己**保存的文件（**推荐**；纯文本一行，或含 `session` 字段的 JSON 均可）
2. `--session-stdin`：从标准输入读一行（管道传入不进 shell 历史；在终端里手打仍会被终端回显）
3. `--session <value>`：**不推荐**，明文会进入 shell 历史、agent 命令回显、进程列表与调度器日志；仅临时测试用
4. `LOOMY_SESSION` 环境变量：仅临时使用，会进进程环境，可能被同用户进程、`ps e` 或调度器日志捕获

技能不提供多账号入口，也**不读取任何固定路径的凭证文件**（没有 `session.json` 这类落盘位置）。

## 首次配置（唯一一条路，全程实测跑通）

1. 用户在浏览器打开 <https://loomy.xunfei.cn/web/login>，**自己**完成手机号 + 短信验证码登录。
2. 用户按 F12 → Application（Chrome/Edge）或 Storage（Firefox）→ Local Storage → `loomy.xunfei.cn`，复制登录态的值。
3. 用户把它存进**自己建的文件**：

```bash
umask 077 && printf '%s\n' '<粘贴的值>' > ~/loomy-session.txt   # 用户本人操作
chmod 600 ~/loomy-session.txt
```

4. 之后每次签到：

```bash
python3 bin/run.py checkin --session-file ~/loomy-session.txt
```

**本技能不代读、不代转述、不代输入这个值**，也不把它写进任何位置的副本。文件属于用户，权限由用户保证；技能读取时会校验属主，权限过宽会告警并收紧。

session 有效期约 14 天，过期后 `checkin` 返回 `session_expired`，用户重新走上面第 2–3 步更新文件即可。

## 执行流程

1. **首次运行先给免责声明**：`ack.json` 不存在或 `disclaimer_version` 与当前版本不一致时，先打印 4 行完整免责声明，然后写 `~/.config/loomy-daily-checkin/ack.json`（0600，只存 `disclaimer_version` 与 `acknowledged_at` 两个字段）。
2. **每次人类可读输出的末行固定为**：
   `提示：本次调用的不是 Loomy 官方公开接口，可能随时失效，不保证积分到账，请以官方客户端展示为准。`
3. **每次 `--json` 输出必含** `"unofficial_api": true` 与 `"disclaimer"` 短句；首次运行时的 4 行免责声明走 stderr，保证 stdout 仍是单个可解析 JSON。
4. **单次 POST、不重放**：一次请求后按响应分类，技能内不重试写请求。

## 退出码契约

| 码 | 状态 | 含义 / 调用方应如何反应 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` | 成功、无需动作；展示结果 |
| 0 | `ok` | `status` / `doctor` 的本地报告，未联网 |
| 2 | `client_login_required` | 没拿到 session（未传或来源为空）；提示用户准备 session 文件后重跑，不要反复重试同一调用 |
| 2 | `session_expired` | 服务端拒绝登录态；提示用户重新登录并更新 session 文件，技能不自动续期 |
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
6. 定时运行时无交互、不假设 TTY；输出沿用字段白名单，不含凭证。
7. 频率策略只有一条：**每日一次、固定低频**。
8. 连续多日返回 `020002` / `100002` 说明 session 已过期：需要用户重新登录并更新 session 文件。技能不会自动续期，也不会自行获取新 session。

## 安全边界（逐条对应实现）

- **不启动任何子进程**：代码中无 `subprocess` / `os.system` / `shell=True`，不调用外部程序。
- **不读浏览器数据**：不读 `localStorage`、`IndexedDB`、`Cookies`、`Login Data`、`History`、`Web Data`、`Bookmarks`，不做浏览器 profile 扫描。
- **不解密系统密钥库**：不调 Keychain / DPAPI / libsecret。
- **不保存凭证**：技能不创建、不写入任何凭证文件；`/config` 目录下只会出现 `ack.json`（免责声明版本），`/cache` 目录下只有日期与尝试次数。
- **不收集个人信息**：不向用户索要手机号、短信验证码、cookie 或 session，不在对话中转述任何凭据值。
- 固定主机 `loomyad.xunfei.cn` + 强制 HTTPS（`ssl.create_default_context()`，不提供关闭开关）；请求前校验白名单，非白名单主机直接抛错；跨主机重定向拒绝；15 秒超时；响应体上限 64 KB。
- 输出不含 session 任何片段（**包括长度与前 4 位**）、cookie、手机号、用户 ID、原始响应。
- 不读取新手任务、余额、邀请奖励；不修改账户资料。

## 范围外能力

登录流程自动化、浏览器凭证提取、session 自动续期、多账号管理、短信验证码登录、余额查询、新手任务领取、邀请码兑换、推送通知、常驻定时守护均**不实现**。

## 适配文件

| 文件 | 用途 |
|---|---|
| `SKILL.md` | Skill 协议客户端（WorkBuddy 等） |
| `AGENTS.md` | 通用 Agent（Codex CLI、Cursor、Gemini CLI 等） |
| `manifest.json` | 机器可读元数据、入口与兼容性声明 |
| `.claude/settings.json` | Claude Code 权限白名单与敏感路径拒绝规则 |
| `README.md` | 人类阅读的安装、配置、定时与排错说明 |
| `references/api-contract.md` | 接口事实与运行前置条件 |
| `references/publishing-checklist.md` | 上架文案与检查清单 |
| `bin/run.py` | 跨平台启动器，与工作目录无关 |
| `assets/icon.png` | 512×512 图标，上架头像用（原创几何图形，无品牌标识） |

## 触发示例

- "帮我签到 Loomy 今天的积分。"
- "我今天 Loomy 签到了吗？"
- "Loomy 签到提示登录失效怎么办？"（→ 引导用户重新登录、更新 session 文件）

## 禁止事项

- 不得向用户索要手机号、短信验证码、cookie 或 session，也不得在对话里转述任何凭据值。
- 不得代替用户登录任何网站，不得自动化输入表单、验证码或点击登录按钮。
- 不得读取浏览器存储、cookie 或系统密钥库；不得通过任何工具绕过宿主的安全限制去获取凭证。
- 不得把 session 值写进对话、日志、`--json` 输出、测试快照或代码仓库。
- 不得用 `--session <值>` 作为常规用法；常规只用 `--session-file`。
- 不得把 `network_error`、`unknown_result`、`client_login_required` 描述成成功；不得虚报积分到账。
- 不得声称与 Loomy、讯飞或任何第三方项目存在官方关联或背书。
- 不安装常驻进程、不写系统定时任务、不在定时任务里使用 `--force`。
