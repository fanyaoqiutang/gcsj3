<!--
  【应用根组件】
  只做路由出口 + 顶部导航栏
  各页面独立维护自己的左侧参数面板 + 中间地图 + 右侧视图
-->
<template>
  <div class="app-pages-wrapper">

    <!-- ========== 全局路由进度条 + 印章 ========== -->
    <Transition name="rt-fade">
      <div v-if="progress.show" class="rt-bar-wrap">
        <div class="rt-bar" :style="{ width: progress.percent + '%' }"></div>
        <!-- 印章图标：跟随进度条尾部移动 -->
        <svg
          class="rt-stamp"
          :style="{ left: progress.percent + '%', opacity: progress.stampOpacity }"
          viewBox="0 0 12 12" width="12" height="12"
        >
          <circle cx="6" cy="6" r="5.5" fill="none" stroke="#c84238" stroke-width="1"/>
          <text x="6" y="8.2" text-anchor="middle" font-size="5.5"
                font-family="serif" font-weight="700" fill="#c84238">蓉</text>
        </svg>
      </div>
    </Transition>

    <!-- ========== 顶部导航栏 ========== -->
    <nav class="top-nav">
      <div class="nav-brand">🗺️ 蓉城游踪</div>
      <div class="nav-links">
        <router-link to="/"                class="nav-link" active-class="active">🏠 首页 · 地图总览</router-link>
        <router-link to="/point-plan"      class="nav-link" active-class="active">📍 单点路径规划</router-link>
        <router-link to="/multi-spot-plan" class="nav-link" active-class="active">🎯 多景点游览</router-link>
        <router-link v-if="store.isDebugMode" to="/dev-performance" class="nav-link dev" active-class="active">🛠️ 开发者工具</router-link>
      </div>
      <div class="nav-toggles">
        <button class="nav-toggle-btn" :class="{ active: store.isDebugMode }"
          @click="store.toggleDebug()"
          :title="store.isDebugMode ? '调试模式已开启 · 显示开发者入口' : '调试模式'"
        >🛠️ 调试</button>
      </div>
    </nav>

    <!-- ========== 路由出口 ========== -->
    <main class="page-container">
      <router-view v-slot="{ Component }">
        <transition name="fade" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>

    <!-- ========== 全局可拖拽悬浮麦克风（ASR 语音指令） + TTS 设置 ========== -->
    <div
      v-if="!asrHidden"
      class="asr-float-wrap"
      :style="micStyle"
      @mousedown="onMicDragStart"
    >
      <div v-if="asrTip" class="asr-tip">{{ asrTip }}</div>
      <!-- 设置面板 -->
      <div v-if="ttsSettingsOpen" class="tts-panel" @mousedown.stop>
        <div class="tts-panel-title">🎛️ 朗读效果 <button class="tts-close" @click="ttsSettingsOpen=false">×</button></div>
        <div class="tts-row">
          <label>语速</label>
          <input type="range" min="0.5" max="1.5" step="0.05" v-model.number="ttsSettings.rate" />
          <span class="tts-val">{{ ttsSettings.rate.toFixed(2) }}</span>
        </div>
        <div class="tts-row">
          <label>音调</label>
          <input type="range" min="0.5" max="1.5" step="0.05" v-model.number="ttsSettings.pitch" />
          <span class="tts-val">{{ ttsSettings.pitch.toFixed(2) }}</span>
        </div>
        <div class="tts-row">
          <label>音量</label>
          <input type="range" min="0.3" max="1.0" step="0.05" v-model.number="ttsSettings.volume" />
          <span class="tts-val">{{ ttsSettings.volume.toFixed(2) }}</span>
        </div>
        <div class="tts-row">
          <label>语音</label>
          <select v-model="ttsSettings.voiceName" @change="saveTts(ttsSettings)">
            <option :value="null">自动选择（推荐）</option>
            <option v-for="v in zhVoices" :key="v.name" :value="v.name">{{ v.name }}</option>
          </select>
        </div>
        <div class="tts-actions">
          <button class="tts-test" @click="testSpeak">🔊 试听</button>
          <button class="tts-reset" @click="resetTts">↺ 重置</button>
        </div>
      </div>
      <!-- 麦克风按钮 -->
      <button
        class="asr-mic"
        :class="{ active: asrActive, disabled: ttsSpeaking, dragging: micDragging }"
        :title="asrActive ? '点我停止收音' : '语音指令 · 可拖动（右键或长按可移动）'"
        @click="onMicClick"
      >
        <span class="mic-icon">{{ asrActive ? '🎙️' : '🎤' }}</span>
        <span v-if="asrActive" class="mic-ring"></span>
      </button>
      <!-- 设置齿轮按钮 -->
      <button class="asr-gear" :class="{ active: ttsSettingsOpen }" title="朗读设置" @click.stop="ttsSettingsOpen = !ttsSettingsOpen">⚙️</button>
      <div v-if="asrActive && asrLive" class="asr-live">{{ asrLive }}</div>

      <!-- 手动命令输入框（ASR 网络不通降级） -->
      <div v-if="asrUnavailable" class="asr-fallback">
        <input v-model="manualCmd" @keydown="onManualCmdKey" placeholder="打开地铁 / 从宽窄到锦里" class="manual-cmd-input" />
        <button class="manual-cmd-btn" @click="tryManualCommand()">▶</button>
        <div class="manual-cmd-hint">语音识别网络不通，输入命令回车执行</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted, onUnmounted } from 'vue'
