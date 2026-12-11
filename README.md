# Loomy 每日积分签到助手

用**你自己提供的 session**，每日发送一次 Loomy「每日首登积分」请求，并如实回报结果。

> **这不是 Loomy / 讯飞官方工具。** 所调用的接口来自第三方开源项目的记录，不是 Loomy 官方公开 API，也未获 Loomy 官方确认。接口可能随时变更、限流或失效，**不保证积分到账**，一切以 Loomy 官方客户端展示为准。

## 为什么 v2 能真跑，而 v1 只能空转

v1 依据未经核实的假设，假定了并不存在的客户端凭证路径（`Application Support/loomy/...` 之类）。社区项目也不读客户端文件，它要求用户自己提供 session。所以 v1 永远拿不到凭证，永远只输出"安全模式"——这就是定时任务一直失败的原因。

v2 的做法：

1. **session 由你自己准备**，三条路径任选（见下节），存到 `~/.config/loomy-daily-checkin/session.json`（0600）。
2. **`checkin` 默认就发请求**，不再需要同意开关。
3. 每日只发一次、网络尝试硬上限 3 次，用本地标记与计数守住频率。

## 第一次配置（三条路径）

### 路径一：浏览器引导登录（需要宿主提供页面自动化）

```bash
python3 bin/run.py login
```

1. 技能用宿主的页面自动化能力（`ego-browser`）打开**官方**网页版登录页。
2. 终端提示：`请在浏览器中自行完成手机号与短信验证码登录，完成后回到这里按回车`。
3. 你**自己在浏览器里**输入手机号与验证码 —— 技能不读、不填、不提交任何表单字段。
4. 登录完成后回终端按回车。技能读取**该页面自身** localStorage 里的登录态并保存为 0600。

✅ 检查点：输出 `已把 session 保存到：.../session.json（文件权限 0600）` + 3 行明文凭证警告。

**第一次通常会先返回 `session_key_not_found`**，只列出 localStorage 的 **key 名**（不含任何值）：

```bash
python3 bin/run.py login --session-key session     # 用上一步里正确的 key 名
```

> 只按你指定的 key 名精确读取。技能不会遍历取值、不会猜 key、不轮询登录状态。

### 路径二：保存你已有的 session（无浏览器能力时的通用路径）

```bash
python3 bin/run.py save-session --session-file ~/my-loomy-session.txt
# 或从 stdin 管道传入（不回显、不进 shell 历史）
cat ~/my-loomy-session.txt | python3 bin/run.py save-session --session-stdin
```

文件里可以是裸 session 值，也可以是含 `session` 字段的 JSON。

### 路径三：手动复制（最通用，兜底）

1. 浏览器打开 <https://loomy.xunfei.cn/web/login>，用手机号 + 短信验证码**你自己**登录。
2. 按 `F12` → **Application**（Chrome/Edge）或 **Storage**（Firefox）。
3. 左侧 **Local Storage** → 选中 `https://loomy.xunfei.cn`。
4. 右侧找到 `session`（或同名 token 键），双击值复制。
5. `cat ~/my-loomy-session.txt | python3 bin/run.py save-session --session-stdin`，或用 `--session-file`。

> 手动步骤里**不要**把值截图发到任何对话里。

### 确认能识别

```bash
python3 bin/run.py status
```

✅ 检查点：`登录态：可用（来源：local session file）`。

## 日常使用

```bash
python3 bin/run.py status                 # 只查本地状态，不联网
python3 bin/run.py checkin                # 每日一次请求（默认就发）
python3 bin/run.py checkin --dry-run      # 预演：不发请求，告诉你将会做什么
python3 bin/run.py checkin --json         # 机器可读
python3 bin/run.py doctor                 # 环境自检（含浏览器引导登录是否可用）
```

不带 `--dry-run` 时，命中当日本地标记会直接返回 `already_processed_today`，不再发请求。

**从 v1 升级需要注意**

| v1 用法 | v2 行为 |
|---|---|
| `checkin --consent-unofficial-api` | 参数仍被接受，但**已废弃、被忽略**（不再当门槛）。保留它只为让你已配好的定时任务不报错 |
| v1 的多账号变量 | 已彻底移除，v2 只支持单账号 |
| v1 假设的客户端凭证文件路径 | 已删除，v2 不读任何客户端凭证文件 |

## 定时配置示例

技能本身**不安装常驻进程、不写 cron/launchd/systemd**。定时请你在自己的调度器里配置，用退出码决定是否重试。

**crontab（每天 09:10）**

```cron
10 9 * * * cd /path/to/loomy-daily-checkin && HOME=/home/you /usr/bin/python3 bin/run.py checkin --json >> /home/you/.cache/loomy-daily-checkin/run.log 2>&1
```

