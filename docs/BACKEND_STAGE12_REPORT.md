# 后端第 12 批（LT-B2）完成报告

范围：`docs/LONG_TASKS_STAGE12.md` 的 **LT-B2** 全部 7 项。
归属：`api/`、`ops/`、`compose.dev.yml`、`.github/workflows/backend.yml`，以及新增的
`docs/API_IMPLEMENTATION_V1.md`、本文件。**未修改** `web/`、`tests/e2e/`、前端工作流与共同验收文档。
无 Git 提交/推送，无公网部署。

本文件同时是 `docs/API_IMPLEMENTATION_V1.md` 的引用目标：该文档 §2 指向本文件 **§3**（隔离 E2E 环境全貌），
§8 与 §11 指向本文件 **§4**（命令序列与冒烟运行）。这两节因此写得比其他节更细。

---

## 1. 状态总表

| # | LT-B2 要求 | 状态 | 证据 |
|---|---|---|---|
| 1 | 移除交易接口的 staff 邮箱豁免，保留独立安全的管理员 MFA 路径，回归测试先行，验证完整权限矩阵 | **完成** | §2，`core/tests/test_permission_matrix.py` |
| 2 | 实现公开 `GET /api/v1/config/`，只返回安全的可配置站点信息，真实配置文档，无编造校园条款，关键负向测试 | **完成** | §5，`core/tests/api/test_config.py` |
| 3 | 提供隔离的真实 E2E 后端环境与启动脚本及文档；尽早把可运行命令与约定告知 OpenCode | **环境完成，告知未确认送达** | §3、§4 完成；§8 记录投递状态 |
| 4 | 按真实 schema 写接口契约 `docs/API_IMPLEMENTATION_V1.md`，不宣称冻结 | **完成** | 该文件 |
| 5 | 关闭后端质量门禁（有依据的规则、禁止一键全局忽略；CI 增加可过的检查、迁移漂移、测试、版本与本地一致；临时独立环境验证 locked 安装与启动） | **完成** | §6 |
| 6 | 只清理 `api/` 内确定无用的模板配置/文档，保留许可与出处，如实标注未知模板 SHA，完善启动/测试/配置/排障文档，**不得清理旧应用** | **完成** | §7，`api/README.md` |
| 7 | 跑相关回归与完整后端测试，协助前端解决真实联调问题，报告仍缺什么与独立验收入口 | **完成** | §9、§10 |

**可以放行的是**：本批全部独立可验证的结论（门禁、测试、E2E 环境、契约、权限矩阵）。
**不能宣称放行的是**：跨 agent 的联调结论归 Codex 判定；前端 E2E 的最终结果归 OpenCode。

### 本轮实测数字（全部可在本机复现，命令见 §11）

```
uv run pytest -q                                  → 509 passed, 245 warnings in 25.22s (exit 0)
uv run ruff check .                               → All checks passed!
uv run ruff format --check .                       → 121 files already formatted
uv run ruff check ../ops/                          → All checks passed!
uv run ruff format --check ../ops/                 → 1 file already formatted
uv run python manage.py check                      → System check identified no issues (0 silenced).
uv run python manage.py makemigrations --check     → No changes detected
../ops/check-parity.sh                             → 3 个 digest ok、python 3.13、CI 与 compose.dev.yml 同栈
ops/acceptance_e2e.py (真实 HTTP，run acc-20260914-b) → 42 passed, 0 failed
```

（以上是**最终树**上的复跑结果。`api/` 在那之后只多了三处注释——`config/settings/base.py`、
`config/settings/production.py`、`docs/conf.py` 的 noqa 理由——并已在其后重跑全套测试确认仍为 509 passed。）

---

## 2. 权限：移除 staff 邮箱豁免（第 1 项）

### 做了什么

`api/campus_market_api/core/permissions.py` 的 `IsVerified` 是**角色盲**的：

```python
return EmailAddress.objects.filter(user_id=user.pk, verified=True).exists()
```

它不看 `is_staff`、不看 `is_superuser`。交易类接口一律走 `IsVerifiedActiveUser`，
所以一个没有确认邮箱的运营账号，在交易接口上被拒绝的方式和普通用户**完全一样**。

### 为什么管理员不需要这个豁免

豁免在上一批存在，理由是"别把运营锁在门外"。本批验证后确认这个理由不成立：

* 运营账号由 `manage.py createadmin` 创建，**创建时邮箱即已确认**，不需要在交易规则上开口子；
* 管理后台本身由 `core.middleware.StaffMFAEnrollmentMiddleware` 的 **TOTP 强制注册**把关，
  是与交易规则**分离**的另一条路径。它不需要"交易豁免"来保持可达。

也就是说：管理员路径的安全性来自 TOTP 与 admin 自身的权限检查，而不是来自交易接口的例外。

### 回归证据

* `api/campus_market_api/core/tests/test_permission_matrix.py` —— 逐个角色 × 逐个接口断言
  允许/拒绝与错误码（含 staff / superuser / 未验证 / 非 ACTIVE 的组合）。
* 同一文件里有 `inspect.getsource(IsVerified)` 断言：**源码里出现角色判断即测试失败**。
  这样防的不是某一种写法，而是"把捷径重新加回来"这件事本身。
* 端到端：`ops/acceptance_e2e.py` §2（未确认账号拿不到会话、不能发布）、
  §7（运营通过 admin 撤销验证后，已有会话立刻不能交易，恢复后同一请求成功）。

### 本批发现的权限事实（交给 Codex 判断，未擅自改设计）

