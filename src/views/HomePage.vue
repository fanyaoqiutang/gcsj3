<!--
  【页面 1：首页 / 地图总览 · 严格对齐总体设计文档】
  图层（由底至上）：基础底图 → 成都地铁矢量线路 → POI 景点点位 → 动态路网仿真（红色封闭路段）
  交互：POI 点击 → 便利贴弹窗（名称/简介/图片URL/停留时长）+ 加入规划
  控件：缩放、复位、图层开关（地铁/POI/封闭仿真 独立开关）
-->
<template>
  <div class="page-home">

    <!-- ========== 地图容器（所有悬浮控件都在里面） ========== -->
    <div class="home-map-area">

      <!-- ✅ 真实 OpenLayers 地图组件（高德瓦片底图 + POI markers） -->
      <MapContainer
        ref="mapRef"
        @poi-click="onPoiClick"
      >
        <template #poi-popup>
          <PoiPopupCard
            :poi-data="currentPoi"
            :visible="!!currentPoi"
            mode="home"
            @close="closePopup"
            @join-plan="handleJoinPlan"
          >
            <!-- 🤖 AI 推荐助手（首页专属，通过 slot 传入） -->
            <div class="ai-recommend" :class="{ collapsed: aiCollapsed }">
              <div class="ai-header" @click="aiCollapsed = !aiCollapsed">
                <span class="ai-title">🤖 AI 旅游助手</span>
                <span class="ai-toggle">{{ aiCollapsed ? '▼' : '▲' }}</span>
              </div>
              <div v-show="!aiCollapsed">
                <!-- 对话输入框（仅 agent 模式） -->
                <div v-if="aiMode === 'agent'" class="ai-chat-input">
                  <input v-model="userHint" class="ai-chat-text" type="text"
                    placeholder="告诉我你的偏好，如'适合老人'、'拍照好看'..."
                    @keyup.enter="sendHint" />
                  <button class="ai-chat-send" @click="sendHint" :disabled="aiLoading">问</button>
                </div>

                <div class="ai-tabs">
                  <button class="ai-tab" :class="{ active: aiMode === 'agent' }" @click.stop="switchMode('agent')">✨ 智能</button>
                  <button class="ai-tab" :class="{ active: aiMode === 'similar' }" @click.stop="switchMode('similar')">🏷️ 同类</button>
                  <button class="ai-tab" :class="{ active: aiMode === 'nearby' }" @click.stop="switchMode('nearby')">📍 附近</button>
                </div>

                <!-- 对话历史气泡 -->
                <div v-if="chatHistory.length" class="ai-chat-log">
                  <div v-for="(m, i) in chatHistory" :key="i" class="ai-msg" :class="m.role">
                    <span v-if="m.role === 'user'" class="ai-msg-icon">🧑</span>
                    <span class="ai-msg-text">{{ m.text }}</span>
                    <span v-if="m.role === 'ai'" class="ai-msg-icon">🤖</span>
                  </div>
                </div>

                <div v-if="aiReasons.length && aiMode === 'agent' && !chatHistory.length" class="ai-reasons">
                  <span v-for="(r, i) in aiReasons" :key="i" class="ai-reason-chip">💡 {{ r }}</span>
                </div>
                <div v-if="aiLoading" class="ai-loading">⏳ AI 检索中...</div>
                <div v-else-if="aiError" class="ai-empty">{{ aiError }}</div>
                <div v-else-if="recommendList.length === 0" class="ai-empty">
                  {{ aiMode === 'agent' ? 'AI 暂无推荐' : aiMode === 'similar' ? '暂无同分类' : '附近无其他景点' }}
                </div>
                <div v-else class="ai-list">
                  <div
                    v-for="p in recommendList"
                    :key="p.id"
                    class="ai-item"
                    @click="switchToPoi(p)">
                    <span class="ai-item-icon">●</span>
                    <span class="ai-item-name">{{ p.name }}</span>
                    <span v-if="p.distanceM" class="ai-item-dist">
                      {{ p.distanceM < 1000 ? Math.round(p.distanceM) + 'm' : (p.distanceM / 1000).toFixed(1) + 'km' }}
                    </span>
                    <span v-else-if="p.type" class="ai-item-type">{{ p.type }}</span>
                  </div>
                </div>
              </div>
            </div>
          </PoiPopupCard>
        </template>
      </MapContainer>

      <!-- ========== 悬浮控件层（全部 absolute 脱离文档流） ========== -->

      <!-- ① 左上 Tab 容器：图层工具 / 景点库 / 宝藏路线 -->
      <div class="home-tab-panel sticky-card" :class="{ collapsed: sidebarCollapsed }">
        <!-- Tab 头部 -->
        <div class="home-tab-header">
          <button
            v-for="t in homeTabs"
            :key="t.key"
            class="home-tab-btn"
            :class="{ active: store.currentHomeTab === t.key }"
            @click="store.setCurrentHomeTab(t.key)"
          >{{ t.label }}</button>
        </div>

        <!-- Tab1：图层工具（GeoServer WMS 全图层开关） -->
        <div v-show="store.currentHomeTab === 'layer'" class="home-tab-body">
          <div class="layer-switch-title">🗂️ 图层开关</div>
          <label class="layer-switch-item">
            <input type="checkbox" v-model="layers.walkRoad" @change="toggleLayer('gs-walk-road', layers.walkRoad)" />
            <span>🚶 步行路网</span>
          </label>
          <label class="layer-switch-item">
            <input type="checkbox" v-model="layers.metroLine" @change="toggleLayer('gs-subway-line', layers.metroLine)" />
            <span>🚇 地铁线路</span>
          </label>
          <label class="layer-switch-item">
            <input type="checkbox" v-model="layers.metroStation" @change="toggleLayer('gs-subway-station', layers.metroStation)" />
            <span>🚉 地铁站点</span>
          </label>
          <label class="layer-switch-item">
            <input type="checkbox" v-model="layers.scenicPoint" @change="toggleLayer('gs-scenic-point', layers.scenicPoint)" />
            <span>🏛️ 景点点位（含中文标注）</span>
          </label>
          <label class="layer-switch-item">
            <input type="checkbox" v-model="layers.poi" @change="toggleLayer('poi-marker', layers.poi)" />
            <span>📍 POI 交互层（hover/点击）</span>
          </label>
        </div>

        <!-- Tab2：景点库（PoiGallery 组件：筛选 + 网格卡片 + hover 联动） -->
        <div v-show="store.currentHomeTab === 'poi'" class="home-tab-body pg-body">
          <PoiGallery :map-ref="mapRef" @poi-click="onPoiClick" />
        </div>

        <!-- Tab3：宝藏路线 -->
        <div v-show="store.currentHomeTab === 'route'" class="home-tab-body tr-body">
          <TreasureRoutes :map-ref="mapRef" />
        </div>
      </div>

      <!-- 🆕 推拉折叠按钮（和 home-tab-panel 兄弟级，独立 absolute 定位） -->
      <div class="sidebar-toggle" :class="{ collapsed: sidebarCollapsed }">
        <button
          @click="sidebarCollapsed = !sidebarCollapsed"
          :title="sidebarCollapsed ? '展开面板' : '收起面板'"
        >
          <span class="toggle-arrow">{{ sidebarCollapsed ? '▶' : '◀' }}</span>
        </button>
      </div>

      <!-- ② 复位控件（右上） -->
      <div class="map-controls">
        <button class="ctrl-btn" title="🎯 复位到成都" @click="resetView">🎯</button>
      </div>

      <!-- ③ 欢迎便利贴（右上，在缩放控件左边） -->
      <div class="home-welcome sticky-card">
        <h2>蓉城游踪</h2>
        <p class="welcome-sub">专为 Dijkstra / A* 算法对照实验设计的可视化平台。</p>
        <div class="welcome-btns">
          <router-link to="/point-plan" class="btn-primary">📍 单点规划</router-link>
          <router-link to="/multi-spot-plan" class="btn-secondary">🎯 多景点</router-link>
        </div>
        <div class="welcome-tip">💡 开启右上角「🛠️调试」进入开发者页</div>
      </div>

    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import MapContainer from '@/components/MapContainer.vue'
