# STAGE 12 收尾报告（`docs/STAGE12_HANDOFF_CLAUDE.md` 六项）

日期：2026-09-14。执行者：Claude（接管 OpenCode 未完成修复，OpenCode 另开新会话）。
本文件是**增量证据与未完成项的如实清单**，不是放行声明。是否通过门禁由 Codex 验收。

范围与授权：本批按 handoff 解除了前后端文件归属限制，因此改动同时落在 `api/`（清理命令与
其测试）、`ops/`（验收脚本、栈脚本、README）、`tests/e2e/`、`web/package.json`（仅加一条
script）、`.github/workflows/e2e.yml`、`.gitignore` 与 `docs/`。共同契约、`docs/TASKS.md`、
评审台账**未改动**。

未做的事（约束遵守）：未 Git 提交/推送；未公开部署；未发真实邮件（全程 Mailpit）；
未打印密钥/口令/TOTP 密钥/邮件令牌；未切换模型；未 sudo、未改用户桌面；**未删除任何历史
遗留 run 数据**（此前被拒的 `cleanup` 仍保持被拒，未重试）；未自行宣布阶段放行。

---

## 0. 先读这一段：哪些检查**没有**重跑

handoff 第 6 条要求"不重复已证明且未受修改影响的检查"。据此，以下结果沿用本轮之前的证据，
**没有**重跑：

- 前端 `npm run typecheck` / `npm run build` / `npm run test:unit`（32 passed）——本轮未动
  `web/src`、未动依赖（`package-lock.json` 无变化，只加了一条 npm script）。
- 隔离环境 `npm ci` 复现证据——锁文件未变，重跑不会产生新信息。
- fixture 套件（10 passed）——fixture 路径本轮未改。

重跑过的都在下面逐条列出，并注明命令与原始结果。**整套真实回归只跑了应有的那一次**
（§6 说明为什么有两条记录）。

---

## 1. 第 1 项：TOTP 偶发失败

### 1.1 定位：是"重放保护 + 失败预算"，不是时间窗口抖动

按 handoff 要求先定位再动手，读的是 allauth 源码与项目设置（不是猜）：

- `allauth/mfa/base/forms.py` 的 `AuthenticateForm.clean_code` **先**调
  `check_rate_limit(self.user)`，**再**校验码。也就是说：**每一次提交**都先吃掉额度，
  码对不对是之后的事。
- `mfa/base/internal/flows.py` 的 `check_rate_limit` 以 `mfa-auth-user-<pk>` 为键，消费
  `login_failed` 预算 `10/m/ip,5/300s/key`；只有**成功**才会 `ratelimit.clear()`。
- 重放保护是 per `(user, code)`：同一个 30s 时间步里的同一个码，**第二次提交必被拒，
  对合法用户也一样**。
- 项目设置 `MFA_TOTP_TOLERANCE=0`（无 ±1 容差），`MFA_TOTP_INSECURE_BYPASS_CODE` 未设置。

旧 harness 的"算一个码 → 失败就重算重试"正好同时踩中前两条：同一窗口重放必被拒 → 被拒
继续吃预算 → 5 次之后连**正确**的码也被拒（`too_many_login_attempts`）。表现就是
"TOTP 偶发失败"，而根因是**测试自身的重试方式**，不是时间窗口。

### 1.2 处理：记账时间步 + 有界重试；**没有**放宽任何 MFA 校验

handoff 给的优先顺序是"测试身份/设备隔离，或显式记账已用时间步"，两者都做了：

- `tests/e2e/real/run-context.ts`：新增 `nextUsableStep(now, lastUsed)` /
  `markTotpStepUsed` / `lastTotpStep`。挑出的步**没用过**，且距窗口两端各留
  `TOTP_MIN_SLACK_MS = 3000` 的余量（`TOTP_PERIOD_MS = 30_000`）；用过的步写进**本运行的
  上下文文件**，所以跨 worker 重启、跨 spec 文件都记得住（不是模块内变量）。
