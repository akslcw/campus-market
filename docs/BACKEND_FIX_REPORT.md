# 验收修复 B —— 后端（QA-02/03/04 后端支持）报告

任务：`docs/ACCEPTANCE_SAMPLE_01.md` 的 QA-02 / QA-03 / QA-04 **后端支持部分**。
写入范围：`api/`、`ops/`、`compose.dev.yml`、`.github/workflows/backend.yml`、
`docs/BACKEND_FIX_REPORT.md`。
状态：**待验收**。未 Git 提交/推送、未部署公网、未发送真实外发邮件（一律 Mailpit）。

> **本文第 1–4 节是给 OpenCode 的前端对接条款，已按真实服务实测。**
> 第 5 节起是后端自测、CI 与遗留项。
> 本批**未修改** `web/`、`tests/e2e/`、`frontend.yml` 或 `FRONTEND_FIX_REPORT.md`；
> 前端目录在本会话中仅**只读**查阅（`web/vite.config.ts`、`web/src/api/client.ts`、
> `web/src/api/allauth.ts`、`web/src/views/{VerifyEmailView,ResetPasswordView}.vue`
> 以及 `web/src/views/*.vue` 中的 `route.query` 用法），未写入任何文件。

---

## 1. 本地联调：后端地址与启动命令

| 项 | 值 |
| --- | --- |
| 后端监听 | `http://127.0.0.1:8000`（**仅本机**，启动前已确认 8000 无其他进程占用） |
| 前端 dev server | `http://127.0.0.1:5173`（`web/vite.config.ts` 已 `strictPort`，代理 `/_allauth`、`/api`、`/media` 到 8000） |
| PostgreSQL | `127.0.0.1:55432` |
| Valkey | `127.0.0.1:56379` |
| Mailpit | SMTP `127.0.0.1:51025`，UI/API `http://127.0.0.1:58025` |

> **当前 8000 上跑的后端已经带上了本批的全部配置修复**（`CSRF_COOKIE_HTTPONLY=False`、
> 信任 5173、`HEADLESS_FRONTEND_URLS` 指向 5173）。daphne **没有自动重载**，
> 所以本批改完设置后我把它重启了一次；如果你改了 `api/config/settings/*` 或任何 Python 文件，
> 也要重启它才会生效。日志：`/tmp/campus-backend-8000.log`。
>
> 重启后实测（真实服务，非推断）：
> ```
> Set-Cookie: csrftoken=…; … SameSite=Lax          <- 无 HttpOnly，JS 可读
> Origin 5173 + X-CSRFToken -> 200                 <- 通过
> Origin 5173 无 token      -> 403
> Origin 9999 + token       -> 403
> 注册后 Mailpit 正文       -> http://127.0.0.1:5173/verify-email?key=<TOKEN>
> ```

启动依赖服务与后端：

```bash
# 1) 依赖服务（PostgreSQL / Valkey / Mailpit）
cd /home/akslcw/Projects/campus-market
./ops/dev-services.sh up          # 或 docker compose -f compose.dev.yml up -d

# 2) 迁移（首次或模型变更后）
cd api
DJANGO_SETTINGS_MODULE=config.settings.local uv run python manage.py migrate

# 3) 后端（daphne 是本项目唯一的 ASGI 服务器）
DJANGO_SETTINGS_MODULE=config.settings.local \
  uv run daphne -b 127.0.0.1 -p 8000 config.asgi:application

# 4) 前端（另一个终端，web/ 目录）
npm run dev                       # http://127.0.0.1:5173，代理到 8000
```

自检：`curl -s http://127.0.0.1:8000/api/v1/session/` 应返回 `{"user":null,"csrfToken":"…"}`。

---

## 2. QA-03：邮件回跳链接已配到前端 5173（实测）

`HEADLESS_FRONTEND_URLS` 现在由 `FRONTEND_BASE_URL` 推导，四个 flow 全部指向 SPA：

