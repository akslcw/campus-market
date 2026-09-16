# v1 候选契约：账号 / 商品已实现接口（S3-00 交付文档一）

日期：2026-09-15。执行者：OpenCode（S3-00 契约收口）。本文只记录**当前仓库实际服务**的
账号与商品接口、字段、状态、权限、allauth/CSRF 行为，并逐项对齐旧草案
`docs/IMPLEMENTATION_CONTRACT.md`。本文不改动旧契约、不改 `DOMAIN_DESIGN.md`；发现的分歧
只列不清洗。

性质声明：本文描述的是**实现事实**，不是承诺、不是冻结界面。阶段 3 尚未实现的部分在
`PHASE3_CONTRACT_CANDIDATE.md`，那不构成本份证的"已实现"。

---

## 1. 事实来源（为何可采信）

按 S3-00 要求，本份只读代码与文档核对，未重跑测试，未回读全仓。以下证据路径为已有交付
证据，用于支撑本份的"已实现"结论：

| 证据 | 路径 | 说明 |
| --- | --- | --- |
| 接口描述由 schema 生成并实测 | `api/` + `docs/API_IMPLEMENTATION_V1.md` | 18 路径 OpenAPI 0 错误 0 警告；状态码/载荷/错误码均来自真实 E2E 服务器 |
| 权限矩阵逐身份断言 | `api/campus_market_api/core/tests/test_permission_matrix.py` | 7 种身份 × 全部入口 |
| 商品视图/服务测试 | `api/campus_market_api/listings/tests/api/test_views.py`、`test_services.py`、`test_visibility.py`、`test_slots.py` | 状态机、可见性、R1/R3、槽位接缝 |
| 上传与归属 | `api/campus_market_api/uploads/tests/` | 归属、引用保护、清理 |
| 后端阶段收尾报告 | `docs/BACKEND_STAGE12_REPORT.md`、`docs/STAGE12_CLOSURE_REPORT.md` | 509 测试、42 真实 HTTP 断言、locked 独立安装 |
| 收尾补修验收 | `docs/ACCEPTANCE_SAMPLE_04.md` | Codex 采信 |

---

## 2. 账号域（已实现）

### 2.1 会话与身份

- `GET /api/v1/session/`（`AllowAny`）：返回**信封** `{user, csrfToken}`；未登录时
  `user: null`，从不是 401。调用同时设 CSRF cookie。
- `user` 字段（`users/api/serializers.py:SessionUserSerializer`）：
  `id`(int), `email`, `nickname`, `is_staff`(bool), `state`(str), `email_verified`(bool)。
- `state ∈ ACTIVE / BANNED / DEACTIVATED`；`email_verified` 与 `state` **分开上报**，
  不由"是否有会话"推导（地址可被撤回验证）。交易资格 = `email_verified AND state==ACTIVE`，
  角色不参与判定。
- `GET`/`PATCH /api/v1/profile/`：`{id,email,nickname}`，仅 `nickname` 可写（≤32、非空）。
  改邮箱走 allauth 流程，不走此接口。

### 2.2 认证（allauth headless，非本仓实现）

- 基路径 `/_allauth/browser/v1/`，同源 session cookie + CSRF。
- 五个流程：注册、验证邮件、登录（含 TOTP 阶段）、重置密码、登出。端点与载荷见
  `API_IMPLEMENTATION_V1.md` §7（signup `{email,password}`、验证 `{key}`（解码后）、
  login、`auth/2fa/authenticate` `{code}`、`auth/password/request`、`auth/password/reset`、
  `DELETE auth/session`）。
- **验证强制**：未验证不能登录（401 带 `verify_email` pending flow）；验证成功仍不登录，
  须再调 login。管理员的 TOTP 为登录的第二阶段。
