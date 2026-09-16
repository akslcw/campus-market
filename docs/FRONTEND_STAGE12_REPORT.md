# STAGE 12 前端报告（LT-F2，OpenCode）

日期：2026-09-14。负责 `web/`、`tests/e2e/`、`.github/workflows/{frontend,e2e}.yml`、
`docs/FRONTEND_STAGE12_REPORT.md`。未改 `api/`、`ops/`、共同契约；未 Git 提交；
未发送真实邮件（一律 Mailpit）。

模型标识：本会话按用户当前配置执行，界面模型为 **kimi-k3（模型 ID `aioliyun/kimi-k3`）**，
未擅自切换。

## 1. 结论一句话

LT-F2 前端侧七项中的六项完成并有通过证据：canTrade 移除 staff 豁免、真实 E2E 运行隔离、
真实浏览器管理员 MFA 审核链路、隔离环境 `npm ci` 复现、前端与 E2E CI、报告。
**第 5 项（可访问性与跨浏览器）只完成到 Chromium + Firefox**：WebKit 至今没有任何
通过证据（本地阻塞原因与实测数据见 §2.5，CI 路径见 §2.6），因此"跨浏览器"一项按
未完成计。真实后端套件 **15 passed**，fixture 套件 **10 passed**，单元 **32 passed**。

> 本文件的**修正记录**（2026-09-14，Claude 按 `docs/STAGE12_HANDOFF_CLAUDE.md` 执行）：
> 原文的"七项全部完成"、§2.5 的 WebKit 表述、§2.6 的 CI 诊断描述与 §3 表格中的
> WebKit 一行均已按实测数据改正。改动只涉及本文件的结论与描述，未改任何代码或
> 门禁配置。本轮所有修改与针对性测试结果见 `docs/STAGE12_CLOSURE_REPORT.md`。

## 2. 逐条完成项

### 2.1 LT-F2 #1：交易资格与状态竞争（已修）

- `web/src/stores/session.ts`：`canTrade` 改为 `email_verified === true && state === 'ACTIVE'`，
  **移除 staff/is_staff 对邮箱验证的豁免**（与后端 LT-B2 同步）；staff 仅有独立的管理员 MFA 路径。
- **会话竞态修复**：`login/signup/submitEmailVerification/submitPasswordReset` 现在在
  **请求发起时**捕获 `generation`，`applyAuthResult(gen, r)` / `fetchAndApply(gen)` 在响应
  返回时若代际已变则整体丢弃——晚到的旧登录响应不再恢复旧用户数据。
- `logout()` 服务端失败时：本地私有状态仍清理（安全优先），但**错误抛给调用方**；
  `SettingsView` 显示"本地已退出，但服务端注销请求失败…"的诚实提示，不再假称已注销。
- 回归测试 `web/tests/unit/session.spec.ts`：在途 login 于 clear 后返回不恢复旧用户、
  logout 服务端 500 抛错但本地已清、staff 不免除邮箱验证——三条先红后绿。

### 2.2 LT-F2 #2：真实 E2E 运行隔离（已修，优先完成）

- 清理不再按 `e2e-*` 宽泛前缀删除。改为 `ops/e2e-backend.sh admin/cleanup`（Claude 交付）
  按 `e2e-<runId>-` 精确命中、零残留断言；所有账号邮箱以该前缀生成（`startRun()` 生成
  小写 runId 写入 `tests/e2e/real/.current-run.json`）。
- `createRunOpsUser` 走脚本、凭据只经环境变量（不出现在 `ps`），并预置 TOTP 密钥。
- 错误信息不再输出邮件正文/token（`extractFlowLink` 失败只报路径，不含正文）。
- 强制识别真实后端：`00-env.spec.ts` 断言 5173/5273 响应不带 `X-Fixture-Api`；
  `global-setup` 校验后端健康与 Mailpit 可达，缺失即失败，不退 fixture。
- `pre-run-id` 与清理零残留是硬门禁：缺 RUN_ID 清理拒绝执行。

### 2.3 LT-F2 #3：API 契约与 config 对齐（已修）

- `config` 端点接入：`GET /api/v1/config/` 的 `max_images_per_listing` 作为图片上限
  （`PublishView`/`ListingEditView` 用 `computed` 取，不再硬编码 9）。
- 条款/隐私文案：后端未配置项返回空串，`useConfigText` 区分 `ready/unconfigured/unavailable`
  三种态，页面标注"本校区尚未配置，展示默认说明"，不虚构已配置条款。
- 账号/商品页面状态按 `docs/API_IMPLEMENTATION_V1.md` 收口（见 §5 遗留）。

### 2.4 LT-F2 #4：真实浏览器链路（已完，含管理员审核走真实管理页面）

`tests/e2e/real/`（隔离栈 8001/55433/56380/51026/58026，Chromium）：

- `account-flow`：注册→Mailpit 取验证邮件→点真实链接→验证→登录→上传真实 PNG→草稿→
  提交审核→退出；另含忘记密码→Mailpit 重置链接→新密码登录/旧密码失效。