import PoiPopupCard from '@/components/PoiPopupCard.vue'
import TreasureRoutes from '@/components/TreasureRoutes.vue'
import PoiGallery from '@/components/PoiGallery.vue'
import { useGlobalStore } from '@/store'
import { speak, stopSpeak } from '@/utils/speech'

const router = useRouter()

// ========== TTS 播报 ==========
const ttsSpeaking = ref(false)
function toggleSpeakPoi() {
  if (ttsSpeaking.value) {
    stopSpeak(); ttsSpeaking.value = false; return
  }
  if (!currentPoi.value) return
  const p = currentPoi.value
  // ✅ 美化朗读模板：空值自动跳过，绝对不读 null/undefined
  const parts = [`欢迎来到${p.name}`]
  const t = p.type?.trim()
  if (t && !/null|undefined/i.test(t)) parts.push(`这是一处${t}`)
  const a = p.address?.trim()
  if (a && !/null|undefined/i.test(a)) parts.push(`地点位于${a}`)
  parts.push(`建议停留${p.stayDuration || 30}分钟`)
  const text = parts.join('，') + '。'
  const r = speak(text, { onEnd: () => ttsSpeaking.value = false }, { profile: 'poi' })
  if (r.ok) ttsSpeaking.value = true
}

const store = useGlobalStore()
const mapRef = ref(null)

