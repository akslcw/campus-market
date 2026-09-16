# 开源复用与依赖评估（P02 返工版 v2）

核验日期：**2026-09-13**。责任人：Claude / DeepSeek Flash。依据：`docs/TASKS.md` P02、`docs/REQUIREMENTS.md` 第 29 行、`docs/DESIGN_REVIEW.md` DR-01～DR-04 与总指挥裁决。

本文只做依赖评估：不含应用代码、未安装依赖、未提交 Git。全部版本、许可证与标签值均取自官方来源并在文末给出可复现命令。

标注：**[事实]** = 已在官方来源直接查到（附链接/SHA）；**[推测]** = 由事实推导、未验证；**待核验** = 无官方证据。

> **免责**：本文是工程依赖评估，**不是法律意见**，也不构成任何法律保证。义务判定以**上游 LICENSE 原文**为准（本文已逐项附链接）。常规宽松许可（MIT / BSD-3-Clause / PostgreSQL License）按原文保留声明即可，**不把法务审查设为前置条件**；仅在原文存在歧义、或涉及弱 copyleft 的分发形态（如 psycopg）时，才作为**针对性后续事项**在 `D02` 按需处理。

## 返工对照

| 评审项 | 本轮修正 |
| --- | --- |
| DR-01 | 删除"引入 Redis 8 必然非 OSI 依赖"的推论；改为准确描述 Redis 8+ 三许可（含 OSI 认可的 AGPLv3），Valkey 选择以**宽松许可偏好与运维治理**解释。见第六节。 |
| DR-02 | psycopg 的 LGPL-3.0 **移出**宽松许可清单；按上游 `LICENSE.txt` 原文描述分发义务，区别"应用代码"与"库本身"义务，不作无条件保证。见第五节。 |
| DR-03 | 删除"所有组件均覆盖 Django 5.2"的过强结论；改为**上游声明 / 缺口 / 验收条件**三列，并明确分类器不是兼容性证明。补全 django-filter、channels-redis、redis-py 许可证。见第三、四节。 |
| DR-04 | 删除"只改一行""维护成本低"表述；给出**已核实可固定的 5.2 标签及其 SHA**、该标签固定值与当前受支持补丁的逐项差异、风险与**上游安全修复由我方承担**的责任说明。见第八节。 |

---

## 一、结论摘要

1. **Python 3.13 + Django 5.2 LTS 方向维持不变**（`DESIGN_REVIEW.md` 裁决 1），补丁版本在 F01 安装时按本文来源锁定为 `5.2.17`。**[事实]** Django 5.2 官方支持 Python 3.10–3.14（3.14 自 5.2.8 加入），因此选 3.13 属**项目兼容决策**，不得再称 Django 不支持 3.14 [Django FAQ]。
2. **[事实] 剩余组件中仍有未声明支持 Python 3.14 者**：`celery 5.6.3`、`gunicorn 26.2.0`、`daphne 4.2.3` 的 PyPI 分类器均止于 3.13。**分类器只是上游声明，不等于兼容性证明**；真实安装与运行验收归 F01/F03（第四节）。
3. **采用已核实的固定标签 `2026.03.01`（SHA `39fba6cd21ee6e26e3e1f7fcc8dd2c50146f6cc6`）**，其 `django==5.2.11` [事实]。该标签的其余固定值已过时，须逐项更新到受支持补丁并做上游安全复核（第八节）。**不再主张它是"最后一个"固定 5.2 的标签**——核实中已见 2026.02.13、2026.03.01 均为 5.2.x，穷尽枚举无必要且未做。
4. **服务器/客户端组合收敛为单套**：ASGI 服务器只用 **Daphne**（Channels 官方维护），不引入 uvicorn/gunicorn 第二套；Redis 协议客户端只用 **redis-py**（`channels-redis` 与 `django-redis` 均依赖它），**不引入 valkey-py**。见第七节。
5. **Valkey 服务端保留**（BSD-3-Clause，Linux Foundation）；客户端与服务端许可证**分别**核实（第七节）。

---

## 二、许可证总览（直接依赖）

宽松许可证组（仅要求保留版权与许可声明，无 copyleft 传染）：