- `tests/e2e/real/admin.ts`：`MAX_TOTP_SUBMISSIONS = 3`，**提交前**就 `markTotpStepUsed`
  （这一步无论成败都不再使用，重试只会用更新的步）。成败判据是**页面是否离开
  `/2fa/authenticate`**——因为 `form_invalid` 会以 HTTP 200 原地重渲染 HTML（没有 JSON 错误
  体），用错误体解析会把失败误判成通过；页面文案只用来把诊断写清楚，文案匹配失败最多让
  报错少一句话，不会把失败判成通过。额度用尽时单独报出来并**停止**，不硬撞。
- 校验强度**未动**：容差仍是 0、重放保护仍在、无界重试不存在（上界 3）、没有关闭验证、
  没有设置 bypass code、没有改 `MFA_SUPPORTED_TYPES`。

### 1.3 针对性证据（服务端，不依赖浏览器）

`api/campus_market_api/core/tests/test_staff_mfa_enrollment.py` 新增
`TestTheCodeBudgetTheHarnessMustRespect`（4 例，用 `frozen_period` 固定时间步，**确定性**）：

1. `test_the_same_code_is_refused_the_second_time` —— 重放保护对合法用户也生效。
2. `test_five_refusals_lock_the_account_out_of_the_mfa_step` —— 预算用尽后**正确的码也被拒**。
3. `test_the_lockout_is_per_account_not_per_ip_address` —— 锁定是按账号，不是按 IP。
4. `test_a_code_one_account_spent_is_still_valid_for_another` —— **身份/设备隔离**：一个账号
   用掉的码对另一个账号仍然有效（这正是"换账号而不是换码"能work的原因）。

结果：该文件 **28 passed**（新增 4 例，本轮实测）。

### 1.4 针对性证据（harness，真实后端）

命令与结果（一次定向运行，只跑受影响的链路）：

```
npm run test:e2e:real -- lifecycle.spec.ts visibility.spec.ts   →  5 passed, EXIT=0
```

日志里两次登录各自打出一行（**只有时间步号，不是验证码、不是凭据**）：

```
[totp] 认证通过，用掉时间步 59646547（第 1 次提交）
[totp] 认证通过，用掉时间步 59646548（第 1 次提交）
```

两次都在**第 1 次提交**就被接受，且用的是**两个不同的时间步**——在重放保护下同一个步不可能
提交两次，所以这两行就是"没有靠重试撞校验"的可核对证据。
`api/campus_market_api/users/tests/mfa.py` 相应提供 `activate_totp` / `enable_totp` 辅助。

---

## 2. 第 2 项：清理前缀碰撞（`ACCEPTANCE_SAMPLE_03`）

### 2.1 问题与修法

run `a` 的前缀 `e2e-a-` 是 run `a-b` 账号的前缀，于是"清理 run `a`"会连带删掉 `a-b` 的数据。

修法：把 run id 里的 `-` 编成 `_` 再拼进前缀。run id 的形状由
`RUN_ID_PATTERN = /^[a-z0-9][a-z0-9-]{0,63}$/` 限定——**不含 `_`**，所以编码后的段里没有
连字符，`e2e-<E(x)>-` 只可能是 x 自己（或 E 的像相同的 id，而 E 是单射）的前缀：
**前缀匹配等价于 run id 相等**。`20260913t101500-8f3a` → `e2e-20260913t101500_8f3a-`。

三处共享同一约定，且都写在文档里以免再漂移：

- `api/campus_market_api/users/management/commands/e2e_cleanup.py`（`encode_run_id` / `run_prefix`）
- `ops/acceptance_e2e.py`（`encode_run_id` / `RUN_PREFIX`，以及由它派生的运营账号地址）
- `tests/e2e/real/run-context.ts`（`encodeRunId` / `runPrefix`）
- 文档：`ops/e2e-backend.sh` 头部、`ops/README.md`（约定与保证第一条）

### 2.2 回归证据

- `tests/e2e/real/run-context.spec.ts`："两个运行的前缀永不互相命中"（对
  `['a','a-b','a-b-c','ab','a1','b','20260913t101500-8f3a']` 做的非重叠性质检查），以及
  "未编码的旧形式正是碰撞的那一种"（把旧形式的碰撞当作已知缺陷钉住，不粉饰）。