const layers = ref({ walkRoad: true, metroLine: true, metroStation: true, scenicPoint: true, poi: true })
const currentPoi = ref(null)

// ========== 🆕 侧边栏折叠状态（localStorage 持久化） ==========
const sidebarCollapsed = ref(localStorage.getItem('home.sidebar.collapsed') === '1')
watch(sidebarCollapsed, (v) => localStorage.setItem('home.sidebar.collapsed', v ? '1' : '0'))

const homeTabs = [
  { key: 'layer', label: '🗂️ 图层工具' },
  { key: 'poi',   label: '📖 景点库' },
  { key: 'route', label: '🧭 宝藏路线' }
]

// ========== 首页初始化 ==========
onMounted(() => {
  // 让 MapContainer 进入「只响应 POI 点击」模式
  // MapContainer 默认 clickMode 是 'pick-endpoint'（拾取起终点），
  // 首页不需要拾取，只需要点 POI 弹便利贴
  mapRef.value?.setClickMode?.('click-poi')
})

// ========== POI 点击事件（Overlay 显示由 MapContainer 自动处理） ==========
function onPoiClick(poiData) {
  currentPoi.value = poiData
}
function closePopup() {
  currentPoi.value = null
  recommendList.value = []
  aiReasons.value = []
  pickReasons.value = {}
  mapRef.value?.hidePopup?.()
  mapRef.value?.clearPersistHighlight?.()
}

// ========== 🤖 AI 推荐助手 ==========
const aiMode = ref('agent')
const recommendList = ref([])
const aiReasons = ref([])
const pickReasons = ref({})
const aiLoading = ref(false)
const aiError = ref('')
const descExpanded = ref(false)
const aiCollapsed = ref(true)
const userHint = ref('')
const chatHistory = ref([])

function loadChatForPoi(poiId) {
  chatHistory.value = JSON.parse(localStorage.getItem('aiChat_' + poiId) || '[]')
}
function saveChatForPoi(poiId) {
  localStorage.setItem('aiChat_' + poiId, JSON.stringify(chatHistory.value))
}

function switchMode(mode) {
  aiMode.value = mode
  if (mode !== 'agent') chatHistory.value = []
  fetchRecommend()
}

function sendHint() {
  const hint = userHint.value.trim()
  if (!hint || aiLoading.value || !currentPoi.value) return
  chatHistory.value.push({ role: 'user', text: hint })
  userHint.value = ''
  saveChatForPoi(currentPoi.value.rawId || currentPoi.value.id)
  fetchRecommend(hint)
}