| 组件 | 许可证 | 官方链接 |
| --- | --- | --- |
| Django 5.2.17 | BSD-3-Clause | https://pypi.org/project/Django/5.2.17/ |
| django-allauth 65.19.3 | MIT | https://pypi.org/project/django-allauth/65.19.3/ |
| djangorestframework 3.18.1 | BSD-3-Clause | https://pypi.org/project/djangorestframework/3.18.1/ |
| channels 4.3.2 | BSD-3-Clause | https://pypi.org/project/channels/4.3.2/ |
| daphne 4.2.3 | BSD | https://pypi.org/project/daphne/4.2.3/ |
| celery 5.6.3 | BSD-3-Clause | https://pypi.org/project/celery/5.6.3/ |
| django-celery-beat 2.9.0 | BSD | https://pypi.org/project/django-celery-beat/2.9.0/ |
| redis-py 8.1.0 | MIT | https://pypi.org/project/redis/8.1.0/ |
| channels-redis 4.3.0 | BSD-3-Clause | https://pypi.org/project/channels-redis/4.3.0/ |
| django-redis 7.0.0 | BSD-3-Clause | https://pypi.org/project/django-redis/7.0.0/ |
| drf-spectacular 0.30.0 | BSD-3-Clause | https://pypi.org/project/drf-spectacular/0.30.0/ |
| django-filter 26.1 | **BSD-3-Clause**（本轮已核实上游） | https://pypi.org/project/django-filter/26.1/ |
| django-cors-headers 4.9.0 | MIT | https://pypi.org/project/django-cors-headers/4.9.0/ |
| django-environ 0.14.0 | MIT | https://pypi.org/project/django-environ/0.14.0/ |
| django-unfold 0.105.0 | MIT | https://pypi.org/project/django-unfold/0.105.0/ |
| Pillow 12.3.0 | MIT-CMU | https://pypi.org/project/Pillow/12.3.0/ |
| whitenoise 6.12.0 | MIT | https://pypi.org/project/whitenoise/6.12.0/ |
| hiredis 3.4.1 | MIT | https://pypi.org/project/hiredis/3.4.1/ |
| pytest-django 4.14.0 | BSD | https://pypi.org/project/pytest-django/4.14.0/ |
| ruff 0.16.7 | MIT | https://pypi.org/project/ruff/0.16.7/ |
| cookiecutter-django（标签 2026.03.01） | BSD-3-Clause | https://github.com/cookiecutter/cookiecutter-django/releases/tag/2026.03.01 |
| Valkey 服务端 9.1.2 | BSD-3-Clause | https://github.com/valkey-io/valkey/releases/tag/9.1.2 |
| PostgreSQL 18.6 | PostgreSQL License | https://www.postgresql.org/about/licence/ |

**弱 copyleft，单独处理**：

| 组件 | 许可证 | 官方链接 |
| --- | --- | --- |
| psycopg 3.3.5 | **LGPL-3.0-only** | https://pypi.org/project/psycopg/3.3.5/ ；上游原文 https://github.com/psycopg/psycopg/blob/master/LICENSE.txt |

**本轮已解决的待核验项**（原 v1 推迟到 D02，现按 DR-03 立即核实）：

- **django-filter 26.1**：上游 `LICENSE` 为 **BSD 三条款**文本，版权人 "Alex Gaynor and individual contributors"；含"Neither the name…may be used to endorse"条款，故为 3-Clause [事实，上游 LICENSE 原文]。
- **channels-redis 4.3.0**：上游 `LICENSE` 为 **BSD 三条款**文本，版权人 "Django Software Foundation and individual contributors" [事实，上游 LICENSE 原文]。
- **redis-py 8.1.0**：上游 `LICENSE` 为 **MIT**，"Copyright (c) 2022-2023, Redis, inc." [事实，上游 LICENSE 原文]。**注意**：客户端库与 Redis 服务端许可证是两回事——客户端 MIT，服务端见第六节。
- **psycopg**：见第五节，属弱 copyleft，不列入上表。

---

## 三、采用 / 不采用及理由

### 采用

