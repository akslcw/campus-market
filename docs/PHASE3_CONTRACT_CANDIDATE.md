# 阶段 3 候选契约：聊天 / 预约成交 / 通知评价（S3-00 交付文档二）

日期：2026-09-15。执行者：OpenCode（S3-00）。本文产出**可直接开工的阶段 3 输入**：
候选接口契约（Part B/C）、可执行拆分（Part E）、幂等与并发硬规（Part F）、阶段 4 最小依赖
（Part G）。已采信的领域规则均来自 `docs/DOMAIN_DESIGN.md`（v3 修订后稿，Codex 已裁决），
本文**不私改需求**，只把它们落到端点/字段/错误/事件/拆分。凡与旧草案
`IMPLEMENTATION_CONTRACT.md` 冲突之处沿 DOMAIN_DESIGN，并在 Part H 汇总待 Codex 冻结项。

**状态**：S3-01 已批准（Codex 2026-09-15），按 `docs/PHASE3_DECISIONS.md` 修正后即实施；S3-02/03 仍未放行。本文件含修订记录，凡与裁决冲突处以裁决为准。

## 修订记录（S3-01 派单同步）

1. 消息分页冻结为 `after/before/limit` 键集，互斥、正整数范围+上限；响应字段冻结为
   `items`/`has_more`/`first_seq`/`last_seq`（空页游标为 null）。消息请求与响应统一 `text`
   （内部 `body` 可映射），返回 `id`/`seq`/`client_id`/`sender_id`/`text`/`attachment`/`created_at`。
2. 非成员读会话/消息/附件统一 `not_found` 404；交易发送资格=已验证+`ACTIVE`（双方 ACTIVE），
   **普通 staff 不豁免**。拉黑原因不暴露：新消息/新会话拒绝统一 `interaction_unavailable` 403，
   不返回 `BLOCKED_BY_USER` 或具体哪方拉黑。
3. 会话首次创建要求商品当前**可公开联系**、非本人；记录独立商品快照；封面经历史资源授权，
   不读卖家当前私有商品/原始存储路径/邮箱。已存在会话按自身成员资格保留历史。
4. `client_id` 隔离按（会话+发送者）；同键同内容回放，同键异内容 `409 message_client_id_reused`；
   **权限先于回放**。文字空白、长度、CHAT 绑定归属、跨会话复用在服务端校验；已读 `message_id`
   必须属于当前会话，游标不倒退。
5. WebSocket=Channels 会话认证 + 严格 Origin；组身份服务端确定；只推资源 ID/序号提示，不推正文；
   退出/封禁后既有连接及时撤权（非仅握手检查），补确定性撤权测试与时限说明。
6. 消息与 outbox 同事务；S3-01 即实现投递/重试链路（on_commit 仅唤醒；失败与进程重启可补投）；
   前端仍以 REST 补取权威。本批不实现通知中心与订单，不按 24h 删除幂等键。
7. 新错误码小写、每码唯一 HTTP 状态；S3-01 先固化自身错误表。

---

## 0. 规则基线

阶段 3 直接承继 DOMAIN_DESIGN §4.4–§4.5、§6、§8–§11、§13（`messaging`/`orders`/
`notifications` 模块；订单状态机与约束、行锁、幂等、事件、键集分页）。下列已裁决结论为
本契约的强制前提，实现不得回退：

1. 独占槽位 = 持久化布尔 `holds_slot`，唯一索引 `UNIQUE(listing_id) WHERE holds_slot`
   （INV-1/INV-2，D-1）。
2. 复用 Channels 成熟实现做实时，**不自制认证与消息传输协议**；WS 仅提示，重连以 REST 为
   权威（契约 §Rules、C-11）。当前 `api/` **尚未引入 `channels`/`channels-redis` 依赖**
   （`pyproject.toml` 无；仅有 `daphne` 与拒绝式 `config/websocket.py` 占位），归属 S3-01/T02。