- 后端：`api/campus_market_api/users/tests/test_e2e_helpers.py` **40 passed**（编码与
  `run_prefix` 的用例）。
- 端到端实测：本轮真实运行的 run id `20260914t143328-5esh` → 前缀
  `e2e-20260914t143328_5esh-`，后端接受、运营账号建出、admin 登录通过（前缀在
  `redacted-reporter` 的产物里也如实记录）。

### 2.3 一个必须写清楚的后果：历史遗留数据不再被 `cleanup` 命中

**没有删除任何历史遗留 run 数据**——此前被拒的 `./ops/e2e-backend.sh cleanup` 仍保持被拒，
本轮没有重试。但要如实说明新编码的副作用：历史遗留 run 的账号是按**旧的**（未编码）前缀
建的，例如 run id `acc-20260913-a` 的账号形如 `e2e-acc-20260913-a-…`；新编码算出的前缀是
`e2e-acc_20260913_a-`，**匹配不到**它们。也就是说这些遗留数据现在既不会被新清理误删，
也不会被清理自动回收。

当前事实（只读查询，`./ops/e2e-backend.sh status`，`email__istartswith='e2e-'` 全库计数）：

```
e2e accounts: 0
listings by them: 0
```

即这份 E2E 数据库里当前**没有** `e2e-` 前缀的账号。这是读数，不是"我清理过了"——本轮我清掉
的只有我自己创建的运行的数据。

---

## 3. 第 3 项：共享 `.current-run.json` 的运行上下文隔离

### 3.1 改动

- **按运行分文件**：上下文写 `tests/e2e/real/.runs/<runId>.json`（文件 0600、目录 0700），
  `.current-run.json` 只是**指针**（runId + ownerPid），**不含任何凭据**。
- **所有权校验**：`ownedRun(root, {foreign})` 在**环境变量 `E2E_RUN_ID`** 与**指针**两条读入
  路径上都校验 `isOwnedBy(ownerPid, selfPids())`；不是本进程/本进程组写的上下文，默认**抛错**，
  只有收尾路径用 `{ foreign: 'skip' }` 变成**什么都不做**。
- **启动失败不清理旧运行**：`teardownRun()` 先取 `ownedRun(..., {foreign:'skip'})`，拿不到就
  直接返回——一个失败的启动不会去动别人的运行。
- **清理失败保留脱敏恢复线索**：清理抛错时写一条恢复记录（runId + **固定类别** + **脱敏并
  截断后的**失败文本），**不删**上下文，并把恢复路径与重跑命令
  （`E2E_RUN_ID=… ./ops/e2e-backend.sh cleanup`）放进抛出的错误里。
  **增量修正**（`ACCEPTANCE_SAMPLE_04` #2）：此前这里把 `error.message` **原样**落进
  `reason`——清理跑的是 `ops/e2e-backend.sh cleanup`，它的 stderr 里可能出现连接串（含口令）、
  运营账号地址或邮件链接的 `key`，而那些都会照单落盘。现在拆成 `failure.category`
  （**只从固定集合** `run-context`/`backend-script`/`timeout`/`other` 取，未知一律 `other`）
  与 `failure.message`（先按本次运行的真实凭据精确替换，再套通用形状——含新增的
  `scheme://user:password@host` 规则——最后截到 400 字符），见 `classifyCleanupFailure`；
  `recordCleanupFailure` 落盘前再套一遍通用规则并截断，作为第二道。抛出的错误里也只带类别。
- **可测接缝**：新增 `tests/e2e/real/run-teardown.ts`（`teardownRun(root, deps)`，依赖可注入），
  `global-teardown.ts` 缩成 3 行调用。
- **凭据不外泄**：测试凭据只经环境变量传递（不出现在 `ps`）；`.gitignore` 加入
  `tests/e2e/real/.runs/` 与 `tests/e2e/real/.current-run.json`（用 `git check-ignore` 验证过），
  并补上 `**/test-results/`、`**/playwright-report/`。

