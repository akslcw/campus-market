# ops/

运行期辅助脚本。目前只有一个：开发依赖服务的启停包装。

## `dev-services.sh`

包装仓库根的 `compose.dev.yml`，把端口号和常用命令集中到一处，让新会话不必先读
compose 文件。它不做 compose 本身做不到的事。

```bash
./ops/dev-services.sh up      # 启动 Postgres / Valkey / Mailpit，并等待就绪
./ops/dev-services.sh wait    # 只等待就绪（不启动）
./ops/dev-services.sh ps      # 状态与端口
./ops/dev-services.sh logs    # 跟踪日志
./ops/dev-services.sh down    # 停止，保留数据卷
./ops/dev-services.sh wipe    # 停止并销毁数据卷（需输入 yes 确认）
```

端口可用环境变量覆盖：`CAMPUS_DEV_PG_PORT`、`CAMPUS_DEV_VALKEY_PORT`、
`CAMPUS_DEV_MAILPIT_SMTP_PORT`、`CAMPUS_DEV_MAILPIT_HTTP_PORT`。默认值见下表。

| 服务 | 地址 | 用途 |
| --- | --- | --- |
| PostgreSQL 18 | `127.0.0.1:55432` | `DATABASE_URL` |
| Valkey 8 | `127.0.0.1:56379` | `REDIS_URL` / `REDIS_CACHE_URL`；测试用 `/9` |
| Mailpit SMTP | `127.0.0.1:51025` | `EMAIL_PORT` |
| Mailpit UI | <http://127.0.0.1:58025> | 查看捕获的邮件 |

**为什么单独一个 Compose 项目。** `compose.dev.yml` 的 project name 是
`campus-market-dev`，与仓库根遗留的 `compose.yml`（旧的 MySQL/nginx 栈）完全隔离：
不同项目名、不同端口、不同数据卷，因此 `down -v` 不可能碰到旧环境的数据。所有端口都
绑定在 `127.0.0.1`，不监听公网。

**为什么不用 `nc`/`ss`。** 就绪检测用 bash 内建的 `/dev/tcp`，避免额外依赖；CI 里也用
同样的方式轮询 Mailpit。

完整的启动、测试与验收命令见
[`docs/BACKEND_LONG_TASK_REPORT.md`](../docs/BACKEND_LONG_TASK_REPORT.md)。

## `e2e-backend.sh` 与 `compose.e2e.yml`（隔离的真实 E2E 环境）

浏览器端真实联调**不共用开发栈**，而是用一套一次性环境：独立 Compose 项目
（`campus-market-e2e`）、独立数据卷、独立端口、独立数据库与缓存。原因很直接：
E2E 跑完必须能“无脑”清掉自己的数据，而共用开发库的清理只能靠“小心写查询”；把边界做成
结构性的（不同项目名、不同卷），`down -v` 就不可能碰到开发数据，即使清理逻辑写错了也不会。

Django 进程不是 compose 服务，而是由 `ops/e2e-backend.sh` 在
`DJANGO_SETTINGS_MODULE=config.settings.e2e` 下拉起，监听 `127.0.0.1:8001`，因此**E2E
后端与开发后端可以同时运行**，互不遮蔽。

```bash
./ops/e2e-backend.sh up        # 起 Postgres / Valkey / Mailpit 并等待就绪
./ops/e2e-backend.sh start     # up + migrate + collectstatic + 后台 daphne(8001)
./ops/e2e-backend.sh stop      # 只停后端，容器保留
./ops/e2e-backend.sh restart   # daphne 没有自动重载，改后端代码后用它
./ops/e2e-backend.sh serve     # 前台运行 daphne（人工观察用）
./ops/e2e-backend.sh status    # 容器 / 端口 / 后端健康 / 当前 e2e 账号数
./ops/e2e-backend.sh reset     # 销毁 E2E 数据并重新起一套干净的
./ops/e2e-backend.sh down      # 停后端 + 停容器（保留数据卷）
./ops/e2e-backend.sh wipe      # 停后端 + 删数据卷与临时目录（需输入 yes）
./ops/e2e-backend.sh env       # 打印该栈的环境变量（口令以占位符显示）
```

| 服务 | 地址 | 说明 |
| --- | --- | --- |
| 后端 | `http://127.0.0.1:8001` | `config.settings.e2e`；开发后端仍是 8000 |
| PostgreSQL 18 | `127.0.0.1:55433` | 库名 `campus_market_e2e` |
| Valkey 8 | `127.0.0.1:56380` | `/0` broker，`/1` 缓存 |
| Mailpit SMTP | `127.0.0.1:51026` | `E2E_EMAIL_PORT` |
| Mailpit API | <http://127.0.0.1:58026/api/v1> | 取验证邮件正文 |
| Mailpit UI | <http://127.0.0.1:58026> | 人工查看 |
| 静态文件 / 上传 | `/tmp/campus-market-e2e/{staticfiles,uploads}` | 不写进仓库，`reset`/`wipe` 一并删除 |