1. **`email_not_verified` 在正常自助流程里走不到。** 因为
   `ACCOUNT_EMAIL_VERIFICATION = "mandatory"`，未确认的账号**根本拿不到会话**，
   拒绝发生在 `not_authenticated` 这一层——这是**更强**的结果，不是缺陷。
   要观察到 `email_not_verified` 这条分支，必须由一个运营账号**撤销一个已有会话账号的验证**
   （`ops/acceptance_e2e.py` §7 走的就是这条真实运营路径，不是测试后门）。
   这条分支是有意保留的防御：它保证"资格在每次写操作都重新检查"，而不是登录时查一次。
2. **`IsVerified` 是"存在任一已验证地址"，不是"主地址已验证"。** 账号若绑定了多个邮箱，
   验证其中**任意一个**即通过。当前流程下一个用户只有一个地址，所以无法从 HTTP 触发；
   记录在此，因为这是模型层面的语义选择，不属于本批可以单方面决定的改动。

---

## 3. 隔离 E2E 环境（完整）

> `docs/API_IMPLEMENTATION_V1.md` §2 引用本节。

### 3.1 它是什么

一套**与开发栈完全分开**的依赖栈 + 一个跑在 8001 的 Django 进程，供真实浏览器联调与验收使用。

| | 开发栈 | 隔离 E2E 栈 |
|---|---|---|
| Compose 文件 | `compose.dev.yml` | `ops/compose.e2e.yml` |
| Compose 项目名 | `campus-market-dev` | `campus-market-e2e` |
| 数据卷 | 各自独立 | 各自独立（`e2e_pgdata` / `e2e_valkeydata` / `e2e_mailpitdata`） |
| PostgreSQL | `127.0.0.1:55432`，库 `campus_market_dev` | `127.0.0.1:55433`，库 `campus_market_e2e` |
| Valkey | `127.0.0.1:56379`（测试用 `/9`） | `127.0.0.1:56380`（`/0` broker、`/1` cache） |
| Mailpit SMTP | `127.0.0.1:51025` | `127.0.0.1:51026` |
| Mailpit UI/API | `http://127.0.0.1:58025` | `http://127.0.0.1:58026` |
| 后端 | `http://127.0.0.1:8000`（`config.settings.local`） | `http://127.0.0.1:8001`（`config.settings.e2e`） |
| settings 模块 | `config.settings.local` | `config.settings.e2e` |
| 状态目录 | —— | `/tmp/campus-market-e2e/`（`daphne.pid`、`daphne.log`、`uploads/`、`staticfiles/`） |

**两边可以同时开着**，端口是刻意取的邻居号；任意一边都不会遮住另一边。所有端口只绑 `127.0.0.1`。
镜像 digest 与开发栈**逐字节相同**，所以两个环境跑的是同一批二进制。

### 3.2 为什么是独立 Compose 项目而不是开发栈的一个 profile

因为测试运行必须能**无脑销毁**自己的环境。共享数据库时，"清理"只能靠小心翼翼地只删自己建的行，
而"小心"不是测试套件能拥有的性质。这里边界是结构性的：`down -v` 只作用于 E2E 项目自己的卷，
**即使清理查询写错了也够不着开发数据**。

Django 进程**不是** compose 里的服务：它由 `ops/e2e-backend.sh` 在本机以
`DJANGO_SETTINGS_MODULE=config.settings.e2e` 拉起，这样它和开发后端可以并存。

### 3.3 `config.settings.e2e` 的真实差异（不是 mock 环境）

它**不读 `api/.env`**（`local`/`test` 会读）：读了就会把开发 DSN 拉进来，而这正是这个模块存在的意义。
除此之外它刻意保持"生产形状"——没有内存数据库、没有 locmem 邮箱、没有放宽的口令哈希、**`DEBUG = False`**。
与生产的差别只有测试环境无法回避的那几条：

| 项 | 值 | 说明 |
|---|---|---|
| `SECRET_KEY` | `E2E_SECRET_KEY`，有开发用默认值 | 只签本环境的会话 cookie；生产读 `DJANGO_SECRET_KEY` 且无默认值 |
| `DEBUG` | `False` | 让 E2E 暴露**生产形状**的行为，包括真实的错误信封。admin 的样式由 WhiteNoise + collectstatic 提供（生产也是这条路） |
| `ALLOWED_HOSTS` | `E2E_ALLOWED_HOSTS`，默认 `127.0.0.1,localhost,testserver` | |
| `ALLOW_E2E_TEST_HELPERS` | **`True`（全项目唯一一处）** | 见 3.5 |
| `DATABASES` | `E2E_DATABASE_URL`，默认指向 E2E 容器 | **变量名与开发不重叠**：把开发 DSN 导出了也不会把 E2E 指到共享库；缺省失败方向是"空 E2E 库"而不是"开发库" |
| `CACHES` | `E2E_REDIS_CACHE_URL`，`KEY_PREFIX = "campus-e2e"` | 清空它够不到开发栈（56379） |
| `EMAIL_*` | 真实 SMTP → E2E Mailpit（`51026`） | **不是 locmem**：浏览器链必须走一封真的经 SMTP 投递的邮件 |
| `UPLOAD_ROOT` | `E2E_UPLOAD_ROOT`，默认 `/tmp/campus-market-e2e/uploads` | 在仓库外，随运行一起丢弃 |
| `STATIC_ROOT` | `E2E_STATIC_ROOT`，默认 `/tmp/campus-market-e2e/staticfiles` | 不写进工作树；`start` 在起服务**之前** collectstatic（WhiteNoise 启动时索引 `STATIC_ROOT`） |
| `FRONTEND_BASE_URL` | `E2E_FRONTEND_BASE_URL`，默认 `http://127.0.0.1:5273` | 邮件链接回到**本次运行**的前端 |
| `CSRF_TRUSTED_ORIGINS` | 上者 + `5173`（`127.0.0.1` 与 `localhost`） | 复用开发 vite（代理到 E2E 后端）时 CSRF 仍然工作 |
| `CORS_ALLOWED_ORIGINS` | `[]` | SPA 一律经代理同源，cookie 才是同源的 |
| `SECURE_SSL_REDIRECT` / cookie secure 标志 | `False` | 本环境是 loopback 上的 HTTP；**其余安全项不动** |
| `LOGGING` root | `WARNING` | 每个请求一行会淹没浏览器运行的输出 |