3. `order` 幂等动作必需 `Idempotency-Key`（缺失 400）；消息用 `client_id` 不叠加 key。
4. 时钟 = 获锁后 `clock_timestamp()`（`core/clock.py` 已就绪）。

---

## A. 消息 / 会话候选契约（S3-01，T01–T03）

### A.1 模型（`messaging`，对应 DOMAIN_DESIGN §4.4）

| 模型 | 关键字段 / 约束 |
| --- | --- |
| `Conversation` | `id`(uuid), `listing_id`(FK), `buyer_id`, `seller_id`; **`UNIQUE(buyer_id, listing_id)`**; `next_seq` bigint DEFAULT 1 `CHECK(>=1)` |
| `ConversationMember` | `conversation_id` + `user_id`; **`UNIQUE(conversation_id, user_id)`**（同时是 Message 复合外键目标）; `last_read_seq` bigint DEFAULT 0 `CHECK(>=0)`，服务层单调不减 |
| `Message` | `id`(uuid), `conversation_id`, `seq` bigint **`UNIQUE(conversation_id, seq)`**, `client_id`(uuid), `sender_id`, `body`(text, 可空), `attachment_id`(FK Upload kind=CHAT, 可空, **ON DELETE RESTRICT**), `created_at`; 幂等 **`UNIQUE(conversation_id, sender_id, client_id)`**; 复合外键 `(conversation_id, sender_id) → conversation_members` 保证发送者必是成员; `CHECK body/attachment 至少其一非空` |

迁移要点：`fk_messages_sender_is_member` 复合外键要求目标 `conversation_members` 上存在
对应 `UNIQUE`（A.1 已列），迁移顺序 = Conversation → ConversationMember（带 client_id 无关）
→ Message。

### A.2 端点

| 端点 | 方法 | 效果 | 权限 |
| --- | --- | --- | --- |
| `GET /api/v1/conversations/` | 分页 | 会话列表（含 `unread_count`、`last_message`、`listing:{id,title,cover}`、`other_user:{id,nickname}`） | 已登录+ACTIVE |
| `POST /api/v1/conversations/` | `{listing:id}` | 幂等（按 buyer+listing）；返回 Conversation | 已验证+ACTIVE，非本人商品、未被拉黑 |
| `GET /api/v1/conversations/{id}/messages/` | `?after=&before=&limit=` | 键集分页，恒升序 | 成员 |
| `POST /api/v1/conversations/{id}/messages/` | `{client_id:uuid, text?, attachment?:uploadId}` | 建消息（幂等） | 成员+ACTIVE+未被拉黑 |
| `POST /api/v1/conversations/{id}/read/` | `{message_id}` | 推 `last_read_seq=GREATEST(...)` | 成员 |

### A.3 键集分页（DOMAIN_DESIGN §13，替代草案 `?page=`）

三模式互斥：`after` 与 `before` 同给 → `400 invalid_cursor`；`limit` 正整数且有服务端上限
（越界拒绝或钳制，S3-01 采用**拒绝**：非法为正 0/负/超限 → `400 invalid_cursor`）。响应
字段冻结为 `{items, has_more, first_seq, last_seq}`，`items` 恒按 `seq` 升序；空页
`first_seq`/`last_seq` 为 `null`。

| 模式 | 参数 | 语义 |
| --- | --- | --- |
| 最近页（初始） | 无游标 | `ORDER BY seq DESC LIMIT N` 后反转 |
| 增量补取 | `after=<seq>` | `WHERE seq > after ORDER BY seq ASC LIMIT N` |
| 向上翻页 | `before=<seq>` | `WHERE seq < before ORDER BY seq DESC LIMIT N` 后反转 |

### A.4 幂等（`client_id`）

- 命中 `UNIQUE(conversation_id, sender_id, client_id)` 时，**先校验 `sender_id == request.user`
  且该会话属于调用者**；不同发送者同 `client_id` 绝不返回他人消息（D-14）。
