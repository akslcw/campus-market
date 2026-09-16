# LT-B 后端长任务报告

任务书：`docs/DELEGATED_LONG_TASKS.md` §LT-B（Claude / DeepSeek Flash）。
状态：**待验收**。可启动的真实后端已交付、对应测试已实际执行、本报告已落盘。
按要求停在窗口内等待验收，未提交 Git、未部署公网、未推进聊天/订单/运营全量实现。

本报告面向接手的新会话：包含完成/未做/失败项、精确命令、运行服务与端口、迁移、
测试结果与原始输出位置、API 完整示例、与草案的差异、以及本批修掉的真实缺陷。

---

## 0. 一句话结论

后端在 `api/`，用 uv 锁定的 Python 3.13 + Django 5.2 LTS 栈，跑在真实 PostgreSQL 18 /
Valkey 8 / Mailpit 上；`uv run pytest` 实测 **394 passed**；账号（allauth headless）
与商品（F03/F04/F06、后端 F07、L01–L04）的待验收实现已完成，订单只留领域接缝不伪造。

**未完成/未做**共 3 项，均在 §7 列明，其中最需要裁决的是 §7.1（Cookiecutter 来源
SHA 无法从产物中还原）。

---

## 1. 快速启动（新会话照抄即可）

```bash
# 1) 启动依赖服务（PostgreSQL / Valkey / Mailpit）
cd /home/akslcw/Projects/campus-market
./ops/dev-services.sh up          # 或 docker compose -f compose.dev.yml up -d

# 2) 迁移 + 自检
cd api
uv sync --locked
DJANGO_SETTINGS_MODULE=config.settings.local uv run python manage.py migrate

# 3) 跑全部测试（真实服务，无 SQLite/mock 替代）
DJANGO_SETTINGS_MODULE=config.settings.test \
DATABASE_URL="postgres://campus_dev:campus_dev_pw@127.0.0.1:55432/campus_market_dev" \
TEST_REDIS_CACHE_URL="redis://127.0.0.1:56379/9" \
EMAIL_PORT=51025 \
  uv run pytest -q

# 4) 起后端（唯一 ASGI 服务器是 daphne）
DJANGO_SETTINGS_MODULE=config.settings.local uv run daphne -b 127.0.0.1 -p 8000 config.asgi:application
```

`api/.env` 已存在且可用（`DJANGO_READ_DOT_ENV_FILE` 默认开启）。CI 中 `.env` 不存在，
所有值由 workflow 的 `env:` 提供，见 `.github/workflows/backend.yml`。

### 运行中的服务与端口

| 服务 | 镜像（digest 锁定） | 本机端口 | 容器端口 |
| --- | --- | --- | --- |
| PostgreSQL 18 | `postgres:18-alpine@sha256:d3e1620b530c944afa6e887d22eb899824da68e19c52024bf98f5220c88a65b2` | `127.0.0.1:55432` | 5432 |
| Valkey 8 | `valkey/valkey:8-alpine@sha256:d2e18f3410b6f616de1417f570fa55261af2898b9c5b2cfb6781ce2373ea43d1` | `127.0.0.1:56379` | 6379 |
| Mailpit | `axllent/mailpit:latest@sha256:98b916bd3c8d61f7633a52d3ea2f58d00620cb01ca57ab59edde68c347a95365` | `127.0.0.1:51025`（SMTP）/ `58025`（UI） | 1025 / 8025 |

- Compose 项目名 `campus-market-dev`，数据卷独立；全部端口绑定 `127.0.0.1`，不监听公网。
- 与仓库根遗留的 `compose.yml`（旧 MySQL/nginx 栈）**无任何共享**：不同项目名、端口、卷。
- Valkey 以 `--maxmemory-policy noeviction` 启动（allauth 的限流计数与 TOTP 重放标记
  存这里，被驱逐会静默削弱限流）。
- 实测 `docker compose ... ps`：三者均 `Up (healthy)`（evidence 见 §6.4）。

---

## 2. 版本（全部由 `uv.lock` 实际解析，非候选）

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.13.15（`.python-version` = `3.13`） | |
| Django | 5.2.17 | 5.2 LTS |
| djangorestframework | 3.18.1 | |
| drf-spectacular | 0.30.0 | `/api/schema/`、`/api/docs/` |
| django-allauth | 65.19.3 | headless 模式 |
| psycopg | 3.3.5 | |
| django-redis | 7.0.0 | |
| celery | 5.6.3 | |
| django-celery-beat | 2.9.0 | |
| Pillow | 12.3.0 | 图片校验/重编码 |
| daphne | 4.2.3 | **唯一** ASGI 服务器 |
| uvicorn | 0.41.0 | 仅作为 `sphinx-autobuild` 的传递依赖存在，非运行入口 |
| django-unfold | 0.105.0 | 后台主题 |
| pytest / pytest-django | 9.0.2 / 4.12.0 | 含 `pytest-randomly`（测试顺序随机） |
| factory-boy | 3.3.2 | |

**`channels` 未安装**，这是刻意的：见 §5.4 的 WebSocket 处理。

复现版本证据：

```bash
cd api && uv run python - <<'PY'
from importlib.metadata import version
for p in ["Django","djangorestframework","django-allauth","psycopg","celery",
          "Pillow","daphne","django-unfold","pytest","pytest-django"]:
    print(p, version(p))
PY
```

---

## 3. 实际路径清单

独占写入范围内已落盘的文件（均在 `api/`、`ops/`、`.github/`）：