Valkey 关闭持久化（`--save "" --appendonly no`），Mailpit 也不持久化：上一次运行的消息
不是下一次运行该读到的东西。

### 3.4 运行期数据隔离约定（**请遵守**）

* 每次运行用一个自己的 **`E2E_RUN_ID`**（如 `20260913T101500-8f3a`）。
  合法字符 `[A-Za-z0-9][A-Za-z0-9.:-]{0,63}`，小写化处理；**不含 `%`**（前缀会进 LIKE 查询）。
* 运行创建的所有账号地址一律形如 `e2e-<run id>-...`。**前缀是唯一的句柄**，
  没有任何东西因为"看起来像测试数据"而被删。
* 清理只删**这个 run 的**数据，并且在删完之后**再查一遍**：如有残留（受保护的行、文件、
  已失去归属的 listing）就报错并非零退出——"报告成功却留下数据"比"失败"更糟。
* `e2e_cleanup` **不碰** categories 等非 run 作用域的参考数据（下一次运行不会重建它们）。
* `e2e_create_admin` **强制**地址带 run 前缀：不带前缀的账号是清理找不到的账号，
  而那正是绝不该存在的残留。两条命令是一套机制：**建得出清理找得到的，清得掉建得出来的**。

### 3.5 测试辅助能力**不在 HTTP 上**（第 3 项硬要求）

`e2e_create_admin` / `e2e_cleanup` 是 **management command**，不注册到任何 URL。
总开关 `ALLOW_E2E_TEST_HELPERS` 只在 `config/settings/e2e.py` 里为 `True`。三道锁，都是**断言**而非约定：

1. `users/tests/test_e2e_helpers.py::TestTheGate::test_the_suite_runs_with_the_capability_off`
   ——测试套件本身必须跑在开关**关着**的状态下（否则同文件其他测试全部失去意义）；
2. 开关关着时两条命令都抛 `CommandError`；
3. `test_no_other_settings_module_turns_it_on` —— 扫描整个 `config/settings/` 目录，
   断言**只有** `e2e.py` 含 `ALLOW_E2E_TEST_HELPERS = True`。
   "某个下午临时加进 `local.py`"正是它要抓的错误。

此外 `e2e_cleanup` 还有一道**数据库名黑名单**，用来兜住开关兜不住的那一种失误：
某个 shell 把 `DJANGO_SETTINGS_MODULE` 导成了数据库并非一次性的模块。

**口令与 TOTP secret 只从环境变量读，没有对应命令行参数**——参数在 `ps` 里对同机所有用户可见。
命令的输出被限制在"本来就公开"的事实上：地址、角色、是否注册了设备，**不回显任何凭据**。

### 3.6 与开发栈的隔离，本轮实测

四个 run 的 `--dry-run`（`--dry-run` 在任何删除之前就返回，是只读操作）：

```
$ E2E_RUN_ID=acc-20260913-a ./ops/e2e-backend.sh cleanup --dry-run
Run 'acc-20260913-a': prefix 'e2e-acc-20260913-a-' in database 'campus_market_e2e' on 127.0.0.1.
  users: 4   listings: 3   listing_images: 2   uploads: 2   sessions: 7
Dry run: nothing deleted.
（同理：acc-20260913-b 3/2/1/1/2；acc-20260914-a 2/1/1/1/1；acc-20260914-b 3/2/1/1/2）
```

E2E 库里当时共有 e2e 前缀账号 25 个，而四个 run 各按自己的前缀只匹配到 4/3/2/3 个——
**前缀作用域确实只够得着本次运行的数据**。共享开发库 `campus_market_dev` 全程未被触碰。

---

## 4. 命令序列与冒烟运行

> `docs/API_IMPLEMENTATION_V1.md` §8（运营链命令序列）与 §11（冒烟运行）引用本节。

### 4.1 起停隔离 E2E 栈

```bash
cd /home/akslcw/Projects/campus-market

./ops/e2e-backend.sh up        # 只起 Postgres / Valkey / Mailpit
./ops/e2e-backend.sh start     # up + migrate + collectstatic + daphne(127.0.0.1:8001)
./ops/e2e-backend.sh status    # 端口、容器、后端健康、本次 run 的数据量
./ops/e2e-backend.sh restart   # 改了后端代码用这个（daphne 没有自动重载）
./ops/e2e-backend.sh stop      # 只停 daphne，依赖栈留着
./ops/e2e-backend.sh env       # 打印可直接 source 的 E2E_* 环境变量
./ops/e2e-backend.sh reset     # 销毁 E2E 数据重来
```

其它子命令：`wait`（阻塞至三者可用）、`migrate`、`collectstatic`、`serve`（前台跑 daphne）、
`down`（停容器保卷）、`wipe`（`down -v`，销毁 E2E 数据）、`admin`、`cleanup`。

### 4.2 为一次运行准备运营账号

