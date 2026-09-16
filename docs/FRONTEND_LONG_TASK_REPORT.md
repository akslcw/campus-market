# LT-F 前端长任务交接报告（待验收实现）

日期：2026-09-13  
责任人：OpenCode / Qwen3.8 Max（当前界面模型 `qwen3.8-max aioliyun`）  
状态：本批为**待验收实现**，不代表 P03/P05 或 G0 通过。本报告供 Codex 恢复后与新会话接手。

## 1. 交付总结

| 项 | 结论 |
| --- | --- |
| 是否实际交付代码 | 是：`web/`、`tests/e2e/` 已实现，非仅设计 |
| 类型检查 | 通过（`vue-tsc --noEmit`） |
| 生产构建 | 通过（`vite build`，产物 `web/dist/`） |
| 单元测试 | 通过（15 tests，vitest） |
| 浏览器测试 | 通过（10 tests，Playwright + fixture 后端） |
| 是否真实后端联调 | 否。`api/` 在本批开始时为空目录（LT-B 未落盘），故未做真实后端联调；用**显式标记的受控 fixture** 验证组件与浏览器流程 |
| 是否 mock 冒充正式联调 | 否。fixture 模式有醒目横幅、响应带 `X-Fixture-Api: 1`；报告明确区分 |
| Git / 公网 / 邮件 | 未提交、未推送、未部署公网、未发送真实邮件 |
| 修改范围外文件 | 无（未改 `api/`、`ops/`、根配置、共同契约、`TASKS.md`、`PHASE0_STATUS.md`、旧项目） |

## 2. 环境与命令

- Node `v26.8.1`，npm `12.0.2`（另检测到 pnpm，未使用）。
- 安装：`npm install`（在 `web/`，已生成 `package-lock.json`，142 包）。
- 注意：npm 拦截了 `esbuild` 的 postinstall 脚本（`allowScripts` 默认策略），但 esbuild 通过 `@esbuild/linux-x64` 可选依赖提供二进制，实测 `node node_modules/esbuild/bin/esbuild --version` = 0.28.2，构建不受影响。交接接手时若 `npm run build` 报 esbuild 缺失，需 `npm install-scripts approve esbuild`（本机当前无需）。

常用命令（`web/` 目录下）：

```bash
npm run dev            # 开发（同源代理到 127.0.0.1:8000）
npm run dev:fixtures   # 开发 + fixture 后端（端口 5173，静默）
npm run typecheck      # vue-tsc --noEmit
npm run build          # vite build（产物 dist/）
npm run test:unit      # vitest run（jsdom，15 tests）
npm run test:e2e       # playwright（NODE_PATH=./node_modules，10 tests）
```

## 3. 依赖版本（按真实解析落锁，均为匹配当前 Node 的候选版本）

| 包 | 版本 | 用途 |
| --- | --- | --- |
| vue | 3.5.42 | 框架 |
| vue-router | 4.6.4 | 路由 |
| vite | 7.3.6 | 构建/开发服务器 |
| typescript | 5.9.3 | 类型 |
| @vitejs/plugin-vue | 6.0.8 | Vite Vue 插件 |
| vue-tsc | 3.3.11 | 类型检查 |
| vitest | 3.2.7 | 单元测试 |
| @vue/test-utils | 2.5.0 | 组件测试挂载 |
| jsdom | 26.1.0 | 单元测试 DOM |
| @playwright/test | 1.63.0 | 浏览器测试 |

关于 LT-F 特别要求“不沿用未经验证的 Pinia/VeeValidate/Zod 组合”：

- 本批**未使用** Pinia：用 `src/stores/session.ts` 模块级单例 + composable（`useSession`）承载会话状态。
- 本批**未使用** VeeValidate/Zod：表单校验用原生字段 + `ApiError.fieldMessage()` 映射后端错误，不做前端重校验。
- UI 组件为自研轻量可访问组件（`components/ui/*`），遵循 FRONTEND_DESIGN 的墨/白 + 醒目红品牌 token（`src/styles/base.css`），未引入 Tailwind/shadcn-vue CLI（避免未核实的构建链）。此为对 FRONTEND_DESIGN 组件复用方案的**偏差**，已在待协调项记录，等 F02 校准。

