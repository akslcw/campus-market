# P05-A 认证接口取证准备（allauth 65.19.3）

日期：2026-09-13  
责任人：OpenCode / Kimi K3  
范围：只做文档取证与前端适配建议；不写应用代码、不安装依赖、不冻结整体 API。P03 仍在返工，本文不关闭 C-01，只把“凭常识写端点”改为“有来源的候选输入”。

## 1. 证据来源与限制

已取证来源：

- PyPI JSON：`https://pypi.org/pypi/django-allauth/65.19.3/json`。事实：`version=65.19.3`，`license=MIT`，`requires_python>=3.10`，`provides_extra` 含 `headless`、`headless-spec`、`mfa`；发布日期 2026-09-11。
- 官方 tag 源码（GitHub raw，tag `65.19.3`）：
  - `allauth/headless/urls.py`
  - `allauth/headless/account/urls.py`
  - `allauth/headless/account/views.py`
  - `allauth/headless/account/inputs.py`
  - `allauth/headless/base/views.py`
  - `allauth/headless/base/response.py`
  - `allauth/headless/internal/restkit/response.py`
  - `allauth/headless/internal/restkit/views.py`
  - `allauth/headless/internal/decorators.py`
  - `allauth/headless/app_settings.py`
  - `allauth/account/app_settings.py`
- 官方文档：
  - `https://docs.allauth.org/en/latest/headless/configuration.html`
  - `https://docs.allauth.org/en/latest/headless/api.html`
  - `https://docs.allauth.org/en/latest/headless/cors.html`
  - `https://docs.allauth.org/en/latest/account/rate_limits.html`
- 官方/演示 OpenAPI：`https://react.demo.allauth.org/_allauth/openapi.yaml` 成功返回但内容超长，工具输出被截断；本文只引用已可见的组件/响应片段，不把未完整读到的 paths 当作已核实。

限制：

1. 未在本地安装或运行 allauth；以下为静态源码/官方文档/演示 OpenAPI 取证，不是集成测试结论。
2. OpenAPI YAML 的 paths 全量展开未完整读取；具体路径以 `allauth/headless/urls.py` 与 `account/urls.py` 源码为主，OpenAPI 仅作响应结构佐证。
3. 本项目账号配置未冻结：`ACCOUNT_LOGIN_METHODS`、`ACCOUNT_SIGNUP_FIELDS`、`ACCOUNT_EMAIL_VERIFICATION`、`ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED`、`ACCOUNT_PASSWORD_RESET_BY_CODE_ENABLED`、`HEADLESS_CLIENTS`、`HEADLESS_FRONTEND_URLS` 都会影响最终 body/流程，需 P05 与后端配置一起冻结。

## 2. 基础结论（直接影响契约草案）

