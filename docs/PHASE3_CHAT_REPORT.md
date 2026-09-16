# S3-01 聊天批次交付报告（返工补记后）

日期：2026-09-15。执行者：OpenCode。范围：PHASE3_DECISIONS.md 批准的 S3-01，含
PHASE3_CHAT_ACCEPTANCE.md 的 6 项返工。本文件如实列出实现、命令与退出码、真实/`fixture`
区分、失败与修复、限制；是否验收由 Codex 裁决，本文件不放行。

---

## 0. 返工项逐条结论（对照 PHASE3_CHAT_ACCEPTANCE.md）

1. **WS 代理缺失**：`web/vite.config.ts` 补 `/ws` 代理（`ws: true`），保持严格 Origin；
   真实浏览器握手成功（5 项真实浏览器聊天用例全过，见 §3）。
2. **新会话无提示**：consumer 改为只订阅 `user-<id>` 组；`conversation.created` 与
   `message.created` 均直投到参与者的 user 组（不是 conversation 组），因此登录后才创建的
   会话、其首条消息即时可达在线双方（`core.outbox._dispatch_async`）。覆盖测试：
   `test_an_online_member_gets_the_new_conversation_hint_and_first_message`。
3. **断线补取与重复/乱序**：`useRealtime` 增 `connected` 事件；`MessageDetail` 改为
   `reactive Map` 按键去重 + `syncAfter` 有界串行循环补取（>50 条）+ 订阅注销 + 代际令牌 +
   卸载清理。
4. **旧连接撤权靠尽力投递**：consumer 每个入站提示**持续鉴权**（`_authorized_for`：session
   仍有效 + 账号仍 ACTIVE + 仍为该会话成员），失败即 `close(4401)`；撤销 group_send 丢失时
   下一次提示也被拒（fail-closed）。测试：`test_a_banned_account_cannot_keep_receiving_hints`
   （无撤销信号、直接封禁后，下一个提示被拒并关闭）。
5. **outbox 重试时间错误**：改用 `last_attempt_at`/`next_attempt_at` 退避（从上次失败起算，
   不再用 `created_at`）；未知事件类型记为失败而非静默标已发布；达到上限留在未发布并保留
   `last_error` 可诊断。`django_celery_beat` IntervalSchedule(10s) 数据迁移支撑 beat 扫投。
6. **真实浏览器证据**：新增 `tests/e2e/real/chat.spec.ts`（5 例），由真实 Celery worker/beat
   支撑 outbox，未在测试里直接调用 dispatcher。见 §3。

---

## 1. 实现清单（本轮改动）

### 后端（api/）

- `core/outbox.py`：`_dispatch_async` 按事件类型投送到 `user-<id>` 组；`conversation.created`
  → 双方 user 组；`message.created` → 接收方 user 组（提示仅 id/seq/sender，无正文）。退避
  用 `next_attempt_at`；未知事件 `raise`（记为失败）。
- `core/models.py` `OutboxEvent` 增 `last_attempt_at`/`next_attempt_at`；`core/migrations/0003`
  数据迁移注册 `publish-outbox-sweep`（10s IntervalSchedule）。
- `messaging/consumers.py`：只订阅 `user-<id>`；`message_new`/`conversation_new` 处理前
  `database_sync_to_async(_authorized_for)` 持续鉴权；`session_revoked` 关闭 4401。
- `messaging/services.py`：`open_conversation` 写 `conversation.created`；`send_message` 写
  `message.created`（`recipient_ids`）。
- `messaging/migrations/0003`：复合外键 RESTRICT → NO ACTION + DEFERRABLE（RESTRICT 不可延迟，
  会挡住会话级联删除）。
- `users/management/commands/e2e_cleanup.py`：收集并先删本 run 的 `Conversation`（其会员/消息
  级联），禁脔清理不再被 `Conversation.listing/buyer/seller` 的 PROTECT 阻止。
- `config/settings/e2e.py`：补 `CHANNEL_LAYERS`、`CELERY_BROKER_URL/RESULT_BACKEND` 指向本栈
  Valkey（56380）。

### 前端 / ops

- `web/vite.config.ts`：`/ws` 代理（`ws: true`）。
- `web/src/composables/useRealtime.ts`：`connected` 事件、订阅返回注销函数。
- `web/src/views/MessageDetailView.vue`：`reactive Map` 去重、`syncAfter` 有界循环补取、卸载
  与换号清理、代际守卫。
- `web/src/views/MessagesView.vue`：订阅 `conversation`/`connected`/`message` 刷新列表。
- `ops/e2e-backend.sh`：新增 `worker`/`beat`（含 start/stop，SIGTERM+SIGKILL 升级）。

---

## 2. 依赖新增（版本 / 来源）

| 包 | 版本 | 来源 |
| --- | --- | --- |
| channels | 4.3.2 | PyPI，`pyproject.toml` + `uv.lock`（`>=4,<5`） |
| channels-redis | 4.3.0 | PyPI，`pyproject.toml` + `uv.lock`（`>=4,<5`） |

与 Django 5.2.17 并存导入通过；实时走既有唯一 ASGI 服务 `daphne`，无新增服务器；channel
layer 复用既有 Valkey。

---

## 3. 测试命令与结果（退出码；真实 / fixture 区分）

### 后端（真实 PostgreSQL 55432 + 真实 Valkey 56379）