| allauth flow | 生成的链接 |
| --- | --- |
| `account_confirm_email` | `http://127.0.0.1:5173/verify-email?key={key}` |
| `account_reset_password_from_key` | `http://127.0.0.1:5173/reset-password?key={key}` |
| `account_reset_password` | `http://127.0.0.1:5173/forgot-password` |
| `account_signup` | `http://127.0.0.1:5173/register` |

配置位置：`api/config/settings/base.py`（路由模板 + 推导函数 `build_headless_frontend_urls`）
与 `api/config/settings/local.py`（开发默认 `FRONTEND_BASE_URL=http://127.0.0.1:5173`）。
生产默认**为空**：未显式配置 `FRONTEND_BASE_URL` 时，邮件链接回落到 allauth 自带页面，
不会误指向不存在的域名。

### 2.1 实测：Mailpit 里真实的邮件链接

从 Mailpit（`http://127.0.0.1:58025`）取真实邮件正文，链接行如下（token 已替换为占位符）：

```
[Campus Market API] Please Confirm Your Email Address
  To confirm this is correct, go to http://127.0.0.1:5173/verify-email?key=<TOKEN>

[Campus Market API] Password Reset Email
  http://127.0.0.1:5173/reset-password?key=<TOKEN>
```

与你现有的 `/verify-email`、`/reset-password` 两页读取的 `route.query.key`
**完全一致**，无需前端改读取方式。

### 2.2 【重要】链接里的 token 是百分号编码的，回传时要用解码后的值

allauth 的 `render_url` 判断 `{key}` 落在 `?` 之后，因此按 **query 参数**百分号编码，
而不是路径转义。实测同一条确认链接：

```
链接里的形态（编码）  长度 57
浏览器 route.query.key 得到的值（已解码）  长度 53
```

浏览器读 `route.query.key` 时**会自动解码**，所以前端现有代码拿到的就是正确值，
直接放进 `POST {"key": ...}` 或 `x-email-verification-key` header 即可。
**只有脚本/测试自己从邮件正文里抓链接时才需要手动 `decodeURIComponent`**——
用编码形态发回去会得到 `400 invalid_or_expired_key`（我第一遍就是这么踩到的）。

### 2.3 【重要】token 只出现在邮件里，且不要在日志里留

- 一次性 token 只由邮件回跳携带（query 参数），后端**不会**在 API 响应里返回它。
- `GET /api/v1/session/`、登录、注册的响应体里都没有 token。
- 请前端保持现有做法：读到 `route.query.key` 后**立即**
  `history.replaceState` 清掉 query，再发起校验请求；不要把 key 写进
  `console.log`、埋点、错误上报或本地存储（验证成功后它就失效了，但清理仍然值得做，
  因为它会出现在浏览器历史、Referer 与截图里）。
- 后端侧我把邮件链接指向 5173 而**不是** 8000，也有这个原因：邮件链接是一次带 token
  的 GET，指向后端就会把 token 写进后端 access log。

---

## 3. QA-04：`/api/v1/session/` 返回真实账号状态（实测）

响应形状（字段已固定，可直接按此写 `session.ts`）：

```json
{
  "user": {
    "id": 3,
    "email": "user@example.com",
    "nickname": "",
    "is_staff": false,
    "state": "ACTIVE",
    "email_verified": true
  },
  "csrfToken": "WFSDbNThyJpWWZdJe3meXVXSpxEO9MabgZ6dNMWOFfyRIy4XMbJU5C9QK0sGfijT"
}
```

匿名时 `{"user": null, "csrfToken": "…"}`（`csrfToken` 始终在，保持不变）。

新增 / 变更的字段：

| 字段 | 含义 | 取值 |
| --- | --- | --- |
| `email_verified` | **该账号的邮箱是否已确认**（来自 allauth 的 `EmailAddress` 行，不是从"有会话"推断） | `true` / `false` |
| `state` | 账号状态轴 | `"ACTIVE"` / `"BANNED"` / `"DEACTIVATED"` |
| `csrfToken` | 未变，仍在顶层 | 字符串 |