- 同键同 body/attachment → 返回已存在消息；同键异内容 → `409 MESSAGE_CLIENT_ID_REUSED`。

### A.5 WebSocket（T02，引入 Channels）

- `GET /ws/notifications/`：session 认证；事件 `{type: message|order|notification, …}`。
- 认证复用 Django session（`AuthMiddlewareStack`），**不得**用自制 token。
- 跨账号订阅禁止：入组键绑定到当前 user + 会话成员资格，退出/封禁后旧连接撤权（AC-11/AC-14）。
- 客户端断线重连后以 REST 重拉权威（A.2 增量补取）。服务器只推提示，不推正文。

### A.6 事件（outbox → 投递，见 §F.4）

| 事件 | 触发 | 消费 |
| --- | --- | --- |
| `message.created` | 消息入库 | WS 推提示、未读计数、通知 |

### A.7 错误（S3-01 冻结表，每码唯一 HTTP 状态）

| code | HTTP | 语义 |
| --- | --- | --- |
| `not_found` | 404 | 非成员读会话/消息/附件，或资源不存在（同一答案） |
| `not_authenticated` | 403 | 无会话 |
| `email_not_verified` | 403 | 发送/发起会话缺验证 |
| `account_not_active` | 403 | 发送方或对方非 ACTIVE |
| `interaction_unavailable` | 403 | 拉黑（任一方），或不能建立联系；**不含**哪方拉黑 |
| `listing_not_contactable` | 400 | 商品非 ON_SALE/RESERVED，或联系自己发布的商品 |
| `message_client_id_reused` | 409 | 同 client_id 异内容 |
| `invalid_cursor` | 400 | after/before 同给、limit 非法、游标非正整数 |
| `invalid_message` | 400 | 正文与附件均空 / 正文空白 |
| `invalid_attachment` | 400 | 附件非本人 / kind 非 CHAT / 已绑他处 / 跨会话复用 |
| `validation_error` | 400 | 字段错误（如正文超长，`fields` 携带） |

---

## B. 预约 / 订单候选契约（S3-02，T04–T06）

### B.1 模型（`orders`，对应 DOMAIN_DESIGN §4.5，约束为四条双向 CHECK + 槽位唯一）

`Order`：`id`(uuid), `listing_id`(FK), `buyer_id`/`seller_id`(**`CHECK(buyer_id<>seller_id)`),
`status`(**七态**), **`holds_slot`(bool)**（INV-1/INV-2 唯一载体）, **`frozen_from_status`**
(可空, 来源∈{REQUESTED,RESERVED,AWAITING_CONFIRMATION}), `price_cents`(快照), `title_snapshot`,
`cover_upload_id`(FK Upload, **ON DELETE RESTRICT**), `meeting_at`/`meeting_place`/`note`,
`buyer_confirmed_at`/`seller_confirmed_at`(只由双方本人写, 运营/系统不补),
**`first_confirmed_at`**(48h 起点, 必为真实确认时间), **`completion_kind`**∈{MUTUAL,
ADMIN_ADJUDICATED}(非空 ⇔ COMPLETED), `expires_at`(按状态), `closed_at`。

数据库必建（对应返工 A/B/C/D/E，全部落地为约束，不靠约定）：

1. `uq_orders_active_slot`：`UNIQUE(listing_id) WHERE holds_slot`。
2. `ck_orders_slot_status`：`RESERVED/AWAITING_CONFIRMATION ⇒ holds_slot`；
   `FROZEN ⇒ holds_slot = (frozen_from_status <> 'REQUESTED')`；其余非持槽。
3. `ck_orders_frozen_origin`：`(status=FROZEN)=(frozen_from_status IS NOT NULL)` + 来源值域。
4. `ck_orders_first_confirm`：确认时间只在进入确认流程/已完成/有历史的状态存在（CANCELLED
   允许保留 0/1 次真实确认，返工 A）。
