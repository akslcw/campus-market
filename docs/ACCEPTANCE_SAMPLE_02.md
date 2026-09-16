# 第二轮重点验收（2026-09-13）

验收人：Codex。范围为账号、商品与前端基础阶段；不是上线验收。

## 独立复跑

- 后端 `uv run --locked pytest -q`：417 passed，190 warnings，14.11 秒；使用本地 PostgreSQL 与测试 Valkey DB9。
- 前端 typecheck、build 通过；单测 29 passed（4 files）。
- 两方修复报告已审阅。前端报告的 3 项真实联调 E2E 是开发者证据，本轮未独立复跑：先修正其清理范围。

## 尚未关闭的问题

1. `core/permissions.py` 的 IsVerified 与 `web/src/stores/session.ts` 的 canTrade 对 is_staff 豁免邮箱验证。普通交易资格不应因运营身份绕过邮箱验证；管理员 MFA 引导应独立处理。
2. `tests/e2e/real/helpers.ts` 删除所有 `e2e-*@example.com` 用户，超出单次运行范围；审批辅助函数选取任意既有 staff。必须改成运行隔离的精确测试数据，禁止清理共享开发数据。
3. 邮件链接提取失败输出邮件片段，可能泄露验证令牌；真实 E2E 应明确排除 fixture 服务复用。
4. 登录请求返回后才捕获会话 generation，旧认证响应可能在 clear 后重新写入状态；这是静态审查风险，需先补失败回归用例。登出服务端失败被吞掉，不能让界面声称服务端会话已注销。
5. 真正浏览器中的管理员 MFA、审核链路尚无独立验收证据。调用 Django service 审核不能代替管理员浏览器链路。
6. 当前实际 API 与旧 draft 契约、配置端点、CI 与可复现安装仍需收口；模板遗留及 lint 问题应形成可执行质量门槛。

结论：已有修复通过重点回归，G1/G2 暂不宣布全部验收通过。继续执行 LONG_TASKS_STAGE12.md；聊天、订单、上线等后续阶段不因本轮测试通过而自动获验收。
