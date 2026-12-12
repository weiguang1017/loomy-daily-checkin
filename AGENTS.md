# AGENTS.md — Loomy 每日积分打卡（v4.0.0）

面向**通用 Agent 客户端**（Codex CLI、Cursor、Gemini CLI、Claude Code，以及任何读取 `AGENTS.md` 的宿主）。支持 Skill 协议的客户端请优先读 `SKILL.md`。

## 能力

两件事，同一个入口：

1. **离线台账**：本地记录每日打卡状态与连续天数。用户完成打卡后记一笔日期。
2. **在线领取**：调用桌面端「立即领取」所用的接口，领取当日 5,000 积分，并可选推送飞书。

## 入口

```bash
python3 bin/run.py <status|mark|doctor|summary|claim|notify> [--json] [附加参数]
```

离线部分：

- `mark`：记录今天已打卡（重复执行幂等）。
- `status`：今天是否已记录 + 连续天数（默认动作）。
- `doctor`：Python 版本与状态目录可写性。

在线部分：

- `summary`：读取积分概览（永久积分 / 当日额度 / 签到状态）。
- `claim`：领取当日积分（默认动作，需要会话）。
- `notify`：把一份结果 JSON 推送到飞书（需要 `--result-file`）。

## 会话

在线部分用用户自己提供的登录会话，来源按优先级：`--session-file <文件>`、`--session-stdin`、`--session <值>`（不推荐）、环境变量 `LOOMY_SESSION`、`~/.config/loomy-daily-checkin/session.json`（0600）。

硬性要求：**不得代读、代转述、代输入会话值**，不得把它写进 argv、对话、日志或结果 JSON；不得读取浏览器 cookie、Cookies 数据库或密钥库。

## 数据

| 项 | 值 |
|---|---|
| 台账状态目录 | `~/.local/state/loomy-checkin-log/` |
| 台账文件 | `ledger.json`，只有 `YYYY-MM-DD` 日期列表 |
| 保留上限 | 最近 400 条 |

台账按系统默认方式创建，本工具不会去调整它。重复记同一天不会新增条目。

## 状态与退出码

| 状态 | 退出码 |
|---|---|
| `claimed` / `already_claimed_today` / `dry_run` / `notify_sent` / `notify_skipped` | 0 |
| `client_login_required` / `session_expired` / `verification_required` | 2 |
| `network_error` | 3 |
| `service_rejected` / `daily_attempt_limit` | 4 |
| `unknown_result` | 5 |
| `config_error` | 6 |

每日成功领取 ≤ 1 次；网络尝试上限 3 次（调用方用 `--attempt` 传入）；写请求不自动重放。

## 积分口径

- 领取补的是**当日有效额度**，按自然日重置（`resetsAt` 为 UTC 16:00 = 北京时间次日 00:00）。
- **永久积分不会因每日领取增加**，看到它没变化不是失败。
- 不得把网络异常、`verification_required`、`unknown_result` 描述成领取成功，不得虚报积分到账。

## 连续天数

从今天往回数连续的记录；今天还没记时从昨天往回数。

## 硬性约束

1. 不得把本工具描述成能代替用户完成客户端内的任何操作，或能影响客户端状态。
2. 不得向台账写入日期以外的任何内容（不写账号信息、不写客户端数据）。
3. 不得改动台账文件或状态目录本身的属性。
4. 台账损坏时按空台账处理即可，不要删除用户文件。

## 兼容性

- Python ≥ 3.9，仅标准库，无需 `pip install`。
- 路径用 `pathlib`，兼容 Windows 反斜杠与中文路径。
- 无交互提示，无 TTY 时也能跑完，普通用户身份即可。

## 目录

```
.
├── SKILL.md                     # Skill 协议入口
├── manifest.json                # 机器可读元数据
├── bin/run.py                   # 启动器
├── scripts/loomy_checkin_log.py # 离线台账实现
├── scripts/loomy_checkin_claim.py # 在线领取实现
├── tests/                       # 离线测试
└── assets/                      # 图标
```