### 3.1 实测：`email_verified` 与"已登录"确实是两件事

我构造了"**会话有效但邮箱未验证**"的真实状态（登录后把 `EmailAddress.verified`
置回 False），这是前端 `applySession` 把 `authenticated` 直接当 `emailVerified`
必然踩到的场景：

```
GET /api/v1/session/                     -> 200
  {"user": {..., "email_verified": false}, "csrfToken": "…"}

POST /api/v1/listings/  （同一 cookie）   -> 403
  {"code": "email_not_verified", "detail": "Verify your email address before doing this."}
```

以及 `state` 轴（验证有效但被封禁）：

```
GET /api/v1/session/                     -> 200
  {"user": {..., "state": "BANNED", "email_verified": true}, "csrfToken": "…"}

POST /api/v1/listings/  （同一 cookie）   -> 403
  {"code": "account_not_active", "detail": "This account is not allowed to do this."}
```

**两个字段正好是后端实际执行的两条腿**（`core/permissions.py` 的
`IsVerifiedActiveUser` = `IsVerified` + `IsActiveAccount`），所以：

> 前端可交易判定 = `user.email_verified && user.state === 'ACTIVE'`，
> 并且能用 `code` 区分该显示"请去验证邮箱"还是"账号已被限制"：
> `email_not_verified` → 前者，`account_not_active` → 后者。

我没有把它压成一个 `can_trade` 布尔，正是为了让前端能说清**缺的是哪一条**。

### 3.2 【需要前端配合】`csrfToken` 的来源与 Cookie

实测发现两处必须同时成立，前端现有的 `getCookie('csrftoken')` 才能工作：

1. `CSRF_COOKIE_HTTPONLY` 原来是 `True`，JS 读不到 cookie。**已改为 `False`**
   （Django 默认值）。理由写在 `api/config/settings/base.py`：项目已经通过
   `/api/v1/session/` 的 JSON body 把同一个 token 交给客户端了，`HttpOnly`
   挡不住任何拿到 body 的攻击者，只会让 SPA 自己的每个写请求 403。
2. `CSRF_TRUSTED_ORIGINS` 需要包含前端 origin。浏览器只跟 5173 说话，vite 的
   `changeOrigin` 会把 Host 改写成 `127.0.0.1:8000`，于是 Django 看到的 POST
   其 `Origin: http://127.0.0.1:5173` 与自身 host 不符 → CSRF 失败。
   `local.py` 已加入 `http://127.0.0.1:5173` 与 `http://localhost:5173`
   （仅开发；生产同源部署不需要）。

实测三种情况：

| 请求 | 结果 |
| --- | --- |
| `Origin: http://127.0.0.1:5173` + `X-CSRFToken` | **通过**（401/200 按业务语义） |
| 同上但**不带** `X-CSRFToken` | `403` |
| 带 `X-CSRFToken` 但 `Origin: http://127.0.0.1:9999` | `403` |

所以前端不需要改动 CSRF 逻辑；只要 `apiFetch` 继续读 `csrftoken` cookie 并设
`X-CSRFToken`，联调即可通过。

---

## 4. QA-02：allauth 真实成功/失败响应（实测样例）

所有样例均在真实 Mailpit + 真实 PostgreSQL 上实测，`Origin: http://127.0.0.1:5173`
且带有效 `X-CSRFToken`（除非特别说明）。

### 4.1 总规则（一行版）

> **401 不等于失败。** allauth headless 在"流程成功但未建立会话"时返回 **401**。
> 判断依据是 **body 里的 `data.flows` 与 `meta.is_authenticated`**，不是状态码。
> 真正的校验错误是 **400 + `errors[]`**。

