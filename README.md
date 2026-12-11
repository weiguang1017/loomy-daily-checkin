# Loomy 每日积分签到助手

用**你自己提供的 session**，每日发送一次 Loomy「每日首登积分」请求，并如实回报结果。

> **这不是 Loomy / 讯飞官方工具。** 所调用的接口来自第三方开源项目的记录，不是 Loomy 官方公开 API，也未获 Loomy 官方确认。接口可能随时变更、限流或失效，**不保证积分到账**，一切以 Loomy 官方客户端展示为准。

## 为什么 v2 能真跑，而 v1 只能空转

v1 假设登录态存放在客户端文件里（`Application Support/loomy/...` 之类），那些路径是编造的，**实际不存在**。社区项目也不读客户端文件，它要求用户自己提供 session。所以 v1 永远拿不到凭证，永远只输出"安全模式"——这就是定时任务一直失败的原因。

v2 的做法：

1. **session 由你自己准备**（网页版登录后从浏览器复制），存到 `~/.config/loomy-daily-checkin/session.json`（0600）。
2. **`checkin` 默认就发请求**，不再需要同意开关。
3. 每日只发一次、网络尝试硬上限 3 次，用本地标记与计数守住频率。

## 第一次配置（首选手动粘贴）

**第 1 步：登录网页版**

用浏览器打开 <https://loomy.xunfei.cn/web/login>，用手机号 + 短信验证码**你自己**登录。验证码只由你自己输入，本技能不参与、也不索取。

**第 2 步：从浏览器复制 session**

1. 在该页面按 `F12`（macOS 也可 `Cmd+Option+I`）打开开发者工具。
2. 切到 **Application**（Chrome/Edge）或 **Storage**（Firefox）。
3. 左侧展开 **Local Storage** → 选中 `https://loomy.xunfei.cn`。
4. 在右侧键值表里找到 `session`（或同名 token 键），双击它的值，复制。

**第 3 步：保存到本地（0600）**

```bash
python3 bin/run.py login --session '<粘贴的值>'
```

✅ 检查点：输出 `已把 session 保存到：.../session.json（文件权限 0600）`，并打印 3 行安全提示。

**第 4 步：确认能识别**

```bash
python3 bin/run.py status
```

✅ 检查点：`登录态：可用（来源：local session file）`。

> 也可以临时用 `--session` 一次性传入（不落盘），或用 `LOOMY_SESSION` 环境变量（会进进程环境，仅临时用，长期请用 0600 文件）。

## 日常使用

```bash
python3 bin/run.py status                 # 只查本地状态，不联网
python3 bin/run.py checkin                # 每日一次请求（默认就发）
python3 bin/run.py checkin --dry-run      # 预演：不发请求，告诉你将会做什么
python3 bin/run.py checkin --json         # 机器可读
python3 bin/run.py doctor                 # 环境自检
```

不带 `--dry-run` 时，命中当日本地标记会直接返回 `already_processed_today`，不再发请求。

**从 v1 升级需要注意**

| v1 用法 | v2 行为 |
|---|---|
| `checkin --consent-unofficial-api` | 参数仍被接受，但**已废弃、被忽略**（不再当门槛）。保留它只为让你已配好的定时任务不报错 |
| `checkin --session-file <path>` | 已移除，返回 exit 6 并提示改用 `login` |
| v1 的多账号变量 | 已彻底移除，v2 只支持单账号 |

## 定时配置示例

技能本身**不安装常驻进程、不写 cron/launchd/systemd**。定时请你在自己的调度器里配置，用退出码决定是否重试。

**crontab（每天 09:10）**

```cron
10 9 * * * cd /path/to/loomy-daily-checkin && HOME=/home/you /usr/bin/python3 bin/run.py checkin --json >> /home/you/.cache/loomy-daily-checkin/run.log 2>&1
```

- 不要加 `--force`。
- 建议把 `HOME` 显式写出来，保证读取的是你保存 session 的那个用户目录。
- 日志文件权限建议 `600`，里面不会有凭证。

**WorkBuddy 自动化**

在 WorkBuddy 的自动化里创建一个每日任务，prompt 写：

