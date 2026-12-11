# 发布与使用说明（v2.0.0）

## 候选上架文案

**推荐名称**：Loomy 每日积分签到助手｜每日首登积分请求

名称只描述"签到/状态检查"，不承诺结果与长期有效性。Loomy 积分规则可能变化，发布文案一律以官方客户端实时展示为准。

**备选名称**

- Loomy 签到助手：每日积分请求与登录状态检查
- Loomy 每日签到｜first-login 积分请求

**推荐简介**

> 用你自己提供的 session，每日发送一次 Loomy 首登积分请求，并如实回报状态。所调接口来自第三方项目记录，不是 Loomy 官方公开接口，也未获 Loomy 官方确认；接口可能随时失效，积分是否到账请以官方客户端展示为准。技能不收短信验证码、不在对话里索要凭证、不做多账号批量请求，每日最多尝试 3 次。

**搜索关键词**：Loomy、Loomy签到、Loomy每日积分、每日签到、积分请求、first-login、登录状态检查、讯飞Loomy。

平台字符数限制、可检索字段与标题规则需在上架表单确认。

## 依赖与结构

- Python 3.9+，仅标准库；不依赖 `requests`，无需安装第三方包。
- 根目录含 `SKILL.md`；实现位于 `scripts/`；统一入口 `bin/`；说明与清单在 `references/`；离线测试在 `tests/`。
- 未复制第三方仓库脚本或素材。若后续引用或改写其代码，必须保留相应许可证并重新做权利审查。

## 当前使用方式

```bash
python3 bin/run.py status                              # 本地状态，不联网
python3 bin/run.py login --session-key <键名>           # 浏览器引导登录（需宿主支持页面自动化）
python3 bin/run.py save-session --session-file <文件>   # 通用路径：保存已有 session
python3 bin/run.py checkin --json                      # 每日一次请求（默认就发）
python3 bin/run.py checkin --dry-run                   # 预演，不发请求
```

session 来源按优先级：`--session-file` ＞ `--session-stdin` ＞ `--session`（不推荐）＞ `LOOMY_SESSION` ＞ `~/.config/loomy-daily-checkin/session.json`。单账号，无多账号入口。

## 发布前检查清单

### 结构

- [x] 根目录 `SKILL.md`，frontmatter 含 `name`、`version`(2.0.0)、`display_name`、`display_name_en`、`description`、`description_zh`、`description_en`、`agent_created`、`license`，另有 `allowed-tools` 精确到 5 个子命令。
- [x] 统一入口 `bin/run.py`，与工作目录无关，同时支持 CLI 与 `import`。
- [x] 跨客户端适配文件齐备：`SKILL.md`、`AGENTS.md`、`manifest.json`、`.claude/settings.json`。
- [x] `requirements.txt` 明确零第三方运行时依赖。
- [x] `README.md` 含首次配置、日常使用、定时示例、参数表、退出码表、凭证安全、定时约束、兼容性、测试、范围外、目录结构。
- [x] `LICENSE`（MIT）与 `CHANGELOG.md` 齐备。
- [x] `.gitignore` 排除 `__pycache__/`、本地 session / ack / 计数 / 成功标记等运行产物。

### 功能与合规

- [x] 默认即发送每日一次请求；`--consent-unofficial-api` 保留为 accepted-no-op，仅为兼容旧定时任务。
- [x] 三个 description 与 README 均明示：非官方接口、可能失效、不保证积分到账、以官方客户端为准。
- [x] 人类可读输出末行固定携带提示句；`--json` 每次输出必含 `unofficial_api: true` 与 `disclaimer`。
- [x] 首次运行展示 4 行完整免责声明，并写 `ack.json`（0600，仅 `disclaimer_version` 与 `acknowledged_at`）。
- [x] 不收集手机号、短信验证码；不在对话索要凭证；不实现短信自动登录。
- [x] 单账号；无多账号循环入口；每日成功请求 ≤ 1 次、网络尝试 ≤ 3 次。
- [x] 固定主机 + 强制 TLS 校验；跨主机重定向拒绝；单次 POST 不重放；响应体上限 64 KB。
- [x] 本地凭证文件创建即 0600、目录 0700；读时权限变宽自动收紧并告警。
- [x] 输出不含 session 任何片段（含长度与前 4 位）、cookie、手机号、用户 ID、原始响应。
- [x] `login` 为浏览器引导登录：只按已知 key 名取值、只回报 key 名列表、不读 cookie、不碰表单、不轮询、不自建页面、不发签到请求、不被自动调用；无页面自动化时返回 `login_flow_unavailable` 并降级到 `save-session`。
- [x] `save-session` 为通用路径，从文件 / stdin 读裸 session 并落盘 0600。
- [x] 退出码契约覆盖 0/2/3/4/5/6，并含 `client_login_required`、`session_expired`、`session_key_not_found`、`login_flow_unavailable`、`login_confirmation_required`、`daily_attempt_limit`。
- [x] denylist 覆盖 `Cookies`、`Login Data`、`History`、`Web Data`、`Bookmarks`、Keychain 与 `~/.ssh`。
- [x] 离线测试 120 项全部通过；夹具把请求钉在 `127.0.0.1`，任何非本机主机直接抛错，`ego-browser` 由假脚本替代。

### 上架前仍需人工确认

- [x] **头像与封面素材不得使用 Loomy / 讯飞官方 Logo、官方 App 界面截图或任何第三方仓库的素材**；须为原创或已取得授权的素材。
      包内 `assets/icon.png`（512×512）为原创几何图形（日历卡片 + 圆环对勾），由作者用文生图模型生成后人工选定，不含任何品牌标识、界面截图或文字；`assets/icon-source-1024.png` 为同源 1024×1024 母版。
- [ ] 若平台对头像另有限制（如必须无背景透明、或必须为正方形纯色底），上传时按平台预览效果再作裁剪；本图已为满版方图，通常无需额外处理。
- [ ] 平台 frontmatter 字段要求可能随版本变化，上架前重新跑一次平台校验。
- [ ] 平台对"非官方接口调用"类技能的上架政策需自行确认；文案已如实标注非官方属性。
- [ ] 接口随时可能变更或失效，发布文案已声明不保证结果。
- [ ] 若平台要求提供联系人/客服信息，不得暗示与 Loomy / 讯飞存在关联。

## 来源与许可提示

- 接口行为参考：<https://github.com/L0NE-6/Loomy-Daily>（MIT）。
- 上游 README 声明 MIT，要求代码副本保留版权与许可文本；其 NOTICE 对冒充官方、收费包装、搬运引流与凭据滥用作额外提示。本文只引用事实与接口名称，未复制其实现。
- 本 Skill 为独立实现，与 Loomy、讯飞及上游仓库作者无任何关联或背书关系。