| 场景 | 状态 | body 特征 |
| --- | --- | --- |
| 注册成功（验证强制） | **401** | `data.flows` 含 `verify_email{is_pending:true}`，`meta.is_authenticated=false` |
| 邮箱验证成功 | **401** | `data.flows` 只剩 `[login, signup]`（**`verify_email` 消失**），`meta.is_authenticated=false` |
| 密码重置提交成功 | **401** | 同上，`data.flows` = `[login, signup]` |
| 退出成功 | **401** | 同上，`data.flows` = `[login, signup]`，`meta.is_authenticated=false` |
| **重复退出**（本就未登录） | **401** | 与"退出成功"**逐字节相同**（幂等） |
| 登录成功 | **200** | `meta.is_authenticated=true`，`data.user`/`data.methods` |
| 重置申请 | **200** | `{"status":200}`（反枚举：未知邮箱同样 200） |
| 校验失败（key 无效 / 密码错 / 字段错） | **400** | `errors[{message,code,param}]` |

**给前端的判定建议**（与现有 `ApiError` 结构兼容）：

- `verify` / `reset` / `logout`：`status===401 && meta.is_authenticated===false`
  → **视为成功**；若 `data.flows` 里仍有 `verify_email.is_pending`，说明验证**尚未**
  完成。你现有的 `ApiError.pendingVerifyEmail`（401 且 flows 含
  `verify_email is_pending`）正好是这个判据——**验证成功后它自然为 false**，
  所以可以继续用它，但要把"401 且不再 pending"当成成功分支，而不是抛错。
- 真正的失败一律是 **400 + `errors[]`**，用 `errors[0].code` 分支，不要用文案。
- `logout` 不必区分"本来就登出"：两种情况的响应完全一致，都当成功处理即可。

### 4.2 逐条原始样例

**注册成功**（`POST /_allauth/browser/v1/auth/signup`，`{"email","password"}`）：

```json
401
{"status":401,
 "data":{"flows":[{"id":"login"},{"id":"signup"},{"id":"verify_email","is_pending":true}]},
 "meta":{"is_authenticated":false}}
```

**邮箱验证 —— GET 预校验**（`GET .../auth/email/verify`，header `x-email-verification-key: <解码后的 key>`）：

```json
200
{"status":200,
 "data":{"email":"user@example.com",
         "user":{"id":3,"display":"user@example.com","email":"user@example.com","has_usable_password":true}},
 "meta":{"is_authenticating":true}}
```

**邮箱验证 —— 提交成功**（`POST .../auth/email/verify`，`{"key"}`）：

```json
401
{"status":401,"data":{"flows":[{"id":"login"},{"id":"signup"}]},"meta":{"is_authenticated":false}}
```

**邮箱验证 —— key 无效**（同样端点，错误 key）：

```json
400
{"status":400,
 "errors":[{"message":"Invalid or expired key.","code":"invalid_or_expired_key","param":"key"}]}
```

**登录成功**（`POST .../auth/login`）：

```json
200
{"status":200,
 "data":{"user":{"id":3,"display":"user@example.com","email":"user@example.com","has_usable_password":true},
         "methods":[{"method":"password","at":1789300647.5593147,"email":"user@example.com"}]},
 "meta":{"is_authenticated":true}}
```

**登录失败 —— 密码错**（注意是 **400 不是 401**）：

```json
400
{"status":400,
 "errors":[{"message":"The email address and/or password you specified are not correct.",
            "code":"email_password_mismatch","param":"password"}]}
```

**退出**（`DELETE .../auth/session`）与**重复退出**：两次响应**完全相同**，

```json
401
{"status":401,"data":{"flows":[{"id":"login"},{"id":"signup"}]},"meta":{"is_authenticated":false}}
```

**重置申请**（`POST .../auth/password/request`，`{"email"}`）：

```json
200
{"status":200}
```

**重置 —— GET 预校验**（`GET .../auth/password/reset`，header `X-Password-Reset-Key: <解码后的 key>`）：