5. `ck_orders_confirm_coherent`：`first_confirmed_at = LEAST(b,s)`；`ADMIN_ADJUDICATED ⇒ 恰 1 次
   真实确认`；各状态允许的"历史确认次数"显式枚举（返工 A/E）。
6. `uq_orders_review_author`（Review 表）：`UNIQUE(order_id, author_id)`；`CHECK(rating 1..5)`。

### B.2 状态机（七态，真值表见 DOMAIN_DESIGN §6.1/6.2）

`REQUESTED → RESERVED(卖家接受, 获槽) → AWAITING_CONFIRMATION(一方首次确认) → COMPLETED
(另一方确认 or 运营裁决)`；`REQUESTED/RESERVED` 可取消/到期；`FROZEN` 由举报/48h/封禁连带，
来源决定是否继续持槽；终态 `COMPLETED/CANCELLED/EXPIRED` 不可复活。

关键边界（§F 展开）：

- `REQUESTED + 24h` 到期；`RESERVED + meeting_at + 24h` 到期（仅无人确认时）；
  `AWAITING_CONFIRMATION + first_confirmed_at + 48h → FROZEN`（不取消、不自动成交）。
- 首次真实确认后 **48h 升级冻结**，不自动成交（裁决 4）。
- 首次确认后禁取消（无此转移）。

### B.3 端点（草案 §22 沿袭，按 DOMAIN_DESIGN 补拒绝/取消语义）

| 端点 | 方法 | 效果 | 权限/守卫 |
| --- | --- | --- | --- |
| `GET /api/v1/orders/` | 分页 | 本人作为 buyer 或 seller 的订单列表 | 已登录+ACTIVE |
| `POST /api/v1/orders/` | `{listing, meeting_at, meeting_place, note}` | 建 REQUESTED（快照价格/标题/封面） | 已验证+ACTIVE，`orderable(listing)`、非本人商品、未拉黑；幂等 key 必需 |
| `GET /api/v1/orders/{id}/` | 详情 | 返回含 `buyer/seller`、`status`、`buyer_confirmed/seller_confirmed`、`expires_at` 等 | 双方 |
| `POST /api/v1/orders/{id}/accept/` | — | `REQUESTED→RESERVED`，原子获槽；关闭竞争请求 | 卖家；`Idempotency-Key` |
| `POST /api/v1/orders/{id}/cancel/` | `{reason}` | `REQUESTED/RESERVED(未确认)→CANCELLED`；释放槽（若持槽） | 双方；AWAITING 起禁；`Idempotency-Key` |
| `POST /api/v1/orders/{id}/confirm/` | — | 首次→AWAITING；第二次→COMPLETED | 双方各一次；`Idempotency-Key` |
| `POST /api/v1/orders/{id}/report/` | `{reason}` | 目标为本订单时按 14.2 冻结 | 已验证；`Idempotency-Key` |
| `POST /api/v1/orders/{id}/review/` | `{rating, text}` | 双方各评一次 | 双方；仅 COMPLETED |

说明：

- **拒绝预约**不单设端点：卖家在 `REQUESTED` 上 `cancel` 即拒绝（§B.2 允许卖家取消 REQUESTED，
  权限矩阵脚注 6）。可接受为「拒绝」的 UI 别名，但后端不新增 `reject` 端点；是否要独立
  `reject` 动作留 Part H 待裁决。
- `meeting_at` 为**语义字段**，参与幂等 body_hash（不得当时间戳排除）；应校验为未来时间。
- `expires_at` 语义：REQUESTED=`created+24h`，RESERVED=`meeting_at+24h`，AWAITING=NULL
  （改由 `first_confirmed_at+48h` 判定）。

### B.4 锁序与并发（INV-6，`core/locking.py` 已就绪）

