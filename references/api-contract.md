# Loomy 接口事实与运行前置条件

## 事实陈述

以下内容来自第三方开源项目 [`L0NE-6/Loomy-Daily`](https://github.com/L0NE-6/Loomy-Daily)（MIT）的记录，查询日期 2026-12-11，并经本项目实测补充：

- 接口：`POST https://loomyad.xunfei.cn/api/v1/points/first-login`
- 请求体：空 JSON 对象 `{}`
- 鉴权：请求头 `token: <session>` 与 `Authorization: Bearer <session>` 同时携带
- 成功业务码：`000000`
- 鉴权失败业务码：`100002`（响应体形如 `{"code":"100002","desc":"登录已失效，请重新登录","trace_id":"...","data":{}}`）与 `020002`
- TLS：证书由 GlobalSign OV 签发，`CN=*.xunfei.cn`，链路校验正常，无需关闭校验
- session 有效期：约 14 天（社区项目登录请求使用 `expire=1209600`）
- 网页版登录入口：`https://loomy.xunfei.cn/web/login`（手机号 + 短信验证码，由用户自己在浏览器完成）
- 网页版未登录时 localStorage 仅有设备指纹 `loomy.device.fingerprint = web_fp_xxx`，说明 session 是**登录后**才写入 localStorage

**接口来自第三方项目记录，未获 Loomy 官方确认。** 它不是 Loomy 官方公开 API，也没有公开文档或服务条款背书。上述请求头、业务码与第三方脚本行为都不构成任何形式的许可证明。

## 运行前置条件

本项目在这些条件下才被认为可用（当前版本已满足）：

1. 调用方在文档与输出中如实标注"非官方接口"，并说明结果不保证。
2. session 由用户自己准备，且只有三条来源：`--session`、`LOOMY_SESSION`、`~/.config/loomy-daily-checkin/session.json`（0600）。**单账号**，无多账号循环入口。
3. session 不会被注入模型上下文、终端输出、日志、崩溃报告、测试快照或任何持久化副本；凭证泄露测试必须存在且通过。
4. HTTPS 证书校验开启、主机固定、跨主机重定向拒绝、连接与读取超时明确、写请求默认不重放。
5. 对重复处理、session 失效、429、5xx、超时与异常响应给出稳定的结果映射（见下方状态契约）。
6. 每日成功请求 ≤ 1 次，每日网络尝试 ≤ 3 次，`--force` 仅供人工使用。

任一条件不再满足时，应停用直连并回退为"引导用户使用官方客户端"。

## 浏览器读取边界（`from-browser`）

仅在用户明确要求"帮我从浏览器里取 session"时才允许执行，且必须同时满足 8 条：

1. 独立子命令，不进默认流程，不被 `checkin` 自动回退调用。
2. 只读，只认一个 origin：仅取 `loomy.xunfei.cn` 在 localStorage 中的 session 键值，不遍历该浏览器其他站点数据。
3. 白名单浏览器 + 固定路径（Chrome / Edge / Brave / Chromium 的 `Default`、`Profile 1`–`Profile 3` 下的 `Local Storage/leveldb`），不递归扫描用户目录；路径不存在返回 `browser_session_not_found`（exit 2），不猜、不搜索。
4. 不解密：不调 Keychain / DPAPI / libsecret；不读 `Cookies`、`Login Data`、`History`、`Web Data`、`Bookmarks`、`*.keychain`。浏览器若加密该记录，读不到就停，降级为手动粘贴。
5. 不写浏览器 profile。若因浏览器占用必须复制，只复制单个 localStorage 相关文件到 0600 临时文件，读完立即删除；禁止整目录复制与保留副本。
6. 输出零片段：只输出「来源浏览器 + profile 目录名 + 是否命中」。不得输出 session 任何部分，**包括长度与前 4 位**。
7. `.claude/settings.json` 内置 denylist：`Read(**/Cookies)`、`Read(**/Login Data*)`、`Read(**/History)`、`Read(**/Web Data)`、`Read(**/Bookmarks)`、`Read(**/*.keychain*)`、`Read(**/Keychains/**)`、`Read(~/.ssh/**)`。
8. 失败必须可降级：README 提供手动 F12 步骤，且不得使用含真实值的截图。

实现方式是读取 Chrome 系列浏览器 localStorage LevelDB 的明文块（`.log` / `.ldb` 字节级搜索 `loomy.xunfei.cn` 相关记录），这是文本读取而非解密。**尽力而为**：取不到就明确降级，不伪造。

## 短信登录禁用

参考项目的短信登录工具接受手机号/验证码并写入含 session 的本地结果文件。本项目不复用该流程：不在对话收集手机号或验证码，不生成 session，也不自行获取新 session。**本项目不使用第三方短信签名接口。** 用户须自己在网页版完成登录。

## 结果状态契约

| 状态 | 含义 |
|---|---|
| `checked_in` | 接口返回成功业务码，当日一次请求已完成。到账仍以官方客户端为准。 |
| `already_processed_today` | 本地当日标记命中，未发请求。 |
| `dry_run` | 预演模式，未发请求。 |
| `session_missing` | 三条来源都拿不到可用 session。 |
| `session_expired` | 服务端明确拒绝当前登录态（`020002` / `100002` / 401 / 403）。需用户重新登录，技能不自动续期。 |
| `browser_session_not_found` | `from-browser` 在白名单位置没找到。 |
| `rate_limited` | HTTP 429。当日终止。 |
| `service_rejected` | HTTP 5xx。当日终止。 |
| `daily_attempt_limit` | 当日网络尝试已达 3 次上限。 |
| `network_error` | TLS / 连接 / 超时异常，未确认结果。不重放。 |
| `unknown_result` | 无法可靠解析响应。建议到官方客户端核实。 |
| `config_error` | 参数或配置错误。 |

不得记录或展示请求头、原始响应、手机号、账号标识、session、cookie、token、验证码、异常堆栈或本机凭证文件内容。