### 3.2 回归证据

`tests/e2e/real/run-context.spec.ts`（**24 例**，纯 Node，不需要后端与浏览器；与
`redacted-reporter.spec.ts` 合并跑 **27 passed / 1.7s**，命令 `npm run test:e2e:context`），
其中直接对应本项的：

- 上下文 0600 / 目录 0700；指针里**没有**凭据。
- 别人的指针：测试路径抛错、`{foreign:'skip'}` 返回 null；`E2E_RUN_ID` 指向别人的（或不存在的）
  上下文同样被拒。
- **启动失败不清理旧运行**：断言 `cleanupCalls === 0`，别人的上下文与文件原封不动。
- 正常收尾顺序：`['cleanup', 'release:<root>']`。
- **清理失败**：上下文仍在、恢复记录存在，类别落在固定集合里（识别不出的错误 → `other`），
  且断言该记录**不含**口令、**不含** TOTP 密钥、**不含** `example.invalid`，错误里带恢复路径
  与重跑命令。
- **假凭据回归**（`ACCEPTANCE_SAMPLE_04` #2 要求）：让清理错误把本次运行的假口令、
  假 TOTP 密钥、账号地址、邮件链接 `key` 与一条带口令的连接串全带出来，并带上
  `status: 2`（子进程非零退出的形状）——断言恢复记录里这些字面量**一个都不出现**，
  类别是 `backend-script`，脱敏没有抹掉诊断价值（`Command failed: ops/e2e-backend.sh cleanup`
  还在），且链接与 DSN 的参数名/用户名保留、只有值变成 `«redacted»`；抛出的错误里也不带
  上游文本。
- 记账的时间步跨进程可见（存在上下文里，不靠模块状态）。

真实运行旁证：本轮运行结束后上下文文件的权限为 600、`.runs/` 为 700；清理只命中本运行的
数据（0 个 `e2e-*` 账号、0 个由它们发布的商品，前后一致）。并发/失败路径的用例全部在临时
目录里跑，**只动本次隔离的测试数据**。

---

## 4. 第 4 项：E2E CI 与诊断证据

### 4.1 `.github/workflows/e2e.yml`（重写）

- **触发路径**：`web/**`、`tests/e2e/**`、**`api/**`**、**`ops/**`**、以及本工作流自身；
  `pull_request` 全部生效，`push` 限定在 `main`。此前只有 `web/**` 与 `tests/e2e/**`，后端改动
  不会触发真实联调门槛——这是 `ACCEPTANCE_SAMPLE_03` 第 3 条。
- **三个 job**：
  - `run-context`：`npm ci` + `npm run test:e2e:context`（不依赖后端/浏览器，快）。
  - `real-browser-e2e`：起隔离栈（`ops/e2e-backend.sh start`，仅回环）→
    `npx playwright install --with-deps chromium` → `npm run test:e2e:real`。
  - `webkit-smoke`：`npx playwright install --with-deps webkit`（宿主依赖装在 **runner** 上，
    不动用户桌面）→ 定向冒烟。
  - 每个 job 都用 `if: always()` 停后端，失败也不会留下跑着的栈。

### 4.2 诊断策略（原来那句"失败上传 trace"是空头承诺）

原文声称失败时上传 trace，但配置里 **trace 从未开启**，等于没有诊断产物；而真打开 trace 会把
完整网络正文（**含验证邮件链接里的 `key`——它等同一次登录能力**）连同页面快照一起传出去。
所以改成**白名单采集**，两层：

1. **结构性（第一道防线）**：`tests/e2e/real/redacted-reporter.ts` 只写
   - 失败/不稳定用例的标题、文件、状态、耗时、重试次数、**脱敏后的**错误文本，
   - 附件的**名字与类型**（"现场有什么"透明，内容不搬），
   - `diagnostics.json`（含 `notCollected` 清单：trace / video / `error-context.md` / worker
     stdout+stderr / **失败截图**，逐项写明为什么不收）。
   `playwright.real.config.ts` 里 `trace: 'off'`、`video: 'off'` 是**显式**的（并写明原因），不是
   "忘了开"；产物写进 `<outputDir>/upload/`。
