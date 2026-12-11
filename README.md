# Loomy 每日积分签到助手 v3

用**你自己提供的 session**，每日发送一次 Loomy「每日首登积分」请求，并如实回报结果。

> **这不是 Loomy / 讯飞官方工具。** 所调用的接口来自第三方开源项目的记录，不是 Loomy 官方公开 API，也未获 Loomy 官方确认。接口可能随时变更、限流或失效，**不保证积分到账**，一切以 Loomy 官方客户端展示为准。

## 它做什么、不做什么

| 做 | 不做 |
|---|---|
| 用你给的 session 发一次 POST | 不读浏览器存储、不读 cookie |
| 每日一次、网络尝试硬上限 3 次 | 不启动任何子进程、不调用外部程序 |
| 成功只记一个日期 | 不解密 Keychain / DPAPI / libsecret |
| 失败如实返回状态与退出码 | 不保存、不复制任何凭证文件 |

这条边界是 v3 的核心：**技能只读一次你给的 session，用完即弃，全程不落盘。** 唯一写下的三个文件都不含凭证（见「它会写哪些文件」）。

## 为什么会有 v3

v1 依据未经核实的假设，假定了并不存在的客户端凭证路径，永远拿不到凭证，永远只输出"安全模式"。

v2 补上了真实请求，但同时带了浏览器引导登录链路。**该链路在上架安全检测中被判为高风险**——它的代码特征（读取浏览器存储 → 取值 → 落盘 → 作为凭证发往远程）与凭证窃取工具难以区分，因此整条移除。v3 只保留"用户给、技能用"这一条最简单也最可审计的路径。

功能上你什么都没少：**每日自动签到照旧**，只是第一次准备 session 时由你自己动手复制一次（约 30 秒），之后 14 天全自动。

## 第一次配置（一条路，四步）

1. 浏览器打开 <https://loomy.xunfei.cn/web/login>，用手机号 + 短信验证码**你自己**登录。
2. 按 `F12` → **Application**（Chrome/Edge）或 **Storage**（Firefox）。
3. 左侧 **Local Storage** → 选中 `https://loomy.xunfei.cn` → 找到登录态那一项，复制它的值。
4. 存进你自己建的文件，并收紧权限：

```bash
umask 077 && printf '%s\n' '<把复制的值粘到这里>' > ~/loomy-session.txt
chmod 600 ~/loomy-session.txt
```

> 不要在终端里用 `--session <值>` 粘贴 —— 那会把值同时留在 shell 历史、`ps` 进程列表和 agent 对话里。

✅ 检查点：`python3 bin/run.py checkin --session-file ~/loomy-session.txt --dry-run` 应返回 `session_available: true`、`would_send_request: true`、`network_request_sent: false`。

文件里可以是裸值一行，也可以是含 `session` 字段的 JSON。

## 日常使用

```bash
python3 bin/run.py doctor                                    # 环境自检
python3 bin/run.py status --json                             # 本地状态，不联网
python3 bin/run.py checkin --session-file ~/loomy-session.txt --dry-run
python3 bin/run.py checkin --session-file ~/loomy-session.txt
```

## 定时运行

**macOS / Linux（crontab）** — 每天 09:10：

```
10 9 * * * /usr/bin/python3 /path/to/loomy-daily-checkin/bin/run.py checkin --session-file "$HOME/loomy-session.txt" >> "$HOME/.cache/loomy-checkin.log" 2>&1
```

**WorkBuddy 自动化**：新建一个每日定时任务，动作写

```
python3 /path/to/loomy-daily-checkin/bin/run.py checkin --session-file ~/loomy-session.txt
```

约束（技能内已强制，不要在调度器里绕过）：

- 每日成功请求 ≤ 1 次；命中当日标记直接返回 `already_processed_today`。
- 每日网络尝试硬上限 3 次，计数跨进程持久化。
- `429` / `5xx` / 超时当日终止，技能内不重试。
- **定时任务禁止带 `--force`**。
- 技能不装常驻进程、不写 cron/launchd/systemd。
- 频率策略只有一条：每日一次、固定低频。

## 参数

| 参数 | 说明 |
|---|---|
| `--session-file <path>` | 指向你自己的 session 文件（**推荐**）。读取前校验属主，权限过宽会告警并收紧为 0600 |
| `--session-stdin` | 从标准输入读一行。管道传入不进 shell 历史；终端手打仍会被终端回显 |
| `--session <value>` | **仅临时排查用**：明文会进入 shell 历史、agent 命令回显、`ps` 进程列表与调度日志 |
| `--force` | 忽略当日本地标记。**人工专用，定时任务禁用** |
| `--dry-run` | 只打印将要做什么，不发请求 |
| `--json` | 机器可读输出，恒含 `unofficial_api: true` 与 `disclaimer` |
| `--timeout <秒>` | 请求超时，默认 15，上限 120 |
| `--consent-unofficial-api` | **已废弃**：自 2.0 起默认就发请求；保留只为让旧定时任务不因 `unrecognized arguments` 静默失败 |