## 4. 目录与文件

```
web/
  package.json, package-lock.json, tsconfig*.json, vite.config.ts, env.d.ts, index.html
  vite/fixtureApiPlugin.ts           # 仅 VITE_FIXTURES=1 挂载的 fixture 后端
  src/
    api/{client,allauth,listings,types}.ts   # 集中 API 适配层
    stores/session.ts                # 会话状态 + 登出/换账号清理
    composables/{useAsync,useOnline,utils}.ts
    constants.ts                     # 成色枚举（候选，见遗留）
    router/index.ts
    styles/base.css
    App.vue, main.ts
    components/ui/*.vue, components/layout/*.vue, components/listings/*.vue
    views/*.vue                      # 账号 6 页 + 商品页 + 占位页
  tests/unit/{client,utils}.spec.ts
tests/e2e/
  playwright.config.ts, auth.spec.ts, listings.spec.ts
```

## 5. API 适配层说明

`src/api/client.ts` 统一封装 fetch：

- 同源 Cookie 会话；不安全方法自动读 `csrftoken` cookie 填 `X-CSRFToken`。
- 离线（`navigator.onLine===false`）快速失败为 `ApiError{kind:'offline'}`；网络异常归一为 `kind:'network'`。
- 错误区分两套并归一为 `ApiError`：
  - allauth（`/_allauth/`）：顶层 `status`/`errors[]`/`data.flows`/`meta`；
  - 业务（`/api/`）：HTTP 状态 + `{code,detail,fields?}`。
- `ApiError.pendingVerifyEmail`：识别 401 且 `data.flows` 含 `verify_email is_pending`。
- `ApiError.fieldMessage(param)`：取字段错误，供表单展示；逻辑分支只用 `kind/httpStatus/code/flows`，绝不用文案。

`src/api/allauth.ts` 按 `docs/AUTH_API_REVIEW.md` 逐条映射：

- `GET/DELETE /_allauth/browser/v1/auth/session`（会话/退出）；
- `POST auth/signup`、`POST auth/login`（body `{email,password}`）；
- `POST auth/password/request {email}`；
- **重置密码分离**：`GET auth/password/reset` 用 header `X-Password-Reset-Key` 仅校验；`POST` body 才 `{key,password}`；
- **邮箱验证**：`GET auth/email/verify` header `x-email-verification-key` 校验；`POST` body `{key}` 提交；
- `POST auth/email/verify/resend` 仅 code 模式可用；link 模式下用 `PUT account/email` 重发（见 AUTH_API_REVIEW 限制）。

`src/api/listings.ts` 按契约草案：config/categories/listings（q/category/sort/page）、detail、create(DRAFT)/patch/submit/withdraw、mine、favorites、add/remove favorite、profile GET/PATCH、uploads（multipart）。

**与契约草案的已知差异（记录，不自行冻结）**：

1. 账号端点全部走 allauth headless 候选路径；本批没有实现契约草案里自定义的 `GET /api/v1/session/`（该端点是否保留、是否聚合 CSRF 由 P05 裁决，见 AUTH_API_REVIEW §5）。
2. `listing.condition` 枚举未冻结（C-04）：前端暂用 `new/like_new/used` 三档中文候选。
3. 业务错误 `{code,detail,fields?}` 与 allauth `errors[]` 并存，前端适配层分离处理，具体统一方案待 P05。

## 6. Fixture 模式（开发/测试专用，非正式联调）

`web/vite/fixtureApiPlugin.ts` 仅在 `VITE_FIXTURES=1` 时挂载，实现内存态最小后端：

- 覆盖 allauth：config、session、signup(401 pending verify_email)、login、email verify(GET/POST)、password request、password reset(GET header/POST body)、resend(409)、account/email。
- 覆盖业务：config/categories/listings(公开查询/创建/编辑/提交审核/下架/收藏/我的/详情，含非 public 对游客 404)、profile、uploads。
- 每个响应带 `X-Fixture-Api: 1` 与 `csrftoken=fixture-csrf-token`，让 CSRF 读取逻辑可测。
- 前端在 fixture 模式下顶部显示红色横幅“Fixture 演示数据模式：非真实后端”。