async function fetchRecommend(hint = '') {
  if (!currentPoi.value) return
  aiLoading.value = true
  aiError.value = ''
  recommendList.value = []
  aiReasons.value = []
  pickReasons.value = {}
  try {
    const poiId = currentPoi.value.rawId || currentPoi.value.id
    let url = ''
    if (aiMode.value === 'agent') {
      url = `/api/recommend/agent?id=${poiId}&hint=${encodeURIComponent(hint)}`
    } else if (aiMode.value === 'similar') {
      url = `/api/recommend/similar?id=${poiId}&limit=5`
    } else {
      url = `/api/recommend/nearby?id=${poiId}&radius=5000&limit=5`
    }
    const res = await fetch(url)
    const data = await res.json()
    if (aiMode.value === 'agent') {
      recommendList.value = data.picks || []
      aiReasons.value = data.reasons || []
      pickReasons.value = data.pickReasons || {}
      if (hint && (data.reasons?.length || data.picks?.length)) {
        const reply = data.reasons?.length
          ? data.reasons.join('；')
          : '为你找到以下推荐：'
        chatHistory.value.push({ role: 'ai', text: reply })
        saveChatForPoi(currentPoi.value.rawId || currentPoi.value.id)
      }
    } else {
      recommendList.value = Array.isArray(data) ? data : []
    }
  } catch (e) {
    aiError.value = '推荐服务暂不可用'
  } finally {
    aiLoading.value = false
  }
}

function switchToPoi(p) {
  currentPoi.value = {
    id: p.id,
    rawId: p.id,
    name: p.name,
    type: p.type,
    address: p.address,
    description: p.description,
    imageUrl: p.imageUrl,
    openTime: p.openTime,
    ticketPrice: p.ticketPrice,
    lon: p.lon,
    lat: p.lat
  }
  if (p.lon && p.lat) mapRef.value?.showPopupAt?.(p.lon, p.lat)
}

watch(currentPoi, (val) => {
  if (val) {
    loadChatForPoi(val.rawId || val.id)
    fetchRecommend()
  } else {
    chatHistory.value = []
  }
})

// ========== 图层显隐控制（MapContainer 已 defineExpose setLayerVisible） ==========
function toggleLayer(layerId, visible) {
  mapRef.value?.setLayerVisible(layerId, visible)
}

// ========== 复位视图 ==========
function resetView() {
  closePopup()
  mapRef.value?.resetView?.()
}

// ========== 🔄 刷新：清空状态 + 重置视图 + 关闭弹窗 ==========
function handleRefresh() {
  closePopup()
  store.clearEndpoints?.()
  store.clearMultiPoi?.()
  store.setCurrentHomeTab('layer')
  mapRef.value?.resetView?.()
  mapRef.value?.clearAll?.()
}

// ========== 加入规划（设为起点 + 跳转单点规划页） ==========
function handleJoinPlan() {
  if (!currentPoi.value) return
  store.setSelectedStart({
    name: currentPoi.value.name,
    lon:  currentPoi.value.lon,
    lat:  currentPoi.value.lat
  })
  closePopup()
  router.push({ path: '/point-plan' })
}
</script>

<style scoped>
/* ========== 页面容器：flex 只有 1 个直接子元素（地图） ========== */
.page-home {
  width:100%; height:100%;
  padding:16px;  /* 外边距，让地图有呼吸空间 */
}

/* ========== 地图容器：占满，position:relative 作为所有悬浮控件的定位基准 ========== */
.home-map-area {
  width:100%; height:100%;
  background:var(--color-card);
  border:1px solid var(--color-border);
  border-radius:var(--radius-card);
  position:relative;   /* ✅ 所有悬浮控件的定位参照 */
  overflow:hidden;
}

/* 占位内容（后续被 MapContainer 替换） */
.map-placeholder { width:100%; height:100%; }

/* =======================================================
   悬浮控件层（全部 position:absolute，脱离文档流）
   z-index 层级：图层开关(5) < 缩放控件(6) < 欢迎卡片(10) < POI弹窗(20)
   ======================================================= */

/* ① Tab 容器 —— 地图左上（替换原 .layer-switch-panel） */
.home-tab-panel {
  position:absolute; top:12px; left:12px; bottom:12px;
  width:210px;
  font-size:12px;
  z-index:5;
  user-select:none;
  padding:0;
  display:flex; flex-direction:column; min-height:0;
  transition: transform 0.3s cubic-bezier(0.4,0,0.2,1);
}
/* 🆕 收起：向左滑出视口（自身 100% + 左边距 12px + 2px 间隙） */
.home-tab-panel.collapsed {
  transform: translateX(calc(-100% - 14px));
}