```json
200
{"status":200,
 "data":{"user":{"id":3,"display":"user@example.com","email":"user@example.com","has_usable_password":true}}}
```

**重置 —— 提交**（`POST .../auth/password/reset`，`{"key","password"}`）：

```json
401
{"status":401,"data":{"flows":[{"id":"login"},{"id":"signup"}]},"meta":{"is_authenticated":false}}
```

提交后用**新密码登录成功（200）**已实测，重置确实生效。

### 4.3 反枚举

- 对**未知邮箱**申请重置：同样返回 `200 {"status":200}`，且会向该地址发一封
  "Account Already Exists" 类邮件（`EMAIL_UNKNOWN_ACCOUNTS` 默认 True）。
- 用**已存在邮箱**注册：响应与全新注册**逐字节相同**（同为 401 + 同样 flows），
  只是邮件内容不同。前端不要试图用响应区分。

---

## 5. 后端自测与回归（已执行）

全部在**真实 PostgreSQL + 真实 Valkey + 真实 Mailpit**上跑，无 SQLite、无内存邮件替身。

```bash
cd /home/akslcw/Projects/campus-market/api
uv run pytest -q
# -> 417 passed, 190 warnings in 16.55s
```

本批（修复 B）新增/改动的测试：

| 文件 | 用例数 | 本批变化 |
| --- | --- | --- |
| `users/tests/api/test_views.py` | 30 | 新增 `TestSessionReportsTheVerificationAndStateAxes`（9 例），含 3 例参数化的"上报值 = 服务端实际执行的门"交叉验证 |
| `users/tests/test_accounts_flow.py` | 15 | 抓取链接的辅助函数由"路径段"改为"query 参数 + 解码"（`_link_token`） |
| `core/tests/test_spa_integration.py` | 12 | **新文件**（见 §5.1） |
| `core/tests/test_mail_transport.py` | 5 | 新增 2 例：真实投递出的正文里链接形状 + 用真实取回的 key 走完验证/重置 |

基线 394 → 417（+23）。

### 5.1 `core/tests/test_spa_integration.py`：本批最有价值的一组回归

这个文件把本次联调踩到的三个**静默失败**钉住了——它们都不报错，只是不工作：

1. **CSRF cookie 是否 `HttpOnly`**：断言读的是响应里 `Set-Cookie` 解析出的 `httponly` 属性
   （不能用测试客户端的 cookie jar——jar 对 `HttpOnly` cookie 一视同仁，两种配置下都能读到，
   断言等于没写；也不能用 `response.headers`，测试客户端会把 `Set-Cookie` 移出 header 映射）。
   旁边配了一例 `@override_settings(CSRF_COOKIE_HTTPONLY=True)` 的**反证**，证明上面那条
   断言真的会随配置变化，不是恒真。
2. **`Origin` 校验**：用 `Client(enforce_csrf_checks=True)`（仓库里其他测试默认**关闭** CSRF 检查，
   所以机制坏了没人会发现）。四例覆盖：受信 origin + token → 通过；无 token → 403；
   陌生 origin + 有效 token → 403；同源 origin 无需 `CSRF_TRUSTED_ORIGINS` → 通过。
3. **开发配置本身**：`FRONTEND_BASE_URL` / `HEADLESS_FRONTEND_URLS` / `CSRF_TRUSTED_ORIGINS` /
   `CSRF_COOKIE_HTTPONLY` 是 `config.settings.local` 的属性，而测试跑在 `config.settings.test` 下，
   **测试全绿也可能开发配置是坏的**。所以这组用子进程真正 import `config.settings.local` 再断言，
   并额外断言 `DEBUG is True` 来防止"探测到的其实是 base 默认值"这种假通过。

顺带把这条也纳入了 CI：如果 `local.py` 有语法/导入错误，子进程返回码非 0，测试直接失败。

### 5.2 本批修正的真实缺陷（不是风格问题）