用户行(FOR SHARE, id 升序) → listing(FOR UPDATE) → order(FOR UPDATE) → … ；
`accept`/`confirm`/`cancel`/任务**各自在获锁后**取 `clock_timestamp()` 判期限（INV-5）。
写语句一律 `UPDATE … WHERE id=:o AND status=:expected_from`，影响行数 0 即回滚。

---

## C. 通知 / 评价 / 举报 / 拉黑（S3-02 尾 + S3-03，T07–T08）

### C.1 通知（`notifications`）

- `Notification`：`id`(uuid), `recipient_id`, `event_type`, `aggregate_type/id`, `payload`
  (JSONB), `read_at`(可空), `created_at`。
- 端点：`GET /api/v1/notifications/`（分页）；`POST /api/v1/notifications/{id}/read/`。
- 投递：outbox 提交后投递（`transaction.on_commit`），消费者幂等（`dedup_key`/`event_id`），
  重复投递不产生重复通知（AC-07/AC-08）。
- 站内通知与关键邮件（order 状态变化）经 Celery；失败重试 `acks_late` + 退避，不重复触发交易。

### C.2 评价（`orders` 内 Review）

- `Review`：`order_id` + `author_id`，`UNIQUE(order_id, author_id)`，`rating 1..5`，`text`，
  `visibility ∈ VISIBLE/HIDDEN`。
- 端点：`POST /api/v1/orders/{id}/review/`（`{rating,text}`，仅双方各一次、仅 COMPLETED）；
  `GET /api/v1/users/{id}/reviews/`（公开，过滤私密字段与 HIDDEN）。
- 公开列表不得泄漏邮箱/内部备注（REVIEW-01/AC-15）。

### C.3 举报（最小前置，冻结规则在 S3-02 落地）

- `Report` 四类目标（listing/order/message/review）恰一，由 DB `ck_reports_exactly_one_target`
  强制；`ReportEvidence` `UNIQUE(report_id,upload_id)`，`upload FK ON DELETE RESTRICT`，仅运营读。
- 冻结范围（DOMAIN_DESIGN §14.2）：**仅目标为该订单且非终态**才冻结该订单；举报
  商品/消息/评价**不冻结任何订单**；举报 `REQUESTED` → `FROZEN(holds_slot=false)`；
  举报 `RESERVED/AWAITING` → `FROZEN(保持持槽)`；终态订单举报**只建工单**（不可复活）。
- 端点：`GET/POST /api/v1/reports/`（own only）；举报归阶段 4 O01 全量派单，但**订单举报→冻结**
  的副作用是 S3-02 的最小交付（见 §G）。

### C.4 拉黑（`accounts.UserBlock` 已建模；S3-02 暴露最小判定，接口归 O04）

- 拉黑只阻止**新消息**与**新预约**（AC-12）；既有订单动作照状态机；不暴露"被拉黑"。
- `UserBlock` 模型已在 `users/models.py`，仅缺服务层 `is_blocked(a,b,双向)` 与封禁竞争锁。

---

## D. 集成接缝（已存在，阶段 3 必须接通，禁止静默）

1. `listings/slots.py` 已按 `settings.CAMPUS_ORDERS_APP == "campus_market_api.orders"` 通过
   app registry 找 `Order`，并要求它暴露 `listing` + `holds_slot` 字段；订单 app 落地后
   `slot_held_by_other` 即生效，`R2`（订单结束重算销售轴）据此写回。**禁止**用静默 catch 或
   `try/except Exception: pass` 绕过 `OrdersIntegrationMissing`。
2. `listings/visibility.orderable()` 已引用 `slot_held_by_other`；订单落地即连通 orderable。
3. `uploads/references.py` 自动发现任何指向 `Upload` 的 FK 作为引用保护；`Message.attachment`、
   `Order.cover_upload`、`ReportEvidence.upload` FK 须 `on_delete=RESTRICT`，否则孤立清理会误删
   证据（12.1）。