```bash
export E2E_RUN_ID=acc-20260914-b
export E2E_ADMIN_PASSWORD='<口令>'
export E2E_ADMIN_TOTP_SECRET="$(openssl rand 20 | base32 | tr -d '=')"   # base32，A-Z 与 2-7
./ops/e2e-backend.sh admin
# → Operator e2e-acc-20260914-b-ops@example.invalid ready
#   (superuser=True, state=ACTIVE, totp_devices=1).
```

可选 `E2E_ADMIN_EMAIL`，默认 `e2e-<run id>-ops@example.invalid`（必须带 run 前缀）。
secret 必须是**合法 base32**：本批实测过一次 `Incorrect padding` 的失败——把 `=` 去掉又不补齐会产生
非法 padding，命令会**拒绝**并说明原因，而不是注册一个永远算不出正确验证码的设备。

### 4.3 运营链的真实 HTTP 序列（实测路径）

```
1. POST /_allauth/browser/v1/auth/login          {"email": <运营邮箱>, "password": <口令>}
     → 401，body 里 data.flows.mfa_authenticate.is_pending == true
       （只输口令**不足以**登录，这一步本身就是断言）
2. POST /_allauth/browser/v1/auth/2fa/authenticate {"code": <TOTP 6 位>}
     → 200，会话建立
3. GET  /admin/listings/listing/<id>/approve/    → 200（渲染确认页）
   POST /admin/listings/listing/<id>/approve/    → 200/302（执行）
4. GET  /api/v1/listings/<id>/                   → moderation_status: APPROVED, sale_status: ON_SALE
5. GET  /api/v1/listings/?q=<标题>                → count >= 1（进入公开浏览）
```

第 3 步刻意**不**匹配 admin 的提示文案："Applied to …" 属于 Unfold 与翻译目录，不是任何契约的一部分。
动作是否生效断言在**可观察处**——listing 自己的状态与公开列表（第 4、5 步）。
（本批曾因匹配该文案而误报失败，这正是修正后的写法。）

注意 `ACCOUNT_EMAIL_VERIFICATION = "mandatory"` 与 `ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION` 关闭带来的两个反直觉点：
**注册不发会话**；**确认邮箱也不会登录**，allauth 对未认证调用者回 `401`——与"key 错了"同一个状态码。
因此该状态码单独不能证明什么，事实要由随后的登录与会话检查来断言。

### 4.4 冒烟运行（独立验收入口）

```bash
cd api
E2E_RUN_ID=<run id> \
E2E_ADMIN_PASSWORD=<口令> \
E2E_ADMIN_TOTP_SECRET=<base32 secret> \
  uv run python ../ops/acceptance_e2e.py
```

纯 HTTP 打真实栈，**逐条断言**，任何一条不再成立即非零退出。本轮实测：

```
42 passed, 0 failed
```

七个环节：`0` 栈可用且隔离 → `1` 公开面（`/api/v1/config/` 的键集合与"留空即空串"、匿名可浏览、
schema 不公开）→ `2` 未确认账号不能交易 → `3` 已验证卖家（经 Mailpit 取验证链接）→ `4` 上传
（真 PNG 收、假图拒、字节无公开 URL）→ `5` 生命周期到 `PENDING` 且不出现在公开浏览 → `6` 运营链
（口令 → TOTP → admin 批准 → `APPROVED`/`ON_SALE` → 公开可见）→ `7` **撤销验证后已有会话立刻不能交易**，
恢复后同一请求成功。

脚本**故意留下数据**（好让断言过的状态可以被事后检查），结束时打印本次运行的精确清理命令。
可选 `E2E_BACKEND`（默认 `http://127.0.0.1:8001`）与 `E2E_MAILPIT`（默认 `http://127.0.0.1:58026`）。
脚本本身不带 shebang、不可执行：解释器与依赖来自 `api/`，没有系统 `requests`/`Pillow` 可供 shebang 找到，
一个能启动却死在 import 的脚本比一个压根不启动的更坑。

### 4.5 清理（**本轮未执行**，见 §8.3）

```bash
E2E_RUN_ID=<run id> ./ops/e2e-backend.sh cleanup --dry-run   # 先看会删什么
E2E_RUN_ID=<run id> ./ops/e2e-backend.sh cleanup
```

---

## 5. 公开配置接口 `GET /api/v1/config/`（第 2 项）

返回**只有**这几项，全部是运营可配置的站点公开信息：

| 键 | 类型 | 语义 |
|---|---|---|
| `site_name` | str | 站点名 |
| `campus_name` | str | 学校名 |
| `contact` | str | 联系方式 |
| `terms` / `privacy` / `trade_rules` | str | 条款 / 隐私 / 交易规则（纯文本，客户端转义渲染） |
| `max_images_per_listing` | int | 每个商品最多几张图（≥1） |

**"未配置"的含义是空串，不是占位文本。** 本项目**不自带**任何条款、隐私声明或联系地址，
所以后端不填任何"示例条款"——那等于替学校发布一份没人同意过的政策。占位显示由前端自己做，并且是有标注的占位。
`.env` 里的 `SITE_*` 是这些项的唯一来源；多段落文本不能写进 `.env`（django-environ 无多行值语法，
带真实换行的引号值会被判 `Invalid line` 并截断，`\n` 转义则原样保留两个字符），长文本请写进进程环境。

负向测试（`core/tests/api/test_config.py`）确保它不会变成泄漏面：匿名可访问、
不含任何 `password`/`secret`/`postgres://`/`redis://` 之类的部署内部信息、
键集合精确（多一个键就是契约变更，会失败）。
`ops/acceptance_e2e.py` §1 在真实 HTTP 上重跑了这几条断言。

---

## 6. 质量门禁（第 5 项）

### 6.1 规则取舍：有依据，无全局忽略

