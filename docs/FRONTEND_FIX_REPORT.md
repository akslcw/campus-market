# 验收修复 F —— 前端（QA-01~05）报告

任务：`docs/ACCEPTANCE_SAMPLE_01.md` 的 QA-01 至 QA-05 前端修复、真实后端浏览器闭环、
组件可访问性与前端 CI。写入范围：`web/`、`tests/e2e/`、`.github/workflows/frontend.yml`、
`docs/FRONTEND_FIX_REPORT.md`（未改 `api/`、`ops/`、共同契约、未 Git 提交、未公网部署、
邮件一律 Mailpit 本机捕获）。

状态：**待验收**。各项均附实测证据；仍存限制见 §8。

## 0. 模型标识记录

- 当前 Herdr/OpenCode 界面显示模型：**kimi-k3**，模型 ID `aioliyun/kimi-k3`。
- 本批修复由该模型执行；与 ACCEPTANCE_SAMPLE_01 记载的 `qwen3.8-max` 指定存在差异。
  按用户恢复后的当前配置执行，未擅自切换模型。此前批次实际所用模型无法由本报告证明。

## 1. 修复项逐条

### QA-01（成色枚举对齐后端五值）→ 已修

- `web/src/constants.ts` 改为与 `api/campus_market_api/listings/models.py`
  `ListingCondition` 严格一致：`BRAND_NEW/LIKE_NEW/GOOD/FAIR/WORN`（中文标签：
  全新/几乎全新/成色较好/成色一般/成色较差）。
- fixture 插件同步改为 `GOOD` 默认值；fixture e2e 选择器由 `used` 改 `GOOD`。
- 实测证据：真实后端 e2e 中发布表单选 `GOOD`/`LIKE_NEW` 提交，后端 201 接受，
  草稿入 `/api/v1/mine/listings/` 可见（见 §4）。

### QA-02（allauth 401 语义）→ 已修

- `apiFetch` 新增 `toleratedStatuses` 选项（仅 allauth 流程端点使用）。
- `allauth.ts`：signup / login / submitEmailVerification / submitPasswordReset / logout
  容忍 **401**；判定依据为 `meta.is_authenticated` 与 `data.flows`，而非状态码。
  **400 + errors[]** 仍抛 `ApiError`（`fieldMessage(param)` 供表单展示）。
- 对齐 `docs/BACKEND_FIX_REPORT.md` §4 实测语义：注册成功 401+pending flow；
  验证/重置成功 401 不建立会话；退出 401 幂等。
- 单元测试锁定（`web/tests/unit/session.spec.ts`）：signup 401→`pending-verify` 不抛错；
  signup 400 抛字段错误；验证成功 401 不抛错；logout 401 幂等清理。
- 浏览器实测：注册→Mailpit 链接→验证→登录→退出全流程通过（§4）。

### QA-03（邮件回跳约定）→ 前端侧已就绪并实测

- 后端（Claude）已把 `HEADLESS_FRONTEND_URLS` 配到 `http://127.0.0.1:5173`
  （`/verify-email?key={key}`、`/reset-password?key={key}`，见 BACKEND_FIX_REPORT §2）。
- 前端读取 `route.query.key`（浏览器自动解码），读取后立即 `history.replaceState`
  清除地址栏 token，不写日志/缓存（`VerifyEmailView`/`ResetPasswordView`）。
- 实测：真实 Mailpit 邮件正文提取链接→浏览器打开→验证/重置成功（§4 e2e）。

### QA-04（真实会话字段 + 清理/中止/防回写）→ 已修

- `stores/session.ts` 重写：会话事实只信自有端点 `GET /api/v1/session/` 的
  `user.email_verified` / `user.state`（不再"登录即 verified"）。`canTrade` =
  已认证 + `state==='ACTIVE'` +（`email_verified` 或 `is_staff`），与后端
  `IsVerifiedActiveUser` 两腿一致。路由 `requiresVerified` 改用该判定；
  `/mine` 降为 `requiresAuth`（后端 `MyListingsView` 仅需 `IsAuthenticated`）。
- `main.ts` 启动即会话引导（下发 csrftoken cookie、恢复登录态）；修复了守卫竞态：
  会话 `refreshing` 时守卫必须等待在途请求（refresh 去重共享），否则整页加载后
  私有页会被误放行——真实 e2e 曾复现"退出后仍可停留 /mine"，修后通过。
- 登出/换账号：`clear()` 递增会话代数并触发 `registerPrivateCleanup`；
  `refresh/login` 检测用户 id 变化时同样执行清理；代数递增使晚到的旧响应被丢弃。