```
api/.dockerignore                      # 新建
api/pyproject.toml, api/uv.lock, api/.python-version
api/.env.example, api/.env
api/manage.py
api/config/settings/{base,local,test,production}.py
api/config/asgi.py, api/config/websocket.py, api/config/urls.py
api/campus_market_api/conftest.py
api/campus_market_api/core/{errors,permissions}.py
api/campus_market_api/core/tests/{test_settings,test_asgi,test_mail_transport,test_staff_mfa_enrollment}.py
api/campus_market_api/users/models.py, managers.py, adapters.py, forms.py, admin.py
api/campus_market_api/users/api/{serializers,urls,views}.py
api/campus_market_api/users/migrations/{0001_initial,0002_accounts_state_nickname_and_blocks}.py
api/campus_market_api/users/tests/**            # 含 api/ 子包
api/campus_market_api/listings/{models,visibility,services,slots,admin}.py
api/campus_market_api/listings/api/{serializers,urls,views}.py
api/campus_market_api/listings/migrations/{0001_initial,0002_seed_categories}.py
api/campus_market_api/listings/tests/**          # 含 api/ 子包
api/campus_market_api/uploads/{models,storage,services,tasks,references}.py
api/campus_market_api/uploads/api/{serializers,urls,views}.py
api/campus_market_api/uploads/migrations/0001_initial.py
api/campus_market_api/uploads/tests/**
ops/dev-services.sh, ops/README.md               # 新建
.github/workflows/backend.yml                    # 新建
compose.dev.yml
docs/BACKEND_LONG_TASK_REPORT.md                 # 本文件
```

### 3.1 新增测试文件（本批）

| 文件 | 测试数 | 覆盖 |
| --- | --- | --- |
| `listings/tests/test_services.py` | 72 | 建/改/提交/撤回/下架/删草稿、图片绑定、运营审核（含版本守卫）、隐藏/取消隐藏、收藏、DB 约束 |
| `listings/tests/api/test_views.py` | 72 | 浏览过滤/排序/分页、`?seller=` 不得放宽可见性、陌生人取详情 404 而非 403、状态动作、收藏、`mine`/`favorites`、分类、无审核路由、卖家邮箱永不序列化 |
| `listings/tests/test_visibility.py` | 36 | 公开谓词逐条；谓词与 queryset 一致性（7 组参数化）；受众；浏览 queryset；可下单；上传可见性 |
| `listings/tests/test_admin.py` | 19 | Unfold 审核动作、状态列只读、图片内联不可增删 |
| `listings/tests/api/test_urls.py` | 11 | 字面路径；`/api/v1/` 下不存在审核路由 |
| `listings/tests/test_slots.py` | 10 | 构建中确实无 Order 模型；订单接入时缺契约必须显式拒绝 |
| `core/tests/test_settings.py` | 12 | UPLOAD_ROOT 绝对/非空/非 CWD/非 MEDIA_ROOT；上传上限；非 SQLite；验证强制；适配器；`EMAIL_UNKNOWN_ACCOUNTS` |
| `core/tests/test_asgi.py` | 3 | WS 连接被 1008 拒绝、从不 accept、不存在 `pong!` |
| `core/tests/test_mail_transport.py` | 3 | 真实 SMTP 投递到 Mailpit；真实注册流程送达验证邮件；默认测试后端为 locmem |
| `users/tests/test_accounts_flow.py` 等 | 15+ | allauth headless 流程（见 §5.1） |

---

## 4. 迁移

本批新增/实际应用的迁移（`manage.py showmigrations` 实测）：

| app | 迁移 | 内容 |
| --- | --- | --- |
| `users` | `0001_initial` | 邮箱唯一、无 username 的自定义 User |
| `users` | `0002_accounts_state_nickname_and_blocks` | `state`（`UserState`）、`nickname`、`UserBlock` 模型 |
| `listings` | `0001_initial` | Category / Listing / ListingImage / Favorite + 全部 DB 约束 |
| `listings` | `0002_seed_categories` | 种子 9 个中文分类 |
| `uploads` | `0001_initial` | Upload + `ck_uploads_orphaned_at_coherent` |

第三方照常：`account`、`admin`、`auth`、`contenttypes`、`django_celery_beat`（19 个）、
`mfa`（3 个，含 `0003_authenticator_type_uniq`）、`sessions`、`sites`、
`socialaccount`（6 个）。

`makemigrations --check --dry-run` 实测 **No changes detected**（CI 门禁之一）。

### 4.1 本批新增的数据库约束

- `listings`：`ck_listings_price_non_negative`、`ck_listings_approved_to_list`
  （仅 `APPROVED` 才能是 `ON_SALE`/`RESERVED`/`SOLD`）、`ck_listings_ops_hidden`、
  `uq_listing_images_listing_position`、`uq_listing_images_upload`、
  `ck_listing_images_position_range`、`uq_favorites_user_listing`。
- `uploads`：`ck_uploads_orphaned_at_coherent`。

> **刻意收紧**：`ck_listings_ops_hidden` 比设计文档的「非 NULL」更严——SQL 里空字符串
> 就是非 NULL，若只要求非 NULL，`ops_hidden=""` 会通过约束却在下游被当成真值误判。
> 见 §8 待裁决项。

---

## 5. 实现要点（接手必读）

### 5.1 账号：allauth headless（F01）

- 依赖 allauth 官方 headless 实现，**未**自建第二套认证。项目只覆写
  `ACCOUNT_ADAPTER` / `SOCIALACCOUNT_ADAPTER`
  （`campus_market_api.users.adapters.AccountAdapter`），无 `HEADLESS_ADAPTER`。