4. `core/clock.py`（`clock_timestamp()`）与 `core/locking.py`（用户行 FOR SHARE）已就绪，
   订单服务直接复用，不得再造一套锁/时钟。

---

## E. 可执行拆分（阶段 3 子任务 → 模型/迁移/服务/前端/后台/权限/测试/边界）

> 每批独立交付，先过小范围接口/状态验收再推进依赖批次。下表"交付边界"列出"不做什么"。

### S3-01（T01 持久会话消息 / T02 实时 / T03 聊UI）

| 维度 | T01/T02/T03 内容 |
| --- | --- |
| 模型/迁移 | `messaging`: Conversation/ConversationMember/Message + A.1 全部约束；`uploads` 已支持 `CHAT` kind |
| 服务/API | A.2 全部端点；`send_message`（锁成员用户行→会话行→上传行，取 `next_seq` 分配）；A.4 幂等 |
| 实时 | 引 `channels`+`channels-redis`（记录版本/来源/兼容证据到 OPEN_SOURCE/交付报告）；`ws/notifications` session 认证 + 组订阅 + outbox 提交后推送（A.5/A.6） |
| 前端 | `/messages`、`/messages/:id` 替换占位；历史加载（最近页/上翻）、发送/重试（client_id 复用）、图片、未读、断线补取 |
| 后台任务 | （无送信任务；`publish_outbox` 归 S3-03/T07） |
| 权限 | 成员资格判定在服务端；非成员读会话=404（DR-06）；ATTACH 访问=sender 所属会话成员（`uploads/policies.py` 增 CHAT 策略） |
| 测试 | 两用户真实消息、私有附件越权（AC-11）、重复 client_id、同键异内容、断线补取（AC-10）、退出/封禁后旧连接撤权 |
| 交付边界 | 不实现预约、不实现通知/评价；WS 只推提示不推正文；不引入自制 token |

### S3-02（T04 独占 / T05 取消到期确认 / T06 订单UI）

| 维度 | T04/T05/T06 内容 |
| --- | --- |
| 模型/迁移 | `orders`: Order(+OrderEvent)+Review + B.1 全部约束；`IdempotencyKey`（core，§F.1） |
| 服务/API | B.3 全部端点；`create/accept/cancel/confirm` + 幂等骨架（§F.2/§F.3）；`expire_*` 任务函数体 |
| 并发 | `uq_orders_active_slot` + 统一锁序 + 获锁后 `clock_timestamp()` 判期限；关闭竞争请求（AC-05） |
| 前端 | `/orders`, `/orders/:id`；发起/接受/取消/双方确认、到期/冻结提示、"无平台收款"文案 |
| 后台任务 | `expire_requested_orders`、`expire_reserved_orders`、`escalate_stale_confirmations`（守卫见 §E 表下） |
| 权限 | 卖家不可自买；接受=卖家；确认/取消=双方各自；首次确认后禁取消；运营不代 accept/confirm |
| 测试 | PostgreSQL 并发接单至多一个持槽（AC-05）；幂等回放（AC-06）；期限边界与时序交错（AC-08/AC-09） |
| 交付边界 | 不实现评价 UI/接口（归 S3-03）、不实现工单/申诉 |

### S3-03（T07 通知 / T08 评价）

| 维度 | T07/T08 内容 |
| --- | --- |
| 模型/迁移 | `notifications.Notification`；Review（若未在 S3-02 建则此处建，但建议 S3-02 同迁） |
| 服务/API | C.1 通知端点（含已读）；C.2 评价端点；outbox 投递服务（`publish_outbox`） |
| 后台任务 | `publish_outbox`（10s，`published_at IS NULL`，指数退避+抖动）；邮件任务重试不重复副作用 |
| 前端 | `/notifications` 替换占位；订单详情评价入口 + 用户评价展示 |
| 权限 | 仅 COMPLETED 双方各评一次（`uq_orders_review_author`）；通知仅本人 |
| 测试 | 事件提交后投递、重复任务不重复副作用、非参与者/未成交/重复评价拒绝、敏感快照按成员授权（AC-07/AC-15 部分） |
| 交付边界 | 不实现举报界面/拉黑界面、不实现运营工作台 |