- `useAsync` 与 `MineView`/`FavoritesView` 的手写加载均接入：每次运行新建
  `AbortController`（信号传入 API 层真实中止 fetch），令牌失效的旧响应不回写，
  清理/卸载时中止并清空。
- 单元测试锁定：晚到响应丢弃、换号触发清理、clear 触发清理、未验证会话
  `emailVerified=false`（`session.spec.ts` 12 例）。

### QA-05（可访问弹窗）→ 已修

- 安装 `reka-ui@2.10.4`（已入 `package-lock.json`），`BaseDialog` 改为 Reka
  `DialogRoot/Portal/Overlay/Content/Title/Close`：获得焦点进入、焦点约束、
  Escape 关闭、关闭后焦点返回触发元素（替换原自研仅 Escape 监听实现）。
- 单元测试 `web/tests/unit/dialog.spec.ts` 实测：打开后焦点进入对话框、
  Escape 关闭、焦点返回触发元素、关闭按钮可用（2 例通过）。

## 2. 顺带对齐真实后端的接口差异（记录，非契约变更）

按 `api/` 源码只读核对后修正，全部属前端适配：

| 项 | 修正 |
| --- | --- |
| `SaleStatus` | `AVAILABLE` → 后端实际 `OFF_SHELF/ON_SALE/RESERVED/SOLD`；`ModerationStatus` 移除 `OFF_SHELF` |
| 下架端点 | 新增 `POST /api/v1/listings/{id}/off-shelf/`；`withdraw/` 恢复为 PENDING→DRAFT 撤回送审 |
| `mine()`/`favorites()` | 改为分页壳 `{count,next,previous,results}`（后端 ListAPIView 默认分页） |
| 上传 | `UploadResult` 无 `url`（后端 8.3），取图经 `GET /api/v1/uploads/{id}/content/`；`kind` 改大写 `LISTING` |
| 上传组件模型 | `UploadRef{id}` + `uploadContentUrl(id)`，编辑页回填同样按 id 取图 |
| 会话引导 | 新增 `src/api/session.ts`（`GET /api/v1/session/`），`AppHeader` 用 `nickname`（原 `display` 不存在于自有端点） |
| `/api/v1/config/` | 后端本批未实现（BACKEND_LONG_TASK_REPORT §7.4）：条款/隐私页保留显式 fallback 文案 + 错误态，不伪造成功 |

fixture 插件同步对齐上述语义（401 流程、`/api/v1/session/`、分页、off-shelf、
按 `fixture_uid` cookie 做浏览器上下文隔离——修复了 fixture 全局登录态串测试的问题）。

## 3. 检查与测试结果（全部实测）

| 检查 | 命令（`web/`） | 结果 |
| --- | --- | --- |
| 类型检查 | `npm run typecheck` | 通过，0 错误 |
| 生产构建 | `npm run build` | 通过（`✓ built in 1.54s`） |
| 单元测试 | `npm run test:unit` | **29 passed**（client 6 + utils 9 + session 12 + dialog 2） |
| fixture 浏览器测试（独立保留） | `npm run test:e2e` | **10 passed**（auth 5 + listings 5，fixture 后端，醒目横幅） |
| 真实后端浏览器闭环 | `npm run test:e2e:real` | **3 passed**（见 §4） |

## 4. 真实联调证据（非 fixture）

配置：`tests/e2e/playwright.real.config.ts` 独立入口，`globalSetup` 强制校验
后端 `/health/ready/` 与 Mailpit API 可达，缺失即失败（不退回 fixture）。

运行前提与端口：

| 服务 | 端口 | 启动 |
| --- | --- | --- |
| PostgreSQL 18 | 127.0.0.1:55432 | `./ops/dev-services.sh up` |
| Valkey 8 | 127.0.0.1:56379 | 同上 |
| Mailpit | SMTP 127.0.0.1:51025 / UI·API 127.0.0.1:58025 | 同上 |
| 后端 daphne | 127.0.0.1:8000 | `cd api && DJANGO_SETTINGS_MODULE=config.settings.local uv run daphne -b 127.0.0.1 -p 8000 config.asgi:application` |
| 前端 vite | 127.0.0.1:5173 | 由 Playwright webServer 启动（`npm run dev`，代理到 8000） |

用例（`tests/e2e/real/`）：

1. **account-flow**：注册（401 pending）→ Mailpit 取验证邮件→点击真实
   `http://127.0.0.1:5173/verify-email?key=…` 链接→确认验证→引导至登录→登录→
   `/publish` 上传真实 PNG（multipart→201）→填表（成色 `GOOD`）→保存草稿→
   `/mine` 可见"草稿"→提交审核→"待审"→设置页退出（Reka 对话框确认）→
   退出后访问 `/mine` 被守卫送回登录。