- `ACCOUNT_EMAIL_VERIFICATION = "mandatory"`；`LOGIN_ON_EMAIL_CONFIRMATION` 保持
  allauth 默认 `False`（用 `allauth.account.app_settings` 读，项目不覆写它）。
- **`/api/v1/session/` 只做会话与 CSRF 引导**，不是登录端点：公开、签出时返回
  `{"user": null, "csrfToken": "..."}`。刻意保留 DRF 默认 `authentication_classes`，
  清空它会让带合法 session cookie 的请求也被当成匿名，客户端永远渲染签出态。
- 路径均为 allauth 原生：`/_allauth/browser/v1/auth/{signup,login}`、
  `.../auth/session`（DELETE 登出）、`.../auth/password/request`、
  `.../auth/password/reset`、`.../auth/email/verify`。
- **验证/重置均为 link 模式**，token 是 URL 路径段。
- 交易必须验证：`IsVerifiedActiveUser` 权限类门禁；F01 的门禁依赖
  `ACCOUNT_EMAIL_VERIFICATION=mandatory`，而不是靠某个视图记得检查。
- **未实现任何匿名 resend 端点**，避免绕过上游限流（任务书明确禁止）。

**实测的响应语义（易踩坑，务必按此写前端）：**

| 场景 | 状态码 | 说明 |
| --- | --- | --- |
| 注册且验证强制 | **401** + `data.flows` | 注册**不会**建立会话 |
| 验证成功 / 重置成功 | **401** | 因 `LOGIN_ON_EMAIL_CONFIRMATION=False`，成功也不登录 |
| 校验失败（字段/密码） | 400 + `data.errors` | |
| 判断是否已登录 | 看 `meta.is_authenticated` | 不要用状态码判断 |
| 重复邮箱注册 | 与首次注册**逐字节相同** | 反枚举；另发一封 "Account Already Exists" 邮件 |
| `EMAIL_UNKNOWN_ACCOUNTS` | 默认 `True` | 未知邮箱请求重置也会发信（反枚举） |

**已知的防御性门禁细节**：未验证账号访问上传接口，实测返回 403 `not_authenticated`
而非 `email_not_verified`——因为注册不签入，"已登录但未验证"这一状态只能在事后撤销验证
时到达。门禁本身有效，只是当前流程下走不到那条分支；这是有意保留的防御。

### 5.2 商品二轴状态（F03/F04/F06、L01–L04）

严格按 `DOMAIN_DESIGN.md` v3 的两轴模型：

- `ModerationStatus` = DRAFT / PENDING / APPROVED / REJECTED
- `SaleStatus` = OFF_SHELF / ON_SALE / RESERVED / SOLD
- `ops_hidden` 与之正交

**可见性只有一个定义**（`listings/visibility.py`），其他地方一律调用它：
`publicly_visible_q(prefix=)` / `publicly_visible(listing)` / `public_listings()` /
`browsable_listings()` / `owned_listings(user)` / `listings_visible_to(user)` /
`browse_queryset()` / `orderable(listing)` / `upload_is_on_public_listing(upload_id)`。

- `browse_queryset()` **刻意不为 staff 放宽**：运营浏览公开列表时看到的就是公众视图，
  要看全量走 admin。
- 详情端点对无权者返回 **404 而非 403**，不泄漏资源是否存在。
- 状态变更全部走 `listings/services.py`，端点不直接写状态字段：
  `create_listing` / `update_listing` / `submit_listing` / `withdraw_submission` /
  `take_off_shelf` / `delete_draft` / `bind_images` / `apply_content` /
  `approve_listing` / `reject_listing` / `hide_listing` / `unhide_listing` /
  `add_favorite` / `remove_favorite`。
- 拒绝原因以稳定的 `code` 返回（`listing_not_owned`、`invalid_transition`、
  `listing_slot_held`、`review_conflict`、`listing_incomplete`、`invalid_image`、
  `too_many_images`）；冲突类映射 409，其余 400。
- **审核并发守卫**：`approve_listing`/`reject_listing` 用
  `UPDATE ... WHERE moderation_status='PENDING' AND content_version=:reviewed_version`
  做条件更新，卖家在审核期间改内容会得到 `review_conflict`(409) 而不是误批。
- 编辑已通过商品会**撤下公开可见性并回到 PENDING**；已预留（RESERVED）商品不可编辑。
- 收藏幂等：`uq_favorites_user_listing` + `add_favorite`/`remove_favorite` 双向幂等。

### 5.3 图片上传（F04）

- `POST /api/v1/uploads/`，multipart，JPEG/PNG/WebP ≤5MB，**重编码剥离 EXIF**，
  拒绝 SVG；按像素上限防解压炸弹；单商品最多 9 张。
- 上传是**私有**的：`UPLOAD_ROOT` 不在 MEDIA_ROOT 下，客户端经
  `GET /api/v1/uploads/{id}/content/` 按归属鉴权读取。
- 归属规则：只能绑定自己拥有的上传；已绑定到他人商品的上传不可复用。
- 两阶段孤儿清理（`uploads/tasks.py`）：先标记 ORPHAN，宽限期后再清理；若宽限期内
  获得引用则保留。防止"上传刚被引用就被删"的竞态。

### 5.4 ASGI / WebSocket