| 命令 | 退出码/结果 |
| --- | --- |
| `uv run pytest -q` | **559 passed, EXIT=0** |
| `uv run pytest campus_market_api/messaging -q` | **40 passed, EXIT=0** |
| `uv run ruff check campus_market_api config` | EXIT=0 |
| `uv run ruff format --check campus_market_api config` | EXIT=0 |
| `uv run python manage.py spectacular --file … --validate --settings=config.settings.test` | EXIT=0（0 错误 0 警告） |
| `uv run python manage.py makemigrations --check --dry-run --settings=config.settings.test` | EXIT=0（No changes detected） |

### 前端

| 命令 | 退出码/结果 |
| --- | --- |
| `npm run typecheck` | EXIT=0 |
| `npm run build` | EXIT=0 |
| `npm run test:unit` | **32 passed, EXIT=0** |

### 真实浏览器聊天链路（隔离 E2E 栈 + 真实 Celery worker/beat）

E2E 栈：`./ops/e2e-backend.sh start`（Postgres 55433 / Valkey 56380 / Mailpit 58026 + daphne
8001 + **worker** + **beat**）。前端 `vite` 代理 `/ws`/`/api` 到 8001。命令：

```
npm run test:e2e:real -- chat.spec.ts      # EXIT=0
```

| # | 用例 | 覆盖的返工点 |
| --- | --- | --- |
| 1 | 两个成员通过 WebSocket 实时收发文字与首条提示 | 首条提示、新会话即时可达（▲发送后卖家列表实时出现） |
| 2 | 图片消息定向送达且第三方越权读不到 | 图片、上传越权（详情/附件均 404） |
| 3 | 拉黑后不得再发新消息，但历史仍在 | 拉黑阻止新通信、历史保留 |
| 4 | 退出登录后无旧内容 | 退出后消息页被守卫拦截、无旧会话渲染 |
| 5 | 离线积累超过 50 条后补齐且不重复 | >50 条分页补齐、seq 去重 |

**真实/fixture 区分**：以上 5 例全部走真实浏览器（Chromium）+ 真实 HTTP/WS + 真实
PostgreSQL/Valkey + 真实 outbox 投递（`on_commit` wake → worker 从 broker 消费 → 投递），
未在测试内直接调用 `dispatch_due`；账号/商品前置数据经 shell 落 `.e2e` 库（与既有
lifecycle.spec 同法），但**聊天交互与消息链路全走浏览器**。后端 `pytest` 跑真实
PostgreSQL/Valkey，非 SQLite/mock。

---

## 4. 失败与修复（如实记录，先红后绿）

1. 消息面板不刷新：`MessageDetail` 用**非响应式** `Map`，`computed` 不重算 → 改为
   `reactive(Map)`；首轮 E2E 全靠这条暴露（浏览器里消息已落库但界面仍“还没有消息”）。
2. E2E 清理 `ProtectedError`：`Conversation.listing` PROTECT 挡住 `e2e_cleanup` 删商品 →
   清理先删 conversation。
3. 级联被复合外键 RESTRICT 挡住：`ON DELETE RESTRICT` 不可延迟，会话删会员时消息还在 →
   改 NO ACTION DEFERRABLE（迁移 `messaging/0003`）。
4. 用例/断言自身问题：`m51` 越界改 `m50`；第三方越权改 `fetch` 断言 404；退出后跳转是
   `/login` 非 `/`。

期间未为让测试通过而放宽任何校验（拉黑隐因、严格 Origin、复合外键、持续鉴权均保持）。

---

## 5. 撤权时限

- 即时：`user_logged_out`/`account_state_changed(BANNED/DEACTIVATED)` → 向 `user-<id>` 组投
  `session.revoked` → 连接 `close(4401)`，延迟 ≈ 一次 channel-layer 往返（秒级）。
- 兜底（持续鉴权）：每个入站提示前重查 session/账号/成员资格，撤销投递丢失时下一个提示即
  被拒并关闭——安全边界不在“尽力投递”，而在逐事件的 fail-closed 重验。

---

## 6. 限制（未验证 / 未做，如实列出，未改变）

- WebKit / 远端 CI / 真机 Safari 维持原有未验证状态，本批不改变、不假称通过。
- 封禁/注销的“真实 HTTP+WS 全链路”未在浏览器里从后台逐层点击验证（服务层解除 + 封禁撤权在
  consumer 单测覆盖；浏览器侧验证的是退出登录关闭路径）。
- 未实现通知中心、订单、举报界面、完整治理 UI、24h 幂等键删除（后续批次）。
- 未 Git 提交/推送，未公网部署，未发真实邮件，未改模型/桌面环境，未联系 Claude。
- channel-layer 在 daphne 端有断开时 `redis TimeoutError` 日志噪音（CancelledError→Timeout，
  功能无影响，5 例真实浏览器用例全过）；已如实记录，未据此改动。

---

## 7. 启动步骤

```bash
./ops/dev-services.sh up                  # 开发依赖
cd api && uv run python manage.py migrate # core/messaging 迁移（含 0003）
uv run daphne config.asgi:application     # 或 runserver
# web/ 内 npm run dev                     # vite 代理 /api /_allauth /ws
# 调实时 outbox：workers + beat（开发可 CELERY_TASK_ALWAYS_EAGER=0 + celery worker/beat）
```

`WS_ALLOWED_ORIGINS` fail-closed；`local.py`/`e2e.py` 已含 dev 前端 origin，生产经环境变量。

---

## 8. 错误表（S3-01 固化）

| code | HTTP |
| --- | --- |
| `not_found` | 404 |
| `not_authenticated` / `email_not_verified` / `account_not_active` | 403 |
| `interaction_unavailable` | 403 |
| `listing_not_contactable` | 400 |
| `invalid_message` / `invalid_attachment` / `invalid_cursor` | 400 |
| `message_client_id_reused` | 409 |
| `validation_error` | 400 |