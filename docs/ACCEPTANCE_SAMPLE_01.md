# 第一轮实现抽验

日期：2026-09-13。执行人：Codex，仅审查/运行验收，未修改应用或测试实现。

结论：基础检查通过，但G1账号门禁及G2商品门禁尚未通过。不能标记当前阶段全部完成。

## 独立运行结果

| 检查 | 结果 |
| --- | --- |
| 开发PostgreSQL/Valkey/Mailpit | 三者healthy，端口绑定127.0.0.1 |
| 后端uv锁环境pytest | 394 passed，172条staticfiles目录警告，15.38秒；原始输出`/tmp/campus-acceptance-backend.log` |
| Django check | 无问题 |
| makemigrations --check --dry-run | No changes detected |
| 前端npm run typecheck | 通过 |
| 前端npm run build | 通过 |
| 前端npm run test:unit | 15 passed |
| 真实前后端浏览器闭环 | 本轮未执行；现有Playwright配置启动fixture服务，不可作为真实联调证据 |

## 必须修复项

| 编号 | 严重度 | 责任 | 证据与影响 | 复验要求 |
| --- | --- | --- | --- | --- |
| QA-01 | 高 | OpenCode | `web/src/constants.ts`提交new/like_new/used，后端要求BRAND_NEW等五值。独立运行ListingWriteSerializer(partial=True, condition=new)返回invalid_choice；真实发布无法按该值通过。 | 对齐枚举，真实上传→保存→提交审核，不用fixture替代 |
| QA-02 | 高 | OpenCode，Claude配合 | apiFetch对所有非2xx抛错；submitEmailVerification/submitPasswordReset直接调用它。当前allauth配置下验证/重置成功可返回401且未登录，前端会当失败；logout也存在预期401归一问题。 | 按真实响应区分流程成功/未登录与校验错误，走Mailpit邮件完成注册验证、重置及退出 |
| QA-03 | 高 | 前后端共同 | 当前读取的HEADLESS_FRONTEND_URLS为空；前端只有/verify-email和/reset-password且只读query.key，后端报告为路径段链接。未建立可用的实际邮件回跳约定。 | 明确本地前端URL配置和token承载格式，点击真实Mailpit邮件链接可达正确页面并清理敏感URL |
| QA-04 | 高 | OpenCode | session.applySession把authenticated直接等同emailVerified=true；registerPrivateCleanup只定义无调用者注册，refresh/login不检测用户身份变更，未提供旧请求晚返回隔离。 | 读取真实验证状态；账号切换/退出与延迟响应交错测试，无前账户私有数据残留 |
| QA-05 | 中 | OpenCode | BaseDialog自研，只有Escape监听，无焦点进入、焦点约束及返回；偏离用户优先复用与既定成熟组件方案。 | 采用已核实成熟可访问组件，键盘及焦点回归 |

上述为有文件或执行证据的缺陷；源码推导的影响未伪称已完成浏览器复现。

## 当前阶段仍缺证据

G1要求真实浏览器注册→Mailpit→验证→登录→退出，以及管理员MFA流程。后端测试通过不替代跨端闭环。F07目前仅后端CI，前端构建/类型检查CI入口尚需补齐；F08的辅助工具虽有实现但需按验收标准记录，不按原开发模型分工虚构完成。

G2商品完整双用户/管理员流程受QA-01阻断；聊天、订单、完整运营与PWA仍为后续阶段，不属于本次通过项。G0/P05的最终契约记录也尚未补完，长任务授权只允许待验收实施，并未自动通过门禁。

## 模型记录

当前Herdr的OpenCode界面显示kimi-k3，完成行显示v4.1，与用户此前指定qwen3.8-max不一致；无法据此证明本批实际模型。后续派开发任务前需先恢复/核实用户指定模型，不能继续沿用报告中的Qwen身份断言。

## 修复派单

用户要求两名代理修复后，已通过Herdr分派：

- Claude：QA-02/03/04后端配合，会话增加真实验证/账号状态，邮件回跳配置与Mailpit回归，后端CI核查；独占api/ops/compose.dev.yml/backend.yml，交付BACKEND_FIX_REPORT.md。
- OpenCode：QA-01至05前端修复，真实后端浏览器闭环、组件可访问性和frontend.yml；独占web/tests/e2e及前端CI，交付FRONTEND_FIX_REPORT.md。
- OpenCode已通过模型选择菜单恢复用户指定qwen3.8-max，界面读回确认。本次调整不证明此前实现所用模型。
- 修复中不得互改代码、提交Git或发布公网；仅Mailpit测试邮件。各项完成须提供实测证据，原缺陷在独立复验前仍为未关闭。

派单后实际检查发现OpenCode请求返回`Free quota exhausted`，未执行本轮修复。未开启付费、未静默切换其他模型。为不中断修复，已明确改派Claude：完成后端后顺序接管web/、tests/e2e/、frontend.yml及FRONTEND_FIX_REPORT.md；这是本批显式文件边界借用。OpenCode本轮无并发写入。后端与前端分别出报告，全部仍待Codex独立复验。

用户随后确认OpenCode恢复可用。再次检查：OpenCode是新会话，当前界面为kimi-k3；按恢复后的当前配置重新派发前端F，并要求报告实际模型。已先向Claude撤销前端借用，仅保留后端B；两边通过BACKEND_FIX_REPORT.md共享接口/端口信息，分别写各自修复报告，不互改文件。Claude当时仍在后端base.py编辑确认界面，已确认其范围内单次编辑，未选择全局自动批准。