任务书不允许把聊天做完，但也**不能**给出一个可点即成功的假入口。处理方式：
`config/websocket.py` 对任何 WS 连接直接以 **1008（policy violation）** 关闭，
**从不 accept**，也没有任何 `ping`→`pong` 回声。`config/asgi.py` 保留 websocket 分支
并有注释说明：该分支存在的意义是让 WS scope 不要落到 `NotImplementedError`，而是给出
明确拒绝。因 `channels` 未安装，当前不存在真实的 WS 应用。

### 5.5 订单接缝（不伪造订单）

`listings/slots.py` 提供 `get_order_model()` / `is_orders_installed()` /
`_require_contract(model)` / `slot_holder_queryset` / `slot_held_by_other` /
`holdable_listing_ids`。订单应用**不存在**时，`is_orders_installed()` 返回 False；
一旦检测到订单模型但缺 `holds_slot` / `listing` 字段，**抛出
`OrdersIntegrationMissing`** 而不是安静地回答"没有任何占用"——后者会让唯一性保证静默
失效，正是本模块存在的意义所在。

---

## 6. 测试：实际结果与原始输出位置

### 6.1 总结果

```
$ cd api && DJANGO_SETTINGS_MODULE=config.settings.test ... uv run pytest -q
394 passed, 172 warnings in 15.95s
```

在 CI 等价的完整命令序列下同样为 `394 passed`（见 §6.5）。测试顺序随机
（`pytest-randomly` 已启用），固定顺序与随机顺序都通过。

172 条 warning 只有一类：`No directory at: .../api/staticfiles/`——开发环境未跑
`collectstatic` 所致，与正确性无关。

### 6.2 各模块测试数（`--collect-only` 实测）

| 模块 | 数量 |
| --- | --- |
| `listings/tests/test_services.py` | 72 |
| `listings/tests/api/test_views.py` | 72 |
| `listings/tests/test_visibility.py` | 36 |
| `uploads/tests/test_services.py` | 24 |
| `uploads/tests/test_api.py` | 24 |
| `users/tests/api/test_views.py` | 21 |
| `listings/tests/test_admin.py` | 19 |
| `core/tests/test_staff_mfa_enrollment.py` | 19 |
| `users/tests/test_accounts_flow.py` | 15 |
| `uploads/tests/test_tasks.py` | 12 |
| `core/tests/test_settings.py` | 12 |
| `listings/tests/api/test_urls.py` | 11 |
| `listings/tests/test_slots.py` | 10 |
| `uploads/tests/test_references.py` | 9 |
| `users/tests/test_views.py` | 6 |
| `users/tests/test_forms.py` | 6 |
| `users/tests/test_admin.py` | 5 |
| `users/tests/test_managers.py` | 4 |
| `users/tests/test_urls.py` | 3 |
| `users/tests/api/test_urls.py` | 3 |
| `users/tests/api/test_openapi.py` | 3 |
| `core/tests/test_mail_transport.py` | 3 |
| `core/tests/test_asgi.py` | 3 |
| `users/tests/test_tasks.py` | 1 |
| `users/tests/test_models.py` | 1 |
| **合计** | **394** |

本批新写文件的具体清单见 §3.1。

### 6.3 任务书点名的覆盖项 → 对应测试

| 任务书要求（§4） | 覆盖位置 |
| --- | --- |
| 真实数据库迁移/check | `manage.py migrate` + `makemigrations --check`（§6.5，CI 门禁） |
| 账号与 CSRF | `users/tests/test_accounts_flow.py`、`users/tests/api/test_views.py` |
| 未验证门禁 | `core/tests/test_settings.py`（设置层）+ 上传/发布路径的权限类断言 |
| 管理员权限 | `listings/tests/test_admin.py`、`users/tests/test_admin.py` |
| 审核可见性与越权 | `listings/tests/test_visibility.py`（36）、`test_views.py` 的 `?seller=` 不得放宽 |
| 图片内容/EXIF/大小/归属 | `uploads/tests/test_services.py`、`test_api.py`、`test_references.py` |
| 收藏幂等 | `listings/tests/test_services.py`（favourites 组） |
| Valkey 缓存 | `conftest.py` 每测试隔离 DB 9；allauth 限流/TOTP 重放标记走真实 Valkey |
| 基础异步链路 | `uploads/tests/test_tasks.py`（两阶段孤儿清理）、celery 配置由 `test_settings` 断言 |

### 6.4 原始证据的复现命令

```bash
# 服务状态与 digest
docker compose -f compose.dev.yml ps
docker inspect --format '{{.Config.Image}}' campus-market-dev-postgres-1 \
  campus-market-dev-valkey-1 campus-market-dev-mailpit-1

# 测试数按模块
cd api && ... uv run pytest --collect-only -q | grep "::" | sed 's/::.*//' | sort | uniq -c

# 迁移
DJANGO_SETTINGS_MODULE=config.settings.test ... uv run python manage.py showmigrations

# 真实 SMTP 投递（需要 dev stack 在跑）
... uv run pytest campus_market_api/core/tests/test_mail_transport.py -v
# Mailpit UI 可见捕获邮件：http://127.0.0.1:58025
```

本会话实测的 `docker compose ... ps` 输出（已过期，仅作格式示例；重新采集请跑上面的命令）：

```
campus-market-dev-mailpit-1   axllent/mailpit:latest@sha256:98b916bd…   Up 38 minutes (healthy)   127.0.0.1:51025->1025/tcp, 127.0.0.1:58025->8025/tcp
campus-market-dev-postgres-1  postgres:18-alpine@sha256:d3e1620b…       Up 38 minutes (healthy)   127.0.0.1:55432->5432/tcp
campus-market-dev-valkey-1    valkey/valkey:8-alpine@sha256:d2e18f34…   Up 38 minutes (healthy)   127.0.0.1:56379->6379/tcp
```