import { useGlobalStore } from '@/store'
import { useRouter, useRoute } from 'vue-router'
import { routerProgress as progress } from '@/router'
import { hasASR, hasTTS, startListen, stopListen, stopSpeak, speak, getTtsSettings, saveTtsSettings, listVoices } from '@/utils/speech'
import { parseIntents, initIntentParser } from '@/utils/intentParser'
import { mockPois } from '@/data/mockPois'
const store = useGlobalStore()

// ========== ASR 状态 ==========
const asrActive = ref(false)
const asrLive   = ref('')
const asrHidden = computed(() => !hasASR())
// 👇 ASR 网络不通时降级：显示手动命令输入框
const asrUnavailable = ref(false)
const manualCmd      = ref('')
const asrTip    = computed(() => {
  if (!hasASR()) return null
  return '💡 Chrome 支持语音指令：打开地铁图层 / 清除路线 / 地图复位'
})
const ttsSpeaking = computed(() => hasTTS() && window.speechSynthesis?.speaking)

// ========== TTS 个性化设置面板 ==========
const ttsSettingsOpen = ref(false)
const ttsSettings = reactive(getTtsSettings())
const zhVoices = computed(() => {
  try { return listVoices() } catch { return [] }
})
function saveTts(s) { saveTtsSettings(s); console.log('[TTS] 设置已保存', s) }
function testSpeak() {
  speak('你好，这是当前设置下的朗读效果试听。', {}, { profile: 'custom', ...ttsSettings })
}
function resetTts() {
  Object.assign(ttsSettings, { rate: 1.0, pitch: 1.0, volume: 1, voiceName: null })
  saveTts(ttsSettings)
}
// 设置变更实时保存
watch(() => ({ ...ttsSettings }), v => saveTts(v), { deep: true })

// ========== 麦克风拖拽 ==========
const MIC_LS_KEY = 'travelmap:micPos'
const micPos = ref(loadMicPos())   // { top, left } px
const micDragging = ref(false)
let _dragStart = null               // { startX, startY, startLeft, startTop, moved }

function loadMicPos() {
  try {
    const raw = localStorage.getItem(MIC_LS_KEY)
    const p = raw ? JSON.parse(raw) : null
    if (p && typeof p.left === 'number' && typeof p.top === 'number') return p
  } catch {}
  // 默认：右下
  return { right: 16, bottom: 16 }
}
const micStyle = computed(() => {
  const p = micPos.value
  const s = { position: 'fixed', zIndex: 999 }
  if (typeof p.left === 'number') s.left = p.left + 'px'
  if (typeof p.top  === 'number') s.top  = p.top  + 'px'
  if (typeof p.right === 'number') s.right = p.right + 'px'
  if (typeof p.bottom === 'number') s.bottom = p.bottom + 'px'
  return s
})