`LOOMY_SESSION` 环境变量可作临时来源，但它会进进程环境，可能被同用户进程、`ps e` 或调度器日志捕获 —— 长期请用文件。

## 退出码

| 码 | 状态 | 含义 |
|---|---|---|
| 0 | `checked_in` | 领取成功（以官方客户端展示为准） |
| 0 | `already_processed_today` | 当日本地标记命中，未发请求 |
| 0 | `dry_run` | 预演，未发请求 |
| 0 | `ok` | `status` / `doctor` 的本地报告 |
| 2 | `client_login_required` | 没拿到 session：未传，或文件里没有可用值 |
| 2 | `session_expired` | 服务端拒绝登录态（`100002` / `020002`），需重新登录并更新文件 |
| 3 | `network_error` | 网络 / TLS / 超时，结果未确认，不自动重放 |
| 4 | `rate_limited` / `service_rejected` / `daily_attempt_limit` | 服务端拒绝或触达当日上限 |
| 5 | `unknown_result` | 无法解析响应，建议到官方客户端核实 |
| 6 | `config_error` | 参数或配置错误 |

## 凭证安全

- **技能不保存凭证。** 没有 `session.json` 这类落盘位置，没有加密副本，没有缓存。
- 你的文件属于你：权限自己保证（`chmod 600`）。技能读取时校验属主，若权限宽于 0600 会告警并**自动收紧**。
- 不要把文件放进 iCloud / OneDrive / Dropbox 等同步目录，不要提交到代码仓库。
- 怀疑泄露：到网页版重新登录，旧 session 立即失效。
- 需要磁盘加密请依赖 FileVault / BitLocker / LUKS —— 技能不自行实现加密，也不向你要"解密密码"。
- session 有效期约 14 天；过期后 `checkin` 返回 `session_expired`，重新复制一次即可。

## 它会写哪些文件

| 路径 | 内容 | 权限 |
|---|---|---|
| `~/.config/loomy-daily-checkin/ack.json` | `disclaimer_version` + `acknowledged_at` | 0600 |
| `~/.cache/loomy-daily-checkin/last-success.json` | 只有一个日期 | 0600 |
| `~/.cache/loomy-daily-checkin/daily-attempts.json` | 日期 + 尝试次数 | 0600 |

**三个文件都不含 session，不含 cookie，不含手机号，不含原始响应。** 可用 `LOOMY_CHECKIN_CONFIG_DIR` / `LOOMY_CHECKIN_STATE_DIR` 改位置（测试用）。

## 兼容性

- Python ≥ 3.9，纯标准库，无需 `pip install`。
- 跨平台：macOS / Linux / Windows；路径用 `pathlib`，兼容中文与空格。
- 入口 `bin/run.py` 与工作目录无关，可在任意目录调用。
- 无需浏览器、无需任何宿主特殊能力；Codex CLI / Cursor / Gemini CLI / Claude Code 行为一致。
- 不触发 shell、无 ANSI 颜色、无交互提示，无 TTY 也能跑完。

## 测试

```bash
python3 -m unittest discover -s tests
```

90 项离线测试全部通过。夹具把请求钉在 `127.0.0.1` 的本地 mock server 上，生产代码另有主机白名单（非白名单主机在建立 socket 之前就抛错），**任何情况下测试都不会访问真实接口**。

覆盖：传输层与证书、响应分类、session 四种来源与优先级、退出码契约、当日幂等与 `--force`、每日尝试上限、免责声明版本化、凭证不泄露（含长度与前 4 位的全量扫描）、以及"技能不写任何凭证文件"。

## 范围外

登录流程自动化、浏览器凭证提取、session 自动续期、多账号管理、短信验证码登录、余额查询、新手任务领取、邀请码兑换、推送通知、常驻定时守护 —— 均不实现。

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
├── .claude/settings.json        # 权限白名单与敏感路径拒绝规则
├── bin/run.py                   # 跨平台启动器
├── scripts/
│   └── loomy_checkin.py         # 核心实现（单文件，纯标准库）
├── references/
│   ├── api-contract.md
│   └── publishing-checklist.md
├── assets/
│   ├── icon.png                 # 512×512 图标，上架头像用（原创几何图形）
│   └── icon-source-1024.png     # 同源 1024×1024 母版
└── tests/
    ├── support.py               # 离线夹具（mock server）
    ├── test_core.py             # 传输/分类/session/本地状态
    └── test_v2_behavior.py      # 行为、节流、免责、凭证卫生
```

## 许可

MIT，见 `LICENSE`。
