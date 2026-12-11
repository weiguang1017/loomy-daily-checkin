# Changelog

## 1.0.0 — 2026-12-11

- 首个公开版本。
- 跨客户端入口：`SKILL.md`（Skill 协议）、`AGENTS.md`（通用 Agent）、`manifest.json`（机器可读元数据）。
- CLI 子命令：`status`（仅本地检测）、`checkin`（需显式同意）、`doctor`（环境自检）。
- 安全默认：不联网；`--consent-unofficial-api` 才发请求。
- 固定 HTTPS 主机、强制证书校验、拒绝跨主机重定向、单次 POST 不重放。
- 同日幂等：本地只记录日期，`--force` 可强制重试。
- 31 项离线测试，全部基于本地 mock 服务。