| # | 问题 | 后果 | 修法 |
| --- | --- | --- | --- |
| 1 | `CSRF_COOKIE_HTTPONLY = True`（模板默认） | SPA 的 `getCookie('csrftoken')` 永远读不到 token，**每个写请求 403 且无法自愈** | 改回 Django 默认 `False`（`base.py`，附理由注释） |
| 2 | vite `changeOrigin` 改写 Host，`Origin: http://127.0.0.1:5173` 与 Django host 不符 | 同上，403 "CSRF verification failed" | `local.py` 把 5173 加入 `CSRF_TRUSTED_ORIGINS` |
| 3 | `HEADLESS_FRONTEND_URLS` 恒为空 | 邮件链接回落到 allauth 自带页面，用户点开是后端页面而不是 SPA | 抽出 `build_headless_frontend_urls()`，`local.py`/`test.py` **各自重算** |
| 4 | `_token_after` 假设链接是 `/accounts/confirm-email/<key>/` 路径段 | 修好 #3 后 5 个既有测试静默失败 | 改为 `_link_token`（query 参数 + `parse_qs` 解码） |
| 5 | 报告 §8.1 把 `withdraw` 语义写反了 | 会把正确的实现当成错的去"修" | 核对 `services.withdraw_submission`：**PENDING → DRAFT**，与 DOMAIN_DESIGN v3 一致，错的是契约草案 |

#1、#2 任何一条都足以让 OpenCode 的联调完全卡死，且报错信息（"CSRF verification failed"）
指不到真正的原因。两条都用真实 curl 三例对照实测过（§3.2）。

---

## 6. 本阶段后端 CI 门禁（核查结果）

### 6.1 真实门禁：`/.github/workflows/backend.yml`

逐条**本地实跑通过**（命令与文件里的完全一致，`DJANGO_SETTINGS_MODULE=config.settings.test`）：

| 步骤 | 结果 |
| --- | --- |
| `uv run python manage.py check` | `System check identified no issues (0 silenced).` |
| `uv run python manage.py makemigrations --check --dry-run` | `No changes detected` |
| `uv run python manage.py migrate --noinput` | `No migrations to apply.` |
| `uv run pytest -q` | `417 passed` |

CI 的服务版本/端口/命令与 `compose.dev.yml` 一致（Postgres 5432、Valkey 6379、Mailpit 51025/58025），
所以 CI 里跑的确实是开发时跑的那一套，不是另一套。

### 6.2 【需要决策】门禁里**没有 lint/format 这一步**

`backend.yml` 只跑 check / migrations / pytest，**没有 ruff**。我实跑了一下现状：

```
uv run ruff check .              -> 348 findings
uv run ruff format --check .     -> 19 files would be reformatted
```

所以现在**不能**直接把 ruff 加成门禁——会立刻变成一条红的门禁。348 条里绝大多数不是缺陷，
而是模板的 `pyproject.toml` 把 ruff 的 `lint.select` 开到了近乎全集带来的风格债：

```
129  PLR2004  magic-value-comparison     <- 测试里的 HTTP 状态码，量大且无害
 58  PLC0415  import-outside-top-level
 38  TRY003   raise-vanilla-args
 34  EM101    raw-string-in-exception
 32  E501     line-too-long
 14  SLF001   private-member-access
  9  I001     unsorted-imports   [可自动修]
  5  F401     unused-import      [可自动修]
```

两条路线，都超出本批范围，**留给你们选**：
- **(a) 收窄 `lint.select`**：把 PLR2004/TRY003/EM101 这类从未被本项目采纳的风格规则去掉，然后加门禁。
- **(b) 一次性清理**：`ruff check --fix` + `ruff format`，再修剩下的几十条。

建议 (a)——门禁的价值在于**拦住新问题**，不在于一次性重排全部历史代码。

### 6.3 【需注意】`docs/**` 的改动不触发后端 CI