- **CSRF**：所有非安全方法（POST/PUT/PATCH/DELETE）需 `X-CSRFToken` 头（读 cookie 或
  `session` 返回的 `csrfToken`）。缺 token 在到达视图前被 Django CSRF 中间件拒绝，返回
  纯 403，不带业务错误信封。

### 2.3 权限（`core/permissions.py`，已实现）

| 类 | 语义 | code |
| --- | --- | --- |
| `IsAuthenticated` | 有会话 | — |
| `IsVerified` | 已确认邮箱，**role-blind** | `email_not_verified` |
| `IsActiveAccount` | `state==ACTIVE` | `account_not_active` |
| `IsVerifiedActiveUser` | 两者且，失败时回报具体腿 | `email_not_verified` / `account_not_active` |

已实现权限矩阵（`IS` = 身份；行 = 动作）：

| 动作 | 匿名 | 未验证 | 已验证买家 | 已验证卖家 | 运营(验证) | 封禁 |
| --- | --- | --- | --- | --- | --- | --- |
| 浏览公开商品/配置/分类 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 收藏 | 403 | ✅ | ✅ | ✅ | ✅ | 403 |
| 发布/改/图片 | 403 | 403 | 403(非本人) / ✅(本人) | ✅ | ✅ | 403 |

细节声明（与契约草案一致、已在 `API_IMPLEMENTATION_V1.md §4.1` 实测）：

- 收藏为"低风险私有动作"：未验证但已登录可收藏；仅封禁不可。
- 双门均关时先报 `email_not_verified`（可操作的那一条）。
- 读取他人 upload 内容一律 `404`（不可区分"不存在"与"不可读"）；运营例外可读任何文件。

---

## 3. 商品域（已实现）

### 3.1 模型（`listings/models.py`，Django ORM，已落库）

- `Listing`：两条正交轴 + 一个运营可见性开关（与 DOMAIN_DESIGN §4.2 一致，实现已完成）。
  - `moderation_status ∈ DRAFT/PENDING/APPROVED/REJECTED`
  - `sale_status ∈ OFF_SHELF/ON_SALE/RESERVED/SOLD`，DEFAULT `OFF_SHELF`
  - `ops_hidden`（bool）+ `ops_hidden_reason/at/by`
  - `condition ∈ BRAND_NEW/LIKE_NEW/GOOD/FAIR/WORN`
  - `content_version` 编辑 +1，供审核的**状态+版本双重守卫**
  - DB 约束：`ck_listings_price_non_negative`、`ck_listings_approved_to_list`（未过审⇒OFF_SHELF）、
    `ck_listings_ops_hidden`（隐藏标记成套）
- `ListingImage`：`UNIQUE(upload)`、`UNIQUE(listing,position)`、`CHECK 0..8`（每商品≤9 张）、
  `upload FK ON DELETE RESTRICT`。
- `Favorite`：`UNIQUE(user,listing)`，物理删除。
- `Category`（flat）：`[{id,name}]`，迁移种子。

### 3.2 接口（`listings/api/`）

| 端点 | 方法 | 返回/效果 | 权限 |
| --- | --- | --- | --- |
| `GET /categories/` | 公开 | 平铺数组，非分页 | 无 |
| `GET /listings/` | 公开 | 分页 `{count,next,previous,results}`；仅 APPROVED+非隐藏+`ON_SALE/RESERVED` | 无 |
| `POST /listings/` | 建草稿 | `201 ListingDetail`；DRAFT/OFF_SHELF | 已验证+ACTIVE |
| `GET/PUT/PATCH/DELETE /listings/{id}/` | 读/改/删草稿 | 改回答 `200 完整detail` | 详情读=本人/运营/公开；写=本人 |
| `POST /listings/{id}/submit/` | DRAFT/REJECTED→PENDING | `200` | 本人+已验证 |
| `POST /listings/{id}/withdraw/` | PENDING→DRAFT | `200` | 本人 |
| `POST /listings/{id}/off-shelf/` | ON_SALE→OFF_SHELF | `200` | 本人 |
| `POST/DELETE /listings/{id}/favorite/` | 幂等收藏 | `204` | 已登录+ACTIVE |
| `GET /mine/listings/` | 自己的任意状态 | 分页 | 已登录 |
| `GET /favorites/` | 仍可读的收藏 | 分页（已隐藏条目自动脱落，行保留） | 已登录+ACTIVE |

