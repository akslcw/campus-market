# Campus Market API

校园二手交易平台的后端：Django 5.2 LTS + DRF，ASGI 由 daphne 提供。
本文件是**后端的操作手册**——怎么起、怎么测、配置在哪、坏了怎么查。
面向接口的契约在 [`../docs/API_IMPLEMENTATION_V1.md`](../docs/API_IMPLEMENTATION_V1.md)，
运行期脚本（依赖服务、隔离 E2E 环境）在 [`../ops/README.md`](../ops/README.md)。

[![Built with Cookiecutter Django](https://img.shields.io/badge/built%20with-Cookiecutter%20Django-ff69b4.svg?logo=cookiecutter)](https://github.com/cookiecutter/cookiecutter-django/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

---

## 1. 来源与许可（provenance）

| 项 | 值 |
| --- | --- |
| 生成器 | [cookiecutter-django](https://github.com/cookiecutter/cookiecutter-django/) |
| 生成器许可 | BSD-3-Clause |
| 本仓库代码 | `pyproject.toml` 声明 `license = { text = "Not open source" }`；生成后的代码归本仓库所有 |
| **生成时使用的 tag 与选项** | **未记录，无法从产物还原** |

**关于"未知的模板 SHA"，如实说明：** 本树里**没有任何**生成凭据——`pyproject.toml`
无 cookiecutter 字段，`README`/提交历史里也没有 tag 或选项记录，`api/` 在本仓库中
尚未纳入版本控制，因此无从追溯。**这里不填一个猜测的 tag。**

需要区分两份不同的记录：

* [`../docs/OPEN_SOURCE_ASSESSMENT.md`](../docs/OPEN_SOURCE_ASSESSMENT.md) 里的
  `2026.03.01`（SHA `39fba6cd21ee6e26e3e1f7fcc8dd2c50146f6cc6`）是**上游标签的核实结果**——
  用来确认许可（BSD-3-Clause）与模板固定版本（`django==5.2.11`）的**参照**，
  **不是**本树"由它生成"的证据。
* 本树实际固定的是 `django>=5.2.17,<5.3` 等一组更晚的补丁版本，已按第八节逐项复核并更新。

因此可以被证实的是**选项的后果**，不是选项本身：例如生成的树里没有 `compose/`
目录（模板的 Dockerfile 所在），`api/.dockerignore` 虽然写了但当前没有任何 Dockerfile
会用到它。若需要补记真实来源，须由用户/Codex 提供生成时的 tag 与选项；**不要自行推断**。

> 上一批（`docs/BACKEND_LONG_TASK_REPORT.md` §7.1）已把这一项列为待裁决；本批维持
> "来源不可考、仅代码可考"的结论，并在此显式标注，不再留白。

---

## 2. 快速启动

依赖服务是 PostgreSQL / Valkey / Mailpit 三个容器，由仓库根的 `compose.dev.yml`
提供，包装脚本在 `ops/`：

```bash
# 1) 依赖服务（一次性）
cd /home/akslcw/Projects/campus-market
./ops/dev-services.sh up          # 等价于 docker compose -f compose.dev.yml up -d

# 2) 依赖 + 迁移 + 自检
cd api
uv sync --locked                  # 严格按 uv.lock 安装
DJANGO_SETTINGS_MODULE=config.settings.local uv run python manage.py migrate
DJANGO_SETTINGS_MODULE=config.settings.local uv run python manage.py check

# 3) 起后端（本项目唯一的 ASGI 服务器是 daphne）
DJANGO_SETTINGS_MODULE=config.settings.local \
  uv run daphne -b 127.0.0.1 -p 8000 config.asgi:application
```

**daphne 没有自动重载。** 改了代码要手动重启进程；只有 `daphne` 是受支持的服务器，
`runserver`/gunicorn/uvicorn 都不在依赖里（P02 决策：每个角色只有一个服务器）。

`api/.env` 已存在且默认被读取（见 §4）。没有它时把 `.env.example` 复制一份即可。

### 端口

| 服务 | 本机地址 | 用途 |
| --- | --- | --- |
| PostgreSQL 18 | `127.0.0.1:55432` | `DATABASE_URL`，库名 `campus_market_dev` |
| Valkey 8 | `127.0.0.1:56379` | `REDIS_URL`（broker）/ `REDIS_CACHE_URL`；**测试用 `/9`** |
| Mailpit SMTP | `127.0.0.1:51025` | `EMAIL_PORT` |
| Mailpit UI | <http://127.0.0.1:58025> | 看捕获到的邮件，验证链接在这里取 |
| 后端 | `http://127.0.0.1:8000` | 开发；E2E 后端同时跑在 8001 |

所有端口只绑 `127.0.0.1`。Compose 项目名是 `campus-market-dev`，与仓库根遗留的
`compose.yml`（旧 MySQL/nginx 栈）**不共享项目名、端口或数据卷**。

---

## 3. 测试

```bash
cd api
uv run pytest -q                  # 全部；默认 --ds=config.settings.test --reuse-db
uv run pytest campus_market_api/core/tests/test_permission_matrix.py -q
uv run pytest -q --create-db      # 迁移变了、或测试库状态可疑时
```

**测试不是 mock 环境**，这是有意为之，也是跑之前必须先 `./ops/dev-services.sh up` 的原因：

* 真实 PostgreSQL——本领域依赖行级锁（`FOR SHARE`）与部分唯一索引，SQLite 无法复现，
  所以**没有** SQLite 回退；
* 真实 Valkey——限流计数与 TOTP 重放标记存在里面，用 `/9` 库以免冲掉开发缓存；
* 邮件默认在内存里捕获，但 `campus_market_api/core/tests/test_mail_transport.py`
  会把 backend 覆写回 SMTP 断言**真实投递**，因此 **Mailpit 必须起着**（51025）。

`--reuse-db` 是默认值：测试库跨次复用，跑得快，但**模型改动后可能报 schema 不匹配**，
那时加 `--create-db` 重建一次。

### 与 CI 一致的门禁命令

CI 就在仓库根 [`.github/workflows/backend.yml`](../.github/workflows/backend.yml)，
它跑的每一步都可以在本地原样执行：

```bash
cd api
uv run ruff check .                       # 静态检查
uv run ruff format --check .              # 格式
uv run python manage.py check             # Django 自检
uv run python manage.py makemigrations --check --dry-run   # 迁移漂移
uv run pytest -q
../ops/check-parity.sh                    # CI 的镜像/解释器版本与 compose.dev.yml 是否一致
```

`check-parity.sh` 断言 CI 的容器镜像与 `compose.dev.yml` **逐字节相同（含 digest）**、
且解释器版本只从 `api/.python-version` 读。改了其中一个文件而没改另一个，它会直接失败——
**修错的那个文件，不要放宽这个检查。**

### 隔离的真实 E2E 环境

浏览器联调**不共用开发栈**：独立 Compose 项目、独立卷、独立端口，后端跑在 8001。
启动、run-id 数据隔离约定、清理命令见 [`../ops/README.md`](../ops/README.md)，
完整流程见 [`../docs/BACKEND_STAGE12_REPORT.md`](../docs/BACKEND_STAGE12_REPORT.md) §3。

---

## 4. 配置

### settings 模块

| 模块 | 谁在用 | 特点 |
| --- | --- | --- |
| `config.settings.base` | 被继承 | 所有共享配置；**不直接使用** |
| `config.settings.local` | 开发 | 读 `api/.env`；DEBUG；放宽的 CORS/CSRF |
| `config.settings.test` | pytest | 读 `api/.env`；加速的口令哈希；邮件进内存；真实 DB/Redis |
| `config.settings.e2e` | `ops/e2e-backend.sh` | **不读 `api/.env`**（读了就会把开发 DSN 拉进来），全部指向 E2E 栈 |
| `config.settings.production` | 部署 | 无默认密钥；必须由环境提供 |

`local` 与 `test` 通过 `config/settings/_env_file.py` 读 `api/.env`，**必须**
`DJANGO_READ_DOT_ENV_FILE=True`；**真实环境变量优先级更高**，CI 里就是靠这一点
（CI 没有 `.env`，所有值由 workflow 的 `env:` 提供）。

### 环境变量

样例与逐条注释在 [`./.env.example`](./.env.example)。分组：GENERAL / DATABASE /
REDIS / EMAIL / CELERY / ACCOUNTS / UPLOADS / CORS / 站点公开配置。

几个容易踩的点：

* **`UPLOAD_ROOT` 留空 ≠ 未设置。** 留空时用默认的 `api/private_uploads`；一旦设为
  空字符串，存储根会变成**进程的工作目录**，文件就落到启动目录里了。要改就写绝对路径。
* **站点公开配置（`SITE_*`）是 `GET /api/v1/config/` 的全部内容**：站点名、学校名、
  联系方式、条款、隐私、交易规则。**留空即"未配置"**，接口返回空串，由前端显示
  自己的、有明确标注的占位。本项目**不自带**任何条款、隐私声明或联系地址，
  所以**不要**在这里填占位文本——那等于发布一份没人同意过的校园政策。
  纯文本，客户端转义渲染（HTML 按字符显示）。
* **多段落文本不能写在 `.env` 里**：django-environ 没有多行值语法（带真实换行的引号值
  会被判为 `Invalid line` 并截断，`\n` 转义则原样保留两个字符）。长文本请写进进程环境
  （部署自己的 env 文件或 unit），接口会保留换行。
* **`CORS_ALLOWED_ORIGINS` 留空**：前端经代理把 `/api`、`/_allauth` 转到本服务时是同源，
  cookie 与 CSRF 都正常。只有浏览器直连本服务（跨源）时才需要填。
* **`CELERY_TASK_ALWAYS_EAGER=True`** 是本地默认，任务在调用进程内跑。要验证真实 broker
  往返就设为 `False` 并起 worker：
  `uv run celery -A config.celery_app worker --loglevel=info --concurrency=1`。

E2E 的测试辅助能力（`e2e_create_admin` / `e2e_cleanup`）由 `ALLOW_E2E_TEST_HELPERS`
开关控制，**只在 `config/settings/e2e.py` 里为 `True`**，且它们是 management command，
**不暴露到任何 HTTP 路由**；`users/tests/test_e2e_helpers.py` 会扫描整个 settings
目录守住这一点。

---

## 5. 排障

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 测试大批失败、连接被拒 | 依赖服务没起 | `./ops/dev-services.sh up`（`wait` 只等待） |
| `test_mail_transport` 失败 | Mailpit 不在 51025 | 同上；`./ops/dev-services.sh ps` 看端口 |
| 测试报 schema / 列不存在 | `--reuse-db` 复用了旧测试库，模型已改 | `uv run pytest -q --create-db` |
| 改了代码但行为没变 | daphne 无自动重载 | 重启进程（E2E 用 `./ops/e2e-backend.sh restart`） |
| `uv sync --locked` 失败 | `pyproject.toml` 与 `uv.lock` 不一致 | `uv lock`，把两个文件一起改 |
| 配置没生效 | 真实环境变量覆盖了 `.env`，或 `DJANGO_READ_DOT_ENV_FILE` 不是 `True` | `uv run python -c "from django.conf import settings; ..."` 打印实际值 |
| `check-parity.sh` 失败 | CI 与 `compose.dev.yml` 漂移 | 改错的那个文件，别放宽检查 |
| `makemigrations --check` 失败 | 模型改了没生成迁移 | `uv run python manage.py makemigrations` |
| 上传的图写到了奇怪的地方 | `UPLOAD_ROOT` 被设为空串 | 见 §4，删掉该变量或用绝对路径 |
| 收不到验证邮件 | 邮件只进 Mailpit，不发真实邮件 | 打开 <http://127.0.0.1:58025> |
| 端口被占 | 开发栈与 E2E 栈同时在跑 | 这是设计允许的（8000/8001、55432/55433…），确认没跑第三份 |

---

## 6. 工具链

| 工具 | 状态 |
| --- | --- |
| `ruff check` / `ruff format` | **门禁**，CI 与本地同一条命令。规则取舍与每条 `noqa` 的理由见 `pyproject.toml` 的注释与 [`../docs/BACKEND_STAGE12_REPORT.md`](../docs/BACKEND_STAGE12_REPORT.md) §5 |
| `pytest` | 门禁 |
| `mypy`、`djlint` | 已配置、可运行，**未进门禁**（CI 不跑） |
| `pre-commit` | **可选**，CI 不跑；首次运行需要联网克隆 hook 仓库。注意它的 `pyproject-fmt` hook 会重写 `pyproject.toml`，`djlint` 会重排模板——跑之前先看清 diff |
| Sphinx（`docs/`） | 模板自带，**可构建**（`uv run sphinx-build -b html docs docs/_build`），但本项目**不发布**文档站点；后端手册就是本文件，接口契约在 `../docs/API_IMPLEMENTATION_V1.md` |
| `utility/` | 模板自带的发行版 apt 依赖脚本。本项目用 `psycopg[binary]` 与 Pillow 的 wheel，**不需要**编译工具链；只有 `gettext`（`makemessages`）和 `libgraphviz-dev`（django-extensions）可能用得上 |
| `locale/` | `LOCALE_PATHS` 指向它，`LocaleMiddleware` 已启用。当前**没有编译出 `.mo`**，所以运行时实际不生效；要用就 `uv run python manage.py compilemessages`。`en_US` 为空目录，`fr_FR`/`pt_BR` 是模板自带的翻译，`makemessages` 可重新生成 |

### 本批删除的模板残留

`docker-compose.docs.yml`、`.readthedocs.yml`、`.github/`（`workflows/ci.yml` 与
`dependabot.yml`）四个文件已删除，**每一个都被证实无法工作**，理由与证据见
[`../docs/BACKEND_STAGE12_REPORT.md`](../docs/BACKEND_STAGE12_REPORT.md) §6。
`locale/`、`utility/`、`docs/`、`.pre-commit-config.yaml` **保留**——它们都能用，
上表说明了各自的实际状态。

---

## 7. 相关文档

| 文档 | 内容 |
| --- | --- |
| [`../docs/API_IMPLEMENTATION_V1.md`](../docs/API_IMPLEMENTATION_V1.md) | 按真实 schema 写成的接口契约（**未冻结**） |
| [`../docs/BACKEND_STAGE12_REPORT.md`](../docs/BACKEND_STAGE12_REPORT.md) | 第 12 批的完成/失败/未做、精确命令、验收入口 |
| [`../ops/README.md`](../ops/README.md) | 依赖服务与隔离 E2E 环境的启停、run-id 隔离约定 |
| [`../docs/DOMAIN_DESIGN.md`](../docs/DOMAIN_DESIGN.md) | 领域设计（v3），不变量与锁序的唯一来源 |
| [`../docs/OPEN_SOURCE_ASSESSMENT.md`](../docs/OPEN_SOURCE_ASSESSMENT.md) | 依赖许可与模板标签核实 |
