# Changelog

## 3.0.0 — 2026-12-11（2026-12-12 修正 frontmatter）

> **2026-12-12 修正**：首次提交被平台以「SKILL.md frontmatter 无法解析（yaml: line 7: mapping values are not allowed in this context）」驳回。根因是 `description_en` 未加引号的值里含 `itself: no browser...` 这个「冒号+空格」，被 YAML 解析成新映射键。已给三条 description 加双引号，并用真实 YAML 解析器验证 10 个字段全部可解析；新增 `tests/test_frontmatter.py`（纯标准库，4 项）作为回归防护，防止字段缺失或同类语法错误再次发生。测试 90 → 94 项全绿。功能与版本号不变，仅修正可解析性。

**BREAKING：移除全部"获取凭证"能力。** 技能不再读取浏览器登录数据、不启动子进程、不保存凭证文件；session 只从用户自己给的文件 / stdin / 环境变量读一次。

起因：v2.0.0 提审被平台以「文件安全等级较低，未通过基础安全检测」驳回。根因是浏览器引导登录链路的代码形态——读取浏览器存储 → 取值 → 写盘 → 作为 Bearer 令牌发往远程主机——与凭证窃取工具的行为链同形，静态与语义引擎都会判为高风险。该能力整体移除，不再以任何形式存在。

### 移除

- `login` 子命令（浏览器引导登录）与 `scripts/browser_login.js` 全部删除。
- `save-session` 子命令删除：技能不再创建任何凭证文件。
- `session.json` 固定路径来源删除；技能不再读写 `~/.config/loomy-daily-checkin/session.json`。
- `subprocess` / `tempfile` / `getpass` 依赖移除，代码中不再有任何子进程调用。
- 相关状态码移除：`session_saved`、`session_key_not_found`、`login_flow_unavailable`、`login_confirmation_required`、`session_missing`（别名）。
- `--session-key` / `--confirm-login-done` / `--label` 参数移除。

### 变更

- session 来源收敛为四条：`--session-file` → `--session-stdin` → `--session` → `LOOMY_SESSION`；没有第五个固定路径。
- `status` 措辞由「已保存」改为「已提供」，不再暗示技能拥有凭证。
- 免责声明版本升至 2（第 3 条改为陈述"不读取浏览器登录数据、不保存任何凭证，仅发送给单一主机"）。
- `manifest.json` safety 段改为如实陈述：`obtains_credentials` / `stores_credentials_locally` / `writes_credential_files` / `reads_browser_storage` / `spawns_processes` / `executes_shell_commands` / `downloads_remote_code` / `obfuscates_code` 全部为 `false`，并新增 `writes_only` 白名单。
- `.claude/settings.json` 的 allow 收敛为 3 个子命令；deny 增加 `*session*.txt`。

### 保留（v2 已验证的部分不变）

- 默认发送每日一次请求；`--consent-unofficial-api` 仍为 accepted-no-op。
- 固定主机 + 强制 TLS + 请求前主机白名单（非白名单主机在建立 socket 之前抛错）+ 跨主机重定向拒绝 + 15 秒超时 + 64 KB 响应上限。
- 每日成功 ≤ 1 次、网络尝试 ≤ 3 次；429/5xx/超时当日终止不重试。
- 输出零凭证（含长度与前 4 位）；`--json` 恒含 `unofficial_api: true` 与 `disclaimer`。

### 测试

- 120 项 → **90 项**：删除 login / save-session 相关 30 项，新增"技能不写任何凭证文件"断言。
- 测试夹具新增硬护栏，确保测试套件任何时候都不会访问真实接口。

---

## 2.0.0 — 2026-12-11

**BREAKING：默认发送网络请求。** `checkin` 不再需要任何同意开关，直接发送每日一次请求。

### 默认行为变更

