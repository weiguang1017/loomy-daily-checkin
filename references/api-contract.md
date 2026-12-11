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
2. session 由用户自己准备，来源按优先级为 `--session-file`、`--session-stdin`、`--session`（不推荐）、`LOOMY_SESSION`、`~/.config/loomy-daily-checkin/session.json`（0600）。**单账号**，无多账号循环入口。
3. session 不会被注入模型上下文、终端输出、日志、崩溃报告、测试快照或任何持久化副本；凭证泄露测试必须存在且通过。
4. HTTPS 证书校验开启、主机固定、跨主机重定向拒绝、连接与读取超时明确、写请求默认不重放。
5. 对重复处理、session 失效、429、5xx、超时与异常响应给出稳定的结果映射（见下方状态契约）。
6. 每日成功请求 ≤ 1 次，每日网络尝试 ≤ 3 次，`--force` 仅供人工使用。

任一条件不再满足时，应停用直连并回退为"引导用户使用官方客户端"。

## 浏览器引导登录（`login`）的边界

`login` 由用户显式要求才可执行，且必须同时满足 9 条：

1. 只按**已知 key 名**精确读取该 origin 下的 session 值；禁止遍历 localStorage 输出全部内容；诊断时最多输出 key **名**列表，永不输出任何 value（含长度、前 4 位、hash）。
2. 只读取本次自己打开的页面；不读用户已有的其他标签页 / 其他 profile / 其他浏览器实例；不跨 origin。
3. 只在**用户确认登录成功后**读：打开官方登录页 → 提示用户自行登录 → 用户显式确认（交互终端按回车，或用户明确说已登录后加 `--confirm-login-done`）后才取值。不轮询猜登录状态、不检测输入框内容。
4. 不读取登录表单任何字段：手机号框、验证码框、提交按钮的值一律不读、不填、不提交、不缓存。
5. 不得自建登录页面或代理页面：禁止起本地 HTTP 服务、弹自绘表单、套壳页收集凭证。
6. session 不得进入 stdout / stderr / `--json` / 日志 / CHANGELOG / 测试快照；落盘即 0600；首次落盘打印 3 行明文凭证警告。
7. key 名未知或取不到 → `session_key_not_found`（exit 2），并给出手动复制指引。不遍历、不猜测、不试探。
8. `login` 不发签到请求：只提取 + 落盘 + 提示下一步。避免一个命令两次请求。
9. `login` 不得被自动调用；`checkin` 无 session 时不得自动串 `login`，只返回 `client_login_required`。

**cookie 禁令照旧成立。** 宿主对通过 CDP 读取 cookie 的调用设有安全闸门（会报 `Reading cookies is not allowed`）。本项目遵守该策略，不以任何方式绕过：不换 CDP 域、不 hook 页面 fetch/XHR/WebSocket 截头、不读磁盘 cookie 库、不解 Keychain / DPAPI / libsecret、不读 `Login Data` / `History` / `Web Data` / `Bookmarks`。

读取页面自身 localStorage 的合法性说明：localStorage 是页面自身 JS 的公开读写 API，值是站点自己写进去的登录态；`page.evaluate` 读它等价于用户按 F12 在控制台复制该值。没有解密、没有触碰密钥库、没有突破权限位。

**宿主能力差异（M13）**：`login` 只在宿主提供页面自动化（`ego-browser`）时可用。无此能力的宿主（Codex CLI / Cursor / Gemini CLI 等）必须降级到 `save-session --session-file`；此时 `login` 返回 `login_flow_unavailable`（exit 2）。


## 短信登录禁用

参考项目的短信登录工具接受手机号/验证码并写入含 session 的本地结果文件。本项目不复用该流程：不在对话收集手机号或验证码，不生成 session，也不做短信自动登录。本技能只在**用户自己完成登录之后**，按用户显式要求读取页面里已有的登录态。**本项目不使用第三方短信签名接口。**

## 结果状态契约

| 状态 | 含义 |
|---|---|
| `checked_in` | 接口返回成功业务码，当日一次请求已完成。到账仍以官方客户端为准。 |
| `already_processed_today` | 本地当日标记命中，未发请求。 |
| `dry_run` | 预演模式，未发请求。 |
| `client_login_required` | 五个来源都拿不到可用 session。 |
| `session_expired` | 服务端明确拒绝当前登录态（`020002` / `100002` / 401 / 403）。需用户重新登录，技能不自动续期。 |
| `session_key_not_found` | `login` 在页面 localStorage 里找不到登录态字段（只回报 key 名，不含值）。 |
| `login_flow_unavailable` | 宿主没有页面自动化能力，`login` 不可用；降级到 `save-session`。 |
| `rate_limited` | HTTP 429。当日终止。 |
| `service_rejected` | HTTP 5xx。当日终止。 |
| `daily_attempt_limit` | 当日网络尝试已达 3 次上限。 |
| `network_error` | TLS / 连接 / 超时异常，未确认结果。不重放。 |
| `unknown_result` | 无法可靠解析响应。建议到官方客户端核实。 |
| `config_error` | 参数或配置错误。 |

不得记录或展示请求头、原始响应、手机号、账号标识、session、cookie、token、验证码、异常堆栈或本机凭证文件内容。
