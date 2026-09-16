import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import { useSession } from './stores/session'
import './styles/base.css'

const app = createApp(App).use(router)

// 会话引导：GET /api/v1/session/ 下发 csrftoken cookie 并恢复登录态。
// 必须在首个写操作前完成，否则注册/登录等 POST 缺 X-CSRFToken 会被拒。
const session = useSession()
void session.refresh().catch(() => {
  // 网络异常：保持 unknown，页面级错误态处理（见 stores/session.ts）。
})

app.mount('#app')
