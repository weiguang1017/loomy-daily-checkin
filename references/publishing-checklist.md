# 发布与使用说明

## 候选上架文案

**推荐名称**：Loomy 每日积分签到助手｜每日 first-login 积分检查

名称准确描述「签到/状态检查」，不承诺积分必定到账或长期有效。Loomy 积分额度与规则可能变化，发布文案应以官方客户端实时展示为准。

**备选名称**：

- Loomy 签到助手：每日积分领取与登录检查
- Loomy 每日签到｜first-login 积分检查

**候选简介**：用户主动触发后检查本机 Loomy 客户端是否可用，并按获准方式处理每日积分签到。登录态缺失时引导用户在官方客户端登录；不收集短信验证码、不保存会话凭证。签到请求默认不发送，需用户显式同意后才会发出；不保证积分到账。

**搜索关键词**：Loomy、Loomy签到、Loomy每日积分、每日签到、积分领取、first-login、登录态检查、讯飞Loomy。

平台字符数限制、可检索字段和标题规则需在上架表单确认。

## 依赖与结构

- Python 3.9+，仅使用标准库；不依赖 `requests`，无需安装第三方包。
- 根目录包含 `SKILL.md`；实现脚本位于 `scripts/`；统一入口位于 `bin/`；协议说明和本清单位于 `references/`；离线测试位于 `tests/`。
- 未复制第三方仓库脚本或素材。本包不包含第三方代码，因此无需将其 MIT LICENSE 当作本包许可证；若后续引用或改写仓库代码，必须保留相应许可证并重新进行权利审查。

## 当前使用方式

```bash
# 统一入口（推荐，与工作目录无关）
python3 bin/run.py status
python3 bin/run.py status --json
python3 bin/run.py doctor

# 实际发起签到：必须显式同意
python3 bin/run.py checkin --consent-unofficial-api
python3 bin/run.py checkin --consent-unofficial-api --json

# 绕过当日本地去重标记
python3 bin/run.py checkin --consent-unofficial-api --force
```

不带 `--consent-unofficial-api` 时，`checkin` 只做本地安全检查并返回退出码 0，**不发送任何网络请求**。

登录态来源优先级：`--session-file` ＞ `LOOMY_SESSION` 环境变量 ＞ `LOOMY_SESSION_FILE` 环境变量 ＞ 固定默认路径（`~/Library/Application Support/loomy/auth-session.json`、`~/.loomy/auth-session.json`）。

## 发布前检查清单

### 结构（已满足）

- [x] 根目录 `SKILL.md`，frontmatter 含平台要求的 `name`、`version`、`display_name`、`display_name_en`、`description`、`description_zh`、`description_en`、`agent_created`、`license`。
- [x] 统一调用入口 `bin/run.py`，工作目录无关，同时支持 CLI 与 `import` 两种调用方式。
- [x] 跨客户端适配文件齐备：`SKILL.md`（Skill 协议）、`AGENTS.md`（通用 Agent）、`manifest.json`（机器可读元数据）、`.claude/settings.json`（Claude Code 权限）。
- [x] 依赖声明 `requirements.txt` 明确零第三方运行时依赖。
- [x] `README.md` 含安装方式、用法、参数表、退出码表、安全设计、兼容性说明。
- [x] `LICENSE`（MIT）与 `CHANGELOG.md` 齐备。
- [x] `.gitignore` 排除 `__pycache__/`、`auth-session.json`、`*_session.json`、`last-success.json`、`.cache/`、`dist/`。

### 功能与安全（已满足）

- [x] 默认安全模式：无 `--consent-unofficial-api` 时不发网络请求。
- [x] 不收集手机号、短信验证码；不保存任何会话凭证；不写入 token 到日志或磁盘。
- [x] 固定主机 `loomyad.xunfei.cn` + 强制 HTTPS，跨主机重定向被拦截。
- [x] TLS 使用 `ssl.create_default_context()` 默认校验，不提供关闭开关。
- [x] 单次 POST，写请求不自动重放；响应体上限 64KB。
- [x] 本地去重标记仅记录日期，权限 0600，位于 `~/.cache/loomy-daily-checkin/last-success.json`。
- [x] 退出码契约明确（0/2/3/4/5/6），覆盖成功、登录失效、网络异常、限流拒绝、未知响应、参数错误。
- [x] 离线测试 31 项全部通过（本地 mock server，不触达真实 API）。
- [x] 平台 `quick_validate.py` 校验返回 `Skill is valid!`。

### 上架前仍需人工确认

- [ ] Loomy 官方 API 文档或书面授权，明确允许第三方客户端请求 `first-login`。
- [ ] Loomy 服务条款、隐私政策、积分规则和接口调用频率已核验。
- [ ] 平台 frontmatter 字段要求可能随版本变化，上架前重新跑一次校验。
- [ ] 图标/封面素材未包含在本包内，如需上架展示需另行提供。
- [ ] 非官方接口随时可能变更或失效，发布文案已声明「不保证积分到账」。

## 来源与许可提示

- 项目协议说明参考：<https://github.com/L0NE-6/Loomy-Daily>
- 上游 README 声明 MIT 许可证，并要求代码副本保留版权与许可文本；NOTICE 对冒充官方、收费包装、搬运引流及凭据滥用作额外提示。本文只引用项目事实和接口名称，没有复制其实现代码。
- 本 Skill 为独立实现，不宣称与 Loomy、讯飞或上游仓库作者合作或背书。