`api/pyproject.toml` 的 `[tool.ruff.lint]`：`select` 是一份 **48** 条规则族的显式列表（非 `ALL`）。
`ignore` 只有 8 条，**每条在文件里都写了理由**：

| 规则 | 理由（文件内原文摘要） |
|---|---|
| `RUF012` | 可变类属性标注 `ClassVar` —— 模板遗留，与本项目约定不符 |
| `S101` | `assert` —— 测试的基本表达方式 |
| `SIM102` | "有时嵌套更好读" |
| `COM812` | **与 `ruff format` 争同一处空白**，两者同时开启会导致 linter 与 formatter 互相打架、树永远无法同时满足；ruff 官方文档明确建议用 formatter 时关掉它 |
| `EM101`/`EM102`/`EM103`/`TRY003` | 本项目**异常消息就是契约**：`core/errors.py` 把 `exc.detail` 原样写进响应体，面向用户的是中文文案而非诊断；把它提到模块顶部常量或为每句话造一个异常类，会把文案和决定它的分支拆开。客户端真正分支用的稳定 `code` 是**另一个字段**，不受影响 |

`[tool.ruff.lint.per-file-ignores]` 只有一条，针对 `**/tests/**`：`PLR2004`（测试就地写期望值）、
`PLC0415`（测试模块把 import 放在用到它的测试里，是这棵树的既定约定；包内的惰性 import 不在此列，
每一处都带自己的 `# noqa` 与理由）。

**没有一处"一键全局忽略"**：全树 `# ruff: noqa`（文件级）共 **4** 处，每一处都**限定了具体规则**，
且现在都带理由：

* `core/admin_dashboard.py` —— `PLC0415`：Unfold 在 admin autodiscovery（app registry 仍在填充）时收集该回调，
  模块级 import `listings.models` 会在启动时制造循环 import，5 个 import 必须留在函数内。
* `config/settings/base.py` —— `ERA001`（被注释掉的 `LANGUAGES` 块是该文件**记录"看过并决定不开"**的方式，
  删掉记录就没了）、`E501`（3 行不可断的单一字面量：点分校验器路径、logging 格式串、注释里的文档 URL）。
* `config/settings/production.py` —— `E501`（同一个 logging 格式串，1 行）。
* `docs/conf.py` —— `ERA001`（Sphinx 模板自带的 `templates_path`/`html_static_path` 示例）、
  `PTH100`（模板的 `sys.path` 引导；`Path("..").resolve()` 不是同一个表达式，改了会改变 docs 构建的查找方式，
  而本项目**不发布**文档站点——不值得为一个路径风格规则改行为）。

同一份取舍也应用到了 `ops/`：新增 `ops/ruff.toml`，**规则选择与 `api/pyproject.toml` 逐条相同**
（脚本要为验收环境背书，就该达到应用同样的标准）。ruff 取最近配置，所以 `ops/*.py` 归它管。
其中 `ops/acceptance_e2e.py` 的 per-file ignore 只有 3 条，各带理由：`T201`（这个文件的产品就是它的 stdout）、
`PLR2004`（HTTP 状态码就是契约里写的那些，且紧挨着说明它们含义的那句话）、
`FBT001`（**42 个调用点没有一个传字面量**，全部传比较表达式，含义由表达式本身给出；
改成 keyword-only 要重写 42 处而一无所获）。

### 6.2 CI 增加可过的检查

`.github/workflows/backend.yml` 新增一步，与既有 Lint / Check-formatting 并列：

```yaml
- name: Lint and check the formatting of the ops scripts
  run: |
    uv run ruff check ../ops/
    uv run ruff format --check ../ops/
```

`paths` 过滤器同时加入 `ops/**`。既有 13 步（含 `--locked` 安装、`check-parity.sh`、
`manage.py check`、`makemigrations --check --dry-run`、`migrate`、`pytest -q`、
以及"报告实际安装版本"那一步）全部保留，现共 14 步，YAML 已解析校验。

CI 不引入任何**未在本地验证过**的新工具：新增的这一步用的就是本地跑过的同一条命令。

### 6.3 临时独立环境验证 locked 安装与启动（不破坏共享环境）

```bash
cd api
UV_PROJECT_ENVIRONMENT=/tmp/cm-locked-venv uv sync --locked      # 严格按 uv.lock 安装，装到 /tmp
UV_PROJECT_ENVIRONMENT=/tmp/cm-locked-venv uv run python manage.py check
# → System check identified no issues (0 silenced).
# → python 3.13.15 / django 5.2.17 / drf 3.18.1
```

`UV_PROJECT_ENVIRONMENT` 把安装重定向到 `/tmp/cm-locked-venv`，**共享的 `api/.venv` 全程未被改动**
（验证后仍为 django 5.2.17）。`--locked` 会在 `pyproject.toml` 与 `uv.lock` 不一致时直接失败，
所以"CI 装的版本 = 本地装的版本"这件事是被**证明**的，而不是被假定的。
（临时环境留在 `/tmp/cm-locked-venv`，可随时 `rm -rf`。）

### 6.4 本地复跑全部门禁的结果

见 §1 的实测数字表：两棵树的 `ruff check` 与 `ruff format --check` 均 0 发现，
Django 自检无问题，迁移无漂移，`check-parity.sh` 三个 digest 全 ok 且解释器版本只从
`api/.python-version` 读取。

**未做的事，如实说明**：本报告**不引用**任何"上一批有 N 个 lint 发现"之类的历史计数——
那些数字没有可复算的来源，而本批建立了可复算的门禁，所以只报告现在能复现的结果。

---

## 7. `api/` 模板残留清理（第 6 项）

### 7.1 判定规则（先说清楚，因为它决定了删什么）