- 不要加 `--force`。
- 显式写 `HOME`，保证读取的是你保存 session 的那个用户目录。
- 日志文件权限建议 `600`，里面不会有凭证。

**WorkBuddy 自动化**

在 WorkBuddy 的自动化里创建一个每日任务，prompt 写：

> 运行 `python3 bin/run.py checkin --json`（工作目录为技能目录），把输出原样贴出来。
> 如果退出码是 2，只提示我去网页版重新登录并运行 login（或 save-session），不要向我索要手机号或验证码；不要加 `--force`；不要重复运行；不要自动串起 login。

## 参数

| 参数 | 说明 |
|---|---|
| `status` / `checkin` / `doctor` / `login` / `save-session` | 子命令，默认 `status` |
| `--json` | 输出机器可读 JSON（必含 `unofficial_api: true` 与 `disclaimer`） |
| `--session-file <路径>` | 从你自己保存的文件读 session（**长期使用推荐**） |
| `--session-stdin` | 从 stdin 读一行 session：**粘贴内容不回显、不进入 shell 历史**（推荐） |
| `--session <值>` | **仅临时排查用**：值会进入 shell 历史、agent 命令回显与进程列表；长期请用 `--session-file` / `save-session --session-stdin` |
| `--session-key <键名>` | `login`：要读取的 localStorage 键名（见 `session_key_not_found` 报出的 key 名列表） |
| `--confirm-login-done` | `login`：声明用户已明确表示完成登录；仅在用户这样说之后才可加 |
| `--dry-run` | 只预演，不发请求，exit 0 |
| `--force` | 忽略当日本地标记；**仅供人工使用**，定时任务禁用；不绕过每日尝试上限 |
| `--timeout <秒>` | 请求超时，默认 15，上限 120 |
| `--label <备注>` | 保存时可选备注（非敏感） |
| `--consent-unofficial-api` | **已废弃**：2.0 起默认发送请求，此参数被接受并忽略 |
| `--version` | 打印版本 |

## 退出码

