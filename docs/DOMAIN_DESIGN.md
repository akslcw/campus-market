# 领域设计（P03）

日期：2026-09-13。责任人：Claude / DeepSeek Flash。状态：**设计稿 v2（返工后），待 Codex 验收**。不改动 `docs/IMPLEMENTATION_CONTRACT.md`；与契约的差异集中列在第十八节，由 P05 裁决。

输入：`REQUIREMENTS.md`（v0.1）、`DESIGN_REVIEW.md`（DR-01～08 与总指挥裁决 1–9）、`FRONTEND_DESIGN.md`（C-01～C-20）、`ACCEPTANCE_MATRIX.md`（AC-01～AC-20）、`IMPLEMENTATION_CONTRACT.md`（草案）。

标注：**[裁决]** = 依据 `DESIGN_REVIEW.md` 已定；**[设计]** = 本文新定，待在 P05 冻结；**[待核验]** = 需实测或需上游确认。

## v2 返工对照

| # | 返工要求 | 落点 | 结论 |
| --- | --- | --- | --- |
| 1 | 审核轴不得含 `OFF_SHELF`，用二轴完整规则；DRAFT 初始 sale、驳回重提、已售出禁编辑/再上架、持槽禁卖家下架、运营下架后取消不得自动公开 | 5.1–5.4、4.2 | 二轴分离 + 运营轴 `ops_hidden` 正交；`R1`/`R2`/`R3` 三条规则 |
| 2 | `ck_orders_frozen_origin` 未强制 FROZEN 有来源；`holds_slot` 单向；缺双向真值表 | 4.5、6.1、8.2 | 四条双向 CHECK + 完整真值表；补 `COMPLETE` 禁用条件、`RELEASE` 目标状态、终态不可复活（6.5、6.7） |
| 3 | `now()` 为事务开始时间；须获锁后取权威时钟；confirm/accept 亦查到期 | INV-5、6.3c、8.1 | 权威时钟 = 获锁后一次 `clock_timestamp()`；每个变更动作自带到期校验 |
| 4 | 幂等 hash 须含目标资源 ID 与全部语义 body；键必需；先鉴权再回放；并发冲突需 savepoint 且与领域写同事务；24h 清理风险 | 第九节 | 已改写 |
| 5 | Message 唯一须含 `sender_id`；同键异内容 409；序号回滚一并回滚、禁止提交后重排；补 `before` 与最近页 | 4.4、第十三节 | 已改写；旧 U-04 关闭 |
| 6 | 快照封面/举报证据不得被孤立清理误删；绑定与清理同锁序；ban/block 与发消息/接单竞争 | 12.1、8.1、8.3 | 引用即 RESTRICT；锁序前置于用户行 |
| 7 | 角色矩阵是资源关系非永久角色；staff 不得代用户 accept/confirm；未验证可收藏 | 第七节 | 已改写 |
| 8 | 不得移除申诉范围：补最小工单参与人文字补充接口 | 14.5 | 新增 `TicketStatement` |
| 9 | 附件同域已裁决；SOLD 只读且运营可下架，默认列表 `ON_SALE`/`RESERVED` | 5.3、12.2、19 | 旧 U-02/旧 U-03 关闭 |
| 10 | 运行版本可安装性不在 P03 阻塞 | 19 | 本文不作可安装性断言 |

## v3 定点修订（5 处阻断）

| # | 问题 | 结论 | 落点 |
| --- | --- | --- | --- |
| **A** | `RELEASE` 来自 `AWAITING_CONFIRMATION` 时，旧 CHECK 强制 `CANCELLED` 的确认时间全为 `NULL` → 阻止处置或抹掉证据 | 终态**允许保留 0/1/2 次真实确认历史**；新增 `completion_kind` 区分**双方确认**与**运营裁决**；**禁止伪造缺席方的确认时间** | 4.5 约束 (3)(4)、6.1、6.5 |
| **B** | `RESTORE` 恢复持槽状态时按 `R2` 重算会把商品从 `RESERVED` 改回 `ON_SALE` | **`R2` 只在订单终止/完成时应用**；恢复持槽状态**不触碰销售轴**；`REQUESTED` 冻结补 `RELEASE → CANCELLED` 路径 | 6.5 |
| **C** | 幂等回放前要求"状态仍可迁"，会让已成功的 `accept` 重试必然失败 | 回放前只校验**身份与查看权限**；**状态迁移校验仅限首次执行且获锁后** | 9.3、9.5 |
| **D** | 8.1 的"后缀子集"例子允许发消息不锁用户行，与防封禁竞争矛盾；8.3 会因拉黑阻断既有 `accept` | 删除后缀例子，**发消息强制锁双方用户行**；拉黑**不得**阻断既有订单动作 | 8.1、8.3 |
| **E** | v2 新增的"卖家直接重新上架到 `ON_SALE`"绕过了重新审核；`PENDING` 期间卖家撤回未定义 | **删除直接上架动作**，重新上架必须经审核（`R1`）；新增 `PENDING` 撤回 → `DRAFT`，并以状态+版本守卫**防迟到审核自动上架** | 5.1、5.2、5.4 |

---

## 一、范围与不变量

本设计只覆盖 `api/` 的领域层与数据层：模型、状态机、权限、事务、幂等、事件与任务。不含 API 序列化细节、前端实现、部署实现，也不含代码。

**全局不变量**（后续所有设计以此为准）：

| 编号 | 不变量 |
| --- | --- |
| INV-1 | 一个商品在任意时刻**至多一个**持有独占槽位的订单。[契约 §Rules] |
| INV-2 | 独占槽位**只由已接受的订单持有**；未被接受的订单（`REQUESTED`）任何情况下都不得占用。[裁决 5] |
| INV-3 | 订单的价格与内容为**不可变快照**，商品后续编辑不影响已存在订单。 |
| INV-4 | 金额一律 **CNY 整数分**；业务 ID 为 UUID 字符串，用户 ID 为整数。[契约] |
| INV-5 | 所有时间戳为 **ISO UTC**。状态判定使用**获锁后的权威时钟**：取得该动作所需的全部行锁**之后**，执行一次 `clock_timestamp()`，其结果在该事务内复用。**禁止**使用 `now()` / `transaction_timestamp()`（取值于事务开始，行锁等待后可能已经过期）与客户端时间。 |
| INV-6 | 固定锁序：**参与用户行（按 id 升序）→ 商品行 → 订单行 → 会话行 → 上传行（按 id 升序）**。同时获取多行时按主键升序。[契约 §Rules] |
| INV-7 | 领域事件与状态变更在**同一事务**写入 outbox，**提交后**才投递。 |
| INV-8 | 服务端不"发明"法定期限；保留期一律为**可配置的运营决策**。[裁决 9] |
| INV-9 | 举报、申诉与工单处置**不得使终态订单复活**，也**不得制造或转移独占**；独占只能由 `holds_slot` 规则改变（6.7）。 |

---

## 二、模块边界

| 模块 | 职责 | 主要模型 |
| --- | --- | --- |
| `core` | 幂等键、outbox、审计、配置、健康检查 | IdempotencyKey, OutboxEvent, AuditLog, SiteConfig |
| `accounts` | 用户、资料、拉黑、封禁、注销 | User, Profile, UserBlock, AccountState |
| `listings` | 分类、商品、图片、收藏、审核 | Category, Listing, ListingImage, Favorite, ModerationRecord |
| `uploads` | 上传与附件归属、私有访问 | Upload |
| `messaging` | 会话、成员、消息、已读游标 | Conversation, ConversationMember, Message |
| `orders` | 预约、独占、双确认、到期、冻结、评价 | Order, OrderEvent, Review |
| `ops` | 举报、证据、工单、补充说明、处置 | Report, ReportEvidence, DisputeTicket, TicketAction, TicketStatement |
| `notifications` | 站内通知与投递 | Notification |

依赖方向：`core` ← 其他模块；`orders` 可读 `listings`/`accounts`（只读快照），不得反向；跨模块写操作只经领域服务，不直接改对端模型字段。[裁决 5"后台调用领域服务"]

---

## 三、ER 图

```mermaid
erDiagram
    User ||--o| Profile : has
    User ||--o{ UserBlock : blocks
    User ||--o{ Listing : owns
    User ||--o{ Upload : uploads
    User ||--o{ Order : buyer
    User ||--o{ Order : seller
    User ||--o{ Report : files
    User ||--o{ Notification : receives

    Category ||--o{ Listing : classifies
    Listing ||--o{ ListingImage : has
    Listing ||--o{ Favorite : favorited_by
    Listing ||--o{ Order : "subject of"
    Listing ||--o{ Conversation : "topic of"
    Listing ||--o| ModerationRecord : "latest decision"

    Upload ||--o| ListingImage : "bound as"
    Upload ||--o| Message : "bound as attachment"
    Upload ||--o{ Order : "snapshot cover"
    Upload ||--o{ ReportEvidence : "evidence"

    Conversation ||--o{ ConversationMember : has
    Conversation ||--o{ Message : contains
    Conversation ||--o| Order : "may lead to"

    Order ||--o{ OrderEvent : "audit trail"
    Order ||--o{ Review : "one per side"
    Order ||--o{ DisputeTicket : "may open"

    Report }o--|| Listing : "target (xor)"
    Report }o--|| Order : "target (xor)"
    Report }o--|| Message : "target (xor)"
    Report }o--|| Review : "target (xor)"
    Report ||--o{ ReportEvidence : "carries"
    Report ||--o{ DisputeTicket : "may open"

    Review ||--o| ModerationRecord : "may be hidden"

    DisputeTicket ||--o{ TicketAction : "actions"
    DisputeTicket ||--o{ TicketStatement : "participant notes"
```

**关系要点**：

1. `Report` 对四个目标为**恰好一个**（见第四节 CHECK 约束）。
2. `Order` 对 `Listing` 多对一，但其中**至多一个** `holds_slot`（INV-1）。
3. `Review` 属于 `Order`，不直接属于 `Listing`。
4. `DisputeTicket` 可由 `Report` 或由**系统规则**（封禁、48h 升级）创建。
5. `Upload` 被 `ListingImage` / `Message` / `Order.cover_upload_id` / `ReportEvidence` **任一**引用时，不可被孤立清理删除（12.1）。

---

## 四、数据模型与约束

以下只列关键字段与**约束**；未列的展示字段（标题、描述等）按契约。

### 4.1 `accounts`

**User**（继承 Django `AbstractUser`，`id` 为整数）

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `email` | citext/`varchar` | **UNIQUE**、NOT NULL、登录标识 |
| `nickname` | `varchar(32)` | NOT NULL，长度与敏感词校验在服务层 |
| `state` | enum | `ACTIVE` / `BANNED` / `DEACTIVATED`，NOT NULL，索引 |
| `state_changed_at` | timestamptz | 记录封禁/注销时刻 |
| `state_reason` | `text` | 运营填写，**仅运营可见**，不随任何用户端接口返回 |

**UserBlock**：`blocker_id` + `blocked_id`，**UNIQUE(blocker_id, blocked_id)**，`CHECK(blocker_id <> blocked_id)`。

### 4.2 `listings`

**Listing**——采用**两条正交轴 + 一条运营可见性开关**，不允许把"下架"混进审核轴：

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `id` | uuid | PK |
| `seller_id` | bigint | FK User，NOT NULL，索引 |
| `category_id` | bigint | FK Category，NOT NULL |
| `title` / `description` | varchar / text | NOT NULL |
| `price_cents` | int | NOT NULL、`CHECK(price_cents >= 0)` |
| `condition` | enum | `BRAND_NEW`/`LIKE_NEW`/`GOOD`/`FAIR`/`WORN`，NOT NULL（见 C-04） |
| **`moderation_status`** | enum | **审核轴**：`DRAFT`/`PENDING`/`APPROVED`/`REJECTED`，NOT NULL，索引 |
| **`sale_status`** | enum | **销售轴**：`OFF_SHELF`/`ON_SALE`/`RESERVED`/`SOLD`，NOT NULL，**DEFAULT `OFF_SHELF`** |
| **`ops_hidden`** | boolean | NOT NULL DEFAULT false。**运营可见性开关**，与两条轴正交 |
| `ops_hidden_reason` / `ops_hidden_at` / `ops_hidden_by_id` | — | 仅运营可见，**不随用户端接口返回** |
| `rejection_reason` | text | 仅 owner/staff 可见 |
| `reviewed_by_id` / `reviewed_at` | FK / timestamptz | 审核人与时间 |
| `content_version` | int | 每次编辑 +1，用于并发检测 |

> **为什么另设 `ops_hidden` 而不是复用 `OFF_SHELF`**：若"运营下架"写在销售轴上，则运营下架已售出商品会**抹掉 `SOLD`**，且取消/到期时的"恢复上架"逻辑会**把运营下架的商品自动公开**（这正是返工要求 1 点名的问题）。把运营下架放在正交开关上，销售轴保持纯业务语义，恢复规则只需多一个条件（`R2`），且 `SOLD` 记录不被破坏。