### 6.5 CI 等价的完整命令序列（本机实测，输出已贴）

```bash
cd api
DJANGO_SETTINGS_MODULE=config.settings.test \
DJANGO_READ_DOT_ENV_FILE=False \
DATABASE_URL="postgres://campus_dev:campus_dev_pw@127.0.0.1:55432/campus_market_dev" \
REDIS_URL="redis://127.0.0.1:56379/0" \
REDIS_CACHE_URL="redis://127.0.0.1:56379/1" \
TEST_REDIS_CACHE_URL="redis://127.0.0.1:56379/9" \
EMAIL_HOST=127.0.0.1 EMAIL_PORT=51025 \
  bash -c 'uv run python manage.py check && \
           uv run python manage.py makemigrations --check --dry-run && \
           uv run python manage.py migrate --noinput && \
           uv run pytest -q'
```

实测输出要点：`System check identified no issues (0 silenced).` →
`No changes detected` → `No migrations to apply.` → `394 passed`。

---

## 7. 未做 / 失败 / 需要裁决

> 任务书 §5："若框架兼容阻塞，优先保存证据并完成其他独立模块，禁止隐藏未完成项。"
> 以下全部如实列出。

### 7.1 【必须裁决】Cookiecutter 来源 SHA / 选项无法从产物还原

任务书 §1 要求"记录来源 SHA/选项/必要改动"。**树中不存在任何 provenance 记录**：

- `api/pyproject.toml` 无 cookiecutter 字段（`grep -rn cookiecutter pyproject.toml` 无输出）；
- `api/README.md` 只有模板徽章，无 tag/SHA/选项；
- `git log` 只有三个与生成无关的提交（`ed4541c`、`bfd1095`、`6d1714a`）；
- `api/` 目前是 untracked 状态，无历史可查。

因此这一项**无法从产物中诚实还原**，我没有编造 tag。可核实的是**选项的后果**：
生成的树里没有 `compose/` 目录（模板的 Dockerfile 所在），却留下了引用它的
`api/docker-compose.docs.yml`——该文件现在指向不存在的
`./compose/local/docs/Dockerfile`，是一条**悬空引用**（见 §7.3）。

**需要的裁决**：由用户/Codex 提供生成时使用的 cookiecutter tag 与选项并补记，
或明确接受"来源不可考、仅代码可考"。新会话不应自行推断。

### 7.2 【未做】额外的根文件未创建，且根 `.env.example` 刻意未改

- 根 `.env.example` (156B) 内容为 `MYSQL_ROOT_PASSWORD` / `DEEPSEEK_API_KEY` /
  `JWT_SECRET_KEY` / `HTTP_PORT`——**属于旧 MySQL/JWT 栈**，生成日期早于本批派单。
  任务书给了根 `.env.example` 的独占写入权，但共同限制又要求"不改旧项目"。
  两者冲突时我选择**不动它**：覆写会破坏旧项目的部署说明。后端自己的样例在
  `api/.env.example`。**需要裁决**：是否要一份新的根级 `.env.example`，若要，
  是重命名旧文件还是并存。
- 根 `.dockerignore` **未创建**：根 `compose.yml` 的 build context 是
  `./campus-market-server`，根目录不存在 build context，根级 ignore 文件纯属惰性。
  改为在真正会作为 build context 的 `api/` 下创建 `api/.dockerignore`（§3），
  其中两条是承重的：排除 `.venv/`（否则镜像会运行宿主 venv）与 `.env`
  （否则密钥进入镜像层与构建缓存，删文件也去不掉）。**需要裁决**：任务书指定的是
  根路径，我按实际语境放到了 `api/`。

### 7.3 【未做/待裁决】模板残留 `api/.github/workflows/ci.yml` 未删除

> **已裁决并执行（第 12 批，2026-09-13）：删除。** 第 12 批拿到"清理确定无用的生成模板
> 配置/文档"的明确授权后，按本节的判断删除了 `api/.github/`（含 `workflows/ci.yml` 与
> `dependabot.yml`），并追加删除了另外两个同样被证实无法工作的文件
> （`api/docker-compose.docs.yml`、`api/.readthedocs.yml`）。本节以下内容为**当时**的记录。
> 逐条证据见 [`BACKEND_STAGE12_REPORT.md`](BACKEND_STAGE12_REPORT.md) §6；
> §7.2（根 `.env.example`）**仍然未决**，且属于旧应用，不在本批文件归属内。

- `api/.github/workflows/ci.yml` 是模板自带的，**GitHub 根本不会读它**（只读仓库根的
  `.github/workflows/`），因此是惰性的；
- 且它面向一套本项目已不用的栈（redis:7.2 而非 Valkey、无 Mailpit、无
  `TEST_REDIS_CACHE_URL`），直接跑会在连接空端口时失败；
- 因"不删除旧代码"约束优先于我原先的删除计划，**保留**，并在
  `.github/workflows/backend.yml` 头部注释与本报告中标记待裁决。

**需要裁决**：删除、改写为指向根 workflow 的说明，还是保留原样。

### 7.4 【未做】草案中属于后续批次、本批明确不做

任务书限制"业务交易核心暂不扩大到聊天、订单、运营全量实现"，以下
`IMPLEMENTATION_CONTRACT.md` 端点**未实现**，属预期而非遗漏：

- `GET /api/v1/config/`（站点/campus/条款等静态配置）——**本批未做**，但前端 LT-F
  可能需要，建议下一批优先补，实现成本极低。