function onMicDragStart(e) {
  if (e.button !== 0) return
  const rect = e.currentTarget.getBoundingClientRect()
  _dragStart = {
    startX: e.clientX, startY: e.clientY,
    startLeft: rect.left, startTop: rect.top,
    moved: false
  }
  micDragging.value = true
  document.addEventListener('mousemove', onMicDragMove)
  document.addEventListener('mouseup', onMicDragEnd)
}
function onMicDragMove(e) {
  if (!_dragStart) return
  const dx = e.clientX - _dragStart.startX
  const dy = e.clientY - _dragStart.startY
  if (Math.abs(dx) > 3 || Math.abs(dy) > 3) _dragStart.moved = true
  const newLeft = _dragStart.startLeft + dx
  const newTop  = _dragStart.startTop  + dy
  micPos.value = { left: newLeft, top: newTop }
}
function onMicDragEnd() {
  document.removeEventListener('mousemove', onMicDragMove)
  document.removeEventListener('mouseup', onMicDragEnd)
  micDragging.value = false
  if (_dragStart?.moved) {
    // 夹到视口内，防止拖出屏幕
    const el = document.querySelector('.asr-float-wrap')
    if (el) {
      const r = el.getBoundingClientRect()
      const clampedLeft = Math.max(0, Math.min(r.left, window.innerWidth  - r.width))
      const clampedTop  = Math.max(0, Math.min(r.top,  window.innerHeight - r.height))
      micPos.value = { left: clampedLeft, top: clampedTop }
    }
    localStorage.setItem(MIC_LS_KEY, JSON.stringify(micPos.value))
  }
  _dragStart = null
}
function onMicClick() {
  console.log('[ASR] 👆 按钮被点击, dragging=', micDragging.value, 'moved=', _dragStart?.moved)
  if (micDragging.value || _dragStart?.moved) {
    console.warn('[ASR] 🚫 点击被拦截（检测到拖动）')
    return  // 拖动不算点击
  }
  toggleListen()
}

function toggleListen() {
  console.log('[ASR] 🔄 toggleListen() 被调用, 当前 active=', asrActive.value, ', hasASR=', hasASR())
  if (asrActive.value) {
    console.log('[ASR] ⏹️ 停止收音')
    stopListen(); asrActive.value = false; asrLive.value = ''
    return
  }
  console.log('[ASR] 🎙️ 准备启动录音…')
  stopSpeak()  // 互斥：先停 TTS
  const r = startListen({
    onPartial: (t) => { asrLive.value = t },
    // 🆕 主回调：任何 final 文本都统一 parseIntents（支持多意图）
    onFinal: (text) => {
      console.log('[ASR] 📞 onFinal:', text)
      asrLive.value = ''
      const intents = parseIntents(text)
      if (intents.length === 0) {
        speak('抱歉没听懂，试试：地图复位、从宽窄到锦里', {}, { profile: 'feedback' })
      } else {
        intents.forEach(i => handleIntent(i))
      }
      stopListen(); asrActive.value = false
    },
    onMatched: (action) => { handleCommand(action) },  // 兼容兜底
    onStatus: (msg) => {
      console.log('[ASR] 📡 onStatus:', msg)
      if (msg?.includes('网络')) asrUnavailable.value = true
      if (!msg) asrLive.value = ''
    }
  })
  console.log('[ASR] 📣 startListen 返回:', r)
  if (r.ok) {
    asrActive.value = true
    console.log('[ASR] ✅ 录音已启动')
  } else {
    asrLive.value = ''
    console.error('[ASR] ❌ 录音启动失败:', r.reason)
  }
}

// ========== 指令分发 ==========
// 图层名：语音指令里的"地铁"对应 MapContainer 里两个 WMS 图层 + 一个交互点
//   地铁线路  → gs-subway-line
//   地铁站点  → gs-subway-station
//   景点点位  → gs-scenic-point
//   POI交互层 → poi-marker
const MAP_LAYER = {
  subwayLine:    'gs-subway-line',
  subwayStation: 'gs-subway-station',
  scenicPoint:   'gs-scenic-point',
  poiMarker:     'poi-marker',
}