- `lifecycle`：已通过商品编辑→回到待审→再经管理页面审核可见；私有附件越权读取被拒；
  账号封禁后交易被后端以 `account_not_active` 拒绝；退出后私有页不可达且无残留。
- `visibility`：A 发布提交→B 不可见→运营经管理页面审核→B 可见并可收藏。
- **管理员链路真实走 Django admin 页面**：`admin.ts` 用 allauth 登录 + 提交 TOTP 码
  （密钥由 globalSetup 预置，测试生成码、不输出）→ `/admin/listings/.../change/` →
  点击 "Approve this listing"（通过 `services.approve_listing`）。未用 service 调用代替页面。
- TOTP 提交处理了后端 `MFA_TOTP_TOLERANCE=0`（无 ±1 窗口）导致的边界拒绝。
  **修正**（2026-09-14）：原文写的"跨窗口重试"是"TOTP 偶发失败"的**成因**而不是修法——
  同一个时间步的码在重放保护下必被拒，每次被拒又消耗该账号 5 次/300s 的失败预算，
  几次之后连正确的码也会被拒（账号被锁）。真实成因与现在的修法见
  `docs/STAGE12_CLOSURE_REPORT.md` §1；MFA 校验强度未放宽。

### 2.5 LT-F2 #5：可访问性、移动布局、跨浏览器（已修）

- `a11y.spec.ts`（真实后端）：360px 关键页无横向溢出；纯键盘 Tab+Enter 完成登录；
  退出对话框 Escape 关闭且焦点返回触发按钮；表单校验失败后修正可重新提交。
- Reka 弹层焦点：单元 `dialog.spec.ts` 已验证焦点进入/约束/返回；E2E 再次覆盖。
- 跨浏览器核心冒烟（`smoke.spec.ts` + `playwright.crossbrowser.config.ts`）：
  chromium + firefox **通过**（4/4）。**WebKit 未通过，本项按未完成计。**
- **WebKit 未跑通，且不是"环境限制"一句话就能带过的**（2026-09-14 实测补记）：
  - 本机缺的是 jammy 时代的宿主库，`ldd` 逐项确认：`libicu*.so.74`、`libxml2.so.2`、
    `libflite*.so.1`、`libjxl.so.0.8`、`libbacktrace.so.0`、`libWPEWebKit-2.0.so.1`。
    Omarchy/Arch 上没有这些版本，也不允许用 sudo 装系统包或改动用户桌面。
  - 容器路径**实测不可行**：`mcr.microsoft.com/playwright:v1.63.0-jammy` 的清单能取到
    （HTTP 200），但层 blob 从 `southeastasia.data.mcr.microsoft.com` 只有约 **26 KB/s**，
    镜像 **904 MB**（约 9.6 小时），实际拉取在 1 MB/40s 后放弃。
  - 因此**本地无法执行 WebKit**，这一条是未完成的阻塞项，不是已通过项。WebKit 的通过证据
    只能来自具备宿主库的 runner，即 §2.6 的 CI `webkit-smoke` job——**该 job 至今没有被
    观察到通过过**，不能据此宣称 WebKit 已通过。

### 2.6 LT-F2 #6：隔离环境 npm ci 复现与 CI（已完）

- 独立目录 `/tmp/opencode/web-ci` 从锁文件 `npm ci` → `typecheck`/`build`/`test:unit`
  **全通过（32 passed）**，锁文件可复现（reka-ui 2.10.4 在锁）。
- `.github/workflows/frontend.yml`：`npm ci` → typecheck → build → unit（已有）。
- `.github/workflows/e2e.yml`（新增，2026-09-14 重写）：触发路径含 `api/**`、`ops/**`
  与工作流自身（后端改动现在能触发真实联调门槛；原文只有 `web/**`、`tests/e2e/**`）；
  `pull_request` 全部生效，`push` 限 `main`。三个 job：
  `run-context`（不依赖后端的隔离/脱敏/运行上下文单测）、`real-browser-e2e`（Chromium，
  复用 `ops/e2e-backend.sh start`，仅回环）、`webkit-smoke`（`--with-deps webkit`，
  定向冒烟）。
  **修正**：原文写的"失败上传 trace"当时是空头承诺——配置里 trace 从未开启，等于没有
  诊断产物；而真开 trace 会把网络正文（含验证邮件链接里的 `key`，等同一次登录能力）与
  页面快照一起传出去。现在的策略是**白名单诊断**：`trace`/`video` 显式 `off`，
  `tests/e2e/real/redacted-reporter.ts` 只写**脱敏后的** `diagnostics.json` 到
  `web/test-results/upload/`，CI 只上传这个目录（不上传 `web/test-results` 本身，
  因为其中有 `error-context.md` 页面快照）。
  **再修正**（2026-09-14，`ACCEPTANCE_SAMPLE_04` #1）：此前该目录里还会**原样**搬进失败
  截图，而报告写成"截图已脱敏"——那是说错了，PNG 像素没有任何处理，也无法证明失败页面
  正文里没有凭据。现在**取消截图的自动上传**：白名单目录里有且只有 `diagnostics.json`，
  截图仍写在本地 `web/test-results/` 下供人工排查，但不出机器。产物里"有什么/没什么"
  写在 `diagnostics.json` 的 `notCollected` 里，可核对。