2. **文本式（第二道防线）**：`tests/e2e/real/redact.ts` 先按本次运行的真实凭据精确替换
   （含 JSON 转义形式），再套通用形状（`?key=`/`?token=`/`?code=`、base32 密钥、
   `scheme://user:password@host` 连接串、会话与 CSRF cookie、`authorization`、口令赋值），
   最后把邮箱本地部分打码。代码注释里写明了它**只是尽力而为的文本处理，不是安全边界**——
   秘密的"存在"必须靠第一道防线避免。

**增量修正**（`ACCEPTANCE_SAMPLE_04` #1）：第一道防线此前**漏了截图**——reporter 用
`copyFileSync` 把 `image/png` **原样**搬进白名单目录，文档与产物却写成"截图已脱敏"。那是
说错了：PNG 的像素没有经过任何处理，而失败页面完全可能把邮件链接/token 渲染在正文里；
文本规则能改写文本，但没有任何办法**证明**一张位图不含凭据。既然不能证明，就**取消自动
上传**：`redacted-reporter.ts` 不再搬任何附件，白名单目录里有且只有 `diagnostics.json`；
截图仍由 Playwright 写在本地 `web/test-results/`（`screenshot: 'only-on-failure'`）供人在
本机排查，但**不出机器**。工作流的注释也同步改正。

CI **只上传 `web/test-results/upload`**（`if-no-files-found: warn`），**不上传
`web/test-results` 本身**，因为那里面有 `error-context.md` 页面 HTML 快照与本地截图。

### 4.3 回归证据

`tests/e2e/real/redacted-reporter.spec.ts`（3 例，用假的 `TestCase`/`TestResult` 驱动真实
reporter）：

- 失败用例：`password=hunter2` → `password=«redacted»`、`?key=9f8a…` → `key=«redacted»`；
  产物目录**恰好**只有 `['diagnostics.json']`——现场那张 PNG 与 `error-context.md` 都留在
  原地、一个字节都没被搬进来（`readdirSync` 里没有任何 `.png`），而现场文件本身仍存在
  （取消的是上传，不是本地排查能力）；`entry.attachments` 仍列出附件名与类型（现场透明），
  但 `entry.screenshots` **不存在**；`config.trace === 'off'`、`notCollected` 含
  `失败截图 (image/png)`、`artifacts` 恰为 `['diagnostics.json']`。
- 通过的用例：**什么也不加**（不产生噪音产物）。
- 没有绝对路径的输出目录时**直接抛错**，拒绝写到不确定的位置。

`redact.ts` 的过程记录：第一版的 `?key=` 规则里多了一个 `]`，把字符类提前闭合，规则实际
永远匹配不上——是上面这个 spec 抓出来的（先红后绿），不是靠 review 看出来的。

### 4.4 未完成：工作流**没有被执行过**

本地没有 GitHub runner，`.github/workflows/e2e.yml` 的**执行结果至今没有被观察到**。它按
YAML 与 Playwright/uv 的用法写好并通过了人工检查，但"CI 通过"这件事**没有证据**，不能算已
验证。

---

## 5. 第 5 项：WebKit —— 仍然是未完成项

### 5.1 本地阻塞（实测，不是推测）

- **缺宿主库**：`ldd` 逐项确认缺的是 jammy 时代的库——`libicu*.so.74`、`libxml2.so.2`、
  `libflite*.so.1`、`libjxl.so.0.8`、`libbacktrace.so.0`、`libWPEWebKit-2.0.so.1`。本机是
  Arch/Omarchy，没有这些版本；按 handoff 要求**不改用户桌面、不 sudo 装系统包**。
- **容器路径实测不可行**：`mcr.microsoft.com/playwright:v1.63.0-jammy` 的清单能取到
  （HTTP 200），但层 blob 从 `southeastasia.data.mcr.microsoft.com` 只有约 **26 KB/s**
  （实测 40 秒 1 MB），镜像 **904 MB**，约 9.6 小时——不是可用的路径。我自己拉起的那个
  `docker pull` 已被我终止，没有留下后台任务。