- `checkin` 默认发送每日一次首登请求（v1 是"默认只做本地检查、不联网"）。
- `--consent-unofficial-api` 保留为**接受即忽略的废弃参数**，仅为让用户已配好的定时任务不因 `unrecognized arguments` 静默失败；`--help` 已标注废弃。
- 删除 v1 里并不存在的凭证路径假设（客户端 `Application Support` 下的会话文件等）。那些路径基于未经核实的假设，实际不存在，导致 v1 永远拿不到凭证、永远只输出安全模式。v2 不再读取任何客户端凭证文件。

### 新增

- 图标素材 `assets/icon.png`（512×512）与 1024×1024 母版：原创几何图形（日历卡片 + 圆环对勾），不含任何品牌标识、界面截图或文字，供上架头像使用。

- `login` 子命令（**浏览器引导登录**）：用宿主的页面自动化能力（ego-browser）打开官方网页版登录页，**用户自己在浏览器里输入手机号与验证码**，用户显式确认后才读取**该页面自身** localStorage 中指定键的值并落盘 0600。只按已知 key 名精确取值；key 名未知时只输出 key **名**列表并返回 `session_key_not_found`，不遍历、不猜；不读 cookie、不碰登录表单、不轮询登录态、不自建页面、不发签到请求、不被自动调用。
- `save-session` 子命令（**通用路径**）：从 `--session-file` / stdin 读取用户已有的裸 session 并落盘 0600，供无页面自动化能力的宿主使用。v2.0.0 **不包含浏览器自动提取**：登录态一律由用户经 `login`（引导登录）或 `--session-file` / `save-session` 提供。
- `--session-file` / `--session-stdin` 作为推荐来源；`--session <值>` 保留但标注"明文会进入 shell 历史与进程列表，仅临时测试用"。
- `--dry-run`：预演，不发请求，exit 0。
- 免责声明机制：首次运行展示 4 行完整声明并写 `ack.json`（只存 `disclaimer_version`、`acknowledged_at`）；`DISCLAIMER_VERSION` 变更后旧 ack 自动失效重展示。
- 人类可读输出末行固定提示句；`--json` 每次输出必含 `unofficial_api: true` 与 `disclaimer`。
- 每日节流：成功请求 ≤ 1 次（`last-success.json`）；网络尝试硬上限 3 次（`daily-attempts.json` 跨进程持久化）；429 / 5xx / 超时当日终止，不内建重试。
- 退出码新增 `client_login_required`(2)、`session_expired`(2)、`session_key_not_found`(2)、`login_flow_unavailable`(2)、`login_confirmation_required`(2)、`rate_limited`(4)、`daily_attempt_limit`(4)。（`session_missing` 保留为同义别名。）
- 资源回收：`login` 的 `close` / `read` 相位结束调用 `space.finish({ keep: [] })`，不再每跑一次残留一个 ego 任务空间；`open` 相位故意不回收（页面要留给用户登录），中断留下的空间记在 `pending-login.json`（只含随机运行时 id 与时间），下次运行时自动回收。

### 删除

- 多账号能力及其环境变量（`备注|session` 形式）**已彻底移除**。多账号循环请求等于批量刷积分，属于合规红线；v2 只支持单账号，README / SKILL.md / AGENTS.md 中不再出现该变量。
- 早期设计里的「读浏览器 LevelDB 磁盘文件提取 session」方案**整体删除**：读浏览器 profile 取登录态在形态上接近凭证窃取，风险等级最高。改为 `login` 浏览器引导流 + `save-session` 通用路径；v2.0.0 不含任何浏览器 profile 读取。
- v1 的 `session_invalid` / `safe_mode_only` 状态名同样移除，由 `session_expired` 与默认发请求取代。

### 安全