| 候选 | 理由 |
| --- | --- |
| Django 5.2 LTS | 当前唯一 LTS，扩展支持至 **2028-04**；6.0/6.1 分别止于 2027-04 / 2027-12 [Django 下载页]。 |
| django-allauth | 邮箱注册/验证/重置内建（AUTH-01）；`mfa` 子模块提供 TOTP 与恢复码（AUTH-02）；`headless` 子模块提供无头 API。`mfa`、`headless` 与主包**同属一个 MIT 包**，不额外收费 [事实，源码目录与文档]。 |
| djangorestframework + drf-spectacular | 契约要求的分页 `{count,next,previous,results}`、HTTP 状态码、结构化错误与 D02 的 OpenAPI 产出。 |
| channels + channels-redis + **daphne** | CHAT-01/T02 需要会话认证的 WebSocket 与先入库后推送。Daphne 为 Channels 官方维护的 ASGI 服务器 [事实，Channels 文档]。 |
| celery + django-celery-beat | T05 订单到期释放、T07 通知重试需要可靠异步与定时任务。 |
| Valkey（服务端） | BSD-3-Clause、Linux Foundation 治理，宽松且无 copyleft 义务；避免再次遭遇上游许可变更。 |
| redis-py（客户端） | `channels-redis` 要求 `redis>=4.6`、`django-redis` 要求 `redis>=4.0.2` [事实，PyPI `requires_dist`]，故 redis-py 是既有依赖链的**必需**客户端。 |
| PostgreSQL 17/18 | QUALITY-01 与 G3 要求真实 PostgreSQL 验证并发；行锁与**部分唯一索引**是"一商品至多一个有效预约"的实现基础。18.6 为当前版本，EOL 2030-11；17.11 EOL 2029-11 [PostgreSQL 官方] |
| django-unfold | MIT、无付费软件版本；构建于 `django.contrib.admin`，权限仍走 Django 原生机制，便于 F06"无后台旁路"。 |
| cookiecutter-django（标签 2026.03.01） | BSD-3-Clause；提供 12-Factor 配置、Docker、CI 与 allauth 预置。**采用条件与风险见第八节。** |

### 不采用

| 候选 | 理由 |
| --- | --- |
| **valkey-py** | **[事实]** `channels-redis`、`django-redis` 的依赖声明均为 `redis`（redis-py），不依赖 valkey-py。引入它属无用途客户端，违反裁决 2。 |
| **uvicorn / uvicorn-worker** | 裁决 2 要求不引入多套 ASGI 服务器。Daphne 已覆盖 HTTP + WebSocket，保留 uvicorn 属重复。 |
| **gunicorn** | 同上：Channels 场景下 Daphne 直接服务 ASGI，gunicorn 为 WSGI 服务器，首版不需要第二套服务器进程。**[推测]** 纯 HTTP 吞吐 Daphne 可能低于 gunicorn，须由 F03/R08 实测，不预设达标。 |
| flower | 模板仅在 `use_docker=y` 时引入；首版无 Celery 可视化需求，不纳入。 |
| Redis 服务端（8.x） | 非"必然不可用"，而是**许可偏好**：8+ 需在 RSALv2/SSPLv1/AGPLv3 三者中择一，其中 AGPLv3 虽经 OSI 认可但带网络使用 copyleft 义务，RSALv2/SSPLv1 则非开源许可。详见第六节。 |
| Django 6.0 / 6.1 | 非 LTS，扩展支持至 2027-04 / 2027-12，短于 5.2 LTS 的 2028-04 [Django 下载页]。 |
| Django Ninja | 契约的 DRF 风格分页与 drf-spectacular OpenAPI 产出更直接；模板对该项为二选一。**[推测]** |
| 第三方聊天/IM、dj-rest-auth 类封装 | 与会话认证、去重、未读游标、私有附件审计深度耦合，外部组件难以满足；allauth `headless` 已提供所需账号端点。**[推测]** |
| Unfold Studio / 支持包 | 属付费服务（咨询、支持包、模板），非软件许可；本轮无采购预算，交付包不依赖。 |
| SQLite | 无法证明并发预约与行锁语义；G3 已明确禁止。 |

---

## 四、兼容性：上游声明 / 缺口 / 验收条件（DR-03 修正）

**方法说明**：下表区分**两个不同信号**，不可混用：

- **`requires_python`（硬约束）**：安装器据此判定能否安装；不满足则**装不上**。
- **分类器（自述支持）**：维护者声明的支持范围，是**建议性**的；未声明**不等于**不能运行，声明了也**不等于**已验证。

**分类器不构成兼容性证明**，`requires_python` 也不构成运行保证（可安装 ≠ 可用）。**本表不做任何"均兼容"的整体结论。**