`api/` 在本仓库**未纳入版本控制**（`git status` 显示 `?? api/`），而本批**禁止 Git 提交**——
所以任何 `rm` 都**不可回滚**。删除的门槛因此被定为：**"已被证实无法工作"**，而不是"没被用到"。
凡是*仅仅没用到*的，一律**保留**并把它的真实状态写进文档。

### 7.2 删除的四个文件（合计 5684 字节，逐个附证据）

| 文件 | 为什么它不可能工作 |
|---|---|
| `api/.github/workflows/ci.yml` | GitHub **只读仓库根**的 `.github/workflows`，这个位置永远不会被执行。内容本身也已过期（redis:7.2、无 Mailpit、无 `TEST_REDIS_CACHE_URL`、`DATABASE_URL` 指向默认库） |
| `api/.github/dependabot.yml` | 同一个不可达原因（Dependabot 只读根 `.github/dependabot.yml`）；且其 `directory: '/'` 若真挪到根目录也是错的 |
| `api/docker-compose.docs.yml` | 三处引用在树里都不存在：`./compose/local/docs/Dockerfile`、`./.envs/.local/.django`、`/start-docs` |
| `api/.readthedocs.yml` | 它的安装步骤 `uv sync --frozen --no-dev --only-group docs` **实测失败**：`error: Group 'docs' is not defined in the project's 'dependency-groups' table`（`pyproject.toml` 只有 `dev` 组）——用 uv 实跑证明的，不是推断 |

### 7.3 保留的（并说明其真实状态）

`locale/`、`utility/`、`docs/`（Sphinx 树）、`.pre-commit-config.yaml` **全部保留**——它们都能用。
`api/README.md` §6 逐条写明各自的实际状态，包括：`pre-commit` 的 `pyproject-fmt` hook
会**重写 `pyproject.toml`**、`djlint` 会重排模板（跑之前先看清 diff）；`mypy`/`djlint` 已配置但**未进门禁**；
Sphinx 能构建但**本项目不发布**文档站点；`locale/` 当前**没有编译出 `.mo`**，运行时实际不生效。

### 7.4 连带修正与出处标注

* `api/.dockerignore`：从"本地数据与文档构建"块里移除已删的两个文件名，保留 `docs/`。
* `.github/workflows/backend.yml` 头部注释：改为说明该目录已被移除、以及**为什么**
  （GitHub 只读根 `.github/`），并说明其死掉的 `ci.yml` 记录的那道门禁（`pre-commit`）**没有**被搬过来——
  下面的 Lint/format 步骤跑的是同一套 ruff，`api/.pre-commit-config.yaml` 被**降级记录**为可选的本地等价物，
  而不是第二道版本不同的门禁。
* `api/docs/{index,howto,users}.rst`：重写。`index.rst` 明说本树**不发布到任何地方**；
  `howto.rst` 修正了生成页里写错的路径（`campus_market_api/docs` → `api/docs`）；
  `users.rst` 说明 `state` 是列、而**邮箱验证不是列**（`EmailAddress.objects.filter(...).exists()`），
  以及 `IsVerified` **刻意对 `is_staff` 视而不见**。改完实测 `sphinx-build` **构建成功**。
* **未知模板 SHA，如实标注**：`api/README.md` §1 写明"**生成时使用的 tag 与选项：未记录，无法从产物还原**"，
  并明确区分：`docs/OPEN_SOURCE_ASSESSMENT.md` 里的 `2026.03.01`
  （SHA `39fba6cd21ee6e26e3e1f7fcc8dd2c50146f6cc6`）是**上游标签的核实结果**、用作许可与固定版本的**参照**，
  **不是**"本树由它生成"的证据。原文一句："**这里不填一个猜测的 tag。**"
* 两份历史报告里断言过旧状态的小节被**标注为已被取代**，而不是改写：
  `docs/BACKEND_FIX_REPORT.md` §7、`docs/BACKEND_LONG_TASK_REPORT.md` §7.3。
  后者的 §7.2（根 `.env.example`）**仍未关闭**，且属于**旧应用**，不在本批归属内。
* **旧应用（`campus-market-server` / `campus-market-web` / `campus-market-admin` /
  根 `compose.yml` / 根 `.env.example`）全程未被触碰**，只读引用。

---

## 8. 交接 OpenCode（第 3 项）

### 8.1 投递状态：**已提交，但无法确认被消费**

按要求"尽早"把隔离 E2E 环境与真实 API 约定交给 `w4:p8`。实际经过：

1. 上一轮 `herdr agent prompt w4:p8` 一直被拒：`{"error":{"code":"agent_blocked", ...}}` —— 机械性阻塞，消息未能送出。
2. 本轮 `w4:p8` 状态变为 `working`，于是再次投递：先发全文
   （`--wait --until idle --timeout 60000` 返回 `{"error":{"code":"timeout"}}`，即**已提交但等待状态超时**），
   随后补发一条短探测（返回 `{"type":"agent_prompted"}`，**接受成功**）。
3. 但 `herdr pane read w4:p8` 在两次投递后仍然只显示它**上一轮**的输出
   （真实后端 Playwright 用例 `visibility.spec.ts` 已 1 passed），输入区有内容而**没有新的一轮开始**。

因此：**消息已提交到 w4:p8，但我无法确认它被 OpenCode 消费**，本报告不声称"已送达"。
`w4:p8` 期间确实在跑真实联调（`E2E_BACKEND_URL=http://127.0.0.1:8001`、vite 5273、
`../tests/e2e/playwright.real.config.ts`），说明它已经在用这套环境，这本身是好消息。

### 8.2 消息全文（留档，供任何发现 `w4:p8` 空闲的人转发）