```sql
-- 只有"已过审"的商品可以处于 在售/被预约/已售出；未过审（DRAFT/PENDING/REJECTED）一律 OFF_SHELF。
-- 这条同时承担三件事：DRAFT 初始 sale 为 OFF_SHELF；"进入 PENDING"必然把销售轴重置为 OFF_SHELF
-- （否则 编辑→PENDING→撤回→DRAFT 会留下 DRAFT+ON_SALE 的非法组合）；重新上架只能经 R1。
ALTER TABLE listings ADD CONSTRAINT ck_listings_approved_to_list CHECK (
  moderation_status = 'APPROVED' OR sale_status = 'OFF_SHELF');

-- 运营隐藏标记必须成套
ALTER TABLE listings ADD CONSTRAINT ck_listings_ops_hidden CHECK (
  (NOT ops_hidden
     AND ops_hidden_reason IS NULL AND ops_hidden_at IS NULL AND ops_hidden_by_id IS NULL)
  OR (ops_hidden AND ops_hidden_reason IS NOT NULL AND ops_hidden_at IS NOT NULL));
```

> **`SOLD` 的终态性没有对应的 CHECK**，这是设计上的取舍而非遗漏：`sale_status` 的**允许转移**由 5.2 的转移表与领域服务强制，SQL 层无法表达"状态只能经合法转移到达"。数据库侧能做的就是**不提供** `SOLD → OFF_SHELF` 的卖家路径（卖家下架前置要求 `ON_SALE`），运营的隐藏走正交的 `ops_hidden`，因此 `SOLD` 记录不会被任何路径抹除（LIST-3、LIST-5）。

**公开可见性判定**（单一函数，全项目复用）：

```
publicly_visible(l) := l.moderation_status == APPROVED
                       AND NOT l.ops_hidden
                       AND l.sale_status IN (ON_SALE, RESERVED, SOLD)
                       AND l.seller.state == ACTIVE
```

**默认浏览列表**只返回 `sale_status IN (ON_SALE, RESERVED)`；`SOLD` **不进入默认列表**，但经详情/旧链接/收藏/卖家过滤仍可读（只读，见 5.3）。[返工 9]

**可下单判定**：

```
orderable(l) := l.moderation_status == APPROVED
                AND NOT l.ops_hidden
                AND l.sale_status == ON_SALE
                AND l.seller.state == ACTIVE
                AND NOT EXISTS(holds_slot order for l)
```

**ListingImage**：`listing_id` + `upload_id`（**UNIQUE**，一个上传只能绑定一次）、`position` **UNIQUE(listing_id, position)**、`CHECK(position BETWEEN 0 AND 8)` → **每商品至多 9 张**由数据库强制。`upload_id` 外键 **ON DELETE RESTRICT**。

**Favorite**：**UNIQUE(user_id, listing_id)**，删除为物理删除。

### 4.3 `uploads`

**Upload**

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `id` | uuid | PK，暴露给客户端的 `uploadId` |
| `owner_id` | bigint | FK User，NOT NULL |
| `kind` | enum | `LISTING` / `CHAT` / **`EVIDENCE`**，NOT NULL |
| `status` | enum | `UNBOUND`/`BOUND`/`ORPHAN`，NOT NULL |
| `storage_key` | text | NOT NULL，**不暴露**；随机不可猜 |
| `mime` / `bytes` / `width` / `height` | — | 由**服务端解码**后写入，不采信客户端声明 |
| `sha256` | char(64) | 内容摘要，用于去重与完整性 |
| `bound_at` / `orphaned_at` | timestamptz | — |

**归属规则 [设计]**：
- `UNBOUND`：**仅上传者本人**可读；
- 绑定时校验 `owner_id == request.user`、`kind` 匹配、且 `status == UNBOUND`（或已绑定到**同一**目标，保证重存幂等）；
- 绑定失败**不得**留下公开文件（AC-04）；
- 商品草稿被删除时，其图片置 `ORPHAN` + `orphaned_at`，**但被任何引用（4.5 快照封面、4.6 举报证据、ListingImage、Message 附件）持有时不得置 `ORPHAN`**（12.1）。

### 4.4 `messaging`

**Conversation**：`listing_id` + `buyer_id` + `seller_id`，**UNIQUE(buyer_id, listing_id)**（契约要求按买家+商品幂等）、`next_seq` bigint NOT NULL DEFAULT 1，**CHECK(`next_seq >= 1`)**。

**ConversationMember**：**UNIQUE(conversation_id, user_id)**（同时是 Message 复合外键的目标）、`last_read_seq` bigint NOT NULL DEFAULT 0，**CHECK(`last_read_seq >= 0`)**；服务层保证其**单调不减**（已读游标不倒退，AC-10）。

**Message**

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `id` | uuid | PK |
| `conversation_id` | uuid | FK，NOT NULL |
| `seq` | bigint | **UNIQUE(conversation_id, seq)**、NOT NULL，见第十三节 |
| `client_id` | uuid | 与下两项组成幂等键 |
| `sender_id` | bigint | FK User，NOT NULL |
| `body` | text | 与 `attachment` 至少其一非空 |
| `attachment_id` | uuid | FK Upload（kind=CHAT），可空、**ON DELETE RESTRICT** |
| `created_at` | timestamptz | NOT NULL，索引 `(conversation_id, seq)` |

```sql
-- 幂等去重按"会话 + 发送者 + client_id"，不同发送者同 client_id 互不影响
ALTER TABLE messages ADD CONSTRAINT uq_messages_sender_client_id
  UNIQUE (conversation_id, sender_id, client_id);

-- 发送者必须是该会话成员（数据库强制，而不是仅靠应用层）
ALTER TABLE messages ADD CONSTRAINT fk_messages_sender_is_member
  FOREIGN KEY (conversation_id, sender_id)
  REFERENCES conversation_members (conversation_id, user_id)
  ON DELETE RESTRICT;

-- 至少要有正文或附件
ALTER TABLE messages ADD CONSTRAINT ck_messages_not_empty CHECK (
  COALESCE(NULLIF(BTRIM(body), ''), '') <> '' OR attachment_id IS NOT NULL);
```

> **为何 `UNIQUE` 必须含 `sender_id`**：若仅按 `(conversation_id, client_id)` 去重，A 用过的 `client_id` 会被 B 命中，B 的重试将**读到 A 消息的响应快照**——跨用户信息泄露。加上 `sender_id` 后幂等域与身份绑定；命中已存在行时仍须校验 `sender_id == request.user`（第十三节）。

### 4.5 `orders`

**Order**（核心表）

| 字段 | 类型 | 约束与说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `listing_id` | uuid | FK，NOT NULL |
| `buyer_id` / `seller_id` | bigint | FK User，NOT NULL、`CHECK(buyer_id <> seller_id)` |
| `status` | enum | 七状态，NOT NULL，见第六节 |
| **`holds_slot`** | boolean | NOT NULL DEFAULT false。**INV-1/INV-2 的唯一载体**（真值表见 6.1） |
| **`frozen_from_status`** | enum | 可空。冻结前状态，**不是 NULL 就是合法来源**（见约束 2） |
| `price_cents` | int | **快照**，NOT NULL、`CHECK(price_cents >= 0)` |
| `title_snapshot` | varchar | 快照 [裁决 8] |
| **`cover_upload_id`** | uuid | FK Upload，可空、**ON DELETE RESTRICT**；订单详情封面不依赖商品当前可见性 [裁决 8] |
| `meeting_at` / `meeting_place` / `note` | — | 预约信息；`meeting_at` 为**语义字段**，参与幂等 body_hash |
| `buyer_confirmed_at` / `seller_confirmed_at` | timestamptz | 可空。**只能由该方本人的确认动作写入**，运营/系统不得补写 |
| **`first_confirmed_at`** | timestamptz | 可空。**48h 计时起点** [裁决 4]；取值必须是某次**真实用户确认**的时间 |
| **`completion_kind`** | enum | 可空。`MUTUAL`（双方确认）/ `ADMIN_ADJUDICATED`（运营裁决）；**非空 ⇔ `status = COMPLETED`** |
| `expires_at` | timestamptz | 可空，语义随状态而定，见 6.4 |
| `closed_at` | timestamptz | 终态时间 |

**数据库约束（四条双向约束，构成完整真值表）**：

```sql
-- INV-1 + INV-2：独占槽位唯一，且只有 holds_slot 的订单参与
CREATE UNIQUE INDEX uq_orders_active_slot
  ON orders (listing_id) WHERE holds_slot;

-- (1) 状态 ↔ 槽位：双向。RESERVED/AWAITING 必须持槽；非持槽状态必须不持槽；
--     FROZEN 的槽位由来源决定（REQUESTED 冻结不得持槽 → INV-2）
ALTER TABLE orders ADD CONSTRAINT ck_orders_slot_status CHECK (
  CASE status
    WHEN 'RESERVED'              THEN holds_slot
    WHEN 'AWAITING_CONFIRMATION' THEN holds_slot
    WHEN 'FROZEN'                THEN holds_slot
                                      = (frozen_from_status IS DISTINCT FROM 'REQUESTED')
    ELSE NOT holds_slot
  END);

-- (2) 状态 ↔ 冻结来源：双向。FROZEN 必须有来源，非 FROZEN 必须没有来源；
--     且来源只能是三个非终态
ALTER TABLE orders ADD CONSTRAINT ck_orders_frozen_origin CHECK (
  (status = 'FROZEN') = (frozen_from_status IS NOT NULL)
  AND (frozen_from_status IS NULL
       OR frozen_from_status IN ('REQUESTED','RESERVED','AWAITING_CONFIRMATION')));

-- (3) 状态 ↔ 首次确认时间：双向真值表
--     CANCELLED 必须放行 "有首次确认时间" 的情形：AWAITING_CONFIRMATION 经运营 RELEASE
--     终止为 CANCELLED 时，那次真实确认是处置依据，不得为了过约束而抹掉（返工 A）。
ALTER TABLE orders ADD CONSTRAINT ck_orders_first_confirm CHECK (
  CASE status
    WHEN 'REQUESTED'             THEN first_confirmed_at IS NULL
    WHEN 'RESERVED'              THEN first_confirmed_at IS NULL
    WHEN 'AWAITING_CONFIRMATION' THEN first_confirmed_at IS NOT NULL
    WHEN 'COMPLETED'             THEN first_confirmed_at IS NOT NULL
    WHEN 'FROZEN'                THEN (frozen_from_status = 'AWAITING_CONFIRMATION')
                                      = (first_confirmed_at IS NOT NULL)
    WHEN 'EXPIRED'               THEN first_confirmed_at IS NULL
    ELSE TRUE                                -- CANCELLED：0 次或保留 1 次历史，均可
  END);

-- (4) 确认字段 ↔ 首次确认时间 ↔ 完成方式
--     PostgreSQL 的 LEAST 忽略 NULL，故 LEAST(b,s) 即"先确认的那一方"的时间。
--     关键点：每个状态允许的"历史确认次数"被显式枚举；运营裁决不得伪造缺席方的确认时间。
ALTER TABLE orders ADD CONSTRAINT ck_orders_confirm_coherent CHECK (
  -- 首次确认时间只能是某次真实用户确认的时间，不得凭空写入
  (first_confirmed_at IS NULL
     OR first_confirmed_at = LEAST(buyer_confirmed_at, seller_confirmed_at))
  AND num_nonnulls(buyer_confirmed_at, seller_confirmed_at) <= 2
  -- 运营裁决完成时，只能存在"那一方真实的确认"，不得补写另一方
  AND (completion_kind IS DISTINCT FROM 'ADMIN_ADJUDICATED'
       OR num_nonnulls(buyer_confirmed_at, seller_confirmed_at) = 1)
  -- 状态 ↔ 历史确认次数
  AND CASE status
        WHEN 'REQUESTED'             THEN num_nonnulls(buyer_confirmed_at, seller_confirmed_at) = 0
        WHEN 'RESERVED'              THEN num_nonnulls(buyer_confirmed_at, seller_confirmed_at) = 0
        WHEN 'AWAITING_CONFIRMATION' THEN num_nonnulls(buyer_confirmed_at, seller_confirmed_at) = 1
        WHEN 'COMPLETED'             THEN num_nonnulls(buyer_confirmed_at, seller_confirmed_at)
                                          = CASE completion_kind WHEN 'MUTUAL' THEN 2 ELSE 1 END
        WHEN 'CANCELLED'             THEN num_nonnulls(buyer_confirmed_at, seller_confirmed_at) <= 1
        WHEN 'FROZEN'                THEN num_nonnulls(buyer_confirmed_at, seller_confirmed_at)
                                          = (frozen_from_status = 'AWAITING_CONFIRMATION')::int
        ELSE num_nonnulls(buyer_confirmed_at, seller_confirmed_at) = 0    -- EXPIRED
      END
  -- 完成方式只对 COMPLETED 有意义
  AND (completion_kind IS NOT NULL) = (status = 'COMPLETED')
  AND (completion_kind IS NULL OR completion_kind IN ('MUTUAL','ADMIN_ADJUDICATED'))
);
```

> **`ADMIN_ADJUDICATED` 为什么强制 `num_nonnulls = 1`**：僵局只可能发生在"一方已确认、另一方不响应"（`FROZEN ← AWAITING_CONFIRMATION`）。如果允许运营裁决时写满两个确认时间，就等于**伪造了一次用户从未做出的确认**——那是证据造假，且会让"运营不得代用户 `confirm`"（第七节脚注 11）形同虚设。因此运营裁决只置 `completion_kind = 'ADMIN_ADJUDICATED'`，**两个用户确认字段保持原样**，`COMPLETED` 由"1 次真实确认 + 裁决"构成。

