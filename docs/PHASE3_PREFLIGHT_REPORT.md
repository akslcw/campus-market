# 阶段 3 起飞前检查报告（S3-00 交付文档三）

日期：2026-09-15。执行者：OpenCode。本份是 S3-00 的收口结论：完成项、差异/待裁决清单、
证据路径、建议先后顺序与可并行项。**不下放行结论**——是否按候选契约开工、门禁是否通过，
由 Codex 裁决。配套候选文档：`CONTRACT_V1_CANDIDATE.md`（账号/商品）、
`PHASE3_CONTRACT_CANDIDATE.md`（聊天/预约成交/通知评价 + 可执行拆分）。

---

## 1. 完成项

- 已只读核对 `REQUIREMENTS`/`DOMAIN_DESIGN`/`DESIGN_REVIEW`/`IMPLEMENTATION_CONTRACT`/
  `API_IMPLEMENTATION_V1`/`ACCEPTANCE_MATRIX`/`TASKS`/收尾验收，并核对 `api/` 实际代码
  （users/listings/uploads/core 四模块 + config 设置与路由），未回读全仓、未跑测试。
- 产出三个文档（本份 + 两份候选契约）。
- 确认当前实现边界：账号/商品已实现；聊天、预约成交、通知评价、举报、拉黑接口、注销、
  WebSocket、业务 API 限流均未实现（订单/消息/评价/举报/通知模块在 `api/` 中不存在）。
- 确认阶段 3 集成接缝已就绪：`listings/slots.py`（`CAMPUS_ORDERS_APP`→`orders.Order` 需暴露
  `listing`+`holds_slot`）、`uploads/references.py`（自动发现 FK 引用保护）、
  `core/clock.py`/`core/locking.py`（权威时钟与行锁可直接复用）。

---

## 2. 差异 / 待裁决清单

### 2.1 账号/商品（旧草案 vs 实现，详见 CONTRACT_V1_CANDIDATE §6）

采纳方向已建议，待 Codex 冻结：`session` 增 `state/email_verified`；`uploads` 元数据不带 `url`；
`config` 增 `max_images_per_listing`；新增 `off-shelf`、`ops_hidden`、`clock_timestamp`、锁序前置
用户行、`condition` 五值枚举。`profile/deactivate` 归阶段 4。

### 2.2 阶段 3（详见 PHASE3_CONTRACT_CANDIDATE §H，共 5 项）

1. DOMAIN_DESIGN 的 D-1/D-13/D-14/D-18/D-19 是否全采纳为契约（建议全采）。
2. 卖家"拒绝预约"是否单设端点（建议：用卖家 cancel REQUESTED 表达，不新增 `reject`）。
3. 消息分页 `after/before` 替代草案 `?page=`（D-4，建议采纳）。
4. 稳定错误码全集冻结（15 个新码清单已在 §H-4）。
5. 保留期/幂等键保留期数值（INV-8，运营决策；建议幂等默认 24h）。

### 2.3 维持独立的未验证项（不归本批，不因本批变化）

WebKit 无通过证据、远端 CI 从未执行、真机 Safari 未记录——维持原状，单列，不假称通过。

---

## 3. 证据路径（已采信，不重跑）

| 对象 | 路径 |
| --- | --- |
| 账号/商品接口实测 | `docs/API_IMPLEMENTATION_V1.md`（18 路径 schema + 真实 HTTP 状态码/载荷/错误） |
| 权限矩阵 | `api/campus_market_api/core/tests/test_permission_matrix.py` |
| 商品状态机/可见性/槽位 | `api/campus_market_api/listings/tests/`（api/views、services、visibility、slots） |
| 上传与引用保护 | `api/campus_market_api/uploads/tests/` |
| 后端整体证据 | `docs/BACKEND_STAGE12_REPORT.md`（509 测试 + 42 HTTP 断言）、`docs/STAGE12_CLOSURE_REPORT.md` |
| 前端整体证据 | `docs/FRONTEND_STAGE12_REPORT.md`（typecheck/32 单测/10 fixture/15 真实浏览器） |
| 收尾补修验收 | `docs/ACCEPTANCE_SAMPLE_04.md`（Codex 采信，27 passed 诊断/上下文） |

前端现状：`web/src/router/index.ts` 已有 `/messages`、`/messages/:id`、`/orders`、`/orders/:id`、
`/notifications` 占位路由（仅 `requiresAuth`），对应占位视图在 `web/src/views/*PlaceholderView.vue`。

---

## 4. 建议先后顺序

1. Codex 冻结 §2.2 五项（尤其 D-1/D-13/D-14/D-18/D-19 与错误码全集）——S3-02 前至少冻结
   幂等与订单状态边界。
2. S3-01（T01→T02→T03）：持久会话/消息 → Channels 实时 → 聊 UI。前置：引入 `channels`+
   `channels-redis` 并登记版本/兼容证据（PHASE3_CONTRACT_CANDIDATE §I）。
3. S3-02（T04→T05→T06）：订单+幂等+独占+到期/确认/冻结 + 订单 UI。前置：S3-01 中已定的会话
   模型不变。
4. S3-03（T07→T08）：通知/邮件重试 + 评价，依赖 S3-02 的订单状态与事件。
5. S3-04（T09/G3 收口）：Codex 定向复查，开发者提供证据。

依赖链仅两条硬依赖：S3-02 依赖 S3-01（会话接单由商品详情入口触发、拉黑判定复用）；
S3-03 依赖 S3-02（通知/评价基于订单事件）。

---

## 5. 可并行项

- **S3-01 的 T01（模型/服务/API）与 S3-02 的 T04（订单模型/约束/幂等表）可并行**：两者都只
  依赖 `uploads`/`users`/`listings` 已冻结接口，交集仅在"order 创建时从会话/商品发起"的两处
  接缝，先定好字段再并行无冲突。
- S3-03 的通知（T07）与 S3-01 的 WS 推送可并行设计 outbox 负载（两者都消费同一
  `OutboxEvent`，约定 `event_type` 枚举即可）。
- 前端 T03/T06/T07 占位视图可并行替换其骨架，联调需等对应后端接口通过小范围验收。
- 不可并行：T05（到期/冻结）依赖 T04 状态机；T06 联调依赖 T05；T08 评价依赖订单完成态。

---

## 6. 常规技术选择（直接建议，不反问用户）

- 实时采用 Channels + `channels-redis`（复用 Valkey），WS 认证走 Django session，不引入 token。
- 消息时序用会话内单调 `seq` + 键集分页；订单幂等用 `core.IdempotencyKey`（`UNIQUE(user,scope,key)`）。
- 后台任务沿用现有 Celery + django-celery-beat 与 Valkey（`config/celery_app.py` 已就绪）。
- 上述均为既有技术栈内选择，无需用户逐项批准；仅"具体保留期数值"属运营决策，留待上线前。

---

## 7. 本份未做 / 边界

只做读取、核对与写文档。未新建/修改任何应用代码、未跑测试、未清理数据、未改模型配置、
未 Git 提交/推送、未联系 Claude。未自行标记 G0/G1/G2/G3 或阶段门禁通过。