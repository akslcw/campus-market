# 校园二手交易平台：项目阅读记录

阅读日期：2026-09-12。用途：为后续完善建立源码基线。

本文基于静态阅读。重点覆盖三端业务、路由与鉴权、请求层、数据库、AI、部署和测试；管理端通用模板组件按调用关系梳理。构建产物、字体、图片、锁文件不逐行审阅。未运行构建、数据库联调或测试，因此以下代码结论不代表运行验证通过。

## 项目结构与当前范围

| 目录 | 技术与职责 | 关键入口 |
| --- | --- | --- |
| campus-market-web | Vue 3、TypeScript、Pinia、Element Plus；移动端宽度的用户界面 | src/main.ts、src/App.vue、src/router/index.ts |
| campus-market-admin | Vue 3、Pure Admin 模板；管理员审核与用户管理 | src/main.ts、src/router/modules/admin.ts |
| campus-market-server | Java 17、Spring Boot 3.5.1、MyBatis-Plus、Sa-Token、MySQL | controller、service/impl、service/ai |
| compose.yml | MySQL、后端、Nginx 聚合部署 | 后端 docker/nginx.conf |

用户端有首页、详情、注册、登录、发布、个人中心六个页面。首页支持分类、关键词、价格排序和分页；发布支持图片上传、描述优化、联系方式；个人中心支持资料编辑和下架。

管理端当前业务路由为 `/admin/audit` 和 `/admin/users`。旧商品管理、系统设置源码仍在，但被动态页面扫描排除；欢迎页使用静态演示数字。不能把这些旧页面视为已经接通的业务功能。

数据库只有 user、category、goods、goods_image 四张表。现阶段交易依赖卖家联系方式；没有发现订单、支付、站内聊天、收藏、举报、评价的完整实现。商品没有编辑、重新上架或驳回后重新提交的业务接口。

## 核心流程

1. 注册：校验用户名和密码，BCrypt 加密；用户名去首尾空白，并处理重复用户名和数据库唯一键冲突。
2. 登录：校验密码、封禁状态，创建 Sa-Token 会话并保存角色。两端请求均直接发送原始 Authorization token。
3. 上传：登录后提交 multipart 图片，后端写入本地目录，返回 `/static/goods/日期/随机文件名`。
4. 发布：校验 DTO，读取卖家，调用 AI 内容检测，再保存商品和图片。
5. AI 检测完成且不违规：直接 APPROVED；检测违规：拒绝发布；AI 异常：保存为 PENDING，进入人工审核。
6. 商品销售状态与审核状态分离：ON_SALE / SOLD / OFF_SHELF，及 PENDING / APPROVED / REJECTED。
7. 管理员只审核 PENDING 商品。卖家只能把自己的 ON_SALE 商品改为 SOLD 或 OFF_SHELF。

## 优先问题

### 1. 商品公开访问边界不完整

`GoodsController.list` 直接绑定 GoodsQueryDTO，其中包含 sellerId 和 auditStatus。`GoodsServiceImpl.queryPage` 将“传了 sellerId”当成个人查询，取消默认销售和审核状态限制；也直接接受外部传入的审核状态。

`GoodsServiceImpl.getDetail` 只检查商品存在，没有检查审核状态、销售状态和访问者身份。游客可以查询非公开状态商品及其详情。需要将公开查询、本人查询、管理员查询的权限边界分开；详情同样应用可见性规则。

### 2. 封禁没有处理现有登录会话

`AdminController.banUser` 只更新 status；登录接口会检查封禁，但请求拦截器只检查登录，商品发布也只检查卖家存在。按当前代码，封禁前已登录用户的业务操作没有账号状态拦截。需补充旧会话的封禁验证和回归测试。

### 3. 管理端会把业务失败当成成功

后端 BusinessException 返回 HTTP 200 与非 200 的业务 code。管理端 `src/utils/http/index.ts` 仅处理 HTTP 错误，不拒绝业务错误；审核和封禁页面在 await 请求后直接提示成功。重复审核或其他业务失败可能显示“操作成功”。用户端请求层已处理业务 code，可统一两端契约。

### 4. AI 结果校验过于宽松

`AiService.checkContent` 将缺失的 violation 补为 false，并设置 reviewCompleted=true。因此返回 `{}` 等缺少关键字段的 JSON 也可能让商品自动通过。应校验审核结果结构，缺失或错误类型转人工审核。

### 5. 发布提示与真实审核状态相反

`Publish.vue` 忽略发布返回值，统一提示“AI 检测通过，正在等待管理员审核”。实际正常通过会直接上架；服务异常才进入人工审核。前端应根据 auditStatus 提示结果。

### 6. 前端请求超时早于 AI 超时

用户端 Axios 为 15 秒，后端 AI 默认连接和读取超时各为 30 秒，发布同步等待 AI。慢请求可能在浏览器已报失败后仍完成入库，用户重试有重复发布风险。需要统一超时策略、明确提交状态，并评估幂等处理。