### S3-04（T09 回归样例 / G3 收口）

开发者先提供证据（并发用 PostgreSQL、真实浏览器），Codex 对缺口定向复查；**不得用 SQLite
证明并发正确**；按 `PHASE3_OPENCODE_TASKS.md §S3-04` 由 Codex 指挥。

---

## F. 特别注意（S3-00 第 5 条的强制项）

### F.1 幂等键（core.IdempotencyKey）

| 字段 | 说明 |
| --- | --- |
| `user_id`, `scope`, `key` | `UNIQUE(user_id, scope, key)`；域以用户为界 |
| `body_hash` | 规范化 `{scope, resource(目标资源ID), body(全语义字段, 含 meeting_at/meeting_place/note/reason)}` 的 SHA-256 |
| `status` | `IN_PROGRESS`/`COMPLETED`；`response_body/response_status/resource_id` 为首次响应快照 |
| `created_at/expires_at` | 保留期配置（默认 24h），`purge_expired_idempotency_keys` 清理 |

- **隔离**：按 `(user, action scope, 目标资源, 语义 body)` 隔离——同 key 不同用户互不影响；
  同 key 不同订单/不同 body 拒绝（`409 IDEMPOTENCY_KEY_REUSED`）。
- **先鉴权再回放**：命中幂等记录时仍重验"身份 + 是否还能看见该资源"，但不要求"动作仍可执行"
  （否则成功 accept 的重试必失败，9.3 C 类返工）。状态迁移校验仅限首次执行、获锁后。
- **同事务 + savepoint**：幂等插入与领域写同一事务，唯一冲突用 `INSERT…ON CONFLICT DO NOTHING`
  或 savepoint，禁止把事务置 aborted 后继续写（9.5）。

### F.2 独占用数据库约束 + 统一行锁

- 槽位唯一由 `uq_orders_active_slot` + `holds_slot` 强制，**不靠计数或应用层检查**。
- `accept` 在获 listing 锁后复查 `orderable` 与 `status='REQUESTED'` 与未过期，再置 `holds_slot`。

### F.3 获锁后判期限 + 首确认 48h 升级冻结，禁止自动成交

- `accept/confirm/cancel` 各自在获锁后 `clock_timestamp()` 判到期，不依赖 cron 唯一判定。
- 后台任务三守卫（可重跑、幂等）：
  - `expire_requested_orders`: `status='REQUESTED' AND clock_timestamp() >= expires_at`
  - `expire_reserved_orders`: `status='RESERVED' AND 双确认字段 IS NULL AND clock_timestamp() >= expires_at`
  - `escalate_stale_confirmations`: `status='AWAITING_CONFIRMATION' AND clock_timestamp() >= first_confirmed_at + 48h` → `FROZEN` + 开单；**禁止取消/自动成交**。

### F.4 事件提交后投递

- outbox 与状态同事务；`on_commit` 投递；at-least-once + 消费者幂等；投递失败不回滚领域状态。

### F.5 拉黑只阻止新通信/新预约；封禁撤权与交易冻结分清

- 拉黑：仅新消息 + 新预约（`message.send`/`order.create` 获锁后复核双向 `UserBlock`）；
  `order.accept/confirm/cancel` **不复核**拉黑（既有订单必要动作，AC-12）。
- 封禁（阶段 4 O02，但 S3-02 要留 hook）：撤销会话 + 公开商品 `ops_hidden` + 持槽订单 `FROZEN`
  + 未持槽订单 `CANCELLED`；**不承诺**被封禁者继续调用原交易接口——撤权与冻结是两个动作，
  不合并成一个"还能交易"的旁路。

---

## G. 阶段 3 必须提前实现的最小依赖（阶段 4 尚未实现）

