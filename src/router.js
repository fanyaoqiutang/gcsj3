// =======================================================
// 【路由配置 · 4 个页面 · 严格对齐总体设计文档】
// 页面 1：/                 首页 · 地图总览
// 页面 2：/point-plan       单点路径规划（两点寻路）
// 页面 3：/multi-spot-plan  多景点游览规划（TSP 多点串联，无 Day 分组）
// 页面 4：/dev-performance   开发者性能测试（调试开关守卫）
// =======================================================

import { createRouter, createWebHashHistory } from 'vue-router'
import { reactive } from 'vue'

// ========== 全局路由进度条状态（App.vue 渲染 DOM） ==========
export const routerProgress = reactive({
  show: false,
  percent: 0,
  stampOpacity: 0,
  scaleEnabled: true   // 降级开关：false=仅淡入淡出，关闭缩放
})
let _timer = null
let _navigating = false

function _start() {
  if (_navigating) return  // 防抖锁：快速连点只响应第一次
  _navigating = true
  routerProgress.show = true
  routerProgress.percent = 0
  routerProgress.stampOpacity = 1
  clearInterval(_timer)
  // 模拟平滑进度：40ms 递增到 ~90%，等待 afterEach 补满
  _timer = setInterval(() => {
    if (routerProgress.percent < 90) {
      routerProgress.percent += Math.random() * 6 + 2
      if (routerProgress.percent > 90) routerProgress.percent = 90
    }
  }, 40)
}
function _done() {
  clearInterval(_timer)
  routerProgress.percent = 100
  // 补满后停留 200ms，整体淡出
  setTimeout(() => {
    routerProgress.show = false
    routerProgress.stampOpacity = 0
    setTimeout(() => {
      routerProgress.percent = 0
      _navigating = false
    }, 320)  // 等 CSS transition 完成
  }, 200)
}

const routes = [
  { path: '/',                name: 'home',         component: () => import('@/views/HomePage.vue'),             meta: { title: '首页 · 地图总览' } },
  { path: '/point-plan',      name: 'pointPlan',    component: () => import('@/views/PointPlanPage.vue'),       meta: { title: '单点路径规划' } },
  { path: '/multi-spot-plan', name: 'multiSpotPlan', component: () => import('@/views/MultiSpotPlanPage.vue'), meta: { title: '多景点游览规划' } },
  { path: '/dev-performance', name: 'devPerf',      component: () => import('@/views/DevPerformancePage.vue'),  meta: { title: '开发者性能测试', requiresDebug: true } }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

// 🔴 调试开关守卫 + 进度条启动
router.beforeEach(async (to, from) => {
  if (to.meta.requiresDebug) {
    const { useGlobalStore } = await import('@/store')
    const store = useGlobalStore()
    if (!store.isDebugMode) {
      console.warn('[Router] 非调试模式，隐藏开发者页面入口')
      return { path: '/' }
    }
  }
  // 只在跨路由页面跳转时触发进度条，排除相同路由
  if (to.path !== from.path) _start()
})

router.afterEach(() => {
  _done()
})

export default router