### 7. 管理端遗留页面妨碍完整类型检查

goods-manage 引用了 api/admin.ts 不存在的 getAllGoods、takeDownGoods、AllGoods；settings 引用了不存在的资料、密码、系统配置等 API。路由扫描明确排除了这些页面，但 tsconfig 仍包含所有 src/**/*.vue，属于类型检查应清理的遗留问题。尚未实际运行 typecheck。

## 用户端体验缺口

- Home.vue 的筛选和分页只保存在 ref 中，没有 README 所述 URL query 恢复；从详情返回会重新初始化。
- App.vue 的发布登录抽屉将 redirect 设为当前页，登录后不会回到用户原本想打开的发布页。
- Profile.vue 的后台入口仍提示“敬请期待”，没有跳转已有管理端。
- API 层有标记 SOLD 方法，个人中心没有对应按钮。
- 接口有 auditRemark，但用户端页面没有显示驳回原因。
- 注册用户名占位提示写 4–16 位，实际校验 3–20 位；前端没有同步后端密码 8–32 位限制。
- 上传限制前端 5MB、后端 10MB，提示和规则尚未统一。
- useAuthAction 未使用，且其注入的 triggerLogin 没有被 App.vue provide；useAnimations 也未被业务页面引用。

## 其他后端与部署注意点

- 上传只依据客户端 Content-Type 判断 image/，扩展名来自原始文件名，未校验真实文件内容或限制扩展名。
- 分类名称直接信任发布请求，没有验证分类存在或名称与 ID 一致。
- 分页无最大 size，部分字符串与原价缺少长度、数值校验。
- 商品分页逐条读取封面，存在 N+1 查询；AI 调用放在发布事务内，慢调用会延长事务。
- 浏览量更新是同步调用；发布后调用详情转换也会增加浏览量。源码注释中的“异步”不准确。
- 管理端退出只清除前端状态，没有调用后端退出接口。
- 根 compose 是正确部署入口；后端子目录 compose 的 admin-dist 使用旧目录路径。
- Nginx 镜像直接复制已提交 dist；更新源码后需要重建前端产物再部署。
- docs/api.md、goods-module-implementation.md、openapi-goods.json 中存在旧审核流程、旧接口和待实现标记，应以控制器和服务实现为准。
- application.yml 提供了公开的 JWT_SECRET_KEY 默认值；仓库中未发现显式 StpLogicJwt 配置，实际 token 模式及签名密钥是否生效需要运行核实，不能仅凭 token-style 配置认定能伪造 JWT。
- 管理员角色校验存在两个来源：StpInterfaceImpl 查数据库，GoodsServiceImpl.audit 读取登录时写入的 session role。需统一角色来源，避免会话角色与数据库变动不一致。
- CORS 允许任意来源并允许凭据；上线前需要按实际前端来源收敛。该配置本身不等于已经验证了跨站攻击。
- application.yml 启用 MyBatis SQL 标准输出和业务 debug 日志，生产环境应核对日志中包含的数据。
- 封禁与解封接口没有约束目标必须为普通用户，接口行为与只展示普通用户的管理列表不一致。
- README 提及的 `/api/hello` 没有对应控制器，仅保留了鉴权排除配置。

## 测试与验证基线

- 后端：注册重复用户名 2 个用例、AI 服务 3 个用例、商品发布 3 个用例，以及 Spring 上下文加载测试。
- 管理端：登录映射、裸 token、路由、请求路径的 Vitest 测试。
- 三端 E2E：admin_flow.py 涵盖注册发布、审核、拒绝、角色限制、封禁解封，但浏览器和图片路径硬编码 Windows；同时假定正常发布后进入待审核，与现有 AI 自动通过流程不一致。
- 用户端 package.json 没有测试脚本，现有 Playwright 依赖不能代表已有自动化覆盖。
- 阅读时两端 node_modules 与后端 target 均不存在，PATH 中没有 java/mvn。未安装依赖或启动服务，未执行构建和测试。

建议后续顺序：先修权限边界、业务错误处理和 AI 结果校验；再统一发布与审核体验、补齐回归验证；最后按产品目标扩展商品编辑、重新上架、收藏或其他业务。

## 协作复核

通过当前 Herdr workspace 的 Claude 进行了后端静态复核，核心发现一致；对其未验证的 JWT 利用链、上传利用链等结论未当作已复现问题。

OpenCode 原模型额度耗尽后，按用户要求改用当前终端中的本地 Ollama `qwen3:8b`。向它提供业务错误处理、公开商品查询、AI 结果解析三个真实代码片段做有限复核；它没有直接访问或通读仓库。其建议经主代理校正：HTTP 200 包装业务错误并非单独的缺陷，问题在前后端处理不一致；游客默认列表有审核过滤，绕过发生于外部传入审核状态或 sellerId；AI 缺失字段应视为审核未完成并交人工，而非判定实际违规。