/* 🆕 推拉按钮 —— 和 panel 兄弟级，独立 absolute 定位 */
.sidebar-toggle {
  position:absolute;
  top:50%;
  transform: translateY(-50%);
  left: 226px;  /* 12px(panel left) + 210px(panel width) + 4px gap */
  z-index:10;
  transition: left 0.3s cubic-bezier(0.4,0,0.2,1);
}
.sidebar-toggle.collapsed {
  left: 12px;  /* 收起后按钮贴回视口左边缘 */
}
.sidebar-toggle button {
  width:30px; height:30px; border-radius:50%;
  background:#fff;
  border:1px solid var(--color-border);
  cursor:pointer;
  z-index:10;
  display:flex; align-items:center; justify-content:center;
  box-shadow:0 1px 4px rgba(0,0,0,0.12);
  color:var(--color-primary); font-size:14px;
  transition: all 0.2s;
}
.sidebar-toggle-btn:hover {
  background:var(--color-tab-bg);
  box-shadow:0 2px 6px rgba(0,0,0,0.18);
}
.sidebar-toggle-btn .tip {
  position:absolute; left:-72px;
  padding:3px 8px; font-size:11px;
  background:#333; color:#fff;
  border-radius:4px;
  white-space:nowrap;
  opacity:0; pointer-events:none;
  transition:opacity 0.15s;
}
.sidebar-toggle-btn:hover .tip { opacity:0.85; }
/* 收起时按钮位置翻转 */
.home-tab-panel.collapsed .sidebar-toggle-btn {
  right:-50px;  /* 收起后按钮完全露在外面 */
}
.home-tab-header {
  display:flex; border-bottom:1px solid var(--color-border); flex-shrink:0;
}
.home-tab-btn {
  flex:1; padding:8px 4px; border:none; background:transparent;
  font-size:11px; cursor:pointer; color:#888;
  border-bottom:2px solid transparent; transition:all 0.15s;
  white-space:nowrap;
}
.home-tab-btn:hover { color:var(--color-primary); }
.home-tab-btn.active {
  color:var(--color-primary); font-weight:600;
  border-bottom-color:var(--color-primary);
  background:var(--color-tab-bg);
}
.home-tab-body { padding:12px; flex:1; min-height:0; overflow:hidden; display:flex; flex-direction:column; }
.home-tab-body.tr-body { flex:1; overflow:hidden; display:flex; padding-top:10px; }
.home-tab-body.tr-body > :deep(.tr-container) { flex:1; min-height:0; }
.home-tab-body.pg-body > :deep(.poi-gallery) { flex:1; min-height:0; display:flex; flex-direction:column; }

