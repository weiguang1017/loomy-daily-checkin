# Loomy 接口事实与运行前置条件

## 事实陈述

以下内容来自第三方开源项目 [`L0NE-6/Loomy-Daily`](https://github.com/L0NE-6/Loomy-Daily)（MIT）的记录，查询日期 2026-12-11：

- 接口：`POST https://loomyad.xunfei.cn/api/v1/points/first-login`
- 请求体：空 JSON 对象 `{}`
- 鉴权：请求头 `token: <session>` 与 `Authorization: Bearer <session>` 同时携带
- 成功业务码：`000000`
- 鉴权失败业务码：`100002` 与 `020002`（表示登录已失效）
- session 有效期：约 14 天（社区项目登录请求使用 `expire=1209600`）
- 网页版登录入口：`https://loomy.xunfei.cn/web/login`（手机号 + 短信验证码，由用户自己在浏览器完成）

以上仅为第三方项目记录；本项目已确认该端点存在，未获 Loomy 官方确认。

**接口来自第三方项目记录，未获 Loomy 官方确认。** 它不是 Loomy 官方公开 API，也没有公开文档或服务条款背书。上述请求头、业务码与第三方脚本行为都不构成任何形式的许可证明。

## 运行前置条件

本项目在这些条件下才被认为可用（当前版本已满足）：

1. 调用方在文档与输出中如实标注"非官方接口"，并说明结果不保证。
2. session 由用户自己准备，按优先级来自 `--session-file`、`--session-stdin`、`--session`（不推荐）、`LOOMY_SESSION`。**单账号**，无多账号循环入口，也没有固定路径的凭证文件。
3. **本项目不获取凭证**：不读浏览器存储与 cookie、不启动子进程、不解密系统密钥库、不创建凭证文件。session 由调用方一次性传入，模块内不做任何形式的落盘或复制。
4. session 不会被注入模型上下文、终端输出、日志、崩溃报告、测试快照或任何持久化副本；凭证泄露测试必须存在且通过。
5. HTTPS 证书校验开启、主机固定且请求前校验白名单、跨主机重定向拒绝、连接与读取超时明确、写请求默认不重放。
6. 对重复处理、session 失效、429、5xx、超时与异常响应给出稳定的结果映射（见下方状态契约）。
7. 每日成功请求 ≤ 1 次，每日网络尝试 ≤ 3 次，`--force` 仅供人工使用。

任一条件不再满足时，应停用直连并回退为"引导用户使用官方客户端"。

## 为什么不做凭证获取（v3 的取舍）

v2 曾实现"浏览器引导登录 + 读取页面 localStorage"的取凭证路径。它在合规上可以自证（localStorage 是页面自身公开 API，等价于用户按 F12 复制），但在**安全检测**上无法自证：其代码形态——读取浏览器存储、取值、写盘、再把该值作为 Bearer 令牌发往远程主机——与凭证窃取工具的行为链完全同形，静态与语义引擎都会判为高风险。

因此 v3 整条移除，改为"用户给、技能用"：技能不拥有凭证，只消费一次。代价是用户首次需手动复制一次 session（约 30 秒），收益是整包不存在凭证获取能力，可审计、可复述、不依赖任何宿主特殊能力。

## 明确不做的事

- 不读 `localStorage` / `IndexedDB` / `Cookies` / `Login Data` / `History` / `Web Data` / `Bookmarks`。
- 不启动子进程、不调用外部程序、不拼接 shell 字符串。
- 不解密 Keychain / DPAPI / libsecret。
- 不下载或执行任何远程代码。
- 不做任何形式的代码混淆或编码规避。
- 不自建登录页、不代理登录页、不收集手机号与验证码。
- **本项目不使用第三方短信签名接口。**

## 结果状态契约

| 状态 | 含义 |
|---|---|
| `checked_in` | 接口返回成功业务码，当日一次请求已完成。到账仍以官方客户端为准。 |
| `already_processed_today` | 本地当日标记命中，未发请求。 |
| `dry_run` | 预演模式，未发请求。 |
| `ok` | `status` / `doctor` 的纯本地报告，未联网。 |
| `client_login_required` | 未传入可用 session（未给、或来源为空）。 |
| `session_expired` | 服务端明确拒绝当前登录态（`020002` / `100002` / 401 / 403）。需用户重新登录，技能不自动续期。 |
| `rate_limited` | HTTP 429。当日终止。 |
| `service_rejected` | HTTP 5xx。当日终止。 |
| `daily_attempt_limit` | 当日网络尝试已达 3 次上限。 |
| `network_error` | TLS / 连接 / 超时异常，未确认结果。不重放。 |
| `unknown_result` | 无法可靠解析响应。建议到官方客户端核实。 |
| `config_error` | 参数或配置错误。 |

不得记录或展示请求头、原始响应、手机号、账号标识、session、cookie、token、验证码、异常堆栈或本机凭证文件内容。

## 本地写入清单

技能只写这三个文件，且都不含凭证：

| 路径 | 内容 |
|---|---|
| `~/.config/loomy-daily-checkin/ack.json` | `disclaimer_version` + `acknowledged_at` |
| `~/.cache/loomy-daily-checkin/last-success.json` | 一个日期 |
| `~/.cache/loomy-daily-checkin/daily-attempts.json` | 日期 + 尝试次数 |