| 组件 | `requires_python`（硬约束） | Python 分类器（自述支持） | Django 分类器 | 缺口 / 备注 |
| --- | --- | --- | --- | --- |
| Django 5.2.17 | `>=3.10` | 3.10–3.14 | — | 基准 |
| django-allauth 65.19.3 | `>=3.10` | 3.10–3.14 | 4.2/5.0/5.1/**5.2**/6.0/6.1 | 无缺口 |
| djangorestframework 3.18.1 | `>=3.10` | 3.10–3.14 | **5.2**/6.0/6.1 | 无缺口 |
| channels 4.3.2 | `>=3.9` | 3.9–3.14 | 4.2/5.1/**5.2**/6.0 | 无缺口 |
| channels-redis 4.3.0 | `>=3.9` | **无分类器** | **无分类器** | **两个信号都缺**；依赖 `channels>=4.2.2`、`redis>=4.6`；须实测 |
| daphne 4.2.3 | `>=3.9` | 3.9, 3.11–**3.13** | 无分类器 | 分类器**未声明 3.14** |
| celery 5.6.3 | `>=3.9` | 3.9–**3.13** | 无分类器 | 分类器**未声明 3.14** |
| django-celery-beat 2.9.0 | `>=3.8` | 3.8–3.14 | 3.2/4.1/4.2/5.0/5.1/**5.2**/6.0 | 无缺口 |
| django-redis 7.0.0 | `>=3.10` | 3.10–3.14 | **5.2**/6.0 | `requires_dist` 约束 `Django<7.0,>=5.2`，与 5.2 一致 |
| **redis-py 8.1.0** | `>=3.10` | **3.10–3.14** | 无分类器 | **分类器含 3.14**（v2 曾误记为 3.9–3.13）；Django 无关 |
| psycopg 3.3.5 | `>=3.10` | 3.10–3.14 | 无分类器 | Django 无关；经 `django.db.backends.postgresql` 使用 |
| drf-spectacular 0.30.0 | `>=3.8` | 3.6–3.14 | 2.2–**5.2**/6.0 | 无缺口 |
| django-filter 26.1 | `>=3.10` | 3.10–3.14 | **5.2**/6.0/6.1 | 无缺口 |
| django-cors-headers 4.9.0 | `>=3.9` | 3.9–3.14 | 4.2/5.0/5.1/**5.2**/6.0 | 分类器未列 6.1，不影响 5.2 |
| django-environ 0.14.0 | `>=3.9,<4` | 3.9–3.14 | 2.2–**5.2**/6.0 | 无缺口 |
| django-unfold 0.105.0 | `>=3.12,<4.0` | 3.12–3.14 | **5.2**/6.0/6.1 | 无缺口 |
| Pillow 12.3.0 | `>=3.10` | 3.10–3.14 | 无分类器 | Django 无关 |
| whitenoise 6.12.0 | `>=3.10` | 3.10–3.14 | 4.2–**5.2**/6.0 | 无缺口 |
| cookiecutter-django 2026.03.01 | — | — | — | 模板固定 `django==5.2.11`；生成后为自有代码，非运行依赖 |

**[事实] 已知真实缺口汇总**：`celery`、`daphne` 的**分类器**止于 3.13，**未声明** Python 3.14；`channels-redis` **两个信号都缺**（无分类器，仅有 `requires_python >=3.9`）。其余组件（**含 redis-py**）分类器均含 3.14。**因此本表不能推出"全部组件均兼容 Django 5.2 于 Python 3.13"的结论。**

**安装与集成验收条件（归 F01 / F03，本文不代替）**：

1. `uv sync` 在 Python 3.13 下解析并安装全部依赖成功（F01）。
2. `python manage.py check --deploy` 与迁移在真实 PostgreSQL 上通过（F01/F03）。
3. `channels-redis` 对 **Valkey 服务端**的实测连通：真实 Compose 环境跑通 Channels layer 与缓存读写（F03）。**待核验——不得仅凭协议兼容推断。**
4. `celery` worker 连 Valkey broker、`django-celery-beat` 落库调度实测（F03）。
5. `daphne` 同时服务 HTTP 与 WebSocket 的实测，并记录是否满足 P95 目标（F03/R08）。
6. allauth `headless` 实际端点与契约逐条比对（P05）。

---

## 五、psycopg 3 的许可证与分发义务（DR-02 修正）

**撤回 v1 的错误表述**：v1 将 LGPL 混入"均为宽松许可，只要求保留声明"，这是错误的。LGPL **不是**宽松许可。