2. **reset-password**：忘记密码→Mailpit 重置链接→设置新密码（401 成功语义）→
   旧密码登录失败（400 错误提示）→新密码登录成功。
3. **visibility**：用户 A 注册→验证→发布→提交审核；用户 B（独立浏览器上下文、
   独立账号）列表与直达链接均不可见（"商品不存在或不可见"）；运营经
   `services.approve_listing`（与 admin 动作同一服务入口）审批后，B 在列表/详情可见
   并可收藏，`/favorites` 可见。

数据清理：`globalTeardown` 删除 `e2e-*@example.com` 账号及其商品/上传
（先删 PROTECT 外键侧）。运营审批用 dev 库中预置 staff 账号 `ops-review@localhost`
（`is_staff`+`is_superuser`，由 manage.py shell 创建，属环境准备而非代码变更）。

## 5. 前端 CI

新增 `.github/workflows/frontend.yml`：`web/**`、`tests/e2e/**`、自身变更触发；
步骤 `npm ci` → `npm run typecheck` → `npm run build` → `npm run test:unit`
（Node 22，`cache-dependency-path: web/package-lock.json`）。
真实联调 e2e 不进该门禁（依赖 compose dev 栈与 daphne，超出此门禁定位）；
fixture e2e 依赖 Playwright 浏览器下载，亦留本地/后续单独门禁（见 §8）。

## 6. 本批改动文件

- `web/`：`src/constants.ts`、`src/api/{client,allauth,listings,types,session}.ts`、
  `src/stores/session.ts`、`src/composables/useAsync.ts`、`src/main.ts`、
  `src/router/index.ts`、`src/components/ui/BaseDialog.vue`（Reka 重写）、
  `src/components/layout/AppHeader.vue`、
  `src/components/listings/{ImageUploader,ListingCard}.vue`、
  `src/views/{MineView,FavoritesView,ListingEditView,PublishView,VerifyEmailView,SettingsView,ListingDetailView}.vue`、
  `vite/fixtureApiPlugin.ts`、`tests/unit/{session,dialog}.spec.ts`（新增）、
  `tests/unit/utils.spec.ts`（枚举值更新）、`package.json`（+reka-ui、+test:e2e:real）、
  `package-lock.json`。
- `tests/e2e/`：`playwright.config.ts`（忽略 `real/**`）、`listings.spec.ts`（`GOOD`）、
  `playwright.real.config.ts`（新增）、`real/{helpers,global-setup,global-teardown,account-flow.spec,visibility.spec}.ts`（新增）。
- `.github/workflows/frontend.yml`（新增）。
- `docs/FRONTEND_FIX_REPORT.md`（本文件）。

## 7. 约束遵守

- 未改 `api/`、`ops/`、`compose.dev.yml`、共同契约（`IMPLEMENTATION_CONTRACT.md` 等）。
- 未 Git 提交/推送；未部署公网；未发送真实外发邮件（全部 Mailpit 本机）。
- 未擅自切换模型；按恢复后的当前配置（界面 kimi-k3）执行。

## 8. 未解决/限制（如实列出）

1. **管理员审核未走浏览器 UI**：运营审批在真实服务层 `services.approve_listing`
   完成（与 admin 动作同一入口）。Django admin 的浏览器路径需交互式 TOTP 注册
   （`StaffMFAEnrollmentMiddleware`），本批未做浏览器自动化；管理员 MFA 闭环仍是
   G1 的已知缺口（ACCEPTANCE_SAMPLE_01 §"仍缺证据"），后端由
   `test_staff_mfa_enrollment` 覆盖。
2. **`/api/v1/config/` 后端未实现**：条款/隐私页用显式 fallback 文案，
   待后端按 BACKEND_LONG_TASK_REPORT §12 补端点后接入。
3. **前端 CI 未含浏览器测试**（fixture/real 均需额外环境），见 §5。
4. **`npm ci` 未在本机实跑**（会重置 `node_modules`，风险操作）；锁文件已含
   reka-ui 2.10.4，CI 首跑若因 esbuild postinstall 策略失败，按
   FRONTEND_LONG_TASK_REPORT §2 的 `install-scripts` 说明处理。
5. **匿名重发验证邮件**：后端刻意不提供匿名 resend 端点；验证页维持
   "登录态重发"说明，待 P05 裁决。
6. Mailpit 链接 token 百分号编码注意事项（BACKEND_FIX_REPORT §2.2）：前端经
   `route.query.key` 自动解码，无需处理；仅自抓邮件正文的脚本需自行解码——
   e2e helper 直接把原始链接交给浏览器导航，与真实用户点击行为一致。