**OrderEvent**：`order_id`、`seq`、`from_status`、`to_status`、`actor_id`、`reason`、`created_at`、`metadata` JSONB。**追加写，不可修改**；运营动作同样落此表 [裁决 5"保留证据"]。

**Review**：`order_id` + `author_id`，**UNIQUE(order_id, author_id)**（每方一次）、`CHECK(rating BETWEEN 1 AND 5)`；`CHECK(author_id IN (buyer_id, seller_id))` 由服务层保证（跨表），另有 `visibility` ∈ `VISIBLE`/`HIDDEN` 供运营隐藏（保留审计）。

### 4.6 `ops`

**Report**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `listing_id` / `order_id` / `message_id` / **`review_id`** | FK，**均可空** | **四类目标**（第四类为评价，见第十四节） |
| `reporter_id` | bigint | FK User，NOT NULL，**不向被举报方暴露** |
| `reason` | text | NOT NULL |
| `status` | enum | `OPEN`/`UNDER_REVIEW`/`RESOLVED`/`REJECTED` |

**恰好一个目标**由数据库强制：

```sql
ALTER TABLE reports ADD CONSTRAINT ck_reports_exactly_one_target CHECK (
  ( (listing_id IS NOT NULL)::int + (order_id IS NOT NULL)::int
  + (message_id IS NOT NULL)::int + (review_id  IS NOT NULL)::int ) = 1
);
```

**ReportEvidence**（举报证据，`UNIQUE(report_id, upload_id)`）：`report_id`、`upload_id`（FK Upload，kind=`EVIDENCE`，**ON DELETE RESTRICT**）、`created_at`。**被引用的 Upload 不得被孤立清理删除**（12.1）。证据仅运营可见。

**DisputeTicket**（工单，新模型）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `kind` | enum | `REPORT`/`BAN_FALLOUT`/`CONFIRM_TIMEOUT`/`UNFREEZE_REVIEW` |
| `order_id` | uuid 可空 | 关联订单（可为终态订单，见 6.7） |
| `report_id` | uuid 可空 | 来源举报 |
| `status` | enum | `OPEN`/`IN_PROGRESS`/`RESOLVED`/`CLOSED` |
| `resolution` | enum 可空 | `RESTORE`/`RELEASE`/`COMPLETE`/`NO_ACTION`，目标状态见 6.5 |
| `resolved_by_id` / `resolved_at` | — | 运营与时间 |

**TicketAction**：工单上的每次处置动作，追加写，含 `actor_id`、动作、理由、时间 → 满足 AC-13「审计记录可追溯」。**运营内部记录，不向用户返回。**

**TicketStatement**（工单参与人文字补充，最小实现，见 14.5）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `ticket_id` | uuid | FK DisputeTicket，NOT NULL |
| `author_id` | bigint | FK User，NOT NULL |
| `body` | text | NOT NULL，纯文本，长度上限由配置决定 |
| `created_at` | timestamptz | NOT NULL |

**追加写，不可修改、不可删除**；索引 `(ticket_id, created_at)`。**不做内容唯一约束**——参与人补充同一事实的不同表述是合法的，重复提交由频率限制在服务层处理。

---

## 五、商品状态机（二轴 + 运营开关）

### 5.1 审核轴 `moderation_status`

**只描述内容审核，不含任何"下架/上架"动作。**

| 起始 | 动作 | 触发者 | 前置 | 目标 | 副作用 |
| --- | --- | --- | --- | --- | --- |
| — | 创建 | 卖家 | 已验证 | `DRAFT` | `sale_status = OFF_SHELF`（由 `ck_listings_approved_to_list` 强制） |
| `DRAFT` | 编辑 | 卖家 | — | `DRAFT` | `content_version += 1` |
| `DRAFT` | 提交审核 | 卖家 | 至少 1 张图、字段完整 | `PENDING` | 进入审核队列；**不改 `sale_status`** |
| `PENDING` | 通过 | 运营 | **状态守卫 + 版本守卫**（见下） | `APPROVED` | 若 `R1` 成立则上架（5.2） |
| `PENDING` | 驳回 | 运营 | 必填原因 + **同一组守卫** | `REJECTED` | 记录 `reviewed_by/at`、原因；**不改 `sale_status`** |
| `PENDING` | **撤回提交** | 卖家 | — | **`DRAFT`** | 退出审核队列；**不改 `sale_status`**；防迟到审核（见下） |
| `PENDING` | 编辑 | 卖家 | **禁止**（须先撤回） | — | — |
| `REJECTED` | 编辑 | 卖家 | 无持槽订单、非 `SOLD` | `REJECTED` | 修正内容，**不自动重提** |
| `REJECTED` | 重新提交 | 卖家 | 修正后 | `PENDING` | **不改 `sale_status`**（驳回重提不得顺带上架） |
| `APPROVED` | 编辑 | 卖家 | **无持槽订单**、非 `SOLD` | `PENDING` | 撤出公开；**`sale_status := OFF_SHELF`**；`content_version += 1` |
| `APPROVED` | **下架后重新提交审核** | 卖家 | `sale_status = OFF_SHELF`、非 `SOLD` | `PENDING` | 重新进入审核队列；**通过后经 `R1` 才上架** |
| `APPROVED` | 违规复核 | 运营 | 必填原因、**无持槽订单** | `REJECTED` | 内容违规，须卖家修正后重提；落审计。有持槽订单时须先在工单内处置该订单（6.5）；**需要即时撤下时用 `ops_hidden`** |
| `APPROVED` | 运营隐藏 | 运营 | 必填原因 | 不变 | 置 `ops_hidden = true`（**不改 `sale_status`**） |
| 任意 | 解除隐藏 | 运营 | — | 不变 | `ops_hidden = false`，可见性按 `R2` 自然恢复 |

**撤回提交为什么置 `DRAFT`**：`DRAFT` 与 `OFF_SHELF` 都不公开，但 `DRAFT` 的语义是"未提交"，可以直接再次提交；用单一目标可避免依赖"该商品是否曾经过审"这种不可靠的隐含状态。

**审核守卫与防迟到审核（返工 E）**：

```sql
-- 审核决策必须同时带状态守卫与版本守卫
UPDATE listings SET moderation_status = :decision,
                    reviewed_by_id = :ops, reviewed_at = :now_ts
 WHERE id = :listing
   AND moderation_status = 'PENDING'
   AND content_version  = :reviewed_version;   -- 运营当时看到的那一版
-- 影响行数为 0 → 审核失败，提示"该商品已被卖家撤回或内容已变更，请重新审核"
```

- **为什么需要**：卖家**撤回提交**（`PENDING → DRAFT`）与运营点"通过"会竞争。若审核不带守卫，运营基于**旧版本**点下的通过会在撤回之后**照常落库**，把一件卖家已经收回的商品**自动上架**——这正是返工 E 要防的"迟到审核自动上架"。`moderation_status = 'PENDING'` 让撤回后的审核失效；`content_version` 让"内容已被改动"的旧审核结论不适用于新内容。
- **`PENDING` 期间禁止编辑**：编辑会改变 `content_version`，使运营正在审的内容与将要上架的内容不一致。卖家需要修改时**先撤回、再改、再重提**，从而保证"审核中所见"与"上架内容"永远是同一版本。
- **`SOLD` 不得提交审核**（无出边）：`SOLD` 商品的 `moderation_status` 可能仍是 `APPROVED`，但任何提交/重提动作都被状态表拒绝。

> **已售出禁止编辑**：`SOLD` 是销售轴终态，编辑、重提、再次上架在 5.2 表中**无转移**，服务层与转移表共同禁止 [返工 1]。

### 5.2 销售轴 `sale_status`

| 起始 | 动作 | 触发者 | 前置 | 目标 |
| --- | --- | --- | --- | --- |
| `OFF_SHELF` | **审核通过上架（`R1`）** | 系统 | `R1` 成立 | `ON_SALE` |
| `OFF_SHELF` | 卖家直接上架 | — | **不提供此动作** | — |
| `ON_SALE` | 接受订单 | 系统 | `orderable(l)` | `RESERVED` |
| `ON_SALE` | 卖家下架 | 卖家 | **无持槽订单** | `OFF_SHELF` |
| `RESERVED` | 订单完成 | 系统 | 双方（或运营裁决）确认 | `SOLD`（**终态**） |
| `RESERVED` | 订单取消 / 到期 / 运营 `RELEASE` | 系统 / 运营 | — | 按 `R2` 计算 |
| `SOLD` | 编辑 / 重提 / 上架 / 卖家下架 | — | **无转移** | — |

**上架的唯一入口是审核通过（返工 E）**：`OFF_SHELF → ON_SALE` **只有 `R1`** 这一条路径，即必须经过"卖家提交审核 → 运营通过"。**不存在**"卖家直接把下架商品重新上架"的动作——下架是自愿的，重新公开仍需重新审核。这是返工 E 明确要求恢复的首版规则，v2 新增的直通动作已删除。

**三条规则**：

- **`R1`（审核通过时的上架）**：`moderation_status` 由 `PENDING` 变为 `APPROVED`，且 `sale_status = 'OFF_SHELF'`，且 `NOT ops_hidden`，且**无持槽订单** → `sale_status := 'ON_SALE'`。否则保持不变（例如卖家只是补齐内容、本就下架中）。
- **`R2`（订单结束/完成时的销售轴重算）**，按顺序判定：
  1. **该商品仍有持槽订单** → `RESERVED`（独占未随本单结束而消失）
  2. 否则 `ON_SALE` ⟺ `moderation_status = 'APPROVED' AND NOT ops_hidden`；不成立则 `OFF_SHELF`
  → **运营隐藏（或审核已失效）后，订单取消/到期/释放都不得把商品自动恢复公开。** [返工 1，重点]
  → 第 1 条不可省：一笔 `FROZEN ← REQUESTED` 的订单被 `RELEASE` 时，商品可能**已被另一笔订单持槽**（这正是 INV-2 允许的情形）。若只按 `moderation_status`/`ops_hidden` 计算就会写成 `ON_SALE`，与仍在持槽的订单矛盾。**任何写回 `ON_SALE` 的语句都必须确认该商品没有持槽订单**（写语句带 `AND NOT EXISTS (SELECT 1 FROM orders WHERE listing_id = :l AND holds_slot)`）。
- **`R3`（持槽保护）**：存在持槽订单（`sale_status = 'RESERVED'`）时，**卖家**不得编辑、不得下架；**运营**的隐藏与违规复核**不受**此限制。

**其它规则**：
- `sale_status` 由**订单领域服务**与上架/下架服务写入，不提供卖家直改接口。
- **两条轴仍是两个独立列、各自有转移表**，但**不是互不相干**：`ck_listings_approved_to_list` 把它们约束成"未过审 ⇒ 必然 `OFF_SHELF`"。因此**任何进入 `DRAFT`/`PENDING`/`REJECTED` 的路径都会把销售轴重置为 `OFF_SHELF`**，重新公开只能等审核通过后由 `R1` 完成。`R2`/`R3` 是两者其余的交互点。
- 运营隐藏**不自动冻结**订单（否则等于用隐藏制造冻结，违反 INV-9）；需要处置时由运营在工单内显式冻结（6.5、6.7）。已存在的持槽订单**照状态机继续走**，其快照封面仍可读 [裁决 8]。

### 5.3 公开可见性矩阵

| `moderation_status` | `ops_hidden` | `sale_status` | 公开可读 | 可下单 | 默认列表 |
| --- | --- | --- | --- | --- | --- |
| `APPROVED` | false | `ON_SALE` | ✅ | ✅ | ✅ |
| `APPROVED` | false | `RESERVED` | ✅ | ❌ | ✅ |
| `APPROVED` | false | `SOLD` | ✅（只读） | ❌ | ❌（经详情/旧链接/收藏/卖家过滤可达） |
| `APPROVED` | false | `OFF_SHELF` | ❌ | ❌ | ❌ |
| `APPROVED` | **true** | 任意 | ❌ | ❌ | ❌ |
| `DRAFT`/`PENDING`/`REJECTED` | 任意 | **必为 `OFF_SHELF`**（`ck_listings_approved_to_list`） | ❌ | ❌ | ❌ |

以上四列还需 `seller.state = ACTIVE`。未过审行的 `sale_status` 不是自由取值，而是被 CHECK 固定为 `OFF_SHELF`。

> `SOLD` **保持公开只读**（收藏与旧链接不立即失效，前端已有"已售出"标签），**运营可下架**（`ops_hidden`），**默认列表只含 `ON_SALE`/`RESERVED`**。[裁决，返工 9，C-05 关闭]

### 5.4 商品不变式

| 编号 | 不变式 |
| --- | --- |
| LIST-1 | 未过审（`DRAFT`/`PENDING`/`REJECTED`）⇒ `sale_status = OFF_SHELF`（DB CHECK `ck_listings_approved_to_list`） |
| LIST-2 | 存在持槽订单 ⇒ 卖家不得编辑、不得下架（`R3`） |
| LIST-3 | `sale_status = SOLD ⇒ 无编辑 / 无重提 / 无再上架` |
| LIST-4 | 销售轴恢复只经 `R2`，且**只在订单终止/完成时**应用；运营隐藏**不得**被取消/到期逻辑清除 |
| LIST-5 | 运营隐藏与内容复核不改变 `sale_status`，不破坏 `SOLD` 记录 |
| LIST-6 | **上架唯一入口是审核通过（`R1`）**；无卖家直通 `ON_SALE` 的动作 |
| LIST-7 | `PENDING` 期间卖家不得编辑；撤回置 `DRAFT`；审核决策带**状态 + 版本**双重守卫，撤回或改版后迟到的审核不得生效 |