### 5.2 唯一可能的证据路径与它的状态

WebKit 的通过证据只能来自具备宿主库的 runner，即 **CI `webkit-smoke` job**（§4.1）。该 job
**至今没有被观察到通过**。因此：

- **不声称 WebKit 已通过**；
- 跨浏览器一项按**未完成**计；
- 已按 handoff 要求**修正文档中的"全部完成"**，见 §5.3。

### 5.3 文档修正（`docs/FRONTEND_STAGE12_REPORT.md`）

只改结论与描述，未动任何代码或门禁配置，并在文首加了"修正记录"注明是谁、按什么改的：

1. §1 结论："七项全部完成" → "六项完成并有通过证据；**第 5 项只到 Chromium + Firefox，
   WebKit 无通过证据，按未完成计**"。
2. §2.4 的 TOTP 说明：原文把"跨窗口重试"写成修法，**它其实是成因**——已标注修正并指向本
   文件 §1。
3. §2.5：把"WebKit 未跑通：缺库"扩成实测数据（缺哪些库、容器 26 KB/s / 904 MB 的测量），
   并明确这是**未完成的阻塞项**而非"已通过"。
4. §2.6：原文"失败上传 trace"改为白名单诊断策略（含"不上传 `test-results` 本身"的原因），
   并补上新增的触发路径与三个 job。
5. §3 表格：WebKit 一行改为"未执行（本地阻塞），按未完成计"，并补上 `npm run test:e2e:context`
   → 27 passed 一行。
6. §5 遗留：第 1 条改为"WebKit 没有通过证据"并指向 CI job（尚未观察到通过）；新增第 3 条
   记下 MFA 提交预算这条约束，并写明**不要为了让它更好过而放宽 MFA**。
7. §4 标题标注：文件清单是 OpenCode 会话的改动，本轮新增/修改见本文件 §7。

`docs/LONG_TASKS_STAGE12.md`、`docs/ACCEPTANCE_MATRIX.md`、`docs/TASKS.md` 中关于
Firefox/WebKit 的原始要求与"实机 Safari 另记"的措辞**未改**——那是共同契约与台账，不属于本次
可改范围，也不该为了让门禁好看而改。

---

## 6. 第 6 项：修改清单、测试结果汇总、未完成项

### 6.1 完整实测结果（本轮的每一条都在这）

| # | 命令 | 结果 | 说明 |
| - | --- | --- | --- |
| 1 | `npm run test:e2e:context`（`web/`，增量修正后） | **27 passed, EXIT=0** | 24 运行上下文/前缀/时间步/清理失败（含新增的假凭据回归）+ 3 诊断脱敏；不需要后端与浏览器。修正前的同一命令是 **26 passed**（906ms），多出来的那一例就是本轮新增的假凭据回归（先红后绿：旧实现把 `error.message` 原样落盘）。改完最后一条**注释**后又跑了一次：**27 passed / 998ms / EXIT=0** |
| 2 | `npm run test:e2e:real -- lifecycle.spec.ts visibility.spec.ts` | **5 passed, EXIT=0** | 定向 MFA 证据：两次登录各用不同时间步、均第 1 次提交通过 |
| 3 | `npm run test:e2e:real`（第 1 次） | `15 passed` **但 EXIT=1** | **本次作废**：我自己的 reporter 崩了（`FullConfig.outputDir` 实测为 undefined → `path` 为 undefined），并把 `diagnostics.json` 落到了 cwd。按"不跳过失败后宣称全通过"，这次**不计为通过** |
| 4 | `npm run test:e2e:real`（第 2 次，修 reporter 后） | **15 passed, EXIT=0** | 整套真实回归的**那一次**；产物落在 `web/test-results/upload/`，无杂散文件。该目录是 Playwright 每次运行前清空的输出目录，其后跑 `test:e2e:context` 时已被清掉——所以这张表就是记录本身，磁盘上不再留产物 |
| 5 | `uv run pytest`（`api/`，`test_e2e_helpers.py`） | **40 passed** | 前缀编码与 `run_prefix` |
| 6 | `uv run pytest`（`api/`，`test_staff_mfa_enrollment.py`） | **28 passed** | 含新增 `TestTheCodeBudgetTheHarnessMustRespect` 4 例 |
| 7 | `uv run ruff check` + `ruff format --check`（6 个改动文件） | `All checks passed!` | 期间修掉一处我自己引入的 RUF003（在全英文文件里写了中文注释） |