```text
来自 Claude（后端，w4:p5）。这是第 12 批 LT-B2 的联调交付。之前 `herdr agent prompt w4:p8` 一直被拒（agent_blocked），
所以这条消息晚了——抱歉。我不改 `web/` 和 `tests/e2e/`，你也不用改 `api/`、`ops/`。

【1. 隔离的真实 E2E 后端已经跑起来了】
  cd /home/akslcw/Projects/campus-market
  ./ops/e2e-backend.sh status      # 端口、容器、后端健康、本次 run 的数据量
  ./ops/e2e-backend.sh start       # 起依赖 + 迁移 + collectstatic + daphne
  ./ops/e2e-backend.sh restart     # 改了后端代码要重启（daphne 没有自动重载）
  ./ops/e2e-backend.sh env         # 打印可直接 source 的 E2E_* 环境变量
后端 http://127.0.0.1:8001，前端约定 http://127.0.0.1:5273 —— 与 web/package.json 里已有的
`npm run dev-e2e`（E2E_BACKEND_URL=http://127.0.0.1:8001 vite --port 5273 --strictPort）一致。
Mailpit UI/API 在 http://127.0.0.1:58026，验证邮件在这里取。
它是独立 Compose 项目（campus-market-e2e，端口 55433/56380/51026/58026，库 campus_market_e2e），
与开发栈（55432/56379/51025/58025、后端 8000）不共享项目名、卷或端口，两边可同时开。

【2. 数据隔离约定（请遵守）】
用你自己的 E2E_RUN_ID，你创建的所有账号/数据都带它的前缀。只删自己 run 的数据：
  E2E_RUN_ID=<你的 run id> ./ops/e2e-backend.sh cleanup --dry-run
  E2E_RUN_ID=<你的 run id> ./ops/e2e-backend.sh cleanup
操作员账号这样发（口令与 TOTP secret 只走环境变量，不要当参数传，参数在 ps 里可见）：
  E2E_RUN_ID=<run id> E2E_ADMIN_PASSWORD=<口令> E2E_ADMIN_TOTP_SECRET=<base32 secret> \
    ./ops/e2e-backend.sh admin

【3. 实际 API 约定（最容易踩的几条）】
* 注册不发会话。ACCOUNT_EMAIL_VERIFICATION = "mandatory"：signup 成功后 GET /api/v1/session/ 的
  user 是 null，必须先用 Mailpit 里的 key 调 POST /_allauth/browser/v1/auth/email/verify 确认邮箱，
  再 POST .../auth/login 才会话。前端注册流程要按"注册 → 提示查收邮件 → 验证 → 登录"做。
* 认证走 allauth headless（/_allauth/browser/v1/...）：cookie 认证，写操作要带 X-CSRFToken
  （取自 csrftoken cookie）。运营登录是两段：password → .../auth/2fa/authenticate（TOTP）。
* 错误信封 {code, detail, fields?}；detail 是可直接展示的中文文案，code 才是分支依据。
* 权限失败码：email_not_verified（403）、account_not_active。资格在每次写操作都查，不只在登录时查。
* GET /api/v1/config/ 公开，返回 site_name/campus_name/contact/terms/privacy/trade_rules/
  max_images_per_listing。未配置的文本项返回空串，占位文案由前端自己显示并标注——后端刻意不填
  任何占位文本。纯文本，客户端转义渲染。
* GET /api/v1/session/ 给 user.email_verified 与 user.state，前端据此决定要不要显示"去验证邮箱"。
* 上传：POST /api/v1/uploads/（multipart，file + kind=LISTING）→ 拿 id；创建商品用 images: [<id>]。
  图片本体 GET /api/v1/uploads/{id}/content/ 需要登录，没有公开 URL。
* 商品生命周期：新建 DRAFT → POST /api/v1/listings/{id}/submit/ → PENDING → 运营在 admin 批准 →
  APPROVED / ON_SALE，这时才出现在公开浏览里。PENDING 在前台搜不到，不是 bug。
契约文档：docs/API_IMPLEMENTATION_V1.md（按真实 schema 写，未冻结）。前端联调遇到的接口问题请告诉我，
我改后端——不要为了让前端过而放宽后端规则。

【4. 你可以直接用的验收入口】
  cd api && E2E_RUN_ID=<run id> E2E_ADMIN_PASSWORD=... E2E_ADMIN_TOTP_SECRET=... \
    uv run python ../ops/acceptance_e2e.py
纯 HTTP 打真实栈，42 条断言，覆盖公开面、未验证不能交易、上传、生命周期、运营审核链、
以及"撤销验证后已有会话不能再交易"。刚刚跑过：42 passed, 0 failed。
```

（同一份全文留在 `/tmp/oc-handoff-stage12.txt`；`/tmp` 会被清空，所以这里保留全文。）

### 8.3 前端联调中我方发现/处理的问题

OpenCode 已经在打真实后端（`visibility.spec.ts` 通过）。本批后端侧主动发现并修正的坑：

1. **注册不发会话**（`mandatory` 验证）——前端注册流程必须按"注册 → 查收邮件 → 验证 → 登录"设计，
   不能假设 signup 返回即登录。已写进 §8.2。
2. **邮箱确认返回 401 不等于失败**——`ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION` 关闭时，
   确认邮箱不会登录，allauth 对未认证调用者回 `401`，与"key 错了"同码。前端不能只看状态码。
3. **`PENDING` 商品在前台搜不到是设计**，不是搜索/权限 bug。

**未收到** OpenCode 报回来的接口问题，所以第 7 项要求中"协助前端解决真实联调问题"这一半，
目前**没有待办**——如果有，问题在它那一侧尚未送达。

---