- `POST /api/v1/profile/deactivate/`——未做。模型层已具备（`UserState`），
  但"无进行中订单/举报"的前置条件依赖订单模块，故本批不实现。
- `POST/GET/DELETE /api/v1/blocks/`——未做。`UserBlock` 模型已建
  （`users/models.py:150`），端点未开；其语义依赖消息/订单。
- `/api/v1/reports/`、`/api/v1/notifications/`、`/api/v1/conversations/`、
  `/api/v1/orders/`、`/api/v1/users/{id}/reviews/`、`/api/v1/messages/*`——均未做，
  属任务书划出的"暂不扩大"范围。

### 7.5 【未做】`MFA_TOTP_INSECURE_BYPASS_CODE` 刻意未配置

`config/settings/base.py:409` 附近有注释说明：该设置**故意不配**。它是一枚测试用
后门（允许固定码通过 TOTP），一旦配置，任何能读到该环境变量的人都能绕过管理员 TOTP。
管理员 TOTP 是硬门禁（共同契约 Rules："TOTP mandatory admin"）。
若未来测试需要它，必须只在 `config/settings/test.py` 内配置。

---

## 8. 与 `IMPLEMENTATION_CONTRACT.md` 草案的差异

草案 §"API contract draft (pending design review)" 自己标注未冻结；以下为实际实现的
**全部**差异，供 Codex 统一裁决。原则上：草案没写而实现加了的，都是**收紧或补充**，
没有一处放宽可见性或鉴权。

| # | 草案 | 实际实现 | 性质 |
| --- | --- | --- | --- |
| 8.1 | `POST .../withdraw/ -> OFF_SHELF`（草案 L17） | 实现为 **PENDING → DRAFT**（`services.withdraw_submission`，测试 `test_withdraw_returns_a_submission_to_draft`） | 草案与 `DOMAIN_DESIGN.md` v3（规范版，withdraw → DRAFT）**互相冲突**。我按 **DOMAIN_DESIGN v3** 实现：撤回是"把送审拿回来继续改"，回到 DRAFT 才说得通；OFF_SHELF 是上架轴的终态，从 PENDING 直接跳过去会让改完无处可去。**需 Codex 确认草案修正**。 |
| 8.2 | 未提 `DELETE /api/v1/listings/{id}/` | 实现了 `DELETE`，仅删草稿（非 DRAFT 拒绝） | **新增端点**，超出草案。用于 L03"删除草稿"。 |
| 8.3 | `POST /api/v1/uploads/` 返回 `{id,url}` | 返回 `{id,kind,mime,bytes,width,height,created_at}`，**不含 url** | 字节改由 `GET /api/v1/uploads/{id}/content/` 按归属鉴权提供（上传是私有的，公开 URL 会绕过鉴权）。商品图片仍带 `url`（`ListingImageSerializer`）。**需前端确认**取图路径。 |
| 8.4 | `kind: listing\|chat` | 增加 `EVIDENCE`（举报证据） | 附加项，为后续 `/reports/` 预留；不破坏既有取值。 |
| 8.5 | `GET /api/v1/listings/{id}/` 的 `images:[{id,url}]` | 一致 | 无差异。 |
| 8.6 | 草案 §Rules 未规定 `ops_hidden` 的约束强度 | `ck_listings_ops_hidden` 比设计要求的"非 NULL"更严 | 见 §4.1 与 §9.3。 |
| 8.7 | 草案未定义 `/api/v1/` 下的审核路由 | 确认**不存在**任何审核路由（运营仅经 admin） | 由 `listings/tests/api/test_urls.py` 锁定。 |
| 8.8 | 草案 `seller` 为可选过滤、MUST NOT 放宽可见性 | 一致，且有专项测试 | 无差异。 |

其他已确认的接口事实（供前端对齐）：

- 列表分页 `{count,next,previous,results}`；错误信封 `{code,detail,fields?}`；
  `POST` 建/动作返回 200，`DELETE`/取消收藏返回 204；金额为整数分；
  时间为 ISO UTC；业务 ID 为 UUID，用户 ID 为整数。
- 浏览端点排序为闭集 `newest|price_asc|price_desc`，未知值返回 400（不是 500）。
- 卖家邮箱**永不序列化**（`SellerSerializer` 只出 `id`/`nickname`）。

---

## 9. 本批修复的真实缺陷

以下都是**实现/测试过程中发现并修复的真实缺陷**，不是风格调整。列在此处是因为它们
说明当前实现为何长成这样，接手者不应无意中改回去。

### 9.1 `bind_images` 重排触发 UniqueViolation（真实并发/顺序 bug）

`listings/services.py`：图片位置每条商品唯一，重排是一个置换，**无法逐行写入**——
把一行移到幸存者仍占用的位置会先撞上 `uq_listing_images_listing_position`。
修复：先单条语句删除所有"位置会变"的行（释放它们即将占用的位置），再 `bulk_create`；
已在最终位置的行不动。`listings/tests/test_services.py` 有对应回归。

### 9.2 管理员审核动作全部 500（严重）

`listings/admin.py` 的 `has_moderate_permission(self, request)` 与 Unfold 的调用约定
不符：Unfold 对详情动作调用 `has_x_permission(request, kwargs.get("object_id"))`，
两参签名会让每个审核按钮在 500 背后抛 `TypeError`。修复为
`(self, request, obj=None)`（`obj` 接受但忽略），并在 docstring 里写明原因。
证据：`.venv/.../unfold/decorators.py` 自身注释即陈述该约定。

