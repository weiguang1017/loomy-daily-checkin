# Changelog

## 2.0.0 — 2026-12-11

**BREAKING：默认发送网络请求。** `checkin` 不再需要任何同意开关，直接发送每日一次请求。

### 默认行为变更

- `checkin` 默认发送每日一次首登请求（v1 是"默认只做本地检查、不联网"）。
- `--consent-unofficial-api` 保留为**接受即忽略的废弃参数**，仅为让用户已配好的定时任务不因 `unrecognized arguments` 静默失败；`--help` 已标注废弃。
- 删除 v1 里并不存在的凭证路径假设（客户端 `Application Support` 下的会话文件等）。那些路径是本项目编造的，实际不存在，导致 v1 永远拿不到凭证、永远只输出安全模式。v2 不再读取任何客户端凭证文件。

### 新增

- `login` 子命令：把用户提供的 session 存到 `~/.config/loomy-daily-checkin/session.json`（创建即 0600）。
- `from-browser` 子命令：仅当用户明确要求时，从白名单浏览器 localStorage 读取 `loomy.xunfei.cn` 的 session。只读、不解密、不写 profile、输出不含 session 任何片段（含长度与前 4 位）。
- `--dry-run`：预演，不发请求，exit 0。
- 免责声明机制：首次运行展示 4 行完整声明并写 `ack.json`（只存 `disclaimer_version`、`acknowledged_at`）；`DISCLAIMER_VERSION` 变更后旧 ack 自动失效重展示。
- 人类可读输出末行固定提示句；`--json` 每次输出必含 `unofficial_api: true` 与 `disclaimer`。
- 每日节流：成功请求 ≤ 1 次（`last-success.json`）；网络尝试硬上限 3 次（`daily-attempts.json` 跨进程持久化）；429 / 5xx / 超时当日终止，不内建重试。
- 退出码新增 `session_missing`(2)、`session_expired`(2)、`browser_session_not_found`(2)、`rate_limited`(4)、`daily_attempt_limit`(4)。

### 删除

- 多账号能力及其环境变量（`备注|session` 形式）**已彻底移除**。多账号循环请求等于批量刷积分，属于合规红线；v2 只支持单账号，README / SKILL.md / AGENTS.md 中不再出现该变量。
- `--session-file` 参数：传入时返回 `config_error`(6) 并提示改用 `login`。
- v1 结果的 `client_login_required` / `session_invalid` / `safe_mode_only` 状态名，分别由 `session_missing` / `session_expired` / （移除）取代。

### 安全

- 本地凭证文件用 `os.open(..., 0o600)` **创建即 0600**（不是写完再 chmod），目录 0700；读取时权限变宽会自动收紧并告警。
- Windows 限制如实写明：`os.chmod` 只切换只读位，该文件仅受用户目录继承 ACL 保护，不等同于 0600。
- `session.json` 只存 `session`、可选 `label`、`saved_at`、可选 `expire_hint`；不存手机号、uid、cookie、验证码、原始响应或完整 Authorization 头。
- `.claude/settings.json` 新增 denylist：`Cookies`、`Login Data*`、`History`、`Web Data`、`Bookmarks`、`*.keychain*`、`Keychains/**`、`~/.ssh/**`。
- 文档明确 `LOOMY_SESSION` 会进入进程环境，可被同进程/`ps e`/调度日志捕获，仅作临时使用。

### 测试

- 82 项离线测试（本地 `http.server` mock），v1 的 31 项等价用例继续覆盖，新增：默认发请求、废弃参数兼容、`--dry-run` 零请求、退出码契约、每日尝试上限、ack 版本化、`--json` 必含字段、末行固定提示、凭证零泄露（含长度与前 4 位）、文件 0600、`from-browser` 白名单与零片段输出。
- 夹具新增硬护栏：`build_opener` 只允许 `127.0.0.1` / `localhost`，任何指向真实主机的请求直接抛 `AssertionError`，防止测试误打线上接口。

## 1.0.0 — 2026-12-11

- 首个公开版本。
- 跨客户端入口：`SKILL.md`、`AGENTS.md`、`manifest.json`。
- CLI 子命令：`status`（仅本地检测）、`checkin`（需显式同意）、`doctor`（环境自检）。
- 安全默认：不联网；`--consent-unofficial-api` 才发请求。
- 固定 HTTPS 主机、强制证书校验、拒绝跨主机重定向、单次 POST 不重放。
- 同日幂等：本地只记录日期，`--force` 可强制重试。
- 31 项离线测试，全部基于本地 mock 服务。
