# Loomy 每日积分打卡

一个入口两件事：

- **离线台账**：本地记录每日打卡状态与连续天数。你在客户端完成打卡后记一笔，之后随时查今天记了没、连续记了多少天。
- **自动领取**：真正调用桌面端「立即领取」所用的接口，领取当日 5,000 积分，并可把结果推送到飞书。

> 台账部分不联网、不代替你打卡；领取部分会真实发一次请求，但**不读取任何 cookie**，会话由你自己提供。

## 安装

无需安装，也无需 `pip`。需要 Python ≥ 3.9（macOS / Linux / Windows 均可）。

```bash
git clone <仓库地址> loomy-daily-checkin
cd loomy-daily-checkin
python3 bin/run.py doctor        # 自检 Python 版本与状态目录是否可写
```

## 离线台账

```bash
python3 bin/run.py mark          # 记录今天已打卡（重复执行不会重复写）
python3 bin/run.py status        # 今天记了没 + 连续天数（默认动作）
python3 bin/run.py doctor        # 环境自检
```

数据只在本机：

| 项 | 值 |
|---|---|
| 状态目录 | `~/.local/state/loomy-checkin-log/` |
| 台账文件 | `ledger.json` |
| 文件内容 | 只有一段 `YYYY-MM-DD` 日期列表 |
| 保留上限 | 最近 400 条 |

连续天数从今天往回数；今天还没记时从昨天往回数。想换个位置放台账，用 `--state-dir <目录>`。

## 自动领取当日积分

```bash
python3 bin/run.py summary       # 看积分概览（永久积分 / 当日额度 / 签到状态）
python3 bin/run.py claim         # 领取当日积分（默认动作）
python3 bin/run.py claim --dry-run   # 只看状态，不发领取请求
python3 bin/run.py notify --result-file claim.json   # 把一份结果推送到飞书
```

会话来源（按优先级）：

```bash
python3 bin/run.py claim --session-file <你的会话文件>    # 推荐
cat <文件> | python3 bin/run.py claim --session-stdin    # 不进 shell 历史
python3 bin/run.py claim --session <值>                  # 不推荐，会进历史与进程列表
```

也可以靠环境变量 `LOOMY_SESSION`，或放在 `~/.config/loomy-daily-checkin/session.json`（0600）由工具自动读取。

调用的是桌面端同款接口：

```
GET  https://loomy.xunfei.cn/api/workspace/auth/points-summary
POST https://loomy.xunfei.cn/api/workspace/points/daily-check-in   body: {"businessDate": "YYYY-MM-DD"}
```

加 `--json` 得到机器可读输出，退出码区分成功、需登录、需人机校验、网络异常、服务端拒绝等状态。

### 积分口径

- 领取补的是**当日有效额度**（`daily`，通常 5,000），按自然日重置（`resetsAt` 是 UTC 16:00，即北京时间次日 00:00）。
- **永久积分（`permanent`）不会因每日领取增加**，看到它没变化不是失败。
- 该接口是客户端内部接口，非官方公开 API，可能随版本变更，积分以官方客户端展示为准。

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

$ python3 bin/run.py claim
已领取 2026-12-12 的 5,000 积分（当日有效）。
今日额度：0 → 5,000
永久积分：10,883（签到只补当日额度，不计入永久积分）
额度重置：12-13 00:00
今日尝试：1 / 3
提示：该接口为客户端内部接口，非官方公开 API，可能随时变更；积分以官方客户端展示为准。
```

## 测试

```bash
python3 -m unittest discover -s tests
```

覆盖台账行为、元数据静态检查，以及用本地 mock 服务跑一遍「读概览 → 领取 → 复核」的完整链路。不访问外网，不使用真实会话。

## 目录结构

```
loomy-daily-checkin/
├── SKILL.md                     # Skill 协议客户端入口
├── AGENTS.md                    # 通用 Agent 入口
├── manifest.json                # 机器可读元数据
├── README.md
├── LICENSE
├── requirements.txt
├── bin/run.py                   # 启动器，路由离线/在线两组子命令
├── scripts/
│   ├── loomy_checkin_log.py     # 离线台账（单文件，纯标准库）
│   └── loomy_checkin_claim.py   # 在线领取 + 飞书推送（单文件，纯标准库）
├── assets/
│   ├── icon.png                 # 512×512 图标
│   └── icon-source-1024.png     # 1024×1024 母版
└── tests/
    ├── test_frontmatter.py      # 元数据静态检查
    ├── test_ledger.py           # 台账行为测试
    └── test_claim.py            # 领取链路测试（本地 mock 服务）
```

## 许可

MIT，见 `LICENSE`。
