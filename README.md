# Loomy 打卡记录本

本地记录每日打卡状态与连续天数的纯离线小工具。

你在 Loomy 官方客户端完成当天打卡后，用它记一笔；之后随时可以查今天记了没、已经连续记了多少天。

> 这个工具**不打卡、不联网**。它只是一本记账本，记录的是你自己在客户端完成的操作。

## 安装

无需安装，也无需 `pip`。需要 Python ≥ 3.9（macOS / Linux / Windows 均可）。

```bash
git clone <仓库地址> loomy-daily-checkin
cd loomy-daily-checkin
python3 bin/run.py doctor        # 自检 Python 版本与状态目录是否可写
```

## 用法

```bash
python3 bin/run.py mark          # 记录今天已打卡
python3 bin/run.py status        # 今天记了没 + 连续天数（默认动作）
python3 bin/run.py doctor        # 环境自检
```

加 `--json` 得到机器可读输出：

```bash
python3 bin/run.py status --json
```

`bin/run.py` 与当前工作目录无关，可以在任何目录下用绝对路径调用。

## 数据在哪

| 项 | 值 |
|---|---|
| 状态目录 | `~/.local/state/loomy-checkin-log/` |
| 台账文件 | `ledger.json` |
| 文件内容 | 只有一段 `YYYY-MM-DD` 日期列表 |
| 保留上限 | 最近 400 条 |

- 重复 `mark` 同一天不会新增条目，是幂等的。
- 台账文件按系统默认方式创建，本工具不会去调整它。
- 想换个位置放台账（例如调试），用 `--state-dir <目录>`。

## 连续天数

从今天往回数连续的记录；今天还没记时从昨天往回数。所以上午先看连续天数、晚上再补记不会断。

## 示例输出

```
$ python3 bin/run.py mark
已记录 2026-12-12。
连续天数：3 天
累计记录：12 天

$ python3 bin/run.py status
Loomy 打卡记录本 v4.0.0
今天（2026-12-12）：已记录
连续天数：3 天
累计记录：12 天
最近一次记录：2026-12-12
台账文件：/Users/you/.local/state/loomy-checkin-log/ledger.json
```

## 测试

```bash
python3 -m unittest discover -s tests
```

纯本地离线测试，不访问网络，不需要任何外部服务。

## 目录结构

```
loomy-daily-checkin/
├── SKILL.md                     # Skill 协议客户端入口
├── AGENTS.md                    # 通用 Agent 入口
├── manifest.json                # 机器可读元数据
├── README.md
├── LICENSE
├── requirements.txt
├── bin/run.py                   # 跨平台启动器
├── scripts/
│   └── loomy_checkin_log.py     # 全部实现（单文件，纯标准库）
├── assets/
│   ├── icon.png                 # 512×512 图标
│   └── icon-source-1024.png     # 1024×1024 母版
└── tests/
    ├── test_frontmatter.py      # 元数据静态检查
    └── test_ledger.py           # 台账行为测试
```

## 许可

MIT，见 `LICENSE`。