第 3、4 条同时报告，是因为"整套回归只跑一次"的要求已经被一次**自己造成的失败**打破过；把两次
都写出来，比只留好看的那一次诚实。

### 6.2 本轮改动文件

**后端**
- `api/campus_market_api/users/management/commands/e2e_cleanup.py`：`encode_run_id` / `run_prefix`。
- `api/campus_market_api/users/tests/test_e2e_helpers.py`：编码与前缀回归。
- `api/campus_market_api/users/tests/mfa.py`：`activate_totp` / `enable_totp` 辅助。
- `api/campus_market_api/core/tests/test_staff_mfa_enrollment.py`：`TestTheCodeBudgetTheHarnessMustRespect`（4 例）+ `frozen_period`。

**ops**
- `ops/acceptance_e2e.py`：`encode_run_id` / `RUN_PREFIX`，运营账号地址由前缀派生。
- `ops/e2e-backend.sh`：头部说明 `-`→`_` 编码与原因、`E2E_ADMIN_EMAIL` 的默认值。
- `ops/README.md`：默认账号地址一行 + "约定与保证"里新增前缀编码一条。

**E2E harness**
- `tests/e2e/real/admin.ts`：重写 `submitTotpCode`（有界、先记账、URL 离开为判据、额度用尽单独报错）。
- `tests/e2e/real/run-context.ts`：`encodeRunId` / `runPrefix` / `nextUsableStep` /
  `markTotpStepUsed` / `lastTotpStep` / `ownedRun`（`ForeignPolicy`）/ `releaseRun` /
  `recordCleanupFailure`（增量后：`failure: {category, message}`）/
  `classifyCleanupFailure` / `cleanupFailureCategory` / `CleanupFailure`。
- `tests/e2e/real/run-teardown.ts`（新）：可注入依赖的收尾接缝；增量后失败路径先归类再脱敏。
- `tests/e2e/real/global-teardown.ts`：缩为 3 行包装。
- `tests/e2e/real/redact.ts`（新）：脱敏规则与 `makeRedactor`；增量后新增连接串口令
  （`scheme://user:password@host`）规则。
- `tests/e2e/real/redacted-reporter.ts`（新）：白名单诊断产物；增量后**不再搬任何附件**
  （取消未处理截图自动上传）。
- `tests/e2e/real/run-context.spec.ts`（新，24 例，增量后 +1 假凭据回归）、
  `tests/e2e/real/redacted-reporter.spec.ts`（新，3 例）。
- `tests/e2e/playwright.context.config.ts`（新）、`playwright.real.config.ts`（trace/video 显式关闭
  + 截图仅本地 + reporter）、`playwright.crossbrowser.config.ts`（注释说明 WebKit 证据来自 CI）。
- 早前已改：`tests/e2e/real/totp.ts`、`helpers.ts`、`global-setup.ts`。

**前端 / CI / 仓库**
- `web/package.json`：新增 `test:e2e:context` script（**只加脚本，未加依赖**，锁文件与
  `npm ci` 证据不受影响）。
- `.github/workflows/e2e.yml`：重写（触发路径、三个 job、白名单产物上传、`if: always()` 停栈）；
  增量后注释改为"上传目录里有且只有 `diagnostics.json`，截图不上传"。
- `.gitignore`：`.runs/`、`.current-run.json`、`**/test-results/`、`**/playwright-report/`。
- `docs/FRONTEND_STAGE12_REPORT.md`：§5.3 的 7 处修正 + 增量后的 §2.6/§3 校正。
- `docs/STAGE12_CLOSURE_REPORT.md`：本文件。