> 运行 `python3 bin/run.py checkin --json`（工作目录为技能目录），把输出原样贴出来。
> 如果退出码是 2，只提示我去网页版重新登录并运行 login，不要向我索要手机号或验证码；不要加 `--force`；不要重复运行。

## 参数

| 参数 | 说明 |
|---|---|
| `status` / `checkin` / `doctor` / `login` / `from-browser` | 子命令，默认 `status` |
| `--json` | 输出机器可读 JSON（必含 `unofficial_api: true` 与 `disclaimer`） |
| `--session <值>` | 一次性传入 session，不落盘 |
| `--dry-run` | 只预演，不发请求，exit 0 |
| `--force` | 忽略当日本地标记；**仅供人工使用**，定时任务禁用；不绕过每日尝试上限 |
| `--timeout <秒>` | 请求超时，默认 15，上限 120 |
| `--label <备注>` | `login` 时可选备注（非敏感） |
| `--browser <名称>` | `from-browser` 时限定单个浏览器 |
| `--consent-unofficial-api` | **已废弃**：2.0 起默认发送请求，此参数被接受并忽略 |
| `--session-file <路径>` | **已移除**：返回 exit 6，请改用 `login` |
| `--version` | 打印版本 |

## 退出码

| 码 | 状态 | 建议处理 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `dry_run` | 展示结果 |
| 2 | `session_missing` / `session_expired` / `browser_session_not_found` | 去网页版重新登录后运行 `login` |
| 3 | `network_error` | 报告未确认，不自动重放 |
| 4 | `rate_limited` / `service_rejected` / `daily_attempt_limit` | 停止，明日再试或人工排查 |
| 5 | `unknown_result` | 到官方客户端核实 |
| 6 | `config_error` | 修正参数 |

## 凭证安全（如实说明）

- `session.json` **创建即 0600**（`os.open` 打开时即指定模式，不是写完再 chmod），目录 0700；读时若权限变宽会自动收紧并告警。
- **Windows 例外，必须知道**：`os.chmod` 在 Windows 只切换只读位，不改变 ACL。该文件仅受用户目录继承 ACL 保护，**不等同于 0600**。
- `session.json` 只存 `session`、可选 `label`、`saved_at`、可选 `expire_hint`（仅用于提前提醒）。不存手机号、uid、cookie、验证码、原始响应，也不存完整的 Authorization 头（只存裸 session，请求时才拼头）。
- 本技能**不自己实现加密**，也不会向你索要解密密码。需要磁盘级保护请依赖 FileVault / BitLocker / LUKS。
- 不要把 `session.json` 放进 iCloud/OneDrive/坚果云等同步目录，不要提交到代码仓库。
- `LOOMY_SESSION` 环境变量会进入进程环境，可能被同用户进程、`ps e` 或调度器日志捕获，**仅作临时使用**。
- 怀疑泄露：立刻到 <https://loomy.xunfei.cn/web/login> 重新登录，旧 session 会失效；然后重新 `login` 覆盖本地文件。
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
- 无 ANSI 颜色、无交互提示；不使用 `subprocess`、不使用 `shell=True`、不需要管理员权限。

## 测试

```bash
python3 -m unittest discover -s tests
```

82 项测试全部离线（本地 `http.server` mock），覆盖：成功/重复/鉴权失效/限流/5xx/未知响应/超时、默认发请求、废弃参数兼容、`--dry-run` 零请求、每日尝试上限 3 次、ack 版本化重展示、`--json` 必含字段、人类可读输出末行固定提示、凭证零泄露（含长度与前 4 位）、文件 0600、`from-browser` 白名单与零片段输出。

**测试不会访问真实 Loomy 接口**：夹具把请求钉在 `127.0.0.1`，并对任何非本机主机直接抛错。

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
├── scripts/loomy_checkin.py     # 核心实现
├── references/
│   ├── api-contract.md
│   └── publishing-checklist.md
└── tests/
    ├── support.py               # 离线夹具（本地 mock server）
    ├── test_core.py             # 传输/分类/session/本地状态
    └── test_v2_behavior.py      # v2 行为、节流、免责、凭证卫生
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