/** 手动输入命令 → parseIntents（和 ASR 统一入口） */
function tryManualCommand() {
  const t = manualCmd.value.trim()
  if (!t) return false
  console.log('[手动命令] 📥', t)
  const intents = parseIntents(t)
  if (intents.length > 0) {
    intents.forEach(i => handleIntent(i))
    manualCmd.value = ''
    return true
  }
  speak('抱歉没听懂，试试：打开地铁、从宽窄到锦里', {}, { profile: 'feedback' })
  return false
}
function onManualCmdKey(e) { if (e.key === 'Enter') tryManualCommand() }

/** 🧠 统一意图分发入口（6 种） */
function handleIntent(r) {
  if (!r) return speak('抱歉没听懂', {}, { profile: 'feedback' })
  const { intent, slots } = r
  console.log('[意图处理] 🎯', intent, slots)
  const bridge = window.__mapBridge
  const ok  = (m) => hasTTS() && speak(m, {}, { profile: 'feedback' })
  const warn= (m) => { console.warn(m); hasTTS() && speak(m, {}, { profile: 'feedback' }) }
  switch (intent) {
    case 'layer-control': {
      if (!bridge) return warn('地图未加载')
      const all = slots.target === 'all'
      if (slots.target === 'metro' || all) { bridge.setLayerVisible(MAP_LAYER.subwayLine, slots.action==='on'); bridge.setLayerVisible(MAP_LAYER.subwayStation, slots.action==='on') }
      if (slots.target === 'poi'   || all) { bridge.setLayerVisible(MAP_LAYER.scenicPoint, slots.action==='on'); bridge.setLayerVisible(MAP_LAYER.poiMarker, slots.action==='on') }
      ok(`好的，${slots.action==='on'?'打开':'关闭'}${all?'所有图层':slots.target==='metro'?'地铁':'景点'}`)
      break
    }
    case 'map-control': {
      if (!bridge) return warn('地图未加载')
      if (slots.action === 'reset')       { bridge.resetView(); ok('好的，地图已复位') }
      if (slots.action === 'clear-route') { bridge.clearRouteAndMarkers(); ok('好的，路线已清除') }
      break
    }
    case 'travel-mode': {
      store.setTravelMode?.(slots.mode)
      window.dispatchEvent(new CustomEvent('intent:travel-mode', { detail: slots.mode }))
      ok(slots.mode==='metro' ? '好的，切换为地铁加步行模式' : '好的，切换为纯步行模式')
      break
    }
    case 'time-budget': {
      store.setTimeBudget?.(slots.minutes)
      window.dispatchEvent(new CustomEvent('intent:time-budget', { detail: { minutes: slots.minutes } }))
      ok(`好的，设置时长上限 ${slots.minutes} 分钟`)
      break
    }
    case 'plan-route': {
      store.setSelectedStart(slots.start)
      store.setSelectedEnd(slots.end)
      console.log('[意图处理] 📍 起终点:', slots.start.name, '→', slots.end.name)
      // 🆕 地图联动
      if (bridge) {
        bridge.setEndpointMarker('start', slots.start.lon, slots.start.lat)
        bridge.setEndpointMarker('end',   slots.end.lon,   slots.end.lat)
        bridge.fitToEndpoints(slots.start, slots.end)
      }
      // 🆕 路由跳到单点规划页
      const router = useRouter(); const route = useRoute()
      if (route.path !== '/point-plan') {
        console.log('[意图处理] 🧭 路由跳转 /point-plan')
        setTimeout(() => router.push({ path: '/point-plan' }), 800)
      }
      ok(`好的，起点${slots.start.name}，终点${slots.end.name}`)
      break
    }
    case 'multi-poi': {
      store.clearMultiPoi()
      slots.pois.forEach(p => store.addMultiPoi(p))
      const names = slots.pois.map(p=>p.name).join('、')
      console.log('[意图处理] 🎯 多景点:', names, slots.ordered?'（按顺序）':'')
      // 🆕 地图联动
      if (bridge) bridge.fitToPoiList(slots.pois)
      // 🆕 路由跳到多景点页
      const router = useRouter(); const route = useRoute()
      if (route.path !== '/multi-spot-plan') {
        console.log('[意图处理] 🧭 路由跳转 /multi-spot-plan')
        setTimeout(() => router.push({ path: '/multi-spot-plan' }), 800)
      }
      ok(`好的，已添加 ${slots.pois.length} 个景点：${names}${slots.ordered?'，已按顺序排列':''}`)
      break
    }
    default: warn('抱歉还不会处理这个指令')
  }
}