> 规则：不得留下"缺模块就允许"的安全降级；也不得无边界扩展成全量运营模块。以下为阶段 3
> 落地即可、且被阶段 4 复用的最小前置。

| 依赖 | 阶段 3 最小形态 | 阶段 4 全量形态（可延后） |
| --- | --- | --- |
| **拉黑判定** | `accounts` 服务层 `blocked_between(a,b) 双向`；`UserBlock` 模型已就绪；`message.send`/`order.create` 获锁后复核 | 拉黑/解除接口、通知、UI（O04） |
| **订单冻结事件与记录** | 订单被举报冻结时写 `OrderEvent` + 触发 `order.frozen` 事件 + 建 `DisputeTicket(kind=REPORT)`；`RESTORE/RELEASE/COMPLETE/NO_ACTION` 的**目标状态白名单**与 `ORDER/TICKET_ACTION_FORBIDDEN` 判定骨架（供 S3-04 集成验证） | 完整工单处置、审计界面、运营工作台（O01/O03） |
| **封禁钩子** | `orders` 暴露 `freeze_user_active_orders(user)`/`cancel_user_requested_orders(user)`（由 6.6 领域服务实现，供 O02 调用） | `User.set_state` + admin 动作 + 会话撤销串联（O02） |
| **冻结/解冻领域服务接口** | `domain.resolve_order_freeze(**kwargs)` 侧栏复用（6.5 复校验：`RESTORE` 回持槽不改销售轴；`RELEASE→CANCELLED` 覆盖三来源；`COMPLETE` 仅 AWAITING 来源且不补写缺席方确认） | 运营后台按钮与证据审计（O03） |
| **通知投递通道** | `notifications` + outbox（T07）即阶段 4 复用，阶段 3 完成 | 邮件重试、模板（R04 后） |

**明确不提前做**：`DisputeTicket` 的 `TicketStatement`、运营工作台、评价 HIDDEN 处置、注销
（O05）——这些据 DOMAIN_DESIGN 归阶段 4，阶段 3 不得抢跑也不得降级成"跳过就放行"。

---

## H. 待 Codex 冻结项（沿用 DOMAIN_DESIGN 但尚未入契约的）

1. D-1/D-13/D-14/D-18/D-19 是否全部采纳为本契约（建议：全采纳）。
2. 是否单设卖家"拒绝"端点，还是用"卖家 cancel REQUESTED"表达（建议：后者，少一个端点少一个幂等 scope）。
3. 消息分页 `after/before` 替代草案 `?page=`（DOMAIN_DESIGN D-4，建议采纳）。
4. 稳定错误码全集冻结：新增 `IDEMPOTENCY_KEY_REQUIRED/REUSED/IN_PROGRESS`、`ORDER_STATE_CONFLICT`、
   `ORDER_EXPIRED`、`LISTING_NOT_ORDERABLE`、`LISTING_HAS_ACTIVE_ORDER`、`LISTING_SOLD_IMMUTABLE`、
   `BLOCKED_BY_USER`、`MESSAGE_CLIENT_ID_REUSED`、`INVALID_CURSOR`、`TICKET_ACTION_FORBIDDEN`、
   `RETENTION_BLOCKED_BY_TICKET`（与既有 `email_not_verified`/`not_found` 等并存）。
5. 保留期/幂等键保留期具体数值（INV-8：运营决策，不作法定期限声明），默认值建议（幂等 24h）。

---

## I. 依赖新增（需记录版本/来源/兼容证据）

S3-01 引入 `channels` 与 `channels-redis`（或按 P02 核实结果选择）。二者当前 **不在**
`pyproject.toml`、`uv.lock` 无记录；引入时须补版本、上游来源、与 Django 5.2 / Daphne 4.2 /
django-redis 7 的兼容证据，并在交付报告登记（遵守 `PHASE3_OPENCODE_TASKS.md §基线与约束` 第 5 条）。