- 浏览 `GET /listings/?q=&category=&seller=&sort=`：`q`≤100 子串（标题或描述）；
  `sort ∈ newest|price_asc|price_desc`（封闭集，未知 400）；`seller` 仅收窄；`page/page_size`
  分页，`page_size≤100`。
- 写体/详情字段见 `API_IMPLEMENTATION_V1.md §5.5–5.6`：
  - 写体 `{title,description,price_cents,category,condition,images:[uploadId]}`
  - **`images` 省略=不动，`[]`=清空**（PUT/PATCH 同）
  - 详情 `{id,title,description,price_cents,category,category_name,condition,
    images:[{id,url}],seller:{id,nickname},sale_status,moderation_status,
    rejection_reason,created_at,is_favorite}`
  - `rejection_reason` 仅 owner/staff，其他人 `""`（不省略键）；卖家邮箱永不序列化；
    `images[].url` 为相对路径 `…/uploads/<id>/content/`。
- 无法通过写接口设置 `moderation_status`/`sale_status`。

### 3.3 状态动作与守卫（`listings/services.py`）

- 编辑 `APPROVED` → 撤出公开，置 `PENDING` + `OFF_SHELF` + `content_version+1`。
- `PENDING` 期间禁编辑（须先撤回）；`SOLD` 禁编辑/重提/上架；持槽（存在 holding 订单）禁编辑/下架（R3）。
- 上架唯一入口 = 审核通过后的 `R1`；**无**卖家直通上架动作。
- 审核决策（运营后台走领域服务 `approve_listing`/`reject_listing`）带
  `moderation_status='PENDING' AND content_version=:reviewed` 守卫，迟到审核不生效。
- 运营隐藏/解除隐藏只动 `ops_hidden`，不动 `sale_status`（LIST-5）。

---

## 4. 上传与私密附件（已实现）

- `POST /uploads/`（multipart `{file,kind(listing|chat|evidence)}`）→ `201 {id,kind,mime,
  bytes,width,height,created_at}`；`storage_key`/`sha256` 不暴露。
- `GET /uploads/{id}/`：元数据，仅上传者。
- `GET /uploads/{id}/content/`：字节；`404` 语义="读不到"，按 `kind` 归属策略（公开商品图片
  任何人；非公开=owner/运营；UNBOUND=上传者；CHAT/EVIDENCE 见阶段3）。
- 服务端解码决定格式（JPEG/PNG/WebP）、拒绝 SVG/超过 5MiB/40MP、重编码去 EXIF、改边≤2048、
  `Content-Disposition` 用 upload id 不用原名。

---

## 5. 错误信封与错误码（已实现）

- 业务 API：`{code, detail, fields?}`（`core/errors.py`）。
- allauth API：allauth 自有 `errors[]/flows/meta`，**不**并入业务信封。
- 匿名 = `403 not_authenticated`（无 401）；`404 not_found` = 缺失或不可读同一答案。
- 已实现业务错误码目录见 `API_IMPLEMENTATION_V1.md §6`（含 `listing_slot_held`/`review_conflict`
  均 409 可重试）。

---

## 6. 与旧草案差异清单（未清洗，含建议）

以下按"旧草案 `IMPLEMENTATION_CONTRACT.md` 原文 → 现状 → 建议"列出；其中 1–7 已在
`API_IMPLEMENTATION_V1.md §9` 记录，本份合并并补判断。