/** 旧 handleCommand：固定 action 字符串兜底（speech.js matchCommand 匹配到时走） */
function handleCommand(action) {
  console.log('[兼容指令] action=', action)
  const bridge = window.__mapBridge; if (!bridge) return
  if (action === 'layer:metro:on')  { bridge.setLayerVisible(MAP_LAYER.subwayLine,true);  bridge.setLayerVisible(MAP_LAYER.subwayStation,true);  speak('好的，地铁已打开', {}, { profile: 'feedback' }) }
  if (action === 'layer:metro:off') { bridge.setLayerVisible(MAP_LAYER.subwayLine,false); bridge.setLayerVisible(MAP_LAYER.subwayStation,false); speak('好的，地铁已关闭', {}, { profile: 'feedback' }) }
  if (action === 'layer:poi:on')    { bridge.setLayerVisible(MAP_LAYER.scenicPoint,true);   bridge.setLayerVisible(MAP_LAYER.poiMarker,true);      speak('好的，景点已打开', {}, { profile: 'feedback' }) }
  if (action === 'layer:poi:off')   { bridge.setLayerVisible(MAP_LAYER.scenicPoint,false);  bridge.setLayerVisible(MAP_LAYER.poiMarker,false);     speak('好的，景点已关闭', {}, { profile: 'feedback' }) }
  if (action === 'layer:all:off')   { Object.values(MAP_LAYER).forEach(id => bridge.setLayerVisible(id,false)); speak('好的，所有图层已关闭', {}, { profile: 'feedback' }) }
  if (action === 'route:clear')     { bridge.clearRouteAndMarkers(); speak('好的，路线已清除', {}, { profile: 'feedback' }) }
  if (action === 'map:reset')       { bridge.resetView(); speak('好的，地图已复位', {}, { profile: 'feedback' }) }
}

// 提供给子组件 MapContainer 注册自己
onMounted(() => {
  window.__mapBridge = window.__mapBridge || {}
  initIntentParser(mockPois)
  console.log('[NLU] ✅ intentParser 初始化完成，POI 数量:', mockPois.length)
})

// ESC 快捷退出收音
function onKey(e) {
  if (e.key === 'Escape') {
    if (asrActive.value) { stopListen(); asrActive.value = false; asrLive.value = '' }
    // 🔴 ESC 退出选点模式（单点规划页生效）
    if (store.isSelectPointMode) store.toggleSelectPoint()
  }
}
onMounted(() => window.addEventListener('keydown', onKey))
onUnmounted(() => { window.removeEventListener('keydown', onKey); stopListen(); stopSpeak() })
</script>

<style scoped>
.top-nav {
  height: 52px; background: var(--color-card); border-bottom: 1px solid var(--color-border);
  display: flex; align-items: center; padding: 0 20px; gap: 16px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06); flex-shrink: 0;
}
.nav-brand { font-size: 16px; font-weight: 700; color: var(--color-primary); letter-spacing: 1px; white-space: nowrap; }
.nav-links { display: flex; gap: 2px; flex: 1; flex-wrap: wrap; }
.nav-link {
  padding: 6px 12px; border-radius: var(--radius-btn); font-size: 12px;
  color: var(--color-text-sub); text-decoration: none; transition: all 0.15s;
}
.nav-link:hover { background: var(--color-btn-sec-bg); color: var(--color-text); }
.nav-link.active { background: var(--color-tab-bg); color: var(--color-primary); font-weight: 600; }
.nav-link.dev { border: 1px dashed var(--color-border); }