| 项 | 取证结论 | 对原契约/前端的影响 |
| --- | --- | --- |
| 基础路径 | `allauth/headless/urls.py`：`browser/` 下 `build_urlpatterns(Client.BROWSER)`，再包 `v1/`；`account/urls.py` 返回 `auth/` 与 `account/`。因此浏览器端基础为 `/_allauth/browser/v1/`。 | 原契约前缀方向正确，但具体端点见下表，不能省略 `browser/v1`。 |
| CSRF | `internal/decorators.py`：browser view 非 `csrf_exempt`，并调用 `get_token(request)` 以设置 CSRF cookie；app view 才是 `csrf_exempt` 并用 `X-Session-Token`。 | 前端浏览器端仍走同源 HttpOnly session cookie + Django CSRF cookie；写操作送 `X-CSRFToken`。allauth `auth/session` 不承诺在 body 返回 `csrfToken`，原契约自定义 `/api/v1/session/` 若保留需自行补该字段。 |
| 响应外壳 | `restkit/response.py`：成功/错误 JSON 顶层必有 `status`；成功可含 `data`、`meta`；输入错误为 `status:400` + `errors:[{code,message,param?}]`。 | 原契约业务错误 `{code,detail,fields?}` 与 allauth 输入错误格式不同；前端适配层必须支持 allauth 的 `errors[]`，不能把 `detail` 当唯一来源。 |
| 401 未认证/流程待定 | `base/response.py`：`AuthenticationResponse` 未认证时 `status:401`，`data.flows` 可含 `{id:"verify_email", is_pending:true}`；演示 OpenAPI 也可见 `UnauthenticatedPendingEmailVerification` 示例。 | 前端不能简单把 401 等同“未登录”；要区分“未登录”和“登录/注册流程卡在验证邮箱”。 |
| 429 | `base/response.py`：`RateLimitResponse` 为 `status:429`；`account/app_settings.py` 给出 `login`、`signup`、`reset_password`、`reset_password_from_key`、`confirm_email` 等默认限流动作。 | 前端所有认证写操作必须处理 429；重发验证/重置请求要有冷却提示，但具体冷却秒数由后端配置决定。 |
| OpenAPI 服务 | 官方文档：`HEADLESS_SERVE_SPECIFICATION` 默认 `False`；启用后才有 `/_allauth/openapi.yaml|json|html`，且需要 `django-allauth[headless-spec]`。 | F01/P05 若要在交付物生成 OpenAPI，需显式开启并记录；默认不开不是缺陷。 |

## 3. 端点逐一核实表

> 路径按 browser client。body 均为 `application/json`；browser client 不写 `X-Session-Token`。除特别说明外，写操作需 CSRF。