| # | 旧草案表述 | 实现现状 | 建议 |
| --- | --- | --- | --- |
| 1 | `session` 返回 `{user:{id,email,nickname,is_staff},csrfToken}` | 增 `state`,`email_verified` | **采纳为正式契约**（客户端判定资格所必需） |
| 2 | `uploads` 返回 `{id,url}` | 返回元数据，无 `url`（url 可由 images 派生） | 采纳现状；前端不得自行拼接 storage 路径 |
| 3 | `config` 六字段 | 七字段（+`max_images_per_listing`） | 采纳现状（表单上传前需上限） |
| 4 | 只有 `submit`/`withdraw` | 增 `off-shelf` | 采纳（领域设计原有；草案未列） |
| 5 | `POST /profile/deactivate/` | **未实现**（依赖 orders/reports 模块） | 归阶段 4 O05；阶段 3 不实现 |
| 6 | conversations/messages/orders/reviews/reports/blocks/notifications/ws | **未实现** | 阶段 3/4 范围，见 PHASE3_CONTRACT_CANDIDATE.md |
| 7 | `condition` 未给枚举 | 五值封闭枚举 | 采纳为正式契约 |
| 8 | 草案称"member/ror..."略；无 `ops_hidden` 概念 | 实现含正交 `ops_hidden` | 采纳（DOMAIN_DESIGN D-11，防抹掉 SOLD） |
| 9 | 草案未指定时钟 | 实现用 `clock_timestamp()`（`core/clock.py`）获锁后 | 采纳（D-12，避免 `now()` 事务起点） |
| 10 | 草案锁序"商品再订单" | 实现锁序=用户行(FOR SHARE, id升序)→listing→…→upload | 采纳（D-16，封禁/拉黑竞争需确定性串行化点） |

**上面 1–10 均为"实现事实"。** 下列是**设计已定但代码尚未到**的项，不得写成已实现：

| 项 | 状态 |
| --- | --- |
| `R2`（订单结束/完成时销售轴重算，含"不得恢复运营隐藏商品公开"） | 设计于 DOMAIN_DESIGN §5.2；**无 orders 模块，未实现**，阶段 3（S3-02）落地 |
| `orderable()` 的槽位支路 | `listings/visibility.py` 已写，但 `slot_held_by_other` 当前因无 orders app 恒返回 False；阶段 3 建 orders 后生效 |
| 幂等 `Idempotency-Key` | 设计于 DOMAIN_DESIGN §9；**未实现**，阶段 3（订单动作）落地 |
| 拉黑 `UserBlock` 模型 | 已在 `users/models.py` 建模（含约束），但**无接口/无服务**，终止于阶段 4 O02（阶段 3 需提前暴露最小判定，见 PHASE3 文档第 G 节） |

---

## 7. 建议与已发现的前端依赖

1. 冻结 `session`/`config`/`listings`/`uploads` 现状为 v1；把 §6 表 1–10 的差异写入契约而非
   让草案与新实现并存。
2. P05 遗留裁决项（DOMAIN_DESIGN §19 U-01..U-06）应在派 S3-02 前由 Codex 至少冻结：
   消息分页 `after/before` 替代 `?page=`（D-4/D-14）、幂等键强制与 body_hash 范围（D-13）、
   `completion_kind`（D-18）、上架唯一入口（D-19）。
3. 前端 `web/src/router/` 已有 `/messages`、`/orders`、`/notifications` 占位路由（仅
   `requiresAuth`）；阶段 3 需在 S3-01/S3-02/S3-03 分别替换为真实视图并把 `/messages/:id`
   与 `/orders/:id` 的权限门（`requiresVerified`）按新契约补上。

---

## 8. 本文不改动与边界

未改 `IMPLEMENTATION_CONTRACT.md`、`DOMAIN_DESIGN.md`、任何 `api/` 源码。本文只陈述事实与
建议；是否采纳由 Codex 裁决。提供的证据路径为已有交付证据，本份未重跑。