### 按 run-id 隔离数据（给 E2E 用例）

同一次 E2E 运行创建的所有账号都必须带 run 前缀 `e2e-<run id>-`，这是清理能“精确删除”
的唯一依据。两个命令都只走环境变量传参（**不**用命令行参数，因为 `ps` 能看到参数，而其中
两个是口令/密钥）：

```bash
export E2E_RUN_ID="20260913t101500-8f3a"
export E2E_ADMIN_PASSWORD="<本次运行用的口令>"
export E2E_ADMIN_TOTP_SECRET="<base32；用例自己生成验证码>"   # 必填，不打印
export E2E_ADMIN_EMAIL=""        # 可选；默认 <run 前缀>ops@example.invalid

./ops/e2e-backend.sh admin       # 建/更新本 run 的运营账号（staff+superuser，已建 TOTP）
./ops/e2e-backend.sh cleanup --dry-run   # 先看会删什么
./ops/e2e-backend.sh cleanup             # 只删本 run 的账号及其数据
```

约定与保证：

* **run id 里的连字符进地址时写成下划线。** 前缀是 `e2e-<run id>-`，run id 原样使用的话
  run `a` 的前缀 `e2e-a-` 会成为 run `a-b` 账号（`e2e-a-b-…`）的前缀，清理 `a` 就会连带删掉
  `a-b` 的数据。run id 不允许含 `_`，所以把 `-` 编码成 `_` 之后，run id 段内不再有连字符、
  前缀里那个 `-` 唯一，**前缀匹配等价于 run id 相等**。于是
  `E2E_RUN_ID=20260913t101500-8f3a` 的账号是 `e2e-20260913t101500_8f3a-…@example.invalid`；
  这一条编码约定在后端 `e2e_cleanup.encode_run_id`、浏览器用例
  `tests/e2e/real/run-context.ts` 与 `ops/acceptance_e2e.py` 里是同一份。
* **只有本 run 的记录会被删。** 清理按前缀精确匹配；删除后立即重跑同样的查询断言
  “零残留”，若有任何东西幸存（受保护的关联、磁盘文件）命令会**非零退出并报出来**，而不是
  假装成功。
* **run id 大小写会被折为小写。** 邮箱地址在库里是小写、登录按精确匹配查，所以
  `E2E_RUN_ID=20260913T101500-8F3A` 与 `...t101500-8f3a` 是同一次运行。
* **`admin` 拒绝不在本 run 前缀内的邮箱地址**，否则清理就找不到它——这正是“不能留下的残留”。
* **测试辅助能力不进生产 HTTP。** 两个命令都是 management command，且被
  `ALLOW_E2E_TEST_HELPERS` 拦住；该开关只在 `config/settings/e2e.py` 里为 `True`
  （`campus_market_api/users/tests/test_e2e_helpers.py` 会扫描整个 settings 目录来守住
  这一点）。清理另外拒绝在名为 `campus_market_dev` 等共享库上运行。
* **不发真实邮件。** 该环境的 SMTP 指向本机 Mailpit；Mailpit 与 Valkey 都不落盘。

`e2e_create_admin` 会同时预置已验证邮箱并写入调用方给的 TOTP 密钥，所以用例可以完整走
“口令 → 验证码 → 后台”的真实链路；`createadmin`（生产路径）不设 TOTP，两者刻意分开。

---

## 本目录的文件

| 文件 | 作用 |
| --- | --- |
| `dev-services.sh` / `compose.dev.yml` | 开发依赖栈（PostgreSQL / Valkey / Mailpit，55432/56379/51025/58025） |
| `e2e-backend.sh` / `compose.e2e.yml` | 隔离 E2E 栈与后端（55433/56380/51026/58026，后端 8001） |
| `check-parity.sh` | 断言 CI 的镜像 digest 与解释器版本和 `compose.dev.yml` 逐项一致 |
| `acceptance_e2e.py` | **独立验收入口**：纯 HTTP 打真实 E2E 栈，42 条断言，任一不成立即非零退出 |
| `ruff.toml` | 本目录的 ruff 配置，规则选择与 `api/pyproject.toml` 逐条相同；CI 用它 lint 本目录 |

`acceptance_e2e.py` 的用法、七个环节与它断言的每一条，见
[`../docs/BACKEND_STAGE12_REPORT.md`](../docs/BACKEND_STAGE12_REPORT.md) §4；
隔离环境全貌与 run-id 约定见同文件 §3。本目录的脚本**不修改**开发栈，也不修改对方目录。