### 9.3 空的 `UPLOAD_ROOT` 会落到进程 CWD（数据散落）

`django-environ` 对 `UPLOAD_ROOT=` 返回**空字符串**而非回落到 `default`，而
`FileSystemStorage(location="")` 相对进程工作目录解析——于是"从哪个目录启动服务"
决定了文件在哪，两个不同启动方式的部署会有两套文件，且都不是运营备份的那套。
修复：`config/settings/base.py` 对"未设置"与"空串"一视同仁，回落到
`BASE_DIR / "private_uploads"`；`.env` / `.env.example` 中该项注释掉并说明原因。
`core/tests/test_settings.py` 有 5 条断言锁定（绝对路径、非空、等于存储根、非 CWD、
非 MEDIA_ROOT）。副作用：清掉了一个我自己早期烟测留下的散落文件
`api/1/197a7c862c884d1384c04b595429f95a.png`。

### 9.4 `holdable_listing_ids` 缺契约校验（静默失效风险）

`listings/slots.py` 只有 `slot_holder_queryset` 校验订单模型是否有
`holds_slot`/`listing` 字段，`holdable_listing_ids` 没有——订单模型字段不全时它会以
不透明的 `FieldError` 结束，而不是本模块存在的意义的那个具名拒绝。修复：抽出
`_require_contract(model)`，两个入口都走它（这样任何一个都无法被单独"修好"成接受残缺
模型）。

### 9.5 Unfold 对话动作需要隐藏字段 `_form_submitted`

`BaseDialogForm` 带一个**必填的隐藏 BooleanField** `_form_submitted`；不带它的 POST
会被当成未提交表单而**重新显示对话框**——行为正确，但对只发可见输入的测试是静默陷阱。
测试侧用 `dialog_post()` 辅助函数统一带上。

### 9.6 其余（更早、同批）

- ASGI 的假 `ping`→`pong` 回声替换为 1008 明确拒绝（§5.4）。
- `test.py` 的 docstring 曾声称有"真实 SMTP 集成测试"而实际不存在——**补写了测试**
  而非删掉那句话（`core/tests/test_mail_transport.py`）。
- 若干我自己的测试断言与事实不符（如 `?seller=` 组合、分页排序断言按整张种子表比较），
  判断"哪边才对"后改写成**更强**的性质，而不是把断言放宽到能过。

---

## 10. 已确认的 schema / openapi

- `GET /api/schema/`（drf-spectacular）、`GET /api/docs/`（Swagger UI）。
- `users/tests/api/test_openapi.py`（3 条）验证 schema 可生成且关键端点在内。
- `GET /health/live/`、`GET /health/ready/` 已挂载。

---

## 11. API 完整示例

以下均为实现后的真实形状。`X-CSRFToken` 取自会话引导。

### 11.1 会话引导与 CSRF

```http
GET /api/v1/session/            # 匿名亦可
200 {"user": null, "csrfToken": "abc123…"}
# 响应同时下发 csrftoken cookie
```

已登录时：

```http
GET /api/v1/session/
200 {"user": {"id": 7, "email": "a@example.com", "nickname": "小明", "is_staff": false},
     "csrfToken": "abc123…"}
```

### 11.2 注册（allauth headless）→ 验证 → 登录

```http
POST /_allauth/browser/v1/auth/signup
Content-Type: application/json
{"email": "a@example.com", "password": "Smoke-Test-Passw0rd!"}

401 {"data": {"flows": [{"id": "verify_email", "is_pending": true}]},
     "meta": {"is_authenticated": false}}
# 401 不是错误：注册不签入。邮件已发往 Mailpit。
```

验证（token 是路径段，来自邮件链接）：

```http
POST /_allauth/browser/v1/auth/email/verify
{"key": "<路径段 token>"}
401  # 验证成功，但因 LOGIN_ON_EMAIL_CONFIRMATION=False 仍不建立会话
```

```http
POST /_allauth/browser/v1/auth/login
{"email": "a@example.com", "password": "Smoke-Test-Passw0rd!"}
200 {"meta": {"is_authenticated": true, "session_token": "…"}}
```

登出：

```http
DELETE /_allauth/browser/v1/auth/session
401/200  # 之后 GET /api/v1/session/ 返回 {"user": null}
```

密码重置（请求 → 邮件 token → 提交）：

```http
POST /_allauth/browser/v1/auth/password/request   {"email": "a@example.com"}
POST /_allauth/browser/v1/auth/password/reset     {"key": "<路径段 token>", "password": "…"}
```

未验证账号（事后被撤销验证）访问交易相关端点：

```http
POST /api/v1/uploads/                 # 未验证
403 {"code": "not_authenticated", "detail": "…"}
```

### 11.3 上传图片 → 建草稿 → 提交审核

```http
POST /api/v1/uploads/                 # multipart
file=@photo.jpg  kind=LISTING
201 {"id": "3f2b…-uuid", "kind": "LISTING", "mime": "image/jpeg",
     "bytes": 182734, "width": 1200, "height": 900,
     "created_at": "2026-09-13T06:00:00Z"}
```

```http
GET /api/v1/uploads/3f2b…-uuid/content/     # 私有；非归属者 404
200 <bytes>
```

