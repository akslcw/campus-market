import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { useSession } from '@/stores/session'

declare module 'vue-router' {
  interface RouteMeta {
    requiresAuth?: boolean
    requiresVerified?: boolean
    title?: string
  }
}

const routes: RouteRecordRaw[] = [
  { path: '/', name: 'home', component: () => import('@/views/HomeView.vue'), meta: { title: '首页' } },
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { title: '登录' } },
  { path: '/register', name: 'register', component: () => import('@/views/RegisterView.vue'), meta: { title: '注册' } },
  { path: '/verify-email', name: 'verify-email', component: () => import('@/views/VerifyEmailView.vue'), meta: { title: '验证邮箱' } },
  { path: '/forgot-password', name: 'forgot-password', component: () => import('@/views/ForgotPasswordView.vue'), meta: { title: '忘记密码' } },
  { path: '/reset-password', name: 'reset-password', component: () => import('@/views/ResetPasswordView.vue'), meta: { title: '重置密码' } },
  { path: '/goods/:id', name: 'listing-detail', component: () => import('@/views/ListingDetailView.vue'), meta: { title: '商品详情' } },
  { path: '/publish', name: 'publish', component: () => import('@/views/PublishView.vue'), meta: { requiresAuth: true, requiresVerified: true, title: '发布' } },
  { path: '/goods/:id/edit', name: 'listing-edit', component: () => import('@/views/ListingEditView.vue'), meta: { requiresAuth: true, requiresVerified: true, title: '编辑商品' } },
  // /mine 后端仅需登录（IsAuthenticated）：查看自己的商品不是交易动作。
  { path: '/mine', name: 'mine', component: () => import('@/views/MineView.vue'), meta: { requiresAuth: true, title: '我的商品' } },
  { path: '/favorites', name: 'favorites', component: () => import('@/views/FavoritesView.vue'), meta: { requiresAuth: true, title: '收藏' } },
  { path: '/messages', name: 'messages', component: () => import('@/views/MessagesView.vue'), meta: { requiresAuth: true, title: '消息' } },
  { path: '/messages/:id', name: 'message-detail', component: () => import('@/views/MessageDetailView.vue'), meta: { requiresAuth: true, title: '聊天' } },
  { path: '/orders', name: 'orders', component: () => import('@/views/OrdersPlaceholderView.vue'), meta: { requiresAuth: true, title: '订单' } },
  { path: '/orders/:id', name: 'order-detail', component: () => import('@/views/OrdersPlaceholderView.vue'), meta: { requiresAuth: true, title: '订单详情' } },
  { path: '/settings', name: 'settings', component: () => import('@/views/SettingsView.vue'), meta: { requiresAuth: true, title: '设置' } },
  { path: '/notifications', name: 'notifications', component: () => import('@/views/NotificationsPlaceholderView.vue'), meta: { requiresAuth: true, title: '通知' } },
  { path: '/terms', name: 'terms', component: () => import('@/views/TermsView.vue'), meta: { title: '交易说明' } },
  { path: '/privacy', name: 'privacy', component: () => import('@/views/PrivacyView.vue'), meta: { title: '隐私说明' } },
  { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('@/views/NotFoundView.vue'), meta: { title: '页面不存在' } },
]

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})

router.beforeEach(async (to) => {
  const session = useSession()
  const needsAuth = to.meta.requiresAuth || to.meta.requiresVerified

  if (needsAuth) {
    // 私有页面前先确认会话，避免渲染上一个账号残数据。
    // status 为 refreshing 时也必须等待在途请求，否则会把进行中的会话当成可放行。
    if (session.state.status === 'unknown' || session.state.status === 'refreshing') {
      try {
        await session.refresh()
      } catch {
        // 网络/服务异常：放行到页面，让页面展示错误态，避免卡死守卫。
        session.clear()
      }
    }
    if (session.state.status === 'unauthenticated') {
      return { path: '/login', query: { next: to.fullPath } }
    }
  }

  if (to.meta.requiresVerified && !session.canTrade.value) {
    // 未登录由上方 requiresAuth 拦截；到这里是已登录但缺验证/非 ACTIVE。
    // 引导到验证页；next 用 router state 传递，不放进 URL query。
    if (session.state.status !== 'authenticated') return true
    return { path: '/verify-email', state: { next: to.fullPath } }
  }

  return true
})

router.afterEach((to) => {
  const base = to.meta.title ? `${to.meta.title} · 校园集市` : '校园集市'
  if (typeof document !== 'undefined') document.title = base
})