---

## 六、订单状态机

### 6.1 状态表与槽位/来源/确认时间真值表

| 状态 | `holds_slot` | `frozen_from_status` | 历史确认次数 | `first_confirmed_at` | `completion_kind` | 语义 |
| --- | --- | --- | --- | --- | --- | --- |
| `REQUESTED` | `false` | `NULL` | 0 | `NULL` | `NULL` | 买家已发起，等卖家处理 |
| `RESERVED` | **`true`** | `NULL` | 0 | `NULL` | `NULL` | 卖家已接受，商品被独占，等约见 |
| `AWAITING_CONFIRMATION` | **`true`** | `NULL` | **1** | **`NOT NULL`** | `NULL` | 一方已确认，等另一方 [裁决 4] |
| `COMPLETED` | `false` | `NULL` | **1 或 2** | `NOT NULL` | **`MUTUAL`(2) / `ADMIN_ADJUDICATED`(1)** | 成交（终态） |
| `CANCELLED` | `false` | `NULL` | **0 或 1** | 随次数 | `NULL` | 取消（终态）；**保留处置前的真实确认**（返工 A） |
| `EXPIRED` | `false` | `NULL` | 0 | `NULL` | `NULL` | 到期未处理（终态） |
| `FROZEN` | **`= (frozen_from_status <> 'REQUESTED')`** | ∈ {`REQUESTED`,`RESERVED`,`AWAITING_CONFIRMATION`} | **`= (frozen_from_status = 'AWAITING_CONFIRMATION')`** | 同上 | `NULL` | 需人工处理；来源决定是否继续独占 |

> 该表与 4.5 的四条 CHECK **一一对应**，即：这些行是数据库允许的**全部**组合，其余组合写入即失败。特别地：`REQUESTED`/`CANCELLED`/`EXPIRED` **不可能**持有槽位；`FROZEN` 必须带来源；`AWAITING_CONFIRMATION` 必须有 `first_confirmed_at`；`COMPLETED` 的确认次数由 `completion_kind` 决定且**不得由运营补写**。

### 6.2 完整状态转移表

| 起始 | 动作 | 角色 | 前置条件 | 目标 | 槽位变化 |
| --- | --- | --- | --- | --- | --- |
| — | 创建预约 | 已验证买家 | `orderable(listing)`、非本人商品、未被拉黑、账号 ACTIVE、幂等键有效 | `REQUESTED` | 不变（false） |
| `REQUESTED` | 接受 | **卖家** | 账号 ACTIVE、商品仍 `orderable` 且**无其他持槽订单**、**未过期（获锁后权威时钟）** | `RESERVED` | **false → true** |
| `REQUESTED` | 拒绝 | 卖家 | — | `CANCELLED` | 不变 |
| `REQUESTED` | 取消 | 买家 | — | `CANCELLED` | 不变 |
| `REQUESTED` | 到期任务 | 系统 | `:now >= expires_at` | `EXPIRED` | 不变 |
| `REQUESTED` | **被举报** | 系统 | 举报目标为**本订单** | `FROZEN`（`frozen_from_status=REQUESTED`） | **不变（false）** ← 关键 |
| `REQUESTED` | 任何其它动作 | — | 状态守卫失败 | 拒绝（`409`） | 不变 |
| `RESERVED` | 首次确认 | 买家或卖家 | 本方未确认、**未过期** | `AWAITING_CONFIRMATION` | 保持 true |
| `RESERVED` | 取消 | 买家或卖家 | **尚无任何确认** | `CANCELLED` | **true → false** |
| `RESERVED` | 到期任务 | 系统 | `:now >= expires_at` **且无人确认** | `EXPIRED` | **true → false** |
| `RESERVED` | 被举报 | 系统 | 举报目标为本订单 | `FROZEN` | **保持 true** |
| `AWAITING_CONFIRMATION` | 第二次确认 | 另一方 | 本方未确认 | `COMPLETED` | **true → false** |
| `AWAITING_CONFIRMATION` | 取消 | — | **禁止**（无此转移） | — | — |
| `AWAITING_CONFIRMATION` | 48h 任务 | 系统 | `:now >= first_confirmed_at + 48h` | `FROZEN` | 保持 true |
| `AWAITING_CONFIRMATION` | 被举报 | 系统 | 举报目标为本订单 | `FROZEN` | 保持 true |
| `FROZEN` | 运营 `RESTORE` | 运营 | 见 6.5 复校验 | 回原状态，或转 `EXPIRED` | 见 6.5 |
| `FROZEN` | 运营 `RELEASE` | 运营 | 来源 ∈ 三者**任一** | `CANCELLED` | 释放（`false`） |
| `FROZEN` | 运营 `COMPLETE` | 运营 | **仅**来源 = `AWAITING_CONFIRMATION` | `COMPLETED`（`completion_kind = ADMIN_ADJUDICATED`） | 释放（`false`） |
| `FROZEN` | 运营 `NO_ACTION` | 运营 | — | 保持 `FROZEN` | 不变 |
| `COMPLETED` | 评价 | 双方各一次 | `status = COMPLETED` | — | — |

**终态**：`COMPLETED`、`CANCELLED`、`EXPIRED`。终态订单**不接受**任何转移（6.7）。

**通用要求**：每一次状态变更多必须有 `UPDATE ... WHERE id = :id AND status = :expected_from` 形式的状态守卫，**影响行数为 0 即视为冲突并回滚**（避免锁外的陈旧判断写坏状态）。

### 6.3 关键裁决落点（本文重点）

**(a) `REQUESTED` 被举报不得制造 FROZEN 独占 [裁决 5，INV-2]**

`REQUESTED` 订单被举报时：
- 订单进入 `FROZEN`，`frozen_from_status = 'REQUESTED'`，**`holds_slot` 保持 false**（由 `ck_orders_slot_status` 强制，不是靠约定）；
- 因此**不占用** `uq_orders_active_slot`，商品对其他买家**仍可被接受**；
- 同时为该订单创建 `DisputeTicket(kind=REPORT)`；`FROZEN` 状态本身已使 `accept` 不可用，无需额外暂停；
- 解冻时按 `frozen_from_status = 'REQUESTED'` 复校验。

> 对比：若把 `REQUESTED` 举报做成占槽的 `FROZEN`，就会出现**一笔未接受的请求凭举报锁死商品**，违反 INV-2，AC-13 的对称情形（"零独占被制造"）也无法通过。

**(b) 举报商品或消息不得冻结第三方订单 [裁决 5]**

`Report` 的目标若是 `listing`、`message` 或 `review`，系统**只**创建 `DisputeTicket`，**不选择、不冻结任何订单**。冻结订单的唯一入口是：举报目标**就是该 `order`**，或**系统规则**（48h 升级、封禁连带）。客户端**无法**指定要冻结哪一笔订单。

**(c) 到期与接受的竞争 [AC-09，返工 3]**

两者都遵守 INV-6 的固定锁序，且**都在取得商品行锁之后**才取权威时钟并判定：

```
接受：
  BEGIN
  SELECT ... FROM users  ... FOR SHARE            -- 参与者，按 id 升序
  SELECT ... FROM listings WHERE id=:l FOR UPDATE  -- 商品锁
  SELECT ... FROM orders   WHERE id=:o FOR UPDATE  -- 订单锁
  SELECT clock_timestamp() AS now_ts               -- ← 权威时钟，锁后取一次
  校验 status='REQUESTED' AND :now_ts < expires_at AND orderable(listing)
  UPDATE orders SET status='RESERVED', holds_slot=true
  COMMIT

到期任务：
  BEGIN
  SELECT ... FROM listings WHERE id=:l FOR UPDATE
  SELECT ... FROM orders   WHERE id=:o FOR UPDATE
  SELECT clock_timestamp() AS now_ts
  校验 status='REQUESTED' AND :now_ts >= expires_at
  UPDATE orders SET status='EXPIRED'
  COMMIT
```

**先拿到商品锁者生效**；后到者读到已变更状态并**放弃**（幂等无副作用）。因此不存在"既过期又被接受"。

**为什么必须是 `clock_timestamp()`**：`now()`（`transaction_timestamp()`）在事务开始时即固定。若接受事务先排队等商品锁 3 秒，`now()` 仍是 3 秒前的值，可能把一个**已经过期**的订单判定为未过期并接受。获锁后取一次 `clock_timestamp()` 才代表"我们真正做判定的那一刻"。[返工 3]

**并且**：`accept`/`confirm`/`cancel` **各自**都必须做到期校验，**不能只靠 cron**：
- `accept`：`:now_ts >= expires_at` → 拒绝并（可选）直接转 `EXPIRED`；
- `confirm`（首次或第二次）：`RESERVED` 且 `:now_ts >= expires_at` → 拒绝并转 `EXPIRED`；`AWAITING_CONFIRMATION` 且 `:now_ts >= first_confirmed_at + 48h` → 拒绝并转 `FROZEN`；
- 定时任务是**兜底扫描**（那些无人再触碰的订单），**不是**到期判定的唯一来源。

**(d) 审核编辑与接受的竞争 [AC-09]**

同一把商品锁串行化：

- 编辑：`FOR UPDATE` 商品 → 校验**无持槽订单**与**非 SOLD** → 置 `PENDING`（撤出公开）。
- 接受：`FOR UPDATE` 商品 → 校验 `orderable`（含 `sale_status = ON_SALE`、`moderation_status = APPROVED`、`NOT ops_hidden`）。

**编辑先到** → 商品变 `PENDING`，接受因 `orderable` 失败而 `409`；
**接受先到** → 商品存在持槽订单，编辑因 `R3` 前置失败而 `409`。
两者不会同时成功。

**(e) 48h 起算与 24h 到期的边界 [裁决 4]**

- `first_confirmed_at` 在**首次确认事务内**用该事务的**权威时钟**写入，48h 从此值起算，**不**从约见时间、也**不**从任务扫描时间起算；
- **约见后 24h 到期只作用于 `RESERVED`**（无人确认）。进入 `AWAITING_CONFIRMATION` 后该规则**失效**；
- **禁止**后台任务把 `AWAITING_CONFIRMATION` 的订单取消或自动完成 [裁决 4]；到期任务必须带 `status = 'RESERVED' AND buyer_confirmed_at IS NULL AND seller_confirmed_at IS NULL` 守卫。

### 6.4 `expires_at` 语义

| 状态 | `expires_at` | 到期动作 |
| --- | --- | --- |
| `REQUESTED` | `created_at + 24h` | → `EXPIRED` |
| `RESERVED` | `meeting_at + 24h` | → `EXPIRED`（**仅当无人确认**） |
| `AWAITING_CONFIRMATION` | `NULL`（改由 `first_confirmed_at + 48h` 判定） | → `FROZEN` |

### 6.5 运营解冻复校验与处置白名单 [裁决 5，返工 2]

解冻/处置**不是**简单回退状态。`resolution` 与**目标订单状态**的对应关系如下（消歧：`RELEASE` 的目标是 `CANCELLED`）：

| resolution | 目标订单状态 | 销售轴（商品） | 允许条件 | 拒绝条件 |
| --- | --- | --- | --- | --- |
| `RESTORE` | 按 `frozen_from_status` 复校验后回到**原状态** | **不变**：回到持槽状态时**保持 `RESERVED`，不按 `R2` 重算** | 复校验全部通过 | 任一校验失败 → 见下（转 `EXPIRED` 或**保持 `FROZEN`**） |
| `RELEASE` | **`CANCELLED`** | **按 `R2` 重算**（订单终止，槽位释放） | `frozen_from_status ∈ {REQUESTED, RESERVED, AWAITING_CONFIRMATION}`（**三者任一**） | 订单已是终态（`TICKET_ACTION_FORBIDDEN`） |
| `COMPLETE` | **`COMPLETED`**（`completion_kind = ADMIN_ADJUDICATED`） | → `SOLD` | **仅当** `frozen_from_status = 'AWAITING_CONFIRMATION'` | `frozen_from_status ∈ {REQUESTED, RESERVED}` → **拒绝**；订单已是终态 → 拒绝 |
| `NO_ACTION` | 保持 `FROZEN` | 不变 | 始终可用 | — |

**`R2` 的适用范围（返工 B）**：`R2`（"`ON_SALE` ⟺ `APPROVED` 且非 `ops_hidden`"）**只在订单终止或完成时应用**——即 `RELEASE → CANCELLED`、复校验失败 `→ EXPIRED`、`COMPLETE → SOLD`。**恢复持槽状态（`RESTORE → RESERVED` / `→ AWAITING_CONFIRMATION`）时不得触碰销售轴**：商品必须保持 `RESERVED`。若在解冻时按 `R2` 把商品改回 `ON_SALE`，会立刻出现"商品可被他人下单，而订单仍持槽"的矛盾状态。