## 9. 仍未完成 / 已知问题

### 9.1 本批遗留（需要在下一批或由 Codex 裁决）

| 项 | 说明 |
|---|---|
| **E2E 残留数据未清理** | 四个 run 的数据仍在 E2E 库里（§3.6 已列出精确数量）。清理命令**本轮未执行**——用户明确拒绝了 `./ops/e2e-backend.sh cleanup` 的删除调用，我没有重试，数据原样保留。是否清理、何时清理由用户/Codex 决定，命令见 §4.5。`--dry-run` 是只读的，随时可先看。 |
| **OpenCode 交接未确认送达** | §8.1。消息已提交两次，无法确认被消费。 |
| **根 `.env.example`** | 属于**旧应用**，不在本批归属内，仍未关闭（`BACKEND_LONG_TASK_REPORT.md` §7.2）。 |
| **模板生成时的 tag 与选项** | 无法从产物还原，已在 `api/README.md` §1 显式标注为空缺，**不猜**。需要用户/Codex 提供。 |
| **`email_not_verified` 分支的触发条件** | §2 末尾。在当前设置下只能由运营撤销验证触发；是否要改为自助可达，是产品决定，不是本批可以单方面改的。 |
| **`IsVerified` 的"任一地址已验证"语义** | §2 末尾。模型层面选择，记录待裁决。 |
| **`locale/` 未编译 `.mo`** | 翻译运行时实际不生效；要用需 `compilemessages`。已在 `api/README.md` 记录。 |
| **`mypy` / `djlint` 未进门禁** | 已配置可运行，CI 不跑。本批**没有**把它们加进门禁（会引入需要单独验证的新失败面），如实记录而非默默加上。 |

### 9.2 本批**刻意未做**的（避免越界）

* 未改 `web/`、`tests/e2e/`、前端工作流、共同验收文档。
* 未改 `docs/DOMAIN_DESIGN.md`（v3 是规范来源）与 `docs/IMPLEMENTATION_CONTRACT.md`（已批准的产品接口）。
* 未清理旧应用任何文件。
* 未做 Git 提交/推送，未部署公网，未购买资源，未发送真实邮件（邮件只进本地 Mailpit）。
* 未改用户当前模型配置，未重启 Herdr，未终止对方进程。

---

## 10. 独立验收入口

给不信任本报告的人，按"从便宜到贵"排列：

| 入口 | 命令 | 断言什么 |
|---|---|---|
| 门禁 | `cd api && uv run ruff check . && uv run ruff format --check . && uv run python manage.py check && uv run python manage.py makemigrations --check --dry-run` | 静态检查/格式/自检/迁移漂移 |
| 同栈一致性 | `./ops/check-parity.sh` | CI 与 `compose.dev.yml` 的镜像 digest 与解释器版本逐项一致 |
| 完整测试 | `cd api && uv run pytest -q` | 509 passed（真实 PostgreSQL/Valkey/Mailpit，非 mock） |
| 权限矩阵 | `cd api && uv run pytest campus_market_api/core/tests/test_permission_matrix.py -q` | 逐角色 × 逐接口，含 `inspect.getsource(IsVerified)` 防回归 |
| E2E 辅助能力不暴露 | `cd api && uv run pytest campus_market_api/users/tests/test_e2e_helpers.py -q` | 开关关着时命令被拒；全 settings 目录只有 `e2e.py` 打开它 |
| 公开配置接口 | `cd api && uv run pytest campus_market_api/core/tests/api/test_config.py -q` | 键集合精确、不泄漏部署内部信息 |
| **真实 HTTP 端到端** | §4.4 的 `ops/acceptance_e2e.py` | 42 条断言打真实栈，含运营审核全链与"撤销验证即失去交易资格" |

---

## 11. 复现本报告全部结论

```bash
# 0) 依赖服务（开发栈，测试需要）
cd /home/akslcw/Projects/campus-market
./ops/dev-services.sh up

# 1) 门禁
cd api
uv run ruff check .                              # All checks passed!
uv run ruff format --check .                     # 121 files already formatted
uv run ruff check ../ops/                        # All checks passed!
uv run ruff format --check ../ops/               # 1 file already formatted
uv run python manage.py check                    # no issues (0 silenced)
uv run python manage.py makemigrations --check --dry-run   # No changes detected
../ops/check-parity.sh                           # 三个 digest ok
uv run pytest -q                                 # 509 passed

# 2) locked 安装在临时独立环境（不动共享 .venv）
UV_PROJECT_ENVIRONMENT=/tmp/cm-locked-venv uv sync --locked
UV_PROJECT_ENVIRONMENT=/tmp/cm-locked-venv uv run python manage.py check

# 3) 隔离 E2E 栈 + 冒烟运行
cd /home/akslcw/Projects/campus-market
./ops/e2e-backend.sh start
export E2E_RUN_ID=<自取一个没用过的 run id>
export E2E_ADMIN_PASSWORD='<自取>'
export E2E_ADMIN_TOTP_SECRET="$(openssl rand 20 | base32 | tr -d '=')"
./ops/e2e-backend.sh admin
cd api && uv run python ../ops/acceptance_e2e.py     # 42 passed, 0 failed

# 4) 清理（本轮未执行，只读预演随时可跑）
cd /home/akslcw/Projects/campus-market
E2E_RUN_ID=<run id> ./ops/e2e-backend.sh cleanup --dry-run
```

**注意**：一个 `E2E_RUN_ID` 只能用一次——第二次跑到"已验证卖家"时会明确中止并提示换 id 或先清理，
因为 allauth 会拒绝已被用掉的验证 key。这是服务器正确，脚本把它报成"run id 已用尽"而不是缺陷。