**[事实] 上游许可证原文**（`https://github.com/psycopg/psycopg/blob/master/LICENSE.txt`，全文 165 行，核验日期 2026-09-13）为 **GNU Lesser General Public License Version 3** 完整文本，以"GNU LESSER GENERAL PUBLIC LICENSE / Version 3, 29 June 2007"开头，并明确"Incorporates the terms and conditions of version 3 of the GNU General Public License, supplemented by the additional permissions listed below"。PyPI 的 SPDX 表达式为 `LGPL-3.0-only`。

**义务描述（按许可证文本，非法律意见）**：

- LGPLv3 **以 GPLv3 条款为基础**，再附加若干额外许可。因此它带 copyleft 性质，并非"只保留声明即可"。
- 许可证区分 **"the Library"（受本许可证约束的作品）** 与 **"Application"（使用库所提供的接口、但并非基于库的作品）**。本项目属于后者：psycopg 作为**未修改的第三方依赖**被 Web 应用调用。
- 若我们**分发**该库（例如交付包含 psycopg 的容器镜像，或随交付包一起分发），则**就该库本身**通常仍需满足：随附许可证文本、提供对应源代码或书面要约、不得施加额外限制、并允许接收方以修改版本替换该库。
- 由于**不修改** psycopg 源码，且应用代码与其是分离作品而非衍生作品，copyleft **不因"未修改"而自动消失**——库自身的分发义务仍然附着于分发行为。这一点是 v1 表述最不准确之处。

**待核验**：`psycopg[binary]` / `psycopg[c]` 的分发形态（wheel 内是否捆绑 libpq、其许可证与声明文件）**尚未核实**，须在 F01 选定分发方式时确认，并在 D02 随附完整许可证清单。

**处理要求**：D02 必须为 psycopg 单列许可证条目与版权声明；若后续需要修改 psycopg 源码，必须重新评估。**本文不构成"可以安全使用"的法律保证。**

---

## 六、Valkey 与 Redis 的选型依据（DR-01 修正）

**撤回 v1 的错误推论**：v1 由"Redis 8+ 为三许可"直接推出"采用 Redis 8 必然引入非 OSI 依赖"，这是错的。

**[事实] Redis 官方许可页**（`https://redis.io/legal/licenses/`，核验日期 2026-09-13）：

| 版本 | 许可证 |
| --- | --- |
| ≤ 7.2 | BSD-3-Clause |
| 7.4 | RSALv2 或 SSPLv1 |
| **8.0 及以上** | **RSALv2 或 SSPLv1 或 AGPLv3** |

官方页面明确：**AGPLv3 是三者中唯一经 OSI 认可的开源许可**；RSALv2 与 SSPLv1 均被官方描述为"不是开源许可"。因此 Redis 8+ **提供了一个开源选项 AGPLv3**，不能笼统称其为非开源依赖。

**选 Valkey 的理由（修正后）**：

1. **宽松许可偏好**：AGPLv3 虽为开源许可，但带**网络使用 copyleft** 义务（提供对应源码等），会给本交付包带来额外合规负担；Valkey 为 **BSD-3-Clause**，无此类义务 [事实，valkey.io 与 GitHub SPDX]。
2. **许可稳定性**：Redis 的许可在 2024 年发生过变更，Valkey 由 **Linux Foundation** 托管，官方声明将保持开源 [事实，valkey.io]。
3. **运维选择**：Valkey 与 Redis 协议兼容，可直接使用现有客户端生态（`redis-py`），迁移成本低。

**服务端与客户端许可证分别核实（裁决 2 要求）**：

| 角色 | 组件 | 版本 | 许可证 | 来源 |
| --- | --- | --- | --- | --- |
| 服务端 | Valkey | 9.1.2（2026-09-01） | **BSD-3-Clause** | https://github.com/valkey-io/valkey/releases/tag/9.1.2 |
| 客户端 | redis-py | 8.1.0 | **MIT** | https://github.com/redis/redis-py/blob/master/LICENSE |

**注意**：客户端 redis-py 由 Redis, inc. 维护且为 MIT [事实]，其许可证与服务端无关；使用 redis-py 连 Valkey 服务端不涉及 Redis 服务端许可。**「redis-py 能否实际驱动 Valkey 服务端」须在 F03 真实环境验证（待核验）。**

---

## 七、服务器与客户端组合收敛（裁决 2）

**目标：不引入无用途客户端，不引入多套 ASGI 服务器。**