**`RELEASE` 必须覆盖 `REQUESTED` 来源（返工 B）**：`FROZEN ← REQUESTED` 的订单**没有其它取消路径**——`cancel` 只接受 `REQUESTED`/`RESERVED`（6.2），而该订单已是 `FROZEN`。因此 `RELEASE` 对三种来源**一律开放**，它是这类订单唯一的终止方式。该路径**只对运营开放**：当事人不能借"举报后被冻结"自行取消订单（否则举报会变成绕过状态机的逃生通道）。

**`COMPLETE` 的硬约束**：运营处置**不得**让一笔**未被接受的请求**（`FROZEN ← REQUESTED`）成交，**也不得**让一笔**无人确认的预约**（`FROZEN ← RESERVED`）成交——两者都缺少足以证明交易意愿的确认。`COMPLETE` 只用于"一方已确认、另一方长期不响应"的僵局，且**只置 `completion_kind = 'ADMIN_ADJUDICATED'`，绝不补写缺席方的确认时间**（4.5 约束 (4) 强制：`ADMIN_ADJUDICATED` 时真实确认次数必须恰为 1）。

**`RESTORE` 的复校验表**：

| `frozen_from_status` | 复校验步骤 | 可能结果 |
| --- | --- | --- |
| `REQUESTED` | ① `:now_ts < expires_at`？② 商品是否已有其他持槽订单？ | 均通过 → 回 `REQUESTED`（`holds_slot = false`）；① 失败 → `EXPIRED`；② 失败 → `EXPIRED` |
| `RESERVED` | ① `:now_ts < meeting_at + 24h`？② 独占冲突？ | 均通过 → 回 `RESERVED`（`holds_slot = true`）；① 失败 → `EXPIRED`；② 失败 → **保持 `FROZEN`** 并升级工单 |
| `AWAITING_CONFIRMATION` | ① `:now_ts < first_confirmed_at + 48h`？② 独占冲突？ | 均通过 → 回 `AWAITING_CONFIRMATION`；① 失败 → **保持 `FROZEN`** 并重新派单；② 失败 → 保持 `FROZEN` |

> **销售轴处理**：上表三个"均通过"分支都**回到持槽状态**，商品**保持 `RESERVED`，不应用 `R2`**；只有在结果为 `EXPIRED`（槽位释放）时才应用 `R2`。

**回到持槽状态前，必须重新申请商品锁**并确认 `uq_orders_active_slot` 未被占用；若被占用，**不得**强行置位（数据库会拒绝），应捕获并转入冲突分支。

**所有处置**必须走**同一领域服务**、在**同一事务**内更新 `order` / `listing` / `ticket` / `TicketAction` / outbox，且以 `UPDATE ... WHERE id=:o AND status='FROZEN'` 的守卫保证并发唯一性。**不允许**后台直改 `status` [裁决 5，AC-14]。

### 6.6 封禁后的存量订单 [裁决 6]

封禁是**运营动作**（非客户端举报），因此可以连带处理订单，但仍须经领域服务：

1. **撤销全部会话**（使长连接与 REST 会话失效）；锁序：目标用户行 `FOR UPDATE` → 其商品 → 其订单 → 其会话；
2. 该用户的公开商品全部**运营隐藏**（`ops_hidden = true` + 原因），**不**改 `sale_status`（保留 `SOLD` 等历史）；
3. **持槽订单**（`holds_slot = true`）→ `FROZEN`（**保持 true**）+ `DisputeTicket(kind=BAN_FALLOUT)`，交运营处置；
4. **未持槽订单**（`REQUESTED`）→ 关闭为 `CANCELLED`（不占槽，无独占影响）；
5. **不承诺**被封禁用户继续调用原交易接口——认证已撤销，这是裁决 6 明确禁止的矛盾状态。

### 6.7 终态与举报：只能开工单，不可复活 [返工 2，INV-9]

- 终态 = `COMPLETED` / `CANCELLED` / `EXPIRED`。
- 对**终态订单**、**已隐藏评价**、**历史消息**、**已隐藏/已售出商品**的举报：**只建 `DisputeTicket`**，不做任何状态变更。
- 在终态订单上，工单可用的 `resolution` 仅 `NO_ACTION`，以及对**可见性/账号**的动作（隐藏评价、隐藏商品、封禁）。`RESTORE` / `RELEASE` / `COMPLETE` **一律拒绝**。
- **不可复活**：任何路径都不得把终态订单改回 `REQUESTED`/`RESERVED`/`AWAITING_CONFIRMATION`，也不得使其 `holds_slot = true`。
- **数据库与代码双重守卫**：领域服务一律以 `UPDATE orders SET ... WHERE id=:o AND status='FROZEN'` 执行处置；终态订单影响行数为 0 → 拒绝（`TICKET_ACTION_FORBIDDEN`）。`RESTORE`/`RELEASE` 恢复目标也必须在同一事务内重新通过 `ck_orders_slot_status` 与 `uq_orders_active_slot` 校验。

---

## 七、角色—动作权限矩阵

**矩阵的列是"对该资源的关系"，不是账号上的永久角色标签。** 同一用户在不同资源上可能同时是 `S`（自己发布商品的卖家）与 `B`（别人商品的买家）；`S`/`B` 只表达"已验证"与"在该资源上的身份"，不写入账号。

角色：**G** 游客、**U** 已登录未验证、**B** 已验证买家、**S** 已验证卖家（本人商品）、**O** 运营/管理员、**X** 被封禁。

| 动作 | G | U | B | S | O | X |
| --- | --- | --- | --- | --- | --- | --- |
| 浏览公开商品/配置 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 收藏 / 取消收藏 | ❌ | **✅**¹⁰ | ✅ | ✅ | ✅ | ❌ |
| 发起会话 | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ |
| 发送消息 | ❌ | ❌ | ✅¹ | ✅¹ | ✅¹ | ❌ |
| 创建商品/保存草稿 | ❌ | ❌ | ❌ | ✅ | ✅ | ❌ |
| 提交审核 / 下架 / 重提 | ❌ | ❌ | ❌ | ✅² | ✅ | ❌ |
| 查看本人驳回原因 | ❌ | ❌ | ❌ | ✅ | ✅ | ❌ |
| 创建预约（下单） | ❌ | ❌ | ✅³ | ❌⁴ | ❌ | ❌ |
| 接受 / 拒绝预约 | ❌ | ❌ | ❌ | ✅⁵ | ❌¹¹ | ❌ |
| 取消订单 | ❌ | ❌ | ✅⁶ | ✅⁶ | ❌¹¹ | ❌ |
| 确认成交 | ❌ | ❌ | ✅⁶ | ✅⁶ | ❌¹¹ | ❌ |
| 评价 | ❌ | ❌ | ✅⁷ | ✅⁷ | ❌ | ❌ |
| 举报 | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ |
| 拉黑 / 解除拉黑 | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ |
| 提交注销 | ❌ | ✅ | ✅ | ✅ | ✅ | ❌ |
| 审核商品 / 处置工单 / 封禁 | ❌ | ❌ | ❌ | ❌ | ✅⁸ | ❌ |
| **冻结订单 / 建工单 / 隐藏评价** | ❌ | ❌ | ❌ | ❌ | ✅¹¹ | ❌ |
| **工单文字补充** | ❌ | ❌ | ✅¹² | ✅¹² | ❌¹³ | ❌ |
| 查看私密会话证据 | ❌ | ❌ | ❌ | ❌ | ✅⁹ | ❌ |

**脚注**：

1. 需会话成员；被拉黑、被封禁或账号非 `ACTIVE` 时禁止新消息。
2. 需 `moderation_status` 允许、且**无持槽订单**、非 `SOLD`（`R3`）。
3. 需已验证、非本人商品、商品 `orderable`、双方无拉黑、双方账号 `ACTIVE`。
4. 卖家不能购买自己的商品。
5. 仅该订单的 `seller_id` 本人。
6. 仅订单双方；`AWAITING_CONFIRMATION` 起禁止取消；`FROZEN` 期间禁止。
7. 仅 `COMPLETED` 订单双方各一次。
8. 普通用户**不得**访问后台；管理员强制 TOTP [契约 §Rules]。
9. **仅经举报绑定的审计视图**，按工单范围授权，并落 `AuditLog` [契约 §Rules，裁决 7]。
10. **已登录未验证可收藏**——收藏是私密低风险动作，与前端设计一致；未验证只在**交易与通信**上受限 [返工 7]。
11. **运营不得代替用户执行普通领域动作**。运营只能通过**工单处置**（`RESTORE`/`RELEASE`/`COMPLETE`/`NO_ACTION`，见 6.5，受 6.7 限制）与**审计**改变订单状态；**不得**以运营身份调用 `accept`/`reject`/`cancel`/`confirm`/评价接口 [返工 7]。
12. 仅该工单的**参与人**（服务端按关联资源解析，见 14.5）。
13. 运营不通过该接口"补充说明"，运营的记录走 `TicketAction`。

**权限实现原则**：前端隐藏入口只是体验；**所有判定在服务端**，且查询层必须对"公开/本人/运营"三类**分别构造查询集**，不接受客户端传入的可见性参数 [契约 §Rules，AC-03]。运营端只能访问后台路由，且不得绕过领域服务直改模型字段。

---

## 八、事务、锁序与数据库约束

### 8.1 固定锁序（INV-6，返工 3、返工 6）

```
0. 参与用户行     SELECT ... FROM users         WHERE id IN (...) ORDER BY id FOR SHARE
1. 商品行         SELECT ... FROM listings      WHERE id = :listing      FOR UPDATE
2. 订单行         SELECT ... FROM orders        WHERE id = :order        FOR UPDATE
3. 会话行（消息）  SELECT ... FROM conversations WHERE id = :conv         FOR UPDATE
4. 上传行         SELECT ... FROM uploads       WHERE id IN (...) ORDER BY id FOR UPDATE
```

- **用户行在最前**：任何需要"参与者必须 `ACTIVE`"或"未被拉黑"的动作，先对涉及的用户行取 `FOR SHARE`（按 id 升序）。封禁与拉黑对目标用户取 `FOR UPDATE`——两者冲突，因此与发消息、下单、接受**天然串行化**，不会出现"封禁提交后仍发出消息"。
- **权威时钟在最后一把锁之后取一次**（INV-5）：`SELECT clock_timestamp()`。
- **发消息必须锁双方用户行**（`FOR SHARE`）+ 会话行 + 上传行：若只锁会话行，发送事务可能在封禁/拉黑提交后仍然成立，出现"已被封禁者发出消息"。**不得**以"后缀子集"为由跳过用户行。
- 允许跳过锁的前提只有一个：该动作的**语义完全不涉及**被跳过的聚合。目前只有**单聚合维护任务**满足（如 `cleanup_orphan_uploads` 只锁上传行，因为它不读用户/商品/订单语义，且必须在取锁后**重新确认引用关系**）。除此之外不得跳锁。
- 多行同类型**按主键升序**获取。
- 只读路径不取锁，改用单个 `SELECT` 的一致性快照语义。

### 8.2 数据库强制项汇总

| 约束 | 目的 |
| --- | --- |
| `uq_orders_active_slot`（partial unique） | INV-1：一商品至多一个持槽订单 |
| `ck_orders_slot_status`（双向真值表） | 槽位只属于 `RESERVED`/`AWAITING_CONFIRMATION`，以及**非 `REQUESTED` 来源**的 `FROZEN` |
| `ck_orders_frozen_origin`（双向） | `FROZEN` 必有来源，非 `FROZEN` 必无来源，来源值域受限 |
| `ck_orders_first_confirm`（双向真值表） | 确认时间只存在于已进入确认流程的状态 |
| `ck_orders_confirm_coherent` | 双方确认字段与 `first_confirmed_at`、状态三者自洽 |
| `ck_orders_listing_buyer_seller`（`buyer_id <> seller_id`） | 不能自买 |
| `ck_listings_approved_to_list` | 未过审（`DRAFT`/`PENDING`/`REJECTED`）一律 `OFF_SHELF`；上架唯一入口是 `R1` |
| `ck_listings_ops_hidden` | 运营隐藏标记成套 |
| `ck_reports_exactly_one_target` | 举报恰好一个目标（四类） |
| `uq_messages_conversation_seq` | 消息序号唯一，无重复 |
| `uq_messages_sender_client_id` | `client_id` 幂等去重（**按发送者隔离**） |
| `fk_messages_sender_is_member`（复合外键） | 发送者必须是会话成员 |
| `ck_messages_not_empty` | 正文与附件至少其一 |
| `uq_favorites_user_listing` | 收藏幂等 |
| `uq_blocks_pair` | 拉黑幂等 |
| `uq_orders_review_author` | 每方一次评价 |
| `uq_listing_images_position` + `CHECK 0..8` | 每商品至多 9 张 |
| `ON DELETE RESTRICT`（`ListingImage.upload_id`、`Message.attachment_id`、`Order.cover_upload_id`、`ReportEvidence.upload_id`） | 被引用的上传不可被清理删除 |
| `CHECK(price_cents >= 0)`、`CHECK(rating BETWEEN 1 AND 5)`、`CHECK(last_read_seq >= 0)` | 值域 |

**原则**：并发正确性**必须**由数据库约束保证，而非仅靠应用层检查；应用层检查用于给出友好错误。

### 8.3 状态复核必须在获锁之后

任何"读状态 → 判断 → 写状态"的三步都必须**发生在同一把锁的保护范围内**，并使用锁后取得的权威时钟：