`backend.yml` 的 `paths` 只列了 `api/**`、`compose.dev.yml`、`.github/workflows/backend.yml`。
本报告（`docs/BACKEND_FIX_REPORT.md`）自身的改动**不会**让后端 CI 跑一遍。如果希望
"后端产物一改就验"，需要把 `ops/**` 或 `docs/**` 加进去——但 `ops/dev-services.sh` 是本地包装脚本，
CI 并不使用它，加进去只会让 CI 白跑。**当前判断：保持原样**，记录在此备查。

---

## 7. 模板残留（`api/` 内）——已核查，**未删除任何文件**

> **本节已被第 12 批取代（2026-09-13）。** 下文描述的是**当时**的状态与判断，保留作历史记录。
> 第 12 批在拿到"清理确定无用的生成模板配置/文档"的明确授权后，删除了本节所述的两处残留
> （`api/docker-compose.docs.yml`、`api/.github/`）**以及另外两个同样被证实无法工作的文件**
> （`api/.readthedocs.yml`、`.github/dependabot.yml`）。删除理由与逐条证据见
> [`BACKEND_STAGE12_REPORT.md`](BACKEND_STAGE12_REPORT.md) §6。下文"我没有删除"、
> "保留未动"等表述**不再反映当前树**。

`api/` 里有两处 cookiecutter-django 残留，都不是"旧应用"，都是**惰性/悬空**的。
我**没有删除**，只在文件头加了说明注释（YAML 仍可解析，已用 `yaml.safe_load` 验证）：

| 文件 | 状态 | 影响 |
| --- | --- | --- |
| `api/docker-compose.docs.yml` | **悬空**：`./compose/local/docs/Dockerfile`、`./.envs/.local/.django`、`/start-docs` 三者在本项目**都不存在**（没有 `api/compose/`、没有 `api/.envs/`） | `docker compose -f api/docker-compose.docs.yml up` 会以"找不到构建上下文"失败，看起来像检出坏了 |
| `api/.github/workflows/ci.yml` | **惰性**：GitHub 只读仓库根目录的 `.github/workflows`，这个文件从来没跑过 | 改它没有任何效果；且内容已过时（redis:7.2 而非 valkey、无 Mailpit、无 `TEST_REDIS_CACHE_URL`、DATABASE_URL 指向默认库） |

**为什么没删**：本批仍受"不删除旧代码"约束，而删除是本批唯一不可逆的动作；这两处都是零影响的死文件，
把决定权留给你们一行话就能定。已加的注释让它们在被人重新发现时**自报家门**，不会再被当成待修的配置。

如果要删，两条命令即可（**我没有执行**）：

```bash
rm api/docker-compose.docs.yml
rm -r api/.github
```

`api/.github/workflows/ci.yml` 里唯一有价值的信息是它记录了一条 `pre-commit` 门禁，
而真实门禁没有——这个缺口已写在 §6.2，删除不会让它消失。

**保留未动的其他模板产物**（都仍可用，动它们属于扩大重构）：
`api/locale/`（en_US/fr_FR/pt_BR 的 `.po`，`LOCALE_PATHS` 真的指向它）、
`api/utility/`（各发行版 apt 依赖脚本，`install_python_dependencies.sh` 用的是 `uv sync --locked`，与项目一致）、
`api/docs/` + `.readthedocs.yml`（sphinx 是锁定的 dev 依赖）。

---

## 8. 交接给 OpenCode / 待决策事项

### 8.1 OpenCode 可直接只读对接（已实测，见 §2/§3）

- **session 字段已固定**：`user.email_verified`（bool）、`user.state`（`ACTIVE`/`BANNED`/`DEACTIVATED`），
  `csrfToken` 仍在顶层，匿名时 `user: null`。
  判定式：`user.email_verified && user.state === 'ACTIVE'`；
  用 `code` 区分提示：`email_not_verified` → 请去验证邮箱，`account_not_active` → 账号被限制。