| 码 | 状态 | 建议处理 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` / `session_saved` | 展示结果 |
| 2 | `client_login_required` | 登录后运行 `login` 或 `save-session` |
| 2 | `session_expired` | 重新登录并更新 session |
| 2 | `session_key_not_found` | 用 `--session-key <键名>` 重跑，或手动复制 |
| 2 | `login_flow_unavailable` | 宿主无页面自动化，改用 `save-session` |
| 3 | `network_error` | 报告未确认，不自动重放 |
| 4 | `rate_limited` / `service_rejected` / `daily_attempt_limit` | 停止，明日再试或人工排查 |
| 5 | `unknown_result` | 到官方客户端核实 |
| 6 | `config_error` | 修正参数 |

## 凭证安全（如实说明）

- `session.json` **创建即 0600**（`os.open` 打开时即指定模式，不是写完再 chmod），目录 0700；读时若权限变宽会自动收紧并告警。
- **Windows 例外，必须知道**：`os.chmod` 在 Windows 只切换只读位，不改变 ACL。该文件仅受用户目录继承 ACL 保护，**不等同于 0600**。
- `session.json` 只存 `session`、可选 `label`、`saved_at`、可选 `expire_hint`（仅用于提前提醒）。不存手机号、uid、cookie、验证码、原始响应，也不存完整的 Authorization 头（只存裸 session，请求时才拼头）。
- 本技能**不自己实现加密**，也不会向你索要解密密码。需要磁盘级保护请依赖 FileVault / BitLocker / LUKS。
- 不要把 session 文件放进 iCloud/OneDrive/坚果云等同步目录，不要提交到代码仓库。
- `--session` 与 `LOOMY_SESSION` 都会外泄（shell 历史 / 进程环境 / `ps e` / 调度日志），**仅作临时使用**。长期请用 `--session-file`、`--session-stdin` 或 `login` 落盘 0600。
- **本技能不读 cookie**：宿主对通过 CDP 读 cookie 的调用设有安全闸门，本技能遵守该策略，不换 CDP 域、不 hook 页面 fetch/XHR/WebSocket、不读磁盘 cookie 库；也不读 `Login Data` / `History` / `Web Data` / `Bookmarks`，不解 Keychain / DPAPI / libsecret。
- 怀疑泄露：立刻到 <https://loomy.xunfei.cn/web/login> 重新登录，旧 session 会失效；然后重新保存覆盖本地文件。
- 输出从不包含 session 的任何片段（包括长度与前 4 位）、cookie、手机号、用户 ID 或原始响应。

## 定时约束

1. 每日成功请求 ≤ 1 次。
2. 每日网络尝试硬上限 3 次（`daily-attempts.json` 跨进程持久化）。
3. `429` / `5xx` / 超时 → 当日终止，技能内不重试。
4. 定时任务禁止 `--force`。
5. 不装常驻进程、不写系统定时、不加开机自启。
6. 无交互、不假设 TTY。
7. **频率策略只有一条：每日一次、固定低频。**
8. 连续多日 `020002` / `100002` = session 过期，需重新登录；技能不自动续期。

## 兼容性

- Python ≥ 3.9，**仅标准库**，无需 `pip install`。
- macOS / Linux / Windows；路径用 `pathlib`，兼容中文与空格。
- 固定主机 `loomyad.xunfei.cn` + 强制 TLS 校验；跨主机重定向直接拒绝；15 秒超时；响应体上限 64 KB。
- 单次 POST，写请求不重放。
- `subprocess` 仅用于以固定参数列表（`shell=False`）调用宿主 `ego-browser`；`login` 之外不需要任何外部命令。
- `login` 与 ego-browser 的对接方式按实测约束固定：脚本走 `-e`（管道 stdin 无法用顶层 `await`）、脚本不带 shebang（会让 `-e` 载荷退化）、报告走文件回传（ego 在 `await` 后会吞掉 stdout）、每次登录用独立 `--session` id（复用旧 id 时 `p1` 已被关闭无法重建）。
- 无 ANSI 颜色；除 `login` 在交互终端等待一次回车外无任何交互提示。

### 宿主能力差异（M13）

`login` 依赖宿主提供页面自动化（`ego-browser`）。**Codex CLI / Cursor / Gemini CLI 等无浏览器能力的宿主必须降级到 `save-session --session-file`**；此时 `login` 返回 `login_flow_unavailable`（exit 2）并给出降级指引。不要把 `login` 当成所有宿主都可用。

## 测试

```bash
python3 -m unittest discover -s tests
```

96 项测试全部离线：本地 `http.server` mock + 假 `ego-browser`。覆盖成功/重复/鉴权失效/限流/5xx/未知响应/超时、默认发请求、废弃参数兼容、`--dry-run` 零请求、每日尝试上限 3 次、ack 版本化重展示、`--json` 必含字段、末行固定提示、凭证零泄露（含长度与前 4 位）、文件 0600、`login` 三种结局（`login_flow_unavailable` / `session_key_not_found` / `session_saved`）、`save-session` 全路径、`login` 不发签到请求、页面脚本零 cookie 调用。

**测试不会访问真实 Loomy 接口，也不会打开任何真实浏览器**：夹具把请求钉在 `127.0.0.1`，对任何非本机主机直接抛错；`ego-browser` 由假脚本替代。

## 范围外

余额查询、8 项新手任务领取、邀请码兑换、多账号管理、短信验证码自动登录、session 自动续期、推送通知、常驻定时守护均不实现。

## 目录结构

```
loomy-daily-checkin/
├── SKILL.md                     # Skill 协议客户端入口
├── AGENTS.md                    # 通用 Agent 入口
├── manifest.json                # 机器可读元数据与兼容性声明
├── README.md
├── LICENSE
├── CHANGELOG.md
├── requirements.txt
├── .claude/settings.json        # 权限白名单与浏览器数据库拒绝规则
├── bin/run.py                   # 跨平台启动器
├── scripts/
│   ├── loomy_checkin.py         # 核心实现
│   └── browser_login.js         # login 的页面脚本（仅 ego-browser 环境执行）
├── references/
│   ├── api-contract.md
│   └── publishing-checklist.md
└── tests/
    ├── support.py               # 离线夹具（mock server + 假 ego-browser）
    ├── test_core.py             # 传输/分类/session/本地状态
    └── test_v2_behavior.py      # v2 行为、节流、免责、凭证卫生、login/save-session
```

本地运行产生的文件（都不进仓库）：

| 文件 | 用途 |
|---|---|
| `~/.config/loomy-daily-checkin/session.json` | 你的 session（明文，0600） |
| `~/.config/loomy-daily-checkin/ack.json` | 免责声明版本确认 |
| `~/.cache/loomy-daily-checkin/last-success.json` | 当日成功标记（只存日期） |
| `~/.cache/loomy-daily-checkin/daily-attempts.json` | 当日尝试计数 |

## 许可

MIT，见 [LICENSE](LICENSE)。

接口行为参考社区项目 [L0NE-6/Loomy-Daily](https://github.com/L0NE-6/Loomy-Daily)（MIT）。本仓库为独立实现，未复制其代码，也不代表该项目或 Loomy 官方的意见。