/* Tab1 内部：图层开关（原样式保留，类名不变） */
.layer-switch-title {
  font-weight:600; color:var(--color-primary); font-size:12px;
  margin-bottom:8px; padding-bottom:4px;
  border-bottom:1px dashed var(--color-border);
}
.layer-switch-item {
  display:flex; align-items:center; gap:6px;
  padding:3px 0; cursor:pointer; color:#555;
}
.layer-switch-item input { accent-color: var(--color-primary); }
.layer-switch-item.disabled { color:#bbb; cursor:not-allowed; }
.layer-switch-item.disabled input { cursor:not-allowed; opacity:0.5; }

/* ② 缩放/复位 —— 地图最右上 */
.map-controls {
  position:absolute; top:12px; right:12px;
  display:flex; flex-direction:column; gap:2px;
  z-index:6;
}
.ctrl-btn {
  width:32px; height:32px;
  border:1px solid var(--color-border); background:#fff;
  cursor:pointer; font-size:16px; font-weight:700;
  border-radius:2px; color:var(--color-text);
}
.ctrl-btn:hover { background:var(--color-tab-bg); }

/* ③ 欢迎便利贴 —— 右上（在缩放控件左边） */
.home-welcome {
  position:absolute; top:12px; right:56px;
  width:230px; padding:14px 16px;
  z-index:10;
}
.home-welcome h2 {
  color:var(--color-primary); font-size:16px; font-weight:700;
  margin:0 0 6px;
}
.welcome-sub {
  color:var(--color-text-sub); font-size:12px; line-height:1.6;
  margin:0 0 12px;
}
.welcome-btns { display:flex; flex-direction:column; gap:6px; margin-bottom:10px; }
.welcome-btns a { display:block; padding:8px; text-align:center; font-size:12px; text-decoration:none; border-radius:var(--radius-btn); }
.welcome-btns .btn-primary { background:var(--color-primary); color:#fff; }
.welcome-btns .btn-secondary { background:var(--color-btn-sec-bg); color:var(--color-text); border:1px solid var(--color-btn-sec-border); }
.welcome-tip {
  font-size:11px; color:#999; line-height:1.5;
  padding-top:8px; border-top:1px dashed var(--color-border);
  margin:0;
}

/* ④ POI 气泡弹窗 —— 跟随地图点位 Overlay */
.poi-popup-bubble {
  position: relative;
  width: 260px;
  padding: 12px 12px 14px;
  max-height: 480px;
  overflow-y: auto;
  animation: bubble-in 0.22s cubic-bezier(.2,.9,.3,1.2);
}
@keyframes bubble-in {
  from { opacity: 0; transform: translateY(10px) scale(0.96); }
  to   { opacity: 1; transform: translateY(0) scale(1); }
}
.popup-tail {
  position: absolute;
  bottom: -7px;
  left: 50%;
  transform: translateX(-50%);
  width: 0; height: 0;
  border-left: 7px solid transparent;
  border-right: 7px solid transparent;
  border-top: 7px solid var(--color-card, #fff);
  filter: drop-shadow(0 2px 2px rgba(0,0,0,0.12));
}
.popup-close {
  position: absolute; top: 5px; right: 6px;
  width: 22px; height: 22px; border-radius: 50%;
  border: none; background: rgba(0,0,0,0.04);
  cursor: pointer; font-size: 12px; color: #888;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.15s; z-index: 2;
}
.popup-close:hover { background: #e74c3c; color: #fff; }
.tts-btn {
  position: absolute; top: 5px; right: 32px;
  width: 22px; height: 22px; border-radius: 50%;
  border: 1px solid rgba(196,69,54,0.4);
  background: #fff; cursor: pointer; font-size: 11px;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.15s; z-index: 2;
}
.tts-btn:hover { background: var(--color-primary, #c44536); color: #fff; }
.tts-btn.speaking {
  background: var(--color-primary, #c44536); color: #fff;
  animation: tts-breathe 1.4s ease-in-out infinite;
}
@keyframes tts-breathe {
  0%,100% { transform:scale(1); }
  50%     { transform:scale(1.15); }
}
.poi-header {
  display: flex; gap: 10px; margin-bottom: 6px;
}
.poi-thumb {
  width: 64px; height: 64px; object-fit: cover;
  border-radius: 6px; flex-shrink: 0; background: #f0ebe3;
}
.poi-header-text { flex: 1; min-width: 0; padding-right: 44px; }
.poi-name {
  margin: 0 0 4px; font-size: 15px; font-weight: 700;
  color: var(--color-text, #333); line-height: 1.25;
  display: -webkit-box;
  -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden;
}
.poi-meta { display: flex; flex-wrap: wrap; gap: 3px; }
.poi-tag {
  font-size: 10px; font-weight: 600;
  color: var(--color-primary, #c44536);
  background: rgba(196,69,54,0.1); border-radius: 8px; padding: 1px 7px;
}
.poi-meta-item {
  font-size: 10px; color: #8b7355;
  background: #f5ebe0; border-radius: 6px; padding: 1px 6px;
}
.poi-addr {
  font-size: 11px; color: #7a6a54; line-height: 1.4;
  margin: 0 0 4px;
  display: -webkit-box;
  -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden;
}
.poi-desc {
  font-size: 12px; color: #555; line-height: 1.55;
  margin: 0 0 8px; cursor: pointer;
  display: -webkit-box;
  -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; transition: all 0.2s;
}
.poi-desc.expanded { -webkit-line-clamp: unset; }
.desc-toggle {
  color: var(--color-primary, #c44536);
  font-size: 11px; font-weight: 600; margin-left: 2px;
}
/* ========== AI ========== */
.ai-recommend {
  margin: 6px 0 8px;
  border: 1px dashed #e0c9a6; border-radius: 8px;
  padding: 8px 10px;
  background: linear-gradient(135deg, #fffaf0 0%, #fdf6e3 100%);
}
.ai-recommend.collapsed { padding-bottom: 6px; }
.ai-header {
  display: flex; align-items: center; justify-content: space-between;
  cursor: pointer; user-select: none;
}
.ai-title { font-size: 12px; font-weight: 700; color: #c44536; }
.ai-toggle { font-size: 10px; color: #b89968; }
.ai-tabs { display: flex; gap: 4px; margin-top: 6px; }
.ai-tab {
  flex: 1; padding: 3px 4px; font-size: 10.5px;
  border: 1px solid #e0d0b8; border-radius: 4px;
  background: #fff; color: #7a6a54;
  cursor: pointer; transition: all 0.12s;
}
.ai-tab:hover { border-color: #c44536; color: #c44536; }
.ai-tab.active { background: #c44536; color: #fff; border-color: #c44536; }
.ai-reasons { display: flex; flex-wrap: wrap; gap: 3px; margin: 5px 0; }
.ai-reason-chip {
  font-size: 10px; color: #8b7355;
  background: rgba(196,69,54,0.06);
  border-radius: 6px; padding: 1px 6px;
}
.ai-list { display: flex; flex-direction: column; gap: 2px; }
.ai-item {
  display: flex; align-items: center; gap: 5px;
  padding: 4px 6px; border-radius: 4px;
  cursor: pointer; transition: background 0.12s;
}
.ai-item:hover { background: rgba(196,69,54,0.08); }
.ai-item-icon { font-size: 8px; color: #c44536; flex-shrink: 0; }
.ai-item-name {
  flex: 1; font-size: 11.5px; color: #333;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.ai-item-dist {
  font-size: 10px; color: #c44536; font-weight: 600;
  background: rgba(196,69,54,0.1);
  padding: 0 5px; border-radius: 7px; flex-shrink: 0;
}
.ai-item-type {
  font-size: 10px; color: #8b7355;
  background: #f5ebe0; padding: 0 5px; border-radius: 7px; flex-shrink: 0;
}
.ai-loading, .ai-empty {
  font-size: 10.5px; color: #999; padding: 5px 0; text-align: center;
}
/* ===== 对话输入框 + 气泡 ===== */
.ai-chat-input {
  display: flex; gap: 4px; margin-bottom: 6px;
}
.ai-chat-text {
  flex: 1; padding: 5px 8px;
  font-size: 11px; color: #333;
  border: 1px solid #e0d0b8; border-radius: 4px;
  background: #fff;
  outline: none; transition: border-color 0.15s;
}
.ai-chat-text:focus { border-color: #c44536; }
.ai-chat-text::placeholder { color: #b89968; font-size: 10px; }
.ai-chat-send {
  padding: 5px 10px; font-size: 11px; font-weight: 600;
  border: none; border-radius: 4px;
  background: #c44536; color: #fff;
  cursor: pointer; transition: background 0.12s;
}
.ai-chat-send:hover:not(:disabled) { background: #a8382b; }
.ai-chat-send:disabled { background: #d4b896; cursor: not-allowed; }

.ai-chat-log {
  display: flex; flex-direction: column; gap: 4px; margin-bottom: 6px;
  max-height: 120px; overflow-y: auto;
}
.ai-msg {
  display: flex; align-items: flex-start; gap: 4px;
  font-size: 11px; line-height: 1.45;
}
.ai-msg.user { justify-content: flex-end; }
.ai-msg.user .ai-msg-text {
  background: #c44536; color: #fff;
  border-radius: 8px 2px 8px 8px;
}
.ai-msg.ai .ai-msg-text {
  background: #f5ebe0; color: #5a4a35;
  border-radius: 2px 8px 8px 8px;
}
.ai-msg-text {
  padding: 4px 8px; max-width: 78%;
  word-break: break-word;
}
.ai-msg-icon { font-size: 11px; flex-shrink: 0; padding-top: 2px; }

.popup-join { width: 100%; padding: 7px; font-size: 13px; margin-top: 2px; }
</style>