- **禁止**在事务开头（或事务外）读一次 `User.state` / `UserBlock` / `Listing.sale_status` / `Order.status`，然后在取锁后直接据此写入；
- 复核内容**按动作区分**（这是返工 D 的要点，不能一律套用）：

  | 动作 | 复核账号 `ACTIVE` | 复核双向 `UserBlock` | 复核商品/订单 |
  | --- | --- | --- | --- |
  | `message.send`（**新**消息） | ✅（双方） | ✅（双方） | — |
  | `order.create`（**新**预约） | ✅（双方） | ✅（双方） | ✅ `orderable` |
  | `order.accept` | ✅（双方） | **❌ 不复核** | ✅ `orderable` + 订单状态守卫 + 未过期 |
  | `order.confirm` / `cancel` / `complete` | ✅（双方） | **❌ 不复核** | ✅ 订单状态守卫 + 未过期 |
  | 举报 / 评价 | ✅（发起方） | ❌ | ✅ 参与者关系 |

- **拉黑只阻断"新通信"与"新预约"，不得阻断既有订单的动作**（AC-12、15.1）：一笔已经存在的 `REQUESTED` 订单，即使双方随后互相拉黑，卖家**仍可接受**——`accept` 属既有交易的必要动作。若在此处复核 `UserBlock`，就会让拉黑变成"用拉黑单方面冻结对方订单"的工具，与裁决 6 冲突。
- 领域服务的写语句一律带 `WHERE ... AND status = :expected_from`，**影响行数为 0 即回滚**。

---

## 九、幂等：scope 与 bodyhash（返工 4）

### 9.1 适用范围与强制性

契约要求 `Idempotency-Key`（UUID）用于**订单动作**：创建 / 接受 / 取消 / 确认 / 举报。消息使用 `client_id`（第十三节），不叠加 `Idempotency-Key`。

- **`Idempotency-Key` 为必需**：缺失 → `400 IDEMPOTENCY_KEY_REQUIRED`，**不执行**。理由：这些动作都有不可逆副作用，允许"无键"等于给客户端留一条绕过幂等的路径。
- **动作标识（scope）**是**动作级**而非端点级：`order.create`、`order.accept`、`order.cancel`、`order.confirm`、`order.report`。

### 9.2 `IdempotencyKey` 模型

| 字段 | 说明 |
| --- | --- |
| `user_id` | 发起人 |
| `scope` | 如 `order.accept` |
| `key` | 客户端提供的 UUID |
| `body_hash` | **规范化请求（含目标资源 ID）的 SHA-256**，见 9.4 |
| `status` | `IN_PROGRESS` / `COMPLETED` |
| `response_body` / `response_status` | 首次执行的响应快照（可空，`IN_PROGRESS` 时为空） |
| `resource_id` | 首次执行产生的资源 ID（如订单 ID） |
| `created_at` / `expires_at` | 保留期（配置项，见 9.6） |

**UNIQUE(user_id, scope, key)** —— 幂等域以**用户**为界。

### 9.3 判定矩阵（对应 AC-06）

`body_hash` 的输入见 9.4。**回放前只校验"身份 + 查看权限"，不校验"动作是否仍可执行"**（9.5）——否则一次成功的 `accept` 重试会因为订单已不是 `REQUESTED` 而必然失败。

| 情形 | 判定 | 行为 |
| --- | --- | --- |
| 同用户 + 同 scope + 同 key + **同** `body_hash` + `COMPLETED` | 重试 | **返回首次响应快照**（如 `resource_id`），不重复写 |
| 同用户 + 同 scope + 同 key + **不同** `body_hash` | 键重用冲突 | **`409 IDEMPOTENCY_KEY_REUSED`**，拒绝执行 |
| 同用户 + 同 scope + 同 key + `IN_PROGRESS` | 首请求仍在执行 | **`409 IDEMPOTENCY_IN_PROGRESS`**（可重试） |
| **不同用户** + 同 key | 幂等域不同 | 视为**独立新请求**，互不影响（`user_id` 在唯一键内） |
| 无 key | 违反 9.1 | `400 IDEMPOTENCY_KEY_REQUIRED` |

### 9.4 `body_hash` 计算（返工 4）

`body_hash` **必须覆盖全部语义输入**，否则两次语义不同的请求会被误判为同一次重试：

```
canonical := json.dumps({
    "scope":    scope,                                  # 如 "order.accept"
    "resource": target_resource_ids,                    # 路径/查询中的目标资源 ID
    "body":     semantic_body                           # 请求体全部语义字段
}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
body_hash := sha256(canonical.encode("utf-8")).hexdigest()
```

- **目标资源 ID 必须入 hash**：`order.create` 含 `listing_id`；`order.accept`/`cancel`/`confirm`/`report` 含 `order_id`。否则"同一键 + 不同订单"会被误判为同一请求并返回**另一笔订单**的响应快照。
- **请求体全部语义字段必须入 hash**，**尤其包括 `meeting_at`、`meeting_place`、`note`、`reason`**：这些字段改变的是**语义**（约见时间不同就是不同的预约），不属于"非确定性字段"。**不得**以"时间戳"为由排除 `meeting_at`。
- **明确排除**的只有：`Idempotency-Key` 头自身、传输层字段（`Content-Length`、`User-Agent`、追踪头）。
- 规范化：键名排序、UTF-8、紧凑分隔符（无多余空白）、数组保序。
- `SHA-256` 十六进制小写。

### 9.5 执行流程：先鉴权，再回放；同事务，savepoint（返工 4）

```
1. 认证：解析会话 → 得到 request.user；未认证 → 401。           ← 先鉴权
2. 回放前校验（只查"身份 + 能不能看这个结果"）：
     - 幂等记录属于同一 user_id；
     - 调用者**仍是**该资源的可见者（资源归属/参与者身份、账号未被封禁、
       资源未被隐藏）——决定"能不能把这个快照返回给你"。
   **不在此处校验"动作是否仍可执行"**：不得要求订单仍处于 `REQUESTED`、
   商品仍 `orderable` 等。那属于**首次执行**的前置条件，放在第 3 步获锁后判定。
3. 事务内：
   BEGIN
     INSERT INTO idempotency_keys (user_id, scope, key, body_hash, status)
       VALUES (..., 'IN_PROGRESS')
       ON CONFLICT (user_id, scope, key) DO NOTHING;             ← 唯一冲突不炸事务
     IF 未插入（已存在）:
         读取已存在行
         COMPLETED 且 body_hash 相同  → 返回 response_body / resource_id（不再写）
         body_hash 不同                 → 409 IDEMPOTENCY_KEY_REUSED
         IN_PROGRESS                    → 409 IDEMPOTENCY_IN_PROGRESS
     ELSE:
         取锁（8.1）→ 领域写 → 写 outbox
         同事务内 UPDATE idempotency_keys SET status='COMPLETED',
                                     response_body=..., resource_id=...
   COMMIT
```

**四条硬性要求**：

1. **先鉴权再回放，但只鉴"身份与可见性"**：命中幂等记录时，**不得**直接返回快照——必须重新确认调用者身份与查看权限（账号可能已被封禁、资源已变更归属）。回放只跳过"重复执行"，不跳过"你是否还能看"。
   同时**不得**用"动作是否仍可执行"当回放门槛：成功的 `accept` 已把订单从 `REQUESTED` 改为 `RESERVED`，若回放时还要求状态可迁，**任何成功请求的重试都会失败**，幂等就失去意义。**状态迁移校验只发生在首次执行路径、且在获锁之后**（8.3）。
2. **唯一冲突必须用可继续的事务**：用 `INSERT ... ON CONFLICT DO NOTHING`，或在嵌套 `transaction.atomic()`（savepoint）中捕获 `IntegrityError`。**禁止**让唯一冲突把整个事务置为 aborted 后继续读写。
3. **幂等记录与领域写必须同一事务**：领域写回滚 → 幂等记录一并回滚 → 客户端重试会**真正重跑**（正确）；只有两者原子提交，才不存在"记录说做过、实际没做"。
4. **并发同键**：由 `UNIQUE(user_id, scope, key)` 串行化，后到者走 9.3 的第二、三行。

### 9.6 保留期与重试窗口风险（返工 4）

- 幂等记录保留期与**数据保留**分离，是**配置项**（默认 24 小时），到期由 `purge_expired_idempotency_keys` 清理。**该默认值属运营决策，不是法定期限**（INV-8）。
- **清理后重试的风险必须写明**：键被清理之后，客户端若用**同一个 key** 重试，服务端会把它当作**全新请求**执行。届时的保护只剩领域层自身的守卫：
  - 状态守卫（`WHERE status = :expected_from`）会拒绝不合法的重复动作；
  - 业务唯一约束（`uq_orders_active_slot`、`uq_messages_sender_client_id`、`uq_orders_review_author`）会拒绝重复的资源创建；
  - **但**"同一次请求恰好落在两次合法转移之间"的重复副作用无法由幂等表阻止。
  → 因此 **24h（可配置）是"重试安全窗口"的下界，不是无限保证**；客户端对**新**请求必须使用**新** key。此风险在文档与客户端约定中都必须声明。

---

## 十、领域事件：提交后投递

### 10.1 Outbox 模式（INV-7）

**问题**：状态变更写数据库、通知投递到 Channels/Celery 是两次写，双写必然存在不一致窗口。
**方案**：状态变更与事件**同事务**写入 `OutboxEvent`；事务**提交后**（`transaction.on_commit`）才投递。

**OutboxEvent**：`id`、`event_type`、`aggregate_type`、`aggregate_id`、`payload` JSONB、`dedup_key` **UNIQUE**、`created_at`、`published_at`（可空）、`attempts`、`last_error`。

### 10.2 事件清单

| 事件 | 触发 | 主要消费者 |
| --- | --- | --- |
| `order.requested` / `order.accepted` / `order.cancelled` | 订单状态转移 | 通知、WS 推送 |
| `order.confirmed` / `order.completed` | 双确认 | 通知、开启评价 |
| `order.expired` / `order.frozen` | 任务或举报 | 通知、工单 |
| `message.created` | 消息入库 | WS 推送、未读 |
| `report.opened` / `ticket.resolved` / `ticket.statement_added` | 举报、处置与补充 | 通知、审计 |
| `listing.moderated` | 审核通过/驳回、隐藏/解除隐藏 | 通知卖家 |

### 10.3 投递语义

- **至少一次**（at-least-once）：投递失败则保留 `published_at = NULL`，由重试任务重投。
- **消费者必须幂等**：以 `event_id` 或 `dedup_key` 去重；重复投递不得产生重复通知或重复状态变更 [AC-07「只产生一次完成事件/通知」]。
- **WS 仅作提示**：客户端重连后以 **REST 为权威**再拉取 [契约，C-11]。
- 投递与业务状态**解耦**：投递失败**不得**回滚已提交的领域状态。

---

## 十一、异步任务与失败重试

| 任务 | 频率 | 幂等守卫 | 失败处理 |
| --- | --- | --- | --- |
| `expire_requested_orders` | 每分钟 | `status='REQUESTED' AND clock_timestamp() >= expires_at` | 重试；单条失败不影响其他 |
| `expire_reserved_orders` | 每分钟 | `status='RESERVED' AND buyer_confirmed_at IS NULL AND seller_confirmed_at IS NULL AND clock_timestamp() >= expires_at` | 同上 |
| `escalate_stale_confirmations` | 每分钟 | `status='AWAITING_CONFIRMATION' AND clock_timestamp() >= first_confirmed_at + interval '48 hours'` | 转 `FROZEN` + 开单；**禁止取消/自动成交** [裁决 4] |
| `publish_outbox` | 每 10 秒 | `published_at IS NULL` | 指数退避 + 抖动，上限后告警 |
| `cleanup_orphan_uploads` | 每日 | `status IN ('UNBOUND','ORPHAN')` **且无任何引用** 且 age > 配置 | 同上 |
| `purge_expired_idempotency_keys` | 每日 | `expires_at < clock_timestamp()` | 同上；风险见 9.6 |
| `apply_retention_policy` | 每日 | 按配置（第十五节） | 同上 |

**通用要求**：
- Celery `acks_late=True`、`autoretry_for` + 指数退避 + 抖动、最大重试次数；
- **所有任务可安全重跑**（状态守卫 + 幂等），重复执行结果一致 [AC-08「并重跑任务…幂等」]；
- **任务不是到期判定的唯一来源**：`accept`/`confirm` 自身也要校验到期（6.3c）；任务只是兜底扫描；
- 超过重试上限 → 记录失败并**告警**，不静默丢弃；
- 任务失败**不得**留下半状态：单个订单的转移在**一个事务**内完成，并带 `WHERE status = :expected_from` 守卫。

---

## 十二、上传归属与私密附件访问

### 12.1 归属与清理（对应 C-17，返工 6）

