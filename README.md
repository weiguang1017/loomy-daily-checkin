# Loomy 每日积分签到助手

跨客户端的 Agent Skill：检查本机 Loomy 客户端与登录态，在用户明确同意后执行一次「每日首登积分」请求。

**默认只做本地检测，不联网。** 实际签到需要显式加 `--consent-unofficial-api`。

> 这不是 Loomy / 讯飞官方工具，接口也不是官方公开 API。服务端规则可能随时调整，不保证积分到账。

## 为什么需要显式确认

Loomy 没有独立的"签到"接口，每日赠送积分由每日首次登录行为触发（`POST /api/v1/points/first-login`，按自然日幂等）。该端点来自社区逆向实践，不属于公开 API 契约。因此本技能把它设为**必须显式同意才会调用**，并在默认路径上完全不联网。

## 安装

### 方式一：WorkBuddy / Skill 协议客户端

把整个目录放到技能目录即可：

```bash
git clone https://github.com/weiguang1017/loomy-daily-checkin.git \
  ~/.workbuddy/skills/loomy-daily-checkin
```

客户端读取 `SKILL.md` 的 frontmatter（`name`、`version`、`display_name`、`display_name_en`、`description_zh`、`description_en`）。

### 方式二：通用 Agent（Codex CLI / Cursor / Gemini CLI / Claude Code 等）

读取仓库根目录的 `AGENTS.md`。若客户端支持 `AGENTS.md` 自动加载，把仓库放到项目目录或作为子模块即可。

Claude Code 用户还会读取 `.claude/settings.json`，其中已把 `python3 bin/run.py` 加入允许列表，并拒绝读取 `auth-session.json` 等凭证路径。

### 方式三：直接命令行

```bash
git clone https://github.com/weiguang1017/loomy-daily-checkin.git
cd loomy-daily-checkin
python3 bin/run.py doctor
```

## 使用

```bash
# 1. 环境自检（Python 版本、客户端、登录态、状态目录）
python3 bin/run.py doctor

# 2. 只查状态，不联网
python3 bin/run.py status --json

# 3. 实际领取（需显式同意；无登录态会返回登录引导）
python3 bin/run.py checkin --consent-unofficial-api --json

# 4. 指向自己的会话文件（路径不会被打印）
python3 bin/run.py checkin --consent-unofficial-api --session-file /path/to/auth-session.json
```

### 参数

| 参数 | 说明 |
|---|---|
| `status` / `checkin` / `doctor` | 子命令，默认 `status` |
| `--json` | 输出机器可读 JSON |
| `--consent-unofficial-api` | 显式同意调用非官方接口；没有它就不发请求 |
| `--session-file <path>` | 指定会话文件，优先级最高 |
| `--force` | 忽略同日本地成功记录 |
| `--timeout <秒>` | 请求超时，默认 15，上限 120 |

### 退出码

| 码 | 状态 | 建议处理 |
|---|---|---|
| 0 | `checked_in` / `already_processed_today` / `safe_mode_only` | 展示结果 |
| 2 | `client_login_required` / `session_invalid` | 引导用户在官方客户端登录 |
| 3 | `network_error` | 报告未确认，不自动重放 |
| 4 | `service_rejected` | 限流或服务端不可用，停止 |
| 5 | `unknown_result` | 建议到官方客户端核实 |
| 6 | `config_error` | 修正参数 |

## 登录态从哪来

按优先级：

1. `--session-file <path>`
2. 环境变量 `LOOMY_SESSION`
3. 环境变量 `LOOMY_SESSION_FILE`
4. 固定默认路径（不扫描用户目录）：

| 系统 | 路径 |
|---|---|
| macOS | `~/Library/Application Support/loomy/auth-session.json`、`~/.loomy/auth-session.json` |
| Windows | `%APPDATA%\loomy\auth-session.json`、`%LOCALAPPDATA%\loomy\auth-session.json` |
| Linux | `~/.config/loomy/auth-session.json`、`~/.loomy/auth-session.json` |

都找不到就返回 `client_login_required`，让你去官方客户端登录。**技能永远不会向你索要手机号、短信验证码、cookie 或 token。**

## 安全设计

| 项目 | 做法 |
|---|---|
| 默认网络 | 关闭，需 `--consent-unofficial-api` |
| TLS | `ssl.create_default_context()` 强制证书校验 |
| 域名 | 固定 `loomyad.xunfei.cn`，跨主机重定向直接抛错 |
| 超时 | 默认 15 秒 |
| 响应体 | 上限 64 KB |
| 写请求重试 | 从不重试 |
| 凭证落盘 | 不落盘；只写日期到 `~/.cache/loomy-daily-checkin/last-success.json`（0600） |
| 输出 | 不含 token、cookie、手机号、用户 ID、原始响应 |
| 目录扫描 | 不做；只查固定路径与 PATH |

## 兼容性

- Python ≥ 3.9，**仅标准库**，无需 `pip install`。
- macOS / Linux / Windows 均可运行；路径用 `pathlib` 处理，兼容中文与空格路径。
- 无 ANSI 颜色、无交互提示，适合管道、CI 和非 TTY 环境。
- 不使用 `subprocess`、不使用 `shell=True`、不需要管理员权限。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

31 项测试全部基于本地 mock HTTP 服务，覆盖成功、重复签到、鉴权失效、限流、5xx、未知响应、超时/网络异常、跨主机重定向拦截、凭证不泄露、同日幂等与 `--force`。**测试不会访问真实 Loomy 接口。**

## 范围外

余额查询、8 项新手任务领取、邀请码兑换、多账号、推送通知、定时调度均不实现。

## 目录结构

```
loomy-daily-checkin/
├── SKILL.md                    # Skill 协议客户端入口
├── AGENTS.md                   # 通用 Agent 入口
├── manifest.json               # 机器可读元数据与兼容性声明
├── README.md
├── LICENSE
├── requirements.txt            # 无第三方运行时依赖
├── .claude/settings.json       # Claude Code 权限配置
├── bin/run.py                  # 跨平台启动器
├── scripts/loomy_checkin.py    # 核心实现
├── references/
│   ├── api-contract.md
│   └── publishing-checklist.md
└── tests/test_safe_mode.py
```

## 许可

MIT，见 [LICENSE](LICENSE)。

接口行为参考社区项目 [L0NE-6/Loomy-Daily](https://github.com/L0NE-6/Loomy-Daily)（MIT），本仓库为独立实现，未复制其代码。
