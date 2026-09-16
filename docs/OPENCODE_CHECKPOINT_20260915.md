# OpenCode 进度快照

记录时间：2026-09-15 19:54（Asia/Tokyo）。用户要求“先读取并记录”；本轮未派新任务、未运行测试、未修改实现、未中断/重开会话。

## 当前位置

- Herdr：w4:pB，OpenCode，模型界面 v4.1 aioliyun；读取时状态 idle。
- 工作：S3-01 聊天第二轮返工，依据 PHASE3_CHAT_ACCEPTANCE.md 最后一节；尚未进入订单批次。
- 最近窗口停在 chat.spec.ts 的历史分页更名与卖家图片接收测试编辑，未见本轮最终交付摘要。idle 不等于任务全部完成。

## 工作区已看到的改动（不代表验证通过）

- MessageDetailView.vue 已修改共享令牌逻辑，增加 pendingHigh 高水位、身份/会话清理与路由 watch。
- core/outbox.py 已把 next_attempt_at 到期条件放在 limit 前；test_outbox.py 新增退避事件不遮挡到期事件的回归。
- 原“离线积累”用例已更名为真实含义的“历史分页”。
- chat.spec.ts 增加真正 setOffline(true/false)、对端 HTTP 发送51条、恢复后不刷新自动补齐52条的场景。
- 图片场景已增加 seller 浏览器上下文和在线接收相关步骤。
- test_consumers.py 新增退出信号关闭旧连接的测试。

## 仍需继续/核实

- 新增代码与测试的本轮运行结果尚未看到，不能沿用上一轮559/40/32/5的数字证明本轮通过。
- PHASE3_CHAT_REPORT.md 仍保留上一轮5例与旧“离线积累”表述，未更新为本轮最终报告。
- logout 新测试虽有“Real HTTP logout”注释，实际调用 user_logged_out.send，未发真实 HTTP 登出请求。记录为待完成的证据缺口，下次续做必须处理。
- 标题可见、在途最后提示不丢、换号迟到回包与图片接收成功等，需在本轮报告明确列对应证据。
- WebKit、远端CI、真机Safari仍未验证；聊天未放行，订单未派发。

## 续接入口

先读本文件、PHASE3_CHAT_ACCEPTANCE.md 第二轮验收、实际未完成编辑，再读取 OpenCode 当前状态。只续做剩余项，不从头重做或重跑全部已接受测试。当前快照只是进度保存，不是验收结论。