## 3. 命令与实测结果

| 检查 | 命令（web/） | 结果 |
| --- | --- | --- |
| 类型检查 | `npm run typecheck` | 通过 |
| 生产构建 | `npm run build` | 通过 |
| 单元测试 | `npm run test:unit` | **32 passed**（4 files） |
| fixture 浏览器 | `npm run test:e2e` | **10 passed** |
| 真实后端浏览器 | `npm run test:e2e:real` | **15 passed** |
| 跨浏览器冒烟 | `playwright test -c ../tests/e2e/playwright.crossbrowser.config.ts` | chromium+firefox 4 passed；**webkit 未执行（本地阻塞，见 §2.5），按未完成计** |
| 隔离/脱敏/运行上下文 | `npm run test:e2e:context` | **27 passed**（不需后端） |

真实栈：`ops/e2e-backend.sh start`（后端 8001 / PG 55433 / Valkey 56380 / Mailpit 51026+58026）；
前端 `npm run dev-e2e`（5273，代理到 8001）。

## 4. 文件清单（OpenCode 会话改动；2026-09-14 收尾轮的新增/修改见 `docs/STAGE12_CLOSURE_REPORT.md` §7）

- `web/src/stores/session.ts`（canTrade 去 staff 豁免、竞态 gen、logout 诚实反馈）
- `web/src/api/{client,allauth,listings,types,session}.ts`（toleratedStatuses、session 端点、
  config 类型、uploadContentUrl、RequestOpts signal）
- `web/src/composables/useAsync.ts`、`web/src/main.ts`、`web/src/router/index.ts`
- `web/src/components/{ui/BaseDialog.vue(Reka)、layout/AppHeader.vue、listings/{ListingCard,ImageUploader}.vue}`
- `web/src/constants.ts`、`web/src/views/{TermsView,PrivacyView,useConfigText,MineView,FavoritesView,PublishView,ListingEditView,ListingDetailView,SettingsView,VerifyEmailView}.vue`
- `web/vite/fixtureApiPlugin.ts`（会话按浏览器上下文隔离、五枚举、分页、off-shelf）
- `web/tests/unit/{session,dialog}.spec.ts`（新增）、`utils.spec.ts`、`client.spec.ts`
- `web/package.json`（+reka-ui、+dev-e2e、+test:e2e:real、+test.crossbrowser）
- `tests/e2e/playwright.{real,crossbrowser}.config.ts`、`tests/e2e/real/**`（新增）
- `.github/workflows/e2e.yml`（新增）、`frontend.yml`（已存在）
- `docs/FRONTEND_STAGE12_REPORT.md`（本文件）

## 5. 遗留 / 环境限制（如实）

1. **WebKit 没有通过证据**（未完成项）：本地因宿主缺库无法执行，容器路径实测不可行
   （数据见 §2.5）；CI 新增的 `webkit-smoke` job 是唯一可能产生该证据的路径，但
   **该 job 尚未被观察到通过**。在它通过之前，跨浏览器一项保持未完成。
2. 全量真实套件若在 <1min 内连跑，会触发 allauth 默认 `signup 20/m/ip` 限流报
   "操作过于频繁"。这是上游生产默认限流，单次干净运行不触发；重跑前 restart 隔离 Valkey
   或等 1min 即可（非缺陷，已复现定位）。
3. 另一条同类约束（2026-09-14 补记）：MFA 提交也有预算——**每次**提交都消耗该账号的
   `login_failed` 额度（5 次/300s），只有成功才清零，所以"失败就重算重试"会在几次之后
   把账号锁死。`tests/e2e/real/admin.ts` 现在把提交次数上界设为 3 并只提交未用过、且离
   窗口两端留有余量的时间步；不要为了让它更好过而放宽 MFA（详见
   `docs/STAGE12_CLOSURE_REPORT.md` §1）。
3. `/api/v1/config/` 的文本项后端刻意空串，前端标注"未配置"并回退默认文案（不虚构条款）。
4. `withdraw`/`off-shelf` 等状态机语义以 `API_IMPLEMENTATION_V1.md` 与后端实测为准，
   前端已对齐（`mine`/`favorites` 分页、上传无 url、SSale/Moderation 枚举）。
5. 未修改后端 CI/lint 相关（`backend.yml` 属 Claude 边界未动）。

## 6. 约束遵守

未 Git 提交/推送；未公网部署；邮件一律 Mailpit；未打印任何密钥/口令/TOTP 密钥；未改
`api/`、`ops/`、`compose.dev.yml`、后端契约文档；未切换模型；未覆盖对方文件。