| 角色 | 唯一选择 | 依据 | 被删除项 |
| --- | --- | --- | --- |
| ASGI 服务器 | **Daphne 4.2.3** | Channels 文档原文："The Channels project maintains an official ASGI HTTP/WebSocket server, Daphne"；并建议"run Daphne inside either a process supervisor (systemd, supervisord) or a container orchestration system" [事实，Channels 部署文档] | `uvicorn`、`uvicorn-worker`、`gunicorn` |
| Redis 协议客户端 | **redis-py 8.1.0** | `channels-redis` requires `redis>=4.6`；`django-redis` requires `redis>=4.0.2` [事实，PyPI `requires_dist`] | `valkey-py`（全项目无引用） |
| 缓存/会话后端 | django-redis 7.0.0（基于 redis-py） | `requires_dist` 约束 `Django<7.0,>=5.2` [事实] | — |
| 键值服务端 | Valkey 9.1.2 | 见第六节 | Redis 服务端 |

**验收条件**：缓存、Celery 任务、Channels layer **三者均须连真实 Valkey 服务端测试**（裁决 2），不得以 SQLite 或内存后端代替（F03）。

---

## 八、cookiecutter-django 采用标签、差异与维护责任（DR-04 修正）

### 采用标签

**`2026.03.01`，提交 SHA `39fba6cd21ee6e26e3e1f7fcc8dd2c50146f6cc6`** [事实，`git ls-remote --tags`]。

选择依据：该标签固定 `django==5.2.11`（属 5.2 LTS 系列），且 `cookiecutter.json` 已使用 **`rest_api`** 选项名（取值 `["None","DRF","Django Ninja"]`），与当前模板一致，不需处理选项改名 [事实]。核验中另见 `2026.02.13`、`2026.03.01` 同为 5.2.x，而 `2026.03.16` 已为 `6.0.3` [事实]。**本文不主张该标签是"最后一个"固定 5.2 的标签**，未做穷尽枚举。

### 该标签固定值 vs 当前受支持补丁（逐项差异）

**[事实] 左列为标签内实测固定值；右列为本次核实的当前版本。全部右列更新均须在 F01 逐项复核上游安全公告后方可落锁。**

**用词约定**：**补丁**级别的更新（同系列第三位，如 `5.2.11 → 5.2.17`）仅含缺陷与安全修复；**次版本**与**主版本**更新可能含行为变更，**不得**等同于补丁。下表逐项标注级别——v2 曾把多个次版本/主版本更新笼统写成"同系列补丁"，此处已更正。

| 组件 | 标签 2026.03.01 固定 | 当前版本 | **级别** | 更新理由 |
| --- | --- | --- | --- | --- |
| Django | 5.2.11 | **5.2.17** | **补丁** | 5.2 LTS 同系列安全修复 |
| django-allauth | 65.14.3 | **65.19.3** | **补丁** | 同系列（65.x）修复 |
| djangorestframework | 3.16.1 | **3.18.1** | **次版本** | 需复核破坏性变更说明 |
| drf-spectacular | 0.29.0 | **0.30.0** | **次版本** | 0.x 语义下 29→30 属次版本 |
| django-environ | 0.13.0 | **0.14.0** | **次版本** | 同上 |
| django-redis | 6.0.0 | **7.0.0** | **主版本** | 主版本跃迁；`requires_dist` 约束 `Django<7.0,>=5.2` |
| redis-py | 7.2.1 | **8.1.0** | **主版本** | 主版本跃迁；满足 `channels-redis` 的 `>=4.6` |
| hiredis | 3.3.0 | **3.4.1** | **次版本** | — |
| celery | 5.6.2 | **5.6.3** | **补丁** | 同系列修复 |
| django-celery-beat | 2.9.0 | 2.9.0 | 无变化 | 已最新 |
| psycopg[c] | 3.3.3 | **3.3.5** | **补丁** | 许可证见第五节 |
| Pillow | 12.1.1 | **12.3.0** | **次版本** | 图像解码安全性相关，**优先复核** |
| whitenoise | 6.12.0 | 6.12.0 | 无变化 | 已最新 |
| django-cors-headers | 4.9.0 | 4.9.0 | 无变化 | 已最新 |
| gunicorn | 25.1.0 | — | **删除** | 改用 Daphne，见第七节 |
| uvicorn / uvicorn-worker | 0.41.0 / 0.4.0 | — | **删除** | 同上 |
| flower | 2.0.1 | — | **不纳入** | 首版无需求 |