| 功能 | 原契约草案 | 65.19.3 取证结果 | 原契约错处/风险 | 前端适配建议 |
| --- | --- | --- | --- | --- |
| 配置读取 | 未列 allauth config；另设 `GET /api/v1/config/` | `GET /_allauth/browser/v1/config` 存在（`base/urls.py` -> `ConfigView`），返回 `status:200,data.account.{login_methods,is_open_for_signup,email_verification_by_code_enabled,login_by_code_enabled,password_reset_by_code_enabled,...}`。 | 原契约漏掉 allauth config，导致前端无法知道 email 验证是 link 还是 code、是否开放注册。 | F05 启动时先读 allauth config；本项目业务配置仍走 `/api/v1/config/`，两者不混用。 |
| 当前会话 | `GET /api/v1/session/ -> {user,csrfToken}` | allauth 有 `GET /_allauth/browser/v1/auth/session`（`account/urls.py` -> `SessionView.get`）。认证时 `status:200,data.user,data.methods,meta.is_authenticated:true`；未认证/流程待定时 `status:401,data.flows,meta.is_authenticated:false`。不返回 `csrfToken` body。 | 原契约把会话与 CSRF 合并，且未描述 401 pending flows。 | 若保留 `/api/v1/session/`，后端需自行聚合 allauth 状态与 CSRF；否则前端直接读 allauth session 并从 cookie 取 CSRF。P05 冻结其一。 |
| 注册 | `POST /_allauth/browser/v1/auth/signup {email,password}` | 路径正确。`SignupInput` 继承 `BaseSignupForm`；`password` 字段存在与否取决于 `ACCOUNT_SIGNUP_FIELDS['password1']`。OpenAPI `BaseSignup` 默认可见 `email` 必填；用户名/二次密码是否出现取决于配置。已登录调用返回 409；注册关闭返回 403；限流 429；输入错误 400 `errors[]`。 | “body 固定 {email,password}”不严谨：默认/模板配置可能带 username 或 password2；本项目必须显式配置为邮箱+单密码并冻结。 | 注册表单按 allauth config 渲染；错误映射读 `errors[].param/code/message`。提交后若 401 且 `flows` 含 `verify_email is_pending`，进入验证页，不视为已登录。 |
| 登录 | `POST .../auth/login {email,password}` | 路径正确。`LoginInput` 支持 `username/email/phone`，具体启用由 `ACCOUNT_LOGIN_METHODS` 决定；`password` 必填。邮箱+密码错误：400 `errors[]`，源码可见 `email_password_mismatch`；失败次数限流在 input 层可抛 `too_many_login_attempts`，视图另有 `login` 429。已登录调用 409。 | 原契约未声明 email-only 登录配置依赖，也未覆盖 pending 验证。 | 前端只发送 email+password 的前提是后端冻结 `LOGIN_METHODS={email}`。登录返回 401 时检查 `data.flows`：有 `verify_email is_pending` 则引导验证；无则按未认证/凭证错误处理。 |
| 退出 | `DELETE .../auth/session` | 路径正确。`SessionView.delete` 调 `adapter.logout(request)` 后返回 `AuthenticationResponse`。 | 原契约未说明退出后响应仍为认证外壳。 | 前端退出后清空内存私有状态、关 WS、跳公开页；以随后 GET session 的结果刷新会话。 |
| 请求重置密码 | `POST .../auth/password/request {email}` | 路径正确。`RequestPasswordResetView.post` 先按 email 做 `reset_password` 限流，超限直接 429；默认 `PASSWORD_RESET_BY_CODE_ENABLED=False` 时返回 `RequestPasswordResponse`（APIResponse 200 外壳）；若启用 reset-by-code 则返回 `AuthenticationResponse`。 | 原契约未区分 link 模式与 code 模式；前端文案不能承诺“必发邮件到已存在账号”之外的细节。 | 提交后统一中性提示“若邮箱可用将发送重置邮件”，防枚举；处理 429。 |
| 校验重置 key | 原契约未单列；前端曾设计加载时提交 | `GET /_allauth/browser/v1/auth/password/reset` 存在，但 **key 在 header**：源码读 `request.headers.get("X-Password-Reset-Key", "")`。默认 link 模式用 `ResetPasswordKeyInput._clean_key_link` 校验 `uidb36-subkey`；成功返回 `PasswordResetKeyResponse`：`status:200,data.user`。 | 关键风险：重置页加载时不能把 key POST 到需要 password 的 reset 接口；也不能把 key 放 body 做 GET。 | `/reset-password` 进入时只做 `GET`，header 送 `X-Password-Reset-Key`；失败展示无效/过期并引导重新请求。key 不写入日志/缓存。 |
| 提交重置密码 | `POST .../auth/password/reset {key,password}` | 路径正确，**POST body 才是 `{key,password}`**（`ResetPasswordInput` = `ResetPasswordKeyInput` + `password`）。视图有 `reset_password_from_key` 限流，429 可能；key/password 错误 400 `errors[]`；成功后返回 `AuthenticationResponse`。 | 原契约方向正确，但必须强调 GET 校验与 POST 提交分离。 | 校验通过后才显示密码表单；提交携带同一 key + 新 password；成功后按返回 session 状态跳登录或已登录页。 |
| 验证邮箱 | `POST .../auth/email/verify {key}` | 路径正确。另有 `GET`：源码读 header `x-email-verification-key`。默认 link 模式（`EMAIL_VERIFICATION_BY_CODE_ENABLED=False`）用邮件确认 key；无效/过期抛 `invalid_or_expired_key`；若 email 已不可设为已验证可抛 `email_taken`。code 模式且匿名无流程时可能 409。 | 原契约只写 POST body，漏掉 GET header 校验；已使用 key 的精确 code 受 `EmailAddress.can_set_verified()` 与模式影响，不能前端自创文案分支。 | `/verify-email` 加载时优先 `GET` header 校验；用户主动确认再 POST body `{key}`。成功/失败后都刷新 session。 |
| 重发验证邮件 | 原契约未明确 | 源码有两条相关路径：`POST /_allauth/browser/v1/auth/email/verify/resend` 只在 `EMAIL_VERIFICATION_BY_CODE_ENABLED=True` 时可用，否则 409；link 模式下邮件管理重发在 `PUT /_allauth/browser/v1/account/email`，body `{email}`，匿名非 POST 会变 401 认证响应，已登录用户可用并返回 `RequestEmailVerificationResponse`（发送成功 200，否则 403）。官方限流文档说明 `confirm_email` 也覆盖“登录未验证账号时隐式发送”。 | 前端不能假设匿名验证页一定有 `verify/resend` 可用；默认 link 模式的重发入口与已登录邮箱管理/登录触发有关。 | P05 需冻结：是否启用 email-verification-by-code。若不启用，验证页重发只提供“重新登录触发/已登录邮箱管理/联系运营”路径；若启用，才使用 `POST auth/email/verify/resend`。 |
| 已使用 key | 原契约要求覆盖失效/重用/过期 | 源码能确认：无效/过期 link key -> 400 `invalid_or_expired_key`；code 模式错误 code -> `incorrect_code`；`email_taken` 表示该邮箱已不能设为 verified。已使用但当前会话已验证是否按成功处理，源码未直接给出独立 code，需运行验证。 | 不能把“已使用”与“已验证成功”混为一谈。 | 前端对 verify/reset 的失败只按 allauth `errors[].code` 展示；`email_taken` 给“邮箱已验证/被占用”类中性提示，最终语义 P05 冻结。 |