- **邮件回跳已配到 5173**，与你现有 `/verify-email`、`/reset-password` 两页读 `route.query.key` 的方式完全一致。
  ⚠️ 唯一要注意的：**自己从邮件正文抓链接的脚本要 `decodeURIComponent`**（浏览器读 `route.query.key` 已自动解码）。
- **CSRF 不需要改前端逻辑**：`CSRF_COOKIE_HTTPONLY=False` + `local.py` 信任 5173 之后，
  现有 `apiFetch` 读 `csrftoken` cookie 即可通过。
- **local 后端已在 `127.0.0.1:8000` 运行**（daphne），启动命令见 §1。

### 8.2 需要你们决定的两件事

1. §6.2：lint 门禁走 (a) 收窄 `lint.select` 还是 (b) 一次性清理。
2. §7：是否删除那两处模板残留。

### 8.3 我这边**未做**的事（不隐藏）

- 未改 `web/`、`tests/e2e/`、`frontend.yml`、`FRONTEND_FIX_REPORT.md`（本会话仅只读查阅）。
- 未改共同契约 `docs/IMPLEMENTATION_CONTRACT.md`（`withdraw` 那条差异只在报告里指出，见 §5.2 #5）。
- 未 Git 提交/推送、未部署公网、未发送任何真实外发邮件（全部 Mailpit 本机捕获）。
- 未加 lint 门禁（理由见 §6.2：会立刻变红，且属扩大重构）。
- 未删除任何文件（理由见 §7）。
- 仍有 §7 的两处模板残留、以及 `docs/BACKEND_LONG_TASK_REPORT.md` §7 列出的历史遗留项未处理。

---

## 9. 本批改动文件清单（精确到文件）

`api/`（全部属于本批授权范围之内）：

| 文件 | 改动 |
| --- | --- |
| `config/settings/base.py` | `CSRF_COOKIE_HTTPONLY=False`；新增 `FRONTEND_BASE_URL`、`_FRONTEND_ROUTES`、`build_headless_frontend_urls()`、`HEADLESS_FRONTEND_URLS` |
| `config/settings/local.py` | 开发默认 `FRONTEND_BASE_URL=http://127.0.0.1:5173`；重算 `HEADLESS_FRONTEND_URLS`；`CSRF_TRUSTED_ORIGINS` 加入 5173 两种写法 |
| `config/settings/test.py` | 同上重算（用 `TEST_FRONTEND_BASE_URL` 可覆盖），使回归测试走真实映射 |
| `campus_market_api/users/api/serializers.py` | `SessionUserSerializer` 新增 `email_verified`（allauth `has_verified_email`）与 `state` |
| `campus_market_api/users/tests/api/test_views.py` | 新增 `TestSessionReportsTheVerificationAndStateAxes`（9 例）；修正既有精确字典断言 |
| `campus_market_api/users/tests/test_accounts_flow.py` | `_token_after` → `_link_token`（query 参数 + 解码），更新 5 处调用 |
| `campus_market_api/core/tests/test_spa_integration.py` | **新增**（12 例）：CSRF cookie 可读性 + 反证、`enforce_csrf_checks` 下四种 origin 情形、子进程读真实 `local` 设置 |
| `campus_market_api/core/tests/test_mail_transport.py` | 新增 `await_message_text()` 与 2 例真实投递链接回归 |
| `docker-compose.docs.yml` | **仅加文件头注释**（说明已死 + 参考替代），YAML 仍可解析 |
| `.github/workflows/ci.yml` | **仅加文件头注释**（说明 GitHub 不读 + 已过时 + 真实门禁在哪），YAML 仍可解析 |

`api/` 之外只动了一个文件：`docs/BACKEND_FIX_REPORT.md`（本文件）。
`ops/`、`compose.dev.yml`、`.github/workflows/backend.yml` 本批**未改**（核查后无需改动，见 §6）。

未产生 Git 提交；`api/.ruff_cache/` 由 ruff 自带 `.gitignore` 自我忽略，不会进入版本库。