.nav-toggles { display: flex; gap: 6px; }
.nav-toggle-btn {
  padding: 5px 10px; font-size: 11px; border: 1px solid var(--color-border);
  background: #fff; border-radius: var(--radius-btn); cursor: pointer;
  transition: all 0.15s; color: var(--color-text-sub);
}
.nav-toggle-btn:hover { border-color: var(--color-primary); }
.nav-toggle-btn.active { background: var(--color-primary); border-color: var(--color-primary); color: #fff; }

.select-banner {
  height: 30px; background: #fff5f5; border-bottom: 1px solid var(--color-primary);
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 20px; font-size: 12px; color: var(--color-primary); font-weight: 600;
}
.banner-close { border: none; background: transparent; cursor: pointer; font-size: 13px; color: var(--color-primary); opacity: 0.6; }
.banner-close:hover { opacity: 1; }

.page-container { flex: 1; overflow: hidden; position: relative; }
.page-container.has-banner { height: calc(100% - 82px); }

/* ========== 路由进度条 ========== */
.rt-bar-wrap {
  position: fixed; top: 0; left: 0; right: 0; z-index: 9999;
  height: 3px; background: #f8e2de; pointer-events: none;
}
.rt-bar {
  height: 100%; background: #c84238;
  transition: width 0.18s ease-out;
  box-shadow: 0 0 6px rgba(200,66,56,0.5);
}
.rt-stamp {
  position: absolute; top: -14px; transform: translateX(-50%);
  animation: rt-breath 2s ease-in-out infinite;
  transition: left 0.18s ease-out, opacity 0.25s;
}
@keyframes rt-breath {
  0%, 100% { transform: translateX(-50%) scale(1); opacity: 1; }
  50%      { transform: translateX(-50%) scale(1.15); opacity: 0.75; }
}
.rt-fade-enter-active, .rt-fade-leave-active { transition: opacity 0.3s; }
.rt-fade-enter-from, .rt-fade-leave-to { opacity: 0; }

/* ========== 页面转场（仅 opacity + 微缩放，禁止 transform 大幅位移） ========== */
.page-fade-enter-active {
  transition: opacity 0.35s ease-out, transform 0.35s ease-out;
}
.page-fade-leave-active {
  transition: opacity 0.22s ease-in, transform 0.22s ease-in;
}
.page-fade-enter-from {
  opacity: 0;
  transform: scale(var(3--page-transition-scale, 0.96));
}
.page-fade-leave-to {
  opacity: 0;
  transform: scale(var(--page-transition-scale, 0.96));
}

/* ========== 悬浮麦克风（可拖拽） ========== */
.asr-float-wrap {
  display: flex; flex-direction: column; align-items: flex-end; gap: 6px;
  user-select: none;    /* 拖拽时禁止选中文字 */
  touch-action: none;   /* 移动端触摸拖拽 */
  cursor: grab;
}
.asr-float-wrap:active { cursor: grabbing; }
.asr-tip {
  font-size: 11px; color: #888;
  background: rgba(255,255,255,0.9);
  padding: 4px 8px; border-radius: 4px;
  border: 1px dashed #e0d6c7;
  max-width: 200px;
}
.asr-mic {
  position: relative;
  width: 44px; height: 44px; border-radius: 50%;
  border: none; cursor: pointer;
  background: linear-gradient(135deg, #c44536, #8b2c20);
  color: #fff;
  box-shadow: 0 2px 10px rgba(196,69,54,0.4);
  display: flex; align-items: center; justify-content: center;
  transition: transform 0.15s, box-shadow 0.15s;
}
.asr-mic:hover { transform: scale(1.08); }
.asr-mic.dragging { cursor: grabbing; transform: scale(0.95); opacity: 0.85; }
.asr-mic.active {
  background: linear-gradient(135deg, #e74c3c, #c0392b);
  box-shadow: 0 2px 16px rgba(231,76,60,0.6);
}
.asr-mic.disabled { opacity: 0.4; cursor: not-allowed; }
.mic-icon { font-size: 18px; }
.mic-ring {
  position: absolute; inset: -4px;
  border-radius: 50%;
  border: 2px solid rgba(196,69,54,0.5);
  animation: mic-pulse 1.2s infinite ease-out;
}
@keyframes mic-pulse {
  0%   { transform: scale(1);   opacity: 0.8; }
  100% { transform: scale(1.8); opacity: 0;   }
}
.asr-live {
  background: rgba(255,255,255,0.96);
  border: 1px solid var(--color-primary, #c44536);
  border-radius: 6px; padding: 6px 12px;
  font-size: 12px; color: var(--color-text, #333);
  min-width: 140px; max-width: 240px;
  box-shadow: 0 2px 6px rgba(0,0,0,0.1);
}

/* 手动命令输入框（ASR 降级） */
.asr-fallback {
  position: absolute; bottom: 54px; right: 0; width: 280px;
  background: #fff; border: 1px solid var(--color-primary, #c44536);
  border-radius: 8px; padding: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.15);
}
.manual-cmd-input { width: calc(100% - 40px); padding: 6px 8px; border: 1px solid #ddd; border-radius: 6px 0 0 6px; font-size: 12px; outline: none; margin-left: -1px; }
.manual-cmd-input:focus { border-color: var(--color-primary, #c44536); }
.manual-cmd-btn { width: 32px; padding: 6px 0; border: 1px solid var(--color-primary, #c44536); background: var(--color-primary, #c44536); color: #fff; border-radius: 0 6px 6px 0; cursor: pointer; font-size: 14px; }
.manual-cmd-btn:hover { background: #8b2c20; }
.manual-cmd-hint { font-size: 10px; color: #c44536; margin-top: 4px; text-align: center; }

/* 齿轮按钮 */
.asr-gear {
  position: absolute; top: -6px; right: -6px;
  width: 20px; height: 20px; border-radius: 50%;
  border: none; cursor: pointer; font-size: 11px;
  background: #fff; border: 1px solid #ddd;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 1px 3px rgba(0,0,0,0.15);
  transition: transform 0.2s;
}
.asr-gear:hover { transform: rotate(45deg); }
.asr-gear.active { background: var(--color-primary, #c44536); color: #fff; border-color: var(--color-primary, #c44536); }

/* 设置面板 */
.tts-panel {
  position: absolute; bottom: 54px; right: 0;
  width: 240px; background: #fff;
  border-radius: 10px; border: 1px solid #e8ddd0;
  box-shadow: 0 4px 18px rgba(0,0,0,0.15);
  padding: 14px 16px; z-index: 1000;
  font-size: 12px;
}
.tts-panel-title { display: flex; justify-content: space-between; align-items: center; font-weight: 700; margin-bottom: 10px; color: var(--color-text, #333); }
.tts-close { border: none; background: transparent; cursor: pointer; font-size: 18px; color: #999; line-height: 1; }
.tts-row { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.tts-row label { width: 36px; color: var(--color-text-sub, #666); flex-shrink: 0; }
.tts-row input[type=range] { flex: 1; accent-color: var(--color-primary, #c44536); }
.tts-row select { flex: 1; padding: 3px 6px; border-radius: 4px; border: 1px solid #ddd; font-size: 11px; background: #fff; }
.tts-val { width: 36px; text-align: right; color: var(--color-primary, #c44536); font-variant-numeric: tabular-nums; }
.tts-actions { display: flex; gap: 8px; margin-top: 10px; }
.tts-test, .tts-reset {
  flex: 1; padding: 6px 0; border-radius: 6px; border: none;
  cursor: pointer; font-size: 12px; font-weight: 600;
}
.tts-test { background: var(--color-primary, #c44536); color: #fff; }
.tts-test:hover { opacity: 0.88; }
.tts-reset { background: #f5f0e8; color: var(--color-text-sub, #666); border: 1px solid #e0d6c7; }
.tts-reset:hover { background: #ece4d6; }
</style>