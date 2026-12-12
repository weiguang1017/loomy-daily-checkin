# AGENTS.md — Loomy 打卡记录本（v1.0.0）

面向**通用 Agent 客户端**（Codex CLI、Cursor、Gemini CLI、Claude Code，以及任何读取 `AGENTS.md` 的宿主）。支持 Skill 协议的客户端请优先读 `SKILL.md`。

## 能力

本地记录每日打卡状态与连续天数的纯离线小工具。

用户在官方客户端完成当天打卡后，用本工具记一笔日期。**工具本身不打卡、不联网**：它是一个记账本，不代替用户完成任何客户端操作。

## 入口

```bash
python3 bin/run.py <status|mark|doctor> [--json] [--state-dir <目录>]
```

- `mark`：记录今天已打卡（重复执行幂等）。
- `status`：今天是否已记录 + 连续天数（默认动作）。
- `doctor`：Python 版本与状态目录可写性。

三个子命令对所有宿主一致，没有需要宿主特殊能力的分支。

## 数据

| 项 | 值 |
|---|---|
| 状态目录 | `~/.local/state/loomy-checkin-log/` |
| 台账文件 | `ledger.json`，只有 `YYYY-MM-DD` 日期列表 |
| 保留上限 | 最近 400 条 |

台账按系统默认方式创建，本工具不会去调整它。重复记同一天不会新增条目。

## 连续天数

从今天往回数连续的记录；今天还没记时从昨天往回数。

## 硬性约束

1. 不得把本工具描述成能代替用户完成打卡，或能影响客户端状态。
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
├── scripts/loomy_checkin_log.py # 全部实现
├── tests/                       # 离线测试
└── assets/                      # 图标
```