- 本地凭证文件用 `os.open(..., 0o600)` **创建即 0600**（不是写完再 chmod），目录 0700；读取时权限变宽会自动收紧并告警。
- Windows 限制如实写明：`os.chmod` 只切换只读位，该文件仅受用户目录继承 ACL 保护，不等同于 0600。
- `session.json` 只存 `session`、可选 `label`、`saved_at`、可选 `expire_hint`；不存手机号、uid、cookie、验证码、原始响应或完整 Authorization 头。
- `.claude/settings.json` 新增 denylist：`Cookies`、`Login Data*`、`History`、`Web Data`、`Bookmarks`、`*.keychain*`、`Keychains/**`、`~/.ssh/**`。
- 文档明确 `LOOMY_SESSION` 与 `--session` 会分别进入进程环境 / shell 历史，仅作临时使用。
- **遵守宿主安全策略，不获取 cookie**：宿主对 CDP 读 cookie 有安全闸门，本项目不换 CDP 域、不 hook 页面 fetch/XHR/WebSocket、不读磁盘 cookie 库、不解 Keychain / DPAPI / libsecret（新增条款）。
- **禁止自建登录页 / 代理页 / 表单收集凭证**（新增条款，M14）。
- **M13 依赖如实声明**：`login` 仅在宿主提供页面自动化时可用；无能力的宿主（Codex CLI / Cursor / Gemini CLI）必须降级到 `save-session`，`login` 返回 `login_flow_unavailable`。不假装跨宿主都支持（新增条款）。

### 修正

- `--json` 只保留一个尝试计数 `attempts_today`：此前 `checkin` 同时输出发请求前的 `daily_attempts_today` 与发请求后的 `attempts_today`，两个值差 1，集成方按前者判断会永久少算一次。`status` 也统一用同一个字段名。
- 非交互终端下的 `login` 改用专用状态 `login_confirmation_required`（exit 2），不再报 `config_error`(6)：后者会被宿主理解成「参数写错」，诱发改参数反复重试；`config_error` 只保留给真正的参数/配置错误。
- `status` 不再把「存了个形状像 session 的值」说成「登录态：可用」，改为「已保存（有效性未验证）」并说明只有 `checkin` 返回 `checked_in` 才算生效；`--json` 增加 `session_validity`（`unverified` / `none`）。
- `--session-stdin` 的说明改为如实：管道传入不进 shell 历史，终端手打仍会被终端回显；真正不回显的方式是 `save-session` 不带参数（`getpass`）。
- `save-session` 无参数且非 TTY 时不再隐式读取 stdin（此前管道里残留的任何文本都会被当成 session 存下并报 `session_saved`）；`_from_session_file` 增加属主校验。
- `scripts/loomy_checkin.py`、`bin/run.py` 加可执行位，与 SKILL.md「可直接执行」的表述一致。
- README 三条配置路径按可靠性重排：手动复制 + `save-session` 放第一（唯一全程实测跑通），`login` 第二并写明「依赖登录态写在 localStorage」这一无法事先确认的前提，`--session-file` 第三；`login --session-key` 示例不再写死键名。

### 测试

- 120 项离线测试（本地 `http.server` mock + 假 `ego-browser`），v1 的 31 项等价用例继续覆盖，新增：默认发请求、废弃参数兼容、`--dry-run` 零请求、退出码契约、每日尝试上限、单一 `attempts_today` 且与本地账本一致、ack 版本化、`--json` 必含字段、末行固定提示、凭证零泄露（含长度与前 4 位）、文件 0600、`login` 四种结局、`save-session` 全路径（含无参数不读 stdin）、`login` 不发签到请求、页面脚本零 cookie 调用、任务空间回收与中断后回收、`status` 不声称 session 可用。
- 测试夹具新增硬护栏，确保测试套件任何时候都不会访问真实接口；`ego-browser` 由假脚本替代，测试不打开任何真实浏览器。

## 1.0.0 — 2026-12-11

- 首个公开版本。
- 跨客户端入口：`SKILL.md`、`AGENTS.md`、`manifest.json`。
- CLI 子命令：`status`（仅本地检测）、`checkin`（需显式同意）、`doctor`（环境自检）。
- 安全默认：不联网；`--consent-unofficial-api` 才发请求。
- 固定 HTTPS 主机、强制证书校验、拒绝跨主机重定向、单次 POST 不重放。
- 同日幂等：本地只记录日期，`--force` 可强制重试。
- 31 项离线测试，全部基于本地 mock 服务。