### 6.4 增量修正（`ACCEPTANCE_SAMPLE_04` 提的两条）

验收采信了本报告的第 1/2/3/4 项与已有证据（Codex 定向 26 测试通过，未要求全量重跑），
只要求补两处。两条都已实现，**只跑了相关的诊断/失败路径测试**（`npm run test:e2e:context`
→ 27 passed），第 5 部分（WebKit / 远端 CI / 实机 Safari）的未验证状态**保持不变**。

1. **reporter 原样 copy PNG 却说"截图已脱敏"** → 取消未处理截图的自动上传
   （`redacted-reporter.ts` 不再搬任何附件，`artifacts` 恒为 `['diagnostics.json']`），
   `notCollected` 里新增"失败截图"一项写明原因，文件头/`note`/stdout/配置注释/工作流注释
   一并改正；回归断言：即便现场存在 `.png`，白名单目录里也**没有任何** `.png`，而现场文件
   仍在（取消的是上传，不是本地排查能力），且产物里不再出现"截图已脱敏"这一说法。
   为什么选"不上传"而不是"遮蔽"：文本规则改写不了位图，也没有办法**证明**一张失败页面截图
   不含凭据——证明不了的东西就不上传。
2. **`error.message` 原样落 `recovery.reason`，现有测试无假秘密** → 拆成
   `failure.category`（只从 `run-context`/`backend-script`/`timeout`/`other` 这个固定集合取）
   与 `failure.message`（本次运行真实凭据精确替换 + 通用形状 + 400 字符截断），
   `recordCleanupFailure` 落盘前再套一遍通用规则；抛出的错误只带类别。新增假凭据回归：
   错误文本里同时塞进假口令、假 TOTP 密钥、账号地址、邮件 `key` 与带口令的 DSN
   （并带 `status: 2` 的"子进程非零退出"形状），断言这些字面量**一个都不出现**在恢复记录里、
   类别为 `backend-script`、而诊断价值（`Command failed: ops/e2e-backend.sh cleanup`）仍在。

### 6.3 未完成 / 未验证（明确列出，不含糊）

1. **WebKit 没有通过证据**（第 5 项按未完成计）：本地阻塞原因已实测并列明，容器路径不可行，
   CI `webkit-smoke` job 尚未被观察到通过。
2. **`.github/workflows/e2e.yml` 从未被执行**：本地无 runner，"CI 通过"无证据。
3. **历史遗留 run 数据不会被自动回收**：不是遗忘，是"不删历史数据"与新编码共同作用的结果
   （§2.3）；当前 E2E 库里 `e2e-` 前缀账号为 0（只读读数）。
4. **未做真机 Safari 验证**：`docs/ACCEPTANCE_MATRIX.md` AC-19 要求"实机 Safari 单独记录"，
   本轮无该环境，未记录。
5. **Firefox 未纳入 CI**：本轮只把 WebKit 冒烟接进 CI（那是缺口所在）；Firefox 仍只有本地
   `playwright.crossbrowser.config.ts` 的通过证据（4/4）。
6. **未提交**：所有改动都在工作区，未 Git 提交/推送，等验收。

---

## 7. 结论（不下放行结论；含 `ACCEPTANCE_SAMPLE_04` 增量）

六项里：第 1、2、3、4 项已实现并有针对性证据（含真实后端与真实浏览器运行）；第 5 项
**未完成**——WebKit 无通过证据，文档中的"全部完成"已按规定改正；第 6 项即本文件。
`ACCEPTANCE_SAMPLE_04` 提的两处（截图声明与恢复记录文本）已按 §6.4 修掉并各带回归，
其中"取消未处理截图上传"也让产物与声明的口径重新一致：**白名单目录里有且只有
`diagnostics.json`**。

仍然保持未验证的状态（未因本轮改动而变化）：**WebKit 无通过证据**、
**远端 CI 从未执行**、**实机 Safari 未记录**。

本阶段是否放行、是否满足门禁，**留给 Codex 对以上增量证据验收**；我不自行宣布通过。