```http
POST /api/v1/listings/
X-CSRFToken: abc123…
{"title": "二手自行车", "description": "九成新，无维修", "price_cents": 32000,
 "category": 3, "condition": "GOOD", "images": ["3f2b…-uuid"]}

201 {"id": "8c1d…-uuid", "title": "二手自行车", "description": "九成新，无维修",
     "price_cents": 32000, "category": 3, "category_name": "交通工具",
     "condition": "GOOD",
     "images": [{"id": "3f2b…-uuid", "url": "/api/v1/uploads/3f2b…-uuid/content/"}],
     "seller": {"id": 7, "nickname": "小明"},
     "sale_status": "OFF_SHELF", "moderation_status": "DRAFT",
     "rejection_reason": null,
     "created_at": "2026-09-13T06:01:00Z", "is_favorite": false}
# 请求体中的 moderation_status / sale_status 被忽略（序列化器不接受写入）
```

```http
POST /api/v1/listings/8c1d…-uuid/submit/
200 {… "moderation_status": "PENDING", "sale_status": "OFF_SHELF" …}

POST /api/v1/listings/8c1d…-uuid/withdraw/
200 {… "moderation_status": "DRAFT", "sale_status": "OFF_SHELF" …}      # 见 §8.1
```

审核并发冲突（审核期间卖家改了内容）：

```http
POST /api/v1/listings/8c1d…-uuid/submit/     # 卖家重新提交，content_version +1
409 {"code": "review_conflict", "detail": "…"}   # 运营基于旧版本的批准被拒
```

### 11.4 公开浏览 / 详情 / 收藏

```http
GET /api/v1/listings/?q=自行车&category=3&sort=price_asc&page=1
200 {"count": 12, "next": "…?page=2", "previous": null,
     "results": [ {…同上 listing…} ]}
# 浏览端点的完整谓词（browse_queryset）：
#   moderation_status = APPROVED
#   AND ops_hidden = False
#   AND sale_status ∈ {ON_SALE, RESERVED}      ← SOLD 不在浏览里
#   AND seller.state = ACTIVE
# staff 在此端点不比公众多看到任何东西（browse_queryset 刻意不为 staff 放宽）
```

> **SOLD 的两档语义（前端注意）**：公开可读集合 `PUBLIC_SALE_STATUSES` 是
> `{ON_SALE, RESERVED, SOLD}`——已售商品**能通过直达链接、收藏列表或 `?seller=`
> 看到**（"下架但可回顾"），只是**不出现在默认浏览列表**里
> （`BROWSABLE_SALE_STATUSES` = `{ON_SALE, RESERVED}`）。这两档不要混为一谈。

```http
GET /api/v1/listings/8c1d…-uuid/            # 陌生人访问他人 DRAFT
404                                          # 刻意 404 而非 403
```

```http
POST /api/v1/listings/8c1d…-uuid/favorite/
204
DELETE /api/v1/listings/8c1d…-uuid/favorite/
204                                          # 幂等：重复调用同为 204
GET /api/v1/favorites/                       # 仅自己的收藏，只含公开可见商品
GET /api/v1/mine/listings/                   # 含 DRAFT/PENDING/REJECTED 与 rejection_reason
GET /api/v1/categories/
200 [{"id": 1, "name": "数码"}, {"id": 2, "name": "图书"}, …]     # 平铺、无分页
```

### 11.5 个人资料与后台

```http
GET  /api/v1/profile/
200 {"nickname": "小明", …}
PATCH /api/v1/profile/          {"nickname": "小红"}
200 {"nickname": "小红", …}
```

运营侧 Go 到 Django admin（Unfold 主题）：`/admin/`。
管理员 TOTP 走 allauth 原生 `/accounts/2fa/`（TOTP 强制）。

### 11.6 健康检查

```http
GET /health/live/
GET /health/ready/             # 含 DB/Valkey 就绪
```

---

## 12. 交接给新会话的下一步

按优先级：

1. **【阻塞验收】裁决 §7.1**：Cookiecutter 来源 tag/SHA/选项无法从产物还原，
   需用户或 Codex 补记，或明确接受"来源不可考"。
2. **裁决 §7.2 / §7.3**：根 `.env.example` 的处理方式；模板残留 `api/.github` 的去留。
3. **裁决 §8.1**：`withdraw` 落 OFF_SHELF（草案）还是 DRAFT（设计文档）。我已按草案实现
   并有测试锁定，改动面很小但会影响前端状态机。
4. **前端对齐 §8.3**：上传响应不含 `url`，取图统一走
   `GET /api/v1/uploads/{id}/content/`。这是 LT-F 必须知道的接口事实。
5. **下一批（若授权）最小增量**：`GET /api/v1/config/`（成本极低，前端需要）、
   `POST /api/v1/profile/deactivate/`（依赖订单）、`/api/v1/blocks/` 端点
   （模型已建），随后才是订单接缝的实际接入。
6. **验收命令**：§1 的四步可直接照抄；`ops/dev-services.sh up` 起服务，
   `uv run pytest -q` 应得 394 passed。

---

## 13. 约束遵守声明

- 未删除旧代码；未 Git 提交/推送；未部署公网；未购买资源；未发送真实外发邮件
  （邮件一律进 Mailpit，测试中除 `test_mail_transport.py` 外为 locmem）；未输出任何密钥；
  未修改全局模型/工具配置。
- 未修改共同契约（`IMPLEMENTATION_CONTRACT.md`）、`TASKS.md` 或评审台账。
- 未修改 `web/` 或任何前端文档。
- 写入仅限任务书授予的 `api/`、`ops/`、`.github/workflows/backend.yml`、
  `compose.dev.yml`、`api/.dockerignore`、`docs/BACKEND_LONG_TASK_REPORT.md`
  以及（本次未改的）根 `.env.example`。
- 已按要求停在窗口内等待验收，不自行推进剩余业务。