- 上传时记录 `owner_id`；**未绑定**上传**仅上传者可见**。
- 绑定时校验 **owner + kind + status**（第 4.3 节）；不匹配 → `403/409`，**不产生公开文件**。
- **绑定与引用写入必须同事务、同锁序**：绑定发生在商品保存 / 消息发送的**同一个事务**内，并按 8.1 取 上传行 `FOR UPDATE` → 校验 → 置 `BOUND` → 连同引用一起提交。**禁止**"先置 BOUND 再异步建引用"。
- **引用即受保护**（返工 6）：`Upload` 被下列任一引用持有时，**不得**置 `ORPHAN`，**不得**被 `cleanup_orphan_uploads` 删除：

  | 引用 | 说明 |
  | --- | --- |
  | `ListingImage.upload_id` | 商品图片 |
  | `Message.attachment_id` | 聊天附件 |
  | **`Order.cover_upload_id`** | **订单快照封面**（商品删除后订单详情仍需展示） |
  | **`ReportEvidence.upload_id`** | **举报证据**（工单结论的审计依据） |

  实现上由 `ON DELETE RESTRICT` 外键**从数据库层面**阻止误删；清理任务只选 `status IN ('UNBOUND','ORPHAN')` **且**不存在任何上述引用的行，并在取 上传行锁后**重新确认引用关系**（避免与绑定事务竞态）。
- **裁定规则**：置 `ORPHAN` 前必须做一次引用检查；存在任一引用时**保持 `BOUND`**。
- 商品保存失败时，已上传的 `UNBOUND` 文件**不**进入公开目录，由 `cleanup_orphan_uploads` 清理；**前端重试**应复用已有 `uploadId`（幂等：已绑定到同一目标则视为成功）。
- 封禁/注销时**保留**订单快照封面与举报证据；这些引用的清理只经保留策略（第十五节），不经孤立上传清理。

### 12.2 访问授权（对应 C-10、裁决 7）

**同域鉴权访问为定案**（裁决 7）：授权判定**在服务端**；公开存储路径**不能**成为旁路。短时签名 URL **不在首版范围**。

| 资源 | 可访问者 |
| --- | --- |
| 公开商品的图片 | 任何人 |
| 非公开商品（`PENDING`/`REJECTED`/`OFF_SHELF`/`ops_hidden`）的图片 | 所有者、运营 |
| `UNBOUND` 上传 | 仅上传者 |
| 聊天附件 | **该会话成员**（成员关系在服务端解析）；运营仅经举报绑定的审计视图 |
| 订单快照封面 | 订单双方（快照独立于商品当前可见性）[裁决 8] |
| 举报证据 | **仅运营** |

- `attachment_url` 由 API 返回，**客户端不得拼接**（前端设计 8.3 已一致）；
- 授权失败统一返回**不可区分**的响应，避免通过 403/404 差异探测资源存在性（对应 DR-06）；
- 存储目录**不可**直接映射为静态文件服务；所有读取经鉴权视图。

---

## 十三、消息分页：无重复、无遗漏（返工 5）

### 13.1 序号分配与回滚语义

契约草案用 `?after=&page=`，存在**重复/遗漏**风险。本文改为**每会话单调递增序号 + 纯键集分页**：

1. 发送消息事务（按 8.1 锁序：会员用户行 → 会话行 → 上传行）：
   `SELECT ... FROM conversations WHERE id = :c FOR UPDATE` → 取 `next_seq` →
   插入 `Message(seq = next_seq)` → `UPDATE conversations SET next_seq = next_seq + 1` → 提交。
2. 由于在同一把会话行锁内分配，**同一会话的 `seq` 严格递增且唯一**（`UNIQUE(conversation_id, seq)` 强制）。
3. **回滚语义**：`next_seq` 的递增是**同一事务内的一次行更新**，因此事务回滚时**计数器一并回滚**——**不会因为回滚而留下序号空洞**，也不存在"有人占用了号却看不见"。**禁止提交后重排**：重排会改变已对外发布的 `seq` 语义，可能造成重复或指向错误消息。
4. 空洞只可能来自**保留策略删除历史消息**（第十五节）。这对键集分页**无影响**（仍无重复、无遗漏），但客户端**不得**把 `seq` 当消息计数使用。

### 13.2 分页语义（含初始最近页与增量补取）

三个互斥的取数模式，均为**键集**，不使用 `OFFSET`：

| 模式 | 参数 | SQL | 用途 |
| --- | --- | --- | --- |
| **最近页（初始）** | 无 `after` / `before` | `ORDER BY seq DESC LIMIT N`，响应前反转 | 首次打开会话，取最新 N 条 |
| **增量补取** | `after=<seq>&limit=N` | `WHERE seq > after ORDER BY seq ASC LIMIT N` | 断线重连、轮询新消息 |
| **向上翻页** | `before=<seq>&limit=N` | `WHERE seq < before ORDER BY seq DESC LIMIT N`，响应前反转 | 加载更早历史 |

- **互斥**：`after` 与 `before` 同时出现 → `400 INVALID_CURSOR`；
- **响应恒按 `seq` 升序**（契约要求 "ascending chronological order"）；上翻页在服务端反转后返回；
- **键集分页不依赖偏移量**，因此并发插入**不会造成重复或跳过**（`OFFSET` 分页在插入时会漂移）；
- 响应附 `has_more` 与首尾 `seq` 游标，供客户端继续翻页；
- `limit` 有服务端上限。

### 13.3 幂等重试与已读

- **发送重试**：命中 `UNIQUE(conversation_id, sender_id, client_id)` 时：
  - **必须先校验** `sender_id == request.user` **且**该消息的 `conversation_id` 属于调用者所在会话——**不同用户使用相同 `client_id` 绝不返回他人消息或其响应**（幂等域按发送者隔离，4.4）；
  - 同键 + **同 body/attachment** → 返回**已存在消息**，不新建 [AC-10「无重复消息」]；
  - 同键 + **不同 body/attachment** → `409 MESSAGE_CLIENT_ID_REUSED`，拒绝执行（不做"覆盖"）。
- **已读**：`last_read_seq` 单调不减（`CHECK(last_read_seq >= 0)` + 服务层 `GREATEST` 语义），**已读游标不倒退** [AC-10]；对不存在的 `seq` 只钳制到当前最大 `seq`。
- **断线补取**：客户端记录最后 `seq`，重连后 `after=<last_seq>` 拉取，**不漏**；WebSocket 只推提示，重连**以 REST 为准** [C-11]。

> **与契约差异**：消息分页由 `after + page` 改为**纯键集 `after`/`before` + `limit`**。见第十八节 D-4、D-14。

---

## 十四、举报与工单

### 14.1 四类目标（含新增第四类）

**恰一个**目标：`listing` / `order` / `message` / **`review`**（评价，新增，对应 C-18）。

### 14.2 冻结范围规则（对应 C-08、AC-13、裁决 5）

| 被举报目标 | 目标当前状态 | 系统动作 | 是否影响订单独占 |
| --- | --- | --- | --- |
| `listing` | 任意 | 建 `DisputeTicket`；**不冻结任何订单** | **否**（不能借举报商品去冻第三方订单） |
| `message` | 任意 | 建 `DisputeTicket`；**不冻结任何订单** | **否** |
| `review` | 任意（含已 `HIDDEN`） | 建 `DisputeTicket`；评价进入待处置（可 `HIDDEN`，保留审计） | **否** |
| **`order`** | **非终态** | 该订单 → `FROZEN`（记 `frozen_from_status`）；建 `DisputeTicket(kind=REPORT)` | **按来源决定**：`REQUESTED` → **不持槽**；`RESERVED`/`AWAITING_CONFIRMATION` → 保持持槽 |
| **`order`** | **终态**（`COMPLETED`/`CANCELLED`/`EXPIRED`） | **只建 `DisputeTicket`**；订单状态**不变**，**不可复活**（6.7） | **否** |

- 举报 `REQUESTED` 订单 → `FROZEN` 且 **`holds_slot = false`**（6.3a）；
- 举报 `RESERVED`/`AWAITING_CONFIRMATION` 订单 → `FROZEN` 且**保持持槽**（AC-13「不产生第二独占」）；
- 举报**不改变商品**的 `sale_status` 与 `ops_hidden`——举报不是下架手段，下架是运营的显式动作。

### 14.3 评价举报与隐藏（C-18）

- 评价可被**订单双方**举报（也可被运营主动处置）；
- 运营可将评价置 `HIDDEN`：**公开列表不展示，但记录保留**，供审计与申诉；
- 隐藏动作落 `TicketAction` + `AuditLog`；
- 公开评价列表**必须过滤**私密字段（邮箱、内部备注）[REVIEW-01、AC-15]。

### 14.4 重复举报

同一用户对同一目标重复举报：允许但**归并到同一工单**，不产生重复处置动作（幂等）。

### 14.5 工单参与人最小文字补充接口（返工 8）

首版**保留**申诉/补充通道，但只做**最小实现**——仅文字，不改变任何状态：

- **模型**：`TicketStatement`（4.6），追加写、不可修改删除。
- **接口**：`POST /dispute-tickets/{id}/statements`，体 `{ "body": "..." }`。
- **参与人判定在服务端**：由工单关联资源解析，**不接受客户端传参**：
  - 关联订单 → 该订单的 `buyer_id` / `seller_id`；
  - 关联商品 → 该商品 `seller_id`；
  - 关联消息 → 该会话成员；
  - 关联评价 → 评价作者与对应订单的另一方。
  举报人**也可**补充，但**举报人身份不向被举报方暴露**。
- **可见性**：
  - **运营**可读全部 `TicketStatement`；
  - **参与人只能读自己提交的内容与最终处置结果**；首版**不提供**参与人之间的互看，也**不返回** `TicketAction.reason`、`AuditLog`、`User.state_reason` 等**内部记录**；
  - 参与者列表不返回给他方（避免通过参与者集合反推举报人）。
- **副作用为零**：提交文字**不得**改变订单/商品/评价状态，**不得**冻结或解冻，**不得**制造或解除独占（INV-9）；终态订单上的补充也**不得**复活订单（6.7）。
- **约束**：长度上限、提交频率限制、内容校验（与商品文本同一套校验），具体阈值属**运营决策**（见未决项）。
- **结果告知**：处置结论通过 `Notification` 通知参与人（引用工单号与 `resolution` 的用户可见表述），**不暴露内部记录**。
- **运营侧**：运营的处置与理由走 `TicketAction`，**不**使用本接口（脚注 13）。

---

## 十五、封禁、拉黑、注销与数据保留

### 15.1 拉黑 [裁决 6，AC-12]

- 拉黑**只**阻止：双方**新消息**、**新预约**；
- **既有订单的必要动作不受拉黑阻断**（仍受状态机、冻结、封禁约束）；
- 不影响历史消息可见性与已读（C-12）；
- 不向对方暴露"被拉黑"，统一提示"当前无法发送/预约"；
- **并发**：拉黑/解除拉黑与发消息、下单走同一锁序（8.1 用户行在最前），并在**获锁后**复核双向 `UserBlock`——不能在锁外预检查。

### 15.2 封禁 [裁决 6]

见 6.6。要点：撤销会话 → 商品运营隐藏 → 持槽订单冻结并开单 → 未持槽订单取消 → 不承诺继续交易。与发消息/接单的竞争由 8.1 的**用户行锁前置**串行化：封禁提交后，未提交的发送/下单事务在获锁后会读到 `BANNED` 并拒绝。

### 15.3 注销与数据保留 [裁决 9，C-14，INV-8]

**注销前置**（`POST /profile/deactivate/`）：

- 存在**有效订单**（非 `COMPLETED`/`CANCELLED`/`EXPIRED`）→ 拒绝；
- 存在**未结工单**（`OPEN`/`IN_PROGRESS`）→ 拒绝；
- 否则允许，进入匿名化流程。

**匿名化**：公开资料去标识（昵称替换、邮箱脱敏）；公开商品运营隐藏；**保留**已完成订单的必要证据与工单记录。

**保留与清理 —— 明确不发明法定期限（INV-8）**：

P03 只提供**机制与配置**，具体数值由运营在上线前决定：

| 配置项 | 语义 | 默认值性质 |
| --- | --- | --- |
| `RETENTION_MESSAGE_DAYS` | 消息正文保留 | **运营决策**，非法律要求 |
| `RETENTION_AUDIT_DAYS` | 审计与工单记录保留 | **运营决策** |
| `RETENTION_ORDER_DAYS` | 完成订单记录保留 | **运营决策** |
| `RETENTION_IDEMPOTENCY_HOURS` | 幂等键保留（重试安全窗口，9.6） | 技术参数，默认 24h |
| `RETENTION_ORPHAN_UPLOAD_HOURS` | 孤立上传清理 | 技术参数 |

**工单例外**：被未结工单引用的记录**不清理**，直至工单 `CLOSED`；该例外由 `apply_retention_policy` 通过工单外键排除实现。被引用为**订单快照封面**或**举报证据**的 `Upload` 同样受保护（12.1）。

**机制**：`apply_retention_policy` 为**可测的清理流程**（干跑模式 + 计数报告）；文档与代码**不得**把这些默认值表述为法定要求 [裁决 9]。上线前需运营确认的决策项列入未决项（第十九节）。

---

## 十六、逐条回应前端 C-01～C-20