生产构建不含该插件；正式入口一律走真实 API。

## 7. 页面交付明细

账号（真实流程，fixture 联测通过）：`/login`、`/register`、`/verify-email`（邮件链接 key 读取后 `history.replaceState` 清除，不落日志/缓存）、`/forgot-password`（防枚举中性口径）、`/reset-password`（GET 校验与 POST 提交分离）、退出（在 `/settings`）。

商品：`/`（首页搜索/分类/排序/分页，URL query 可恢复）、`/goods/:id`（详情/收藏/非公开 404 不泄露）、`/publish`（上传限 9 张/5MB、保存草稿、提交审核）、`/goods/:id/edit`（编辑/重审/下架、驳回原因仅本人可见、已被预约/售出禁编辑）、`/mine`（状态分组 + 提交/下架）、`/favorites`、`/settings`（昵称 + 退出，注销不做假入口）、`/terms`、`/privacy`。

诚实占位（本批不做“可点后成功”的假入口）：`/messages`、`/messages/:id`、`/orders`、`/orders/:id`、`/notifications`——均显示“本批未开放（依赖后端 T01/T03/T04/T05/T07）”。

系统页：`/login` 鉴权守卫（未登录访问私有页跳登录，`next` 站内相对路径校验）；`404` 统一“不存在或不可见”。

## 8. 已落实的安全边界（对齐 FRONTEND_DESIGN）

- 私有页面前置会话确认（router guard），避免渲染上一个账号残留数据。
- 登出/换账号：`session.clear()` 触发 `registerPrivateCleanup` 清理缓存/长连接/倒计时（当前无 WS，钩子已留）。
- `safeNextPath()`：仅站内相对路径，拒绝 `//`、协议、反斜杠。
- 未授权非公开商品统一 404 文案“不存在或不可见”，不泄露下架/审核状态。

## 9. 测试实际执行结果（可复现命令见 §2）

- `npm run typecheck`：通过（0 错误）。
- `npm run build`：通过（`✓ built in 1.13s`）。
- `npm run test:unit`：`15 passed`（client.spec 6 + utils.spec 9），覆盖错误规范化、CSRF 头、pending verify、safeNextPath、formatPrice 等。
- `npm run test:e2e`：`10 passed`（auth 5 + listings 5），覆盖未登录跳转、注册进验证页、登录失败/成功、重置密码页、首页/搜索/详情/404、发布草稿进“我的商品”。

## 10. 遗留问题与假设

1. **未做真实后端联调**：`api/` 本批为空。所有“通过”均基于 fixture；真实联调待 LT-B 落盘后按 `api` 源码只读核对并回归。
2. **通知路由已裁决 `/notifications`**，但通知 API 本批未接入（后端 T07 未实现），页面为诚实占位。
3. **聊天/订单/运营未实现**：占位，不算完成，不做假入口。
4. **`condition` 枚举、`/api/v1/session/` 去留、错误格式统一、重发验证模式**：仍待 P05 冻结。
5. **组件复用方案偏差**：自研 UI 组件替 shadcn-vue/Reka，未引入 Tailwind；是否回正需 F02 与 Codex 校准。
6. **`getSession` 是否返回已验证状态**依赖后端 contract 字段；当前前端在“已认证即视为已验证”，若后端提供 `email_verified`/flows，需同步 `session.ts`。
7. Playwright 在非官方支持的 Linux 发行版上使用 fallback Chromium build（`OS is not officially supported` 警告），测试可运行但实机 Safari 仍属外部补验。

## 11. 交接下一步

1. Codex 恢复后读本报告 + `docs/BACKEND_LONG_TASK_REPORT.md`（若 LT-B 已落盘），只读核对 `api/` 实际接口。
2. 前端按真实 `api` 完成 `src/api/*` 差异适配，去掉 fixture 后跑 `npm run dev` 联调，并补一条真实后端冒烟（不允 mock）。
3. P05 冻结后回填：端点/错误格式/`condition` 枚举/会话入口/重发验证策略。
4. 未在本批实施：消息、订单、通知、举报/拉黑、注销、PWA 离线缓存（R05）、跨浏览器（R06）。