## 4. 关键安全边界

1. `/verify-email` 与 `/reset-password` 页面加载阶段：只允许用 header 做 GET 校验；禁止在加载时把 key POST 到 `password/reset`（该接口需要 password），也禁止把邮箱/key 写入 URL query、日志、埋点、Service Worker 缓存或 Web Storage。
2. 邮件链接由后端 `HEADLESS_FRONTEND_URLS` 生成；前端可以接收 key，但使用后应立即 `history.replaceState` 清理地址栏。
3. 所有认证响应先看 HTTP `status`，再看顶层 `status`、`errors[]`、`data.flows`、`meta.is_authenticated`；不要用响应文案做逻辑分支。
4. 401 不等于“未登录”：可能是 pending email verification、MFA、login-by-code 或 reauthentication；前端只处理本项目启用范围内流程，未启用流程展示通用错误并进待协调。
5. 429 处理要覆盖注册、登录、请求重置、提交重置、验证/重发； cooldown 秒数不硬编码，除非后端在错误响应或配置接口中明确下发。

## 5. 对 P05 的冻结请求（不现在冻结）

1. 冻结账号配置：`LOGIN_METHODS={email}`、`SIGNUP_FIELDS` 是否只含 `email*+password1*`、`EMAIL_VERIFICATION=mandatory`、是否启用 `EMAIL_VERIFICATION_BY_CODE_ENABLED` / `PASSWORD_RESET_BY_CODE_ENABLED`。
2. 冻结会话入口：使用 allauth `GET /_allauth/browser/v1/auth/session` 还是自定义 `/api/v1/session/`；若自定义，必须明确如何映射 allauth `data.flows` 与 CSRF token。
3. 冻结邮件链接：`HEADLESS_FRONTEND_URLS` 中 `account_confirm_email` 与 `account_reset_password_from_key` 的站内相对路径模板；前端不拥有邮件链接生成权。
4. 冻结错误适配：业务 API 继续 `{code,detail,fields?}` 还是统一改为 allauth 风格 `errors[]`；若混用，前端适配层规则要写明。
5. 冻结重发验证策略：link 模式默认无匿名 `verify/resend`；若产品要求匿名重发，需后端明确启用 code 模式或提供安全替代。

## 6. 本次未做

未安装依赖、未运行 allauth、未写 `web/`、未提交 Git、未冻结整体 API。OpenAPI paths 全量未逐行展开；后续如需要，应在 F01 起本地服务后直接读取本项目生成的 `/_allauth/openapi.json` 并回归本文表格。