**级别分布 [事实]**：补丁级 4 项（Django、allauth、celery、psycopg），次版本 5 项，主版本 2 项（django-redis、redis-py），无变化 3 项，删除/不纳入 4 项。**次版本与主版本项必须逐项阅读上游变更说明，不能按补丁对待。**

新增（模板不含，需自行引入）：`channels 4.3.2`、`channels-redis 4.3.0`、`daphne 4.2.3`、`django-unfold 0.105.0`、`django-filter 26.1`。**[事实] 模板不含 Channels**（`requirements/base.txt` 无 channels/daphne）。

### 实际修改面与风险（撤回 v1 的"只改一行"）

v1 称"改动点集中在一行固定值、维护成本低"，**该表述已撤回**。实际情况：

1. **依赖固定值需逐项更新**：上表右列共 11 项需变更并重新解析锁文件（模板用 `requirements/*.txt`，本项目要求 `uv` + `pyproject.toml` + `uv.lock`，属结构性改造）。
2. **新增 5 个直接依赖及其配置**：Channels 需 ASGI 配置、`routing.py`、`asgi.py`、Compose 中独立 daphne 进程；Unfold 需接入 admin 与 settings。
3. **选项名与目录差异须实测**：采用 `rest_api=DRF`、`use_celery=y`、`use_docker=y` 时生成的实际文件清单需在 F01 记录。
4. **Daphne 替代 gunicorn 的吞吐风险**：**[推测]** Daphne 纯 HTTP 吞吐可能低于 gunicorn+sync worker，是否满足 P95<500ms 须实测（F03/R08），不预设达标。

### 维护责任（明确声明）

**上游安全修复不由模板自动提供。** cookiecutter-django 是一次性生成器，生成后代码归本仓库所有，不存在"升级模板"路径；模板固定的是**旧版本**，上游不会回推。因此：

- **Django、allauth、DRF、Pillow、psycopg 等依赖的安全更新跟踪，由本项目（Claude）承担**，须在 F01 建立依赖更新与安全公告复核流程。
- 跟踪时按上文**级别**区分：补丁级可直接随安全公告推进；**次版本与主版本必须逐项阅读上游变更说明**，不能按补丁对待。
- 本项目交付包的安全状态取决于我们的更新纪律，**不取决于所选模板**。

---

## 九、当前可见的模型配置标识与工具可用性

按派单要求，只报告标识与可用性，不输出任何密钥，**不以自我身份作为证明**（`TASKS.md` 第 28 行："不以客户端名称推断模型"）。

**[事实] 配置标识**（核验日期 2026-09-13，只读 `~/.claude/settings.json` 的三个标量键）：

| 键 | 值 |
| --- | --- |
| `model` | **不存在** |
| `env.ANTHROPIC_MODEL` | `deepseek-flash` |
| `env.ANTHROPIC_DEFAULT_SONNET_MODEL` | `deepseek-flash` |

**判读**：配置层将 `ANTHROPIC_MODEL` 与 `ANTHROPIC_DEFAULT_SONNET_MODEL` 指向标识 `deepseek-flash`。**这只是配置值，不是运行时实际模型的证据**——配置与实际服务之间可能存在路由或降级。**[待核验]** 运行时实际生效模型，由 Codex 按 P07 独立验证。

**[事实] 工具可用性**（本会话实测）：文件读写、Shell、网络访问均可用（`pypi.org`、`github.com`、`docs.djangoproject.com`、`redis.io`、`valkey.io`、`postgresql.org` 均 HTTP 200）。环境侧：uv 已装并含 `cpython-3.13.15`；Docker/Compose 可用；`psql` 客户端存在但**无运行中的 PostgreSQL 服务**；**本机无 `valkey-server` 二进制**（F03 须由 Compose 拉取镜像）；Ollama 存在 `qwen3:8b`。

---

## 十、遗留问题