| 编号 | 归属 | 本文回应 |
| --- | --- | --- |
| C-01 | P05 | **非领域项**。allauth 端点核实归 P05。 |
| C-02 | **P03** | 需稳定 `code`。本文定义错误码分层：`IDEMPOTENCY_KEY_REQUIRED`、`IDEMPOTENCY_KEY_REUSED`、`IDEMPOTENCY_IN_PROGRESS`、`ORDER_STATE_CONFLICT`、`ORDER_EXPIRED`、`LISTING_NOT_ORDERABLE`、`LISTING_HAS_ACTIVE_ORDER`、`LISTING_SOLD_IMMUTABLE`、`EMAIL_NOT_VERIFIED`、`BLOCKED_BY_USER`、`UPLOAD_NOT_OWNED`、`MESSAGE_CLIENT_ID_REUSED`、`INVALID_CURSOR`、`TICKET_ACTION_FORBIDDEN`、`RETENTION_BLOCKED_BY_TICKET`。**完整清单待 P05 冻结**。 |
| C-03 | P03/P05 | **消息分页改为纯键集 `after`/`before` + `limit`**，去掉 `page`（第十三节）；其余列表仍用 `page` 分页。 |
| C-04 | **P03** | `condition` 枚举定为 `BRAND_NEW`/`LIKE_NEW`/`GOOD`/`FAIR`/`WORN`（第 4.2 节）。 |
| C-05 | **P03** | 可见性见 5.3：`APPROVED` 且 `NOT ops_hidden` 且 `sale_status ∈ {ON_SALE,RESERVED,SOLD}` 公开；**`SOLD` 只读、运营可下架、默认列表只含 `ON_SALE`/`RESERVED`** [裁决，已关闭]。 |
| C-06 | **P03** | `RESERVED → AWAITING_CONFIRMATION` **由首次确认触发**（非接单、非约见时间到）[裁决 4]。 |
| C-07 | **P03** | 48h **从 `first_confirmed_at`（首次确认事务内的权威时钟）起算** [裁决 4]。 |
| C-08 | **P03** | 举报只在**目标是该订单且订单非终态**时冻结该订单；举报商品/消息/评价不冻结任何订单（14.2、6.7）。 |
| C-09 | **P03** | 解冻**不回退**，按 `frozen_from_status` 复校验期限与独占（6.5）。 |
| C-10 | **P03** | **同域鉴权为定案**（裁决 7）；授权判定在服务端，公开路径不构成旁路；签名 URL 不在首版范围（12.2）。 |
| C-11 | P05 | **非领域项**。WS 负载归 P05/T02；领域侧保证 outbox 提交后投递与幂等消费（第十节）。 |
| C-12 | **P03** | 拉黑不影响历史消息与已读，只阻断新消息/新预约（15.1）。 |
| C-13 | **P03** | 封禁后：会话失效、商品隐藏、持槽订单冻结开单、未持槽订单取消；用户端只给通用提示（6.6、15.2）。 |
| C-14 | **P03** | 注销前置（有效订单/未结工单阻断）；保留期为**配置项，非期限声明**（15.3）。 |
| C-15 | 已裁决 | 通知中心为独立路由 `/notifications` [裁决 3]。 |
| C-16 | **P03** | 配置项含站点名、校区、联系方式、条款/隐私/交易说明；**地点是否结构化列表待 P05/O06**（见未决项）。 |
| C-17 | **P03** | 未绑定上传仅上传者可见；绑定校验 owner+kind+status；**订单快照封面与举报证据受引用保护，孤立清理不误删**（12.1）。 |
| C-18 | **P03** | 评价为**第四类举报目标**，可被隐藏并保留审计（14.1、14.3）。 |
| C-19 | P05 | **非领域项**。建议 `GET /session/` 增加 `email_verified` 与账号状态，归 P05。 |
| C-20 | **P03** | **不做"仅展示结果"的删减**：保留**最小工单参与人文字补充接口**（14.5），仅文字、零状态副作用；运营内部记录与举报人身份不向对方暴露 [返工 8]。 |

**领域项汇总**：C-02、C-04、C-05、C-06、C-07、C-08、C-09、C-10、C-12、C-13、C-14、C-16、C-17、C-18、C-20 已回应并给出规则；C-01、C-11、C-19 归 P05；C-03、C-15 已明确。

---

## 十七、AC-01～AC-20 映射

| 验收项 | 本文对应设计 | 是否已可测 |
| --- | --- | --- |
| AC-01 注册/验证/登录/退出、重放链接 | AUTH-01；allauth 端点归 P05 | 待 P05 |
| AC-02 CSRF/未验证/非管理员/缺 TOTP | 权限矩阵第七节；TOTP 归 F06 | 待 F06 |
| AC-03 编辑撤出公开、旧链接/收藏/seller 过滤不可绕过 | 5.1、5.3、第七节查询分离 | **是** |
| AC-04 伪装扩展名/超体积/畸形/EXIF/他人 uploadId | 4.3 归属规则、12.1 | **是** |
| AC-05 并发接受至多一个独占 | 6.2、8.1、8.2 `uq_orders_active_slot` | **是** |
| AC-06 同键重试/改 body/不同账户（**含 body_hash 含资源 ID**） | 第九节判定矩阵、9.4 | **是** |
| AC-07 双方并发确认、重复确认 | 6.2、4.5 约束 (4)、10.3 事件幂等 | **是** |
| AC-08 首次确认后 +24h/+48h 重跑任务 | 6.3c、6.3e、6.4、第十一节守卫 | **是** |
| AC-09 到期/接受、取消/接受、编辑/接受竞争（**权威时钟**） | 6.3c、6.3d、8.1、8.3 | **是** |
| AC-10 消息重试/断线/已读游标 | 第十三节（`after`/`before`、sender 隔离） | **是** |
| AC-11 非成员访问会话/附件/WS | 12.2、第七节脚注 9 | **是** |
| AC-12 拉黑后新通信/预约与既有订单 | 15.1 | **是** |
| AC-13 举报未接受请求/已预约订单/**终态订单**/伪造关联 | **6.3a、6.3b、6.7、14.2** | **是** |
| AC-14 封禁会话失效/商品撤下/后台不裸改（**运营不得代 accept/confirm**） | 6.5、6.6、15.2、第七节脚注 11 | **是** |
| AC-15 未成交/非参与者/重复评价/举报隐藏 | 4.5 Review 唯一约束、14.3 | **是** |
| AC-16 注销阻断/匿名化/清理可复现（**工单例外、引用保护**） | 15.3、12.1 | **是** |
| AC-17 生产配置校验 | 归 R02 | 待 R02 |
| AC-18 备份恢复、任务重试 | 第十一节；备份归 R03 | 部分 |
| AC-19 多浏览器/360px/退出换号 | 前端；推出清理涉及会话（6.6） | 部分 |
| AC-20 容量与 P95 | 归 R08；本文只提供索引依据 | 待 R08 |

**索引依据（供 R08）**：`orders(listing_id) WHERE holds_slot`、`messages(conversation_id, seq)`、`listings(moderation_status, sale_status, ops_hidden, created_at)`、`reports(status)`、`dispute_tickets(status)`。

---

## 十八、与现有契约的差异清单（不直接改契约，交 P05 裁决）

| # | 契约原文位置 | 契约现有表述 | 本文建议 | 理由 |
| --- | --- | --- | --- | --- |
| D-1 | §Rules 第 30 行 | "partial unique index enforce one RESERVED/AWAITING_CONFIRMATION/FROZEN order per listing" | 改为按**持久化布尔 `holds_slot`** 建部分唯一索引 | 否则被举报的 `REQUESTED` 订单会凭举报占用独占槽，违反裁决 5 与 INV-2 |
| D-2 | §Rules 第 30 行 | 未定义解冻后的状态 | 增加"解冻须按 `frozen_from_status` 复校验期限与独占"，给出 `RESTORE`/`RELEASE`/`COMPLETE`/`NO_ACTION` 的目标状态白名单；**`RELEASE` 对三种来源一律开放**（是 `FROZEN ← REQUESTED` 唯一的终止路径）；**`R2` 只在订单终止/完成时应用**，恢复持槽状态不改销售轴 | 裁决 5；避免未接受请求被处置为成交；避免解冻把 `RESERVED` 商品改回可下单 |
| D-3 | 举报行（第 24 行） | 目标为 `listing`/`order`/`message` | 增加**第四类 `review`** | C-18、REVIEW-01 |
| D-4 | 第 21 行 | `?after=&page=` | 消息改为**纯键集 `after`/`before` + `limit`** | 避免 `OFFSET` 漂移造成重复/遗漏 |
| D-5 | 第 16 行 | `condition` 未给枚举 | 明确五值枚举 | C-04 |
| D-6 | 第 16 行 | `sale_status` 未给枚举与可见性 | 明确四值、`DEFAULT OFF_SHELF`、及 5.3 可见性矩阵 | C-05 |
| D-7 | 第 22 行 | `expires_at` 语义未分状态 | 按 6.4 区分三种语义 | 裁决 4 |
| D-8 | 第 30 行 | 未涉及工单 | 新增 `DisputeTicket` / `TicketAction` | 裁决 5 要求独立工单 |
| D-9 | 第 19–24 行 | 附件访问机制未定 | **同域鉴权**（裁决 7 定案），签名 URL 不入首版 | 裁决 7 |
| D-10 | 第 9 行 | `GET /session/` 无验证状态 | 建议增加 `email_verified`/账号状态 | C-19 |
| **D-11** | 第 16 行 | 无运营下架概念 | 新增正交开关 `ops_hidden`，运营下架**不写入** `sale_status` | 否则运营下架会抹掉 `SOLD`，且取消/到期会把运营下架商品自动公开 |
| **D-12** | §Rules 时间表述 | 未指定时钟 | 明确**获锁后 `clock_timestamp()`** 为权威时钟，禁用 `now()` | `now()` 取事务开始时间，锁等待后可过期 |
| **D-13** | 第 17–20 行 | `Idempotency-Key` 未言明强制与 hash 范围 | 明确**必需**；`body_hash` 必须含**目标资源 ID 与全部语义字段（含 `meeting_at`）**；先鉴权再回放；冲突用 savepoint 且与领域写同事务 | 返工 4 |
| **D-14** | 第 21 行 | 消息幂等键范围未定 | `UNIQUE(conversation_id, sender_id, client_id)`；补 `before` 与最近页语义 | 仅按会话去重会让异用户读到他人响应 |
| **D-15** | 第 24 行 | 未提供用户申诉入口 | 新增 `TicketStatement` 与 `POST /dispute-tickets/{id}/statements`（最小文字补充） | 返工 8：不擅自移除申诉范围 |
| **D-16** | §Rules 第 30 行 | 锁序只提商品与订单 | 锁序前置**参与用户行**（`FOR SHARE`），上传行居末 | 封禁/拉黑与发消息、接单的竞争需要确定性串行化点 |
| **D-17** | 第 18 行 | 未定义终态保护 | 终态订单举报**只开工单**；`RESTORE`/`RELEASE`/`COMPLETE` 在终态一律拒绝 | INV-9：不可复活 |
| **D-18** | 第 18 行 | 成交只有"双方确认"一种 | 新增 `orders.completion_kind`（`MUTUAL`/`ADMIN_ADJUDICATED`）；**运营裁决不得补写缺席方的确认时间**；终态保留 0/1/2 次真实确认历史 | 否则 `AWAITING` 来源的 `RELEASE` 会与旧约束冲突（要么无法处置，要么被逼着抹掉真实确认时间） |
| **D-19** | 第 16 行 | 未定义审核中撤回、未限制上架入口 | `PENDING` 期间卖家禁编辑、可**撤回提交→`DRAFT`**；上架唯一入口是 `R1`（无卖家直通上架）；审核决策带**状态 + 版本**守卫 | 防迟到审核自动上架；恢复首版"重新上架须重新审核" |

**本文未改动 `IMPLEMENTATION_CONTRACT.md`。**

---

## 十九、未决项

**本轮已关闭（下列编号为 v1 旧编号，已不再使用，不与下表的新编号对应）**：

| v1 旧编号 | 事项 | 结论 |
| --- | --- | --- |
| 旧 U-02 | `SOLD` 是否长期公开只读 | **已裁决**：公开只读；运营可下架（`ops_hidden`）；默认列表只含 `ON_SALE`/`RESERVED` |
| 旧 U-03 | 附件访问机制 | **已裁决**：同域鉴权（裁决 7） |
| 旧 U-04 | 消息 `seq` 回滚空洞 | **已定**：计数器与插入同事务，回滚一并回滚，不产生空洞；禁止提交后重排 |
| 旧 U-08 | 幂等键是否强制 | **已定**：必需（缺失 `400`） |

**下表为新编号，与本表旧编号无关。**

| # | 事项 | 类型 | 建议归属 |
| --- | --- | --- | --- |
| U-01 | D-1 至 D-17 差异是否采纳 | **待裁决** | P05 + Codex |
| U-02 | 保留期各配置项的**具体数值** | **运营决策，不得由本文发明** | 上线前运营 |
| U-03 | `config` 是否含结构化地点列表 | 待确认 | P05 / O06 |
| U-04 | 完整稳定错误码清单（含 C-02 列出的 15 个） | 待冻结 | P05 |
| U-05 | 举报归并策略（同用户重复举报）是否需去重提示 | 待确认 | O01 |
| U-06 | 工单文字补充的长度上限、频率限制、内容校验阈值 | **运营决策** | O01 + 上线前运营 |

**不在 P03 阻塞项内**：依赖包的运行版本可安装性（属 F01/F03 与 D02，见 `OPEN_SOURCE_ASSESSMENT.md`），本文不作任何"可安装/可运行"断言。

**本轮未做**：未写业务代码、未安装依赖、未提交 Git、未修改 `IMPLEMENTATION_CONTRACT.md`、未修改 `web/`。本文为设计稿，**不代表实现或运行验证通过**。