| 编号 | 事项 | 类型 | 处理 |
| --- | --- | --- | --- |
| C-01 | Python/Django 版本方向 | **已裁决** | Codex 裁决：Python 3.13 + Django 5.2 LTS；补丁于 F01 锁 5.2.17 |
| C-02 | `channels-redis` / `django-redis` 驱动 **Valkey 服务端**的实测兼容性 | 待核验 | F03 真实 Compose 验证，不得仅凭协议兼容推断 |
| C-03 | `celery`、`daphne` 分类器未声明 Python 3.14；`channels-redis` 无分类器 | 事实（已记录） | 由 Python 3.13 决策规避；持续跟踪上游 |
| C-04 | `psycopg[binary]`/`[c]` 的 libpq 捆绑与声明文件 | 待核验 | F01 选定分发方式时确认；D02 出清单 |
| C-05 | psycopg LGPL 分发义务的**文本核对**（含 libpq 捆绑形态） | 待核验 | **非无条件法务前置**：先确认分发形态，再按需升级处理；D02 随附许可证清单 |
| C-06 | Daphne 单服务器的吞吐是否满足 P95 目标 | 待核验 | F03/R08 实测 |
| C-07 | allauth `headless` 端点与契约逐条比对 | 待核验（P05） | P05 冻结接口时核实 |
| C-08 | 运行时实际模型与代理就绪 | 待核验（P07） | 由 Codex 独立验证 |
| C-09 | 上述 11 项依赖更新的上游安全复核 | 待办 | F01 逐项复核并记录 |

**本轮未做**：未安装依赖、未生成工程、未运行构建或测试、未修改除本文件外的任何文件、未提交 Git。所有"采用"结论均为**版本、许可证与上游声明层面**的评估，**不代表安装或运行验证通过**。

---

## 附：核验来源与可复现命令

官方来源（核验日期均为 **2026-09-13**）：

- Django 支持的 Python 版本：https://docs.djangoproject.com/en/5.2/faq/install/ （5.2 支持 3.10–3.14，3.14 自 5.2.8 加入）
- Django 版本与 LTS 周期：https://www.djangoproject.com/download/ （5.2 LTS 扩展支持至 2028-04）
- PyPI 元数据：`https://pypi.org/pypi/<包名>/json`（版本、`requires_python`、许可证、分类器、`requires_dist`）
- Channels 部署与 ASGI 服务器：https://channels.readthedocs.io/en/latest/deploying.html
- psycopg 许可证原文：https://github.com/psycopg/psycopg/blob/master/LICENSE.txt
- django-filter 许可证原文：https://github.com/carltongibson/django-filter/blob/main/LICENSE
- channels-redis 许可证原文：https://github.com/django/channels_redis/blob/main/LICENSE
- redis-py 许可证原文：https://github.com/redis/redis-py/blob/master/LICENSE
- Redis 许可政策：https://redis.io/legal/licenses/
- Valkey：https://valkey.io/ ；https://github.com/valkey-io/valkey/releases/tag/9.1.2
- PostgreSQL 许可证：https://www.postgresql.org/about/licence/
- PostgreSQL 版本支持：https://www.postgresql.org/support/versioning/ （18.6 当前，EOL 2030-11）
- Unfold：https://pypi.org/project/django-unfold/ ；https://unfoldadmin.com/support/
- cookiecutter-django 标签与固定值：https://github.com/cookiecutter/cookiecutter-django/releases/tag/2026.03.01

可复现命令（只读，不安装依赖）：

```bash
# 版本 / 许可证 / 分类器 / 依赖声明
python3 -c "import json,urllib.request; i=json.load(urllib.request.urlopen('https://pypi.org/pypi/Django/5.2.17/json'))['info']; print(i['requires_python'], i.get('license_expression'))"
python3 -c "import json,urllib.request; i=json.load(urllib.request.urlopen('https://pypi.org/pypi/channels-redis/json'))['info']; print(i['requires_dist'])"

# 模板标签固定值（SHA 与 base.txt）
git ls-remote --tags --refs https://github.com/cookiecutter/cookiecutter-django.git | grep 'refs/tags/2026.03.01$'
curl -s "https://raw.githubusercontent.com/cookiecutter/cookiecutter-django/2026.03.01/%7B%7Bcookiecutter.project_slug%7D%7D/requirements/base.txt"

# 上游许可证原文
curl -s https://raw.githubusercontent.com/psycopg/psycopg/master/LICENSE.txt | head -20
curl -s https://raw.githubusercontent.com/django/channels_redis/main/LICENSE
curl -s https://raw.githubusercontent.com/redis/redis-py/master/LICENSE | head -5

# PostgreSQL 受支持版本
curl -s https://www.postgresql.org/versions.json | python3 -c "import sys,json; [print(v['major']+'.'+v['latestMinor'], v.get('eolDate')) for v in json.load(sys.stdin) if v.get('supported')]"
```
