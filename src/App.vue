<!--   【应用根组件】   只做路由出口 + 顶部导航栏   各页面独立维护自己的左侧参数面板 + 中间地图 + 右侧视图 -->
<template>
  <div class="app-pages-wrapper">
    <!-- ========== 全局路由进度条 + 印章 ========== -->
    <Transition name="rt-fade">
      <div v-if="progress.show" class="rt-bar-wrap">
        <div class="rt-bar" :style="{ width: progress.percent + '%' }"></div>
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
        <router-link to="/" class="nav-link" active-class="active">🏠 首页 · 地图总览</router-link>
        <router-link to="/point-plan" class="nav-link" active-class="active">📍 单点路径规划</router-link>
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
      <router-view v-slot="{ Component, route }">
        <transition name="fade" mode="out-in">
          <keep-alive :include="['HomePage', 'PointPlanPage', 'MultiSpotPlanPage']">
            <component :is="Component" :key="route.path" />
          </keep-alive>
        </transition>
      </router-view>
    </main>

    <!-- ========== 全局圆形话筒（ASR 语音指令） ========== -->
    <div
      v-if="!asrHidden"
      class="asr-float-wrap"
      :class="{ hoverable: !panelOpen }"
      :style="micStyle"
    >
      <!-- 💬 气泡 -->
      <transition name="panda-slide">
        <div v-if="showBubble" class="asr-bubble" :class="{ fail: asrFailed, listen: asrActive }">
          {{ bubbleText }}
          <button v-if="bubbleCloseable" class="bubble-close" title="关闭" @click="closePanel">×</button>
        </div>
      </transition>

      <!-- 🎤 圆形话筒 -->
      <button
        class="asr-mic"
        :class="{
          active: asrActive,
          disabled: ttsSpeaking || panelOpen,
          dragging: micDragging,
          locked: panelOpen
        }"
        :title="panelOpen ? '面板已打开' : asrActive ? '点我停止收音' : '语音指令 · 单击展开面板，长按可拖动'"
        @mouseenter="micHovered = true"
        @mousedown="onMicDown"
        @mouseup="onMicUp"
        @mouseleave="onMicLeave"
      >
        <svg class="mic-svg" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
          <rect x="9" y="2" width="6" height="12" rx="3" fill="#7b4fbf" stroke="#6a3fb0" stroke-width="0.5"/>
          <path d="M5 10C5 13.866 8.13401 17 12 17C15.866 17 19 13.866 19 10" stroke="#7b4fbf" stroke-width="2.2" stroke-linecap="round"/>
          <line x1="12" y1="17" x2="12" y2="22" stroke="#7b4fbf" stroke-width="2.2" stroke-linecap="round"/>
          <line x1="9" y1="22" x2="15" y2="22" stroke="#7b4fbf" stroke-width="2.2" stroke-linecap="round"/>
        </svg>
        <span v-if="asrActive" class="mic-ring"></span>
      </button>

      <!-- 🐼 小熊猫 -->
      <transition name="panda-slide">
        <div v-if="showPanda" class="asr-panda" :class="pandaMood">
          <img class="panda-img" :src="pandaImg" alt="小熊猫语音助手" />
        </div>
      </transition>

      <!-- ⚙️ 齿轮 -->
      <button
        class="asr-gear"
        :class="{ active: ttsSettingsOpen, disabled: panelOpen }"
        :title="panelOpen ? '面板已打开' : '朗读设置'"
        @mousedown.stop="onGearDown"
        @mouseup.stop="onGearUp"
      >
        <svg class="gear-svg" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path d="M12 15.5C13.933 15.5 15.5 13.933 15.5 12C15.5 10.067 13.933 8.5 12 8.5C10.067 8.5 8.5 10.067 8.5 12C8.5 13.933 10.067 15.5 12 15.5Z" fill="#9a8868"/>
          <path d="M19.4 13L21 12L19.4 11L18.8 10.4L19.2 9L17.8 8.3L16.8 9.3L16 8.8L15.4 7.4L14 7.8L13.6 6.3L12.2 6.3L11.8 7.8L10.4 7.4L9.8 8.8L9 9.3L8 8.3L6.6 9L7 10.4L6.4 11L5 12L6.4 13L7 13.6L6.6 15L8 15.7L9 14.7L9.8 15.2L10.4 16.6L11.8 16.2L12.2 17.7L13.6 17.7L14 16.2L15.4 16.6L16 15.2L16.8 14.7L17.8 15.7L19.2 15L18.8 13.6L19.4 13Z" fill="#9a8868"/>
          <circle cx="12" cy="12" r="2.5" fill="#f5ead0"/>
        </svg>
      </button>

      <!-- 设置子面板 -->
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

      <!-- 语音输入面板 -->
      <div v-if="panelOpen" class="asr-panel" @mousedown.stop>
        <div class="asr-panel-header">
          <span class="asr-panel-title">🎙️ 语音指令</span>
          <button class="asr-close" title="关闭" @click="closePanel">×</button>
        </div>
        <div class="asr-panel-body">
          <div class="asr-live-text" style="padding:8px 0 14px;">
            <template v-if="asrActive">
              <div style="display:flex;align-items:center;justify-content:space-between;">
                <span class="live-status">● 正在聆听，请说话…</span>
                <button class="avp-stop-btn" @click="toggleListen">■ 停止录音</button>
              </div>
              <span v-if="asrLive" class="live-content" style="margin-top:6px;">{{ asrLive }}</span>
            </template>
            <template v-else>
              <span class="live-placeholder">🔴 点一下外面的红色话筒开始语音，或直接输入命令</span>
            </template>
          </div>
          <div v-if="asrUnavailable && !asrActive" class="asr-soft-warn">
            📭 当前无法语音识别，可在下方输入命令
          </div>
          <div class="asr-manual-row">
            <input
              v-model="manualCmd"
              @keydown="onManualCmdKey"
              placeholder="打开地铁 / 从宽窄到锦里 / 地图复位"
              class="asr-manual-input"
            />
            <button class="asr-manual-btn" @click="tryManualCommand()">▶</button>
          </div>
          <div class="asr-manual-hint">💡 图层开关 · 地图复位 · 路线清除 · 起终点规划</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted, onUnmounted } from 'vue'
import { useGlobalStore } from '@/store'
import { useRouter, useRoute } from 'vue-router'
import { routerProgress as progress } from '@/router'
import { hasASR, hasTTS, startListen, stopListen, stopSpeak, speak, getTtsSettings, saveTtsSettings, listVoices, submitTextCommand } from '@/utils/speech'
import { parseIntents, initIntentParser } from '@/utils/intentParser'
import { fetchScenicPois } from '@/api/scenicPois'
import pandaImg from '@/小熊猫.png'

const store = useGlobalStore()
const router = useRouter()
const route = useRoute()

// 公共面板状态
const panelOpen = ref(false)
const ttsSettingsOpen = ref(false)
const anyPanelOpen = computed(() => panelOpen.value || ttsSettingsOpen.value)

function openPanel() { panelOpen.value = true }
function closePanel() {
  panelOpen.value = false
  if (asrActive.value) {
    stopListen()
    asrActive.value = false
    asrLive.value = ''
  }
}

// ASR
const asrActive = ref(false)
const asrLive = ref('')
const asrFailed = ref(false)
const asrHidden = computed(() => !hasASR())
const asrUnavailable = ref(false)
const manualCmd = ref('')
const ttsSpeaking = computed(() => hasTTS() && window.speechSynthesis?.speaking)

// TTS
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
watch(() => ({ ...ttsSettings }), v => saveTts(v), { deep: true })

// 公共反馈播报
const feedbackSpeak = (text) => {
  if (hasTTS()) speak(text, {}, { profile: 'feedback' })
}

// 麦克风拖拽
const MIC_LS_KEY = 'travelmap:micPos'
const micPos = ref(loadMicPos())
const micDragging = ref(false)
let _dragStart = null

function loadMicPos() {
  try {
    const raw = localStorage.getItem(MIC_LS_KEY)
    const p = raw ? JSON.parse(raw) : null
    if (p && typeof p.left === 'number' && typeof p.top === 'number') return p
  } catch {}
  return { right: 16, bottom: 16 }
}
const micStyle = computed(() => {
  const p = micPos.value
  const s = { position: 'fixed', zIndex: 999 }
  if (typeof p.left === 'number') s.left = p.left + 'px'
  if (typeof p.top === 'number') s.top = p.top + 'px'
  if (typeof p.right === 'number') s.right = p.right + 'px'
  if (typeof p.bottom === 'number') s.bottom = p.bottom + 'px'
  return s
})

function onMicDragStart(e) {
  if (e.button !== 0 || panelOpen.value) return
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
  if (Math.abs(dx) > 4 || Math.abs(dy) > 4) _dragStart.moved = true
  micPos.value = { left: _dragStart.startLeft + dx, top: _dragStart.startTop + dy }
}
function onMicDragEnd() {
  document.removeEventListener('mousemove', onMicDragMove)
  document.removeEventListener('mouseup', onMicDragEnd)
  micDragging.value = false
  if (_dragStart?.moved) {
    const el = document.querySelector('.asr-float-wrap')
    if (el) {
      const r = el.getBoundingClientRect()
      const clampedLeft = Math.max(0, Math.min(r.left, window.innerWidth - r.width))
      const clampedTop = Math.max(0, Math.min(r.top, window.innerHeight - r.height))
      micPos.value = { left: clampedLeft, top: clampedTop }
    }
    localStorage.setItem(MIC_LS_KEY, JSON.stringify(micPos.value))
  }
  _dragStart = null
}

// 快速点击公共校验
const CLICK_MAX_MS = 250
const CLICK_MAX_PX = 6
function checkQuickClick(start, e) {
  const dt = Date.now() - start.t
  const dx = Math.abs(e.clientX - start.x)
  const dy = Math.abs(e.clientY - start.y)
  return dt <= CLICK_MAX_MS && dx <= CLICK_MAX_PX && dy <= CLICK_MAX_PX
}

// 话筒点击
const micHovered = ref(false)
const _micClickStart = { t: 0, x: 0, y: 0 }
function onMicDown(e) {
  if (e.button !== 0 || panelOpen.value) return
  _micClickStart.t = Date.now()
  _micClickStart.x = e.clientX
  _micClickStart.y = e.clientY
  onMicDragStart(e)
}
function onMicUp(e) {
  if (panelOpen.value) return
  const okClick = checkQuickClick(_micClickStart, e) && !_dragStart?.moved
  if (okClick && !panelOpen.value) {
    openPanel()
    setTimeout(() => toggleListen(), 80)
  }
  onMicDragEnd()
}
function onMicLeave() { micHovered.value = false }

// 齿轮点击
const _gearClickStart = { t: 0, x: 0, y: 0 }
function onGearDown(e) {
  if (e.button !== 0 || panelOpen.value) return
  _gearClickStart.t = Date.now()
  _gearClickStart.x = e.clientX
  _gearClickStart.y = e.clientY
}
function onGearUp(e) {
  if (checkQuickClick(_gearClickStart, e)) {
    ttsSettingsOpen.value = !ttsSettingsOpen.value
  }
}

// 气泡、熊猫状态
const showPanda = computed(() => !ttsSettingsOpen.value && (asrActive.value || asrFailed.value))
const pandaMood = computed(() => {
  if (asrActive.value) return 'focus'
  if (asrFailed.value) return 'confuse'
  return 'happy'
})
const showBubble = computed(() => {
  if (anyPanelOpen.value) return false
  return asrActive.value || asrFailed.value || micHovered.value
})
const bubbleText = computed(() => {
  if (asrActive.value) return '听你说…'
  if (asrFailed.value) return '没听清，可以再说一次'
  return '试试说：打开地铁'
})
const bubbleCloseable = computed(() => asrFailed.value)

function toggleListen() {
  console.log('[ASR] 🔄 toggleListen() active=', asrActive.value, 'hasASR=', hasASR())
  if (asrActive.value) {
    console.log('[ASR] ⏹️ 停止收音')
    stopListen()
    asrActive.value = false
    asrLive.value = ''
    return
  }
  console.log('[ASR] 🎙️ 准备启动录音…')
  stopSpeak()
  const r = startListen({
    onPartial: (t) => { asrLive.value = t },
    onFinal: (text) => {
      console.log('[ASR] 📞 onFinal:', text)
      asrLive.value = ''
      const intents = parseIntents(text)
      if (intents.length === 0) {
        feedbackSpeak('抱歉没听懂，试试：地图复位、从宽窄到锦里')
      } else {
        intents.forEach(i => handleIntent(i))
      }
      stopListen()
      asrActive.value = false
    },
    onStatus: (msg) => {
      console.log('[ASR] 📡 onStatus:', msg)
      if (msg?.includes('网络')) asrUnavailable.value = true
      if (!msg) asrLive.value = ''
    },
    onError: (err) => {
      // network error 时 Chrome 不会触发 onend，靠这里清状态
      console.log('[ASR] 💥 onError:', err)
      stopListen()
      asrActive.value = false
      asrLive.value = ''
    },
    // 🆕 所有语音通道都挂时：标记不可用 + 确保面板打开让用户看到文本输入框
    onFallbackToText: () => {
      console.warn('[ASR] 🎯 已 fallback 到文本输入')
      asrUnavailable.value = true
      panelOpen.value = true   // 确保面板展开（没开的话自动开）
      asrActive.value = false
      asrLive.value = ''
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

// 指令分发
const MAP_LAYER = {
  walkRoad: 'gs-walk-road',        // 🆕 步行路网
  subwayLine: 'gs-subway-line',
  subwayStation: 'gs-subway-station',
  scenicPoint: 'gs-scenic-point',
  poiMarker: 'poi-marker',
}

function tryManualCommand() {
  const t = manualCmd.value.trim()
  if (!t) return false
  // 统一走 submitTextCommand → onFinal → parseIntents → handleIntent
  submitTextCommand(t, {
    onFinal: (text) => {
      const intents = parseIntents(text)
      if (intents.length === 0) feedbackSpeak('抱歉没听懂，试试：打开地铁、从宽窄到锦里')
      else intents.forEach(i => handleIntent(i))
      manualCmd.value = ''
    },
  })
  return true
}
function onManualCmdKey(e) { if (e.key === 'Enter') tryManualCommand() }

function handleIntent(r) {
  if (!r) return feedbackSpeak('抱歉没听懂')
  const { intent, slots } = r
  console.log('[意图处理] 🎯', intent, slots)
  const bridge = window.__mapBridge
  const warn = (msg) => { console.warn(msg); feedbackSpeak(msg) }

  switch (intent) {
    case 'layer-control': {
      if (!bridge) return warn('地图未加载')
      const all = slots.target === 'all'

      // 1️⃣ 地铁线路（含站点）
      if (slots.target === 'metro' || all) {
        bridge.setLayerVisible(MAP_LAYER.subwayLine, slots.action === 'on')
        bridge.setLayerVisible(MAP_LAYER.subwayStation, slots.action === 'on')
      }
      // 2️⃣ 独立地铁站点
      if (slots.target === 'metro-station' || all) {
        bridge.setLayerVisible(MAP_LAYER.subwayStation, slots.action === 'on')
      }
      // 3️⃣ 景点 POI
      if (slots.target === 'poi' || all) {
        bridge.setLayerVisible(MAP_LAYER.scenicPoint, slots.action === 'on')
        bridge.setLayerVisible(MAP_LAYER.poiMarker, slots.action === 'on')
      }
      // 4️⃣ 步行路网
      if (slots.target === 'walk' || all) {
        console.log('[layer-control] walk → setLayerVisible', MAP_LAYER.walkRoad, slots.action)
        bridge.setLayerVisible(MAP_LAYER.walkRoad, slots.action === 'on')
      }
      // 5️⃣ POI 交互层（弹窗/点击响应）
      if (slots.target === 'poi-interact' || all) {
        bridge.setLayerVisible('poiInteractionLayer', slots.action === 'on')
      }

      const targetLabel = {
        metro: '地铁线路',
        'metro-station': '地铁站点',
        poi: '景点点位',
        walk: '步行路网',
        'poi-interact': 'POI交互层',
      }[slots.target] || slots.target
      feedbackSpeak(`好的，${slots.action === 'on' ? '打开' : '关闭'}${all ? '所有图层' : targetLabel}`)
      break
    }
    case 'clear-route': {
      // 🆕 独立意图：只清路线，不清视野/POI/图层
      if (!bridge) return warn('地图未加载')
      bridge.clearRouteAndMarkers()
      // 🆕 同步清空右侧路线规划面板（dispatch 事件让子页面响应）
      window.dispatchEvent(new CustomEvent('intent:clear-route'))
      feedbackSpeak('好的，路线已清除')
      break
    }
    case 'map-control': {
      if (!bridge) return warn('地图未加载')
      if (slots.action === 'reset') {
        bridge.resetView()
        feedbackSpeak('好的，地图已复位')
      }
      break
    }
    case 'travel-mode': {
      store.setTravelMode?.(slots.mode)
      window.dispatchEvent(new CustomEvent('intent:travel-mode', { detail: slots.mode }))
      feedbackSpeak(slots.mode === 'metro' ? '好的，切换为地铁加步行模式' : '好的，切换为纯步行模式')
      break
    }
    case 'time-budget': {
      store.setTimeBudget?.(slots.minutes)
      window.dispatchEvent(new CustomEvent('intent:time-budget', { detail: { minutes: slots.minutes } }))
      feedbackSpeak(`好的，设置时长上限 ${slots.minutes} 分钟`)
      break
    }
    case 'plan-route': {
      // ⭐ 统一走多点规划：起终点就是 2 个按顺序的 POI
      store.clearMultiPoi()
      store.addMultiPoi(slots.start)
      store.addMultiPoi(slots.end)
      store.voiceAutoPlan = 'multi'
      store.voiceMultiPoiOrdered = true  // "从A到B" 本身就是有顺序的
      const names = `${slots.start.name}→${slots.end.name}`
      console.log('[意图处理] 🧭 从A到B → 统一多点规划:', names)
      if (bridge) {
        bridge.setEndpointMarker('start', slots.start.lon, slots.start.lat)
        bridge.setEndpointMarker('end', slots.end.lon, slots.end.lat)
        bridge.fitToEndpoints(slots.start, slots.end)
      }
      if (route.path !== '/multi-spot-plan') {
        console.log('[意图处理] 🧭 路由跳转 /multi-spot-plan')
        setTimeout(() => router.push({ path: '/multi-spot-plan' }), 300)
      } else {
        window.dispatchEvent(new CustomEvent('intent:auto-plan-multi'))
      }
      feedbackSpeak(`好的，从${slots.start.name}到${slots.end.name}，已为您规划路线`)
      break
    }
    case 'multi-poi': {
      store.clearMultiPoi()
      slots.pois.forEach(p => store.addMultiPoi(p))
      store.voiceAutoPlan = 'multi'   // 🔴 目标页消费后自动规划
      store.voiceMultiPoiOrdered = !!slots.ordered  // 🔴 按顺序意图 → sortMode='manual'
      const names = slots.pois.map(p => p.name).join('、')
      console.log('[意图处理] 🎯 多景点:', names, slots.ordered ? '（按顺序）' : '')
      if (bridge) bridge.fitToPoiList(slots.pois)
      if (route.path !== '/multi-spot-plan') {
        console.log('[意图处理] 🧭 路由跳转 /multi-spot-plan')
        setTimeout(() => router.push({ path: '/multi-spot-plan' }), 300)
      } else {
        console.log('[意图处理] 📢 已在 multi-spot-plan 页，dispatch 事件自动规划')
        window.dispatchEvent(new CustomEvent('intent:auto-plan-multi'))
      }
      feedbackSpeak(`好的，已添加 ${slots.pois.length} 个景点：${names}${slots.ordered ? '，已按顺序排列' : ''}`)
      break
    }
    default:
      warn('抱歉还不会处理这个指令')
  }
}

// 🔴 启动时先拉真实 POI，再初始化 intentParser（保证 id/name 和地图一致）
async function _initNlu() {
  try {
    const realPois = await fetchScenicPois()
    initIntentParser(realPois)
    console.log('[NLU] ✅ intentParser 初始化完成（真实数据），POI 数量:', realPois.length,
      '示例:', realPois.slice(0, 3).map(p => `{id:${p.id},name:${p.name}}`))
    // 存入全局 store，其他组件也可以用
    if (store) store.globalPois = realPois
  } catch (e) {
    console.error('[NLU] ❌ fetchScenicPois 失败:', e)
  }
}

onMounted(() => {
  window.__mapBridge = window.__mapBridge || {}
  _initNlu()  // 异步，不阻塞 UI
  window.addEventListener('keydown', onKey)
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKey)
  stopListen()
  stopSpeak()
})

function onKey(e) {
  if (e.key === 'Escape') {
    if (asrActive.value) {
      stopListen()
      asrActive.value = false
      asrLive.value = ''
    }
    // 🆕 ESC 也关面板，否则面板开着话筒被 locked 拖不动
    if (panelOpen.value) closePanel()
    if (store.isSelectPointMode) store.toggleSelectPoint()
  }
}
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

.page-container { flex: 1; overflow: hidden; position: relative; }
.page-container.has-banner { height: calc(100% - 82px); }

/* 路由进度条 */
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

/* 页面转场 */
.page-fade-enter-active {
  transition: opacity 0.35s ease-out, transform 0.35s ease-out;
}
.page-fade-leave-active {
  transition: opacity 0.22s ease-in, transform 0.22s ease-in;
}
.page-fade-enter-from {
  opacity: 0;
  transform: scale(var(--page-transition-scale, 0.96));
}
.page-fade-leave-to {
  opacity: 0;
  transform: scale(var(--page-transition-scale, 0.96));
}

/* 语音指令 */
.asr-float-wrap {
  user-select: none;
  touch-action: none;
  font-family: inherit;
  position: relative;
  width: 132px;
  height: 56px;
}

.asr-mic {
  position: absolute;
  width: 56px; height: 56px; border-radius: 50%;
  border: 3px solid #d4a847;
  cursor: pointer;
  background: radial-gradient(circle at 38% 28%, #e85a48, #b63020 55%, #8a1f15 100%);
  box-shadow:
    inset 0 3px 6px rgba(255,255,255,0.28),
    inset 0 -3px 8px rgba(0,0,0,0.22),
    0 4px 14px rgba(138,31,21,0.5);
  display: flex; align-items: center; justify-content: center;
  transition: transform 0.15s;
  z-index: 2;
}
.asr-mic:hover     { transform: scale(1.06); }
.asr-mic.dragging  { cursor: grabbing; transform: scale(0.9); opacity: 0.8; }
.asr-mic.active    { animation: mic-breathe 1.6s ease-in-out infinite; }
.asr-mic.locked    { opacity: 0.55; cursor: default; }
.asr-mic.disabled  { opacity: 0.5; cursor: not-allowed; }

.mic-svg { width: 28px; height: 28px; filter: drop-shadow(0 1px 2px rgba(0,0,0,0.2)); }
.mic-ring {
  position: absolute; inset: -6px; border-radius: 50%;
  border: 2px solid rgba(196,69,54,0.6);
  animation: mic-pulse 1.2s infinite ease-out;
}
@keyframes mic-pulse {
  0%   { transform: scale(1);   opacity: 0.8; }
  100% { transform: scale(1.8); opacity: 0;   }
}
@keyframes mic-breathe {
  0%, 100% { transform: scale(1); }
  50%      { transform: scale(1.05); }
}

.asr-gear {
  position: absolute;
  left: 60px; top: 16px;
  width: 24px; height: 24px; border-radius: 50%;
  border: 1px solid rgba(120,100,80,0.35);
  background: rgba(255,255,255,0.65);
  cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  backdrop-filter: blur(4px);
  box-shadow: 0 1px 3px rgba(0,0,0,0.08);
  transition: transform 0.15s, background 0.15s;
  z-index: 1;
}
.asr-gear:hover:not(.disabled) { transform: scale(1.12); background: rgba(255,255,255,0.9); }
.asr-gear.active { box-shadow: 0 0 0 2px #c44536; background: #fff; }
.asr-gear.disabled { opacity: 0.4; cursor: default; }
.gear-svg { width: 14px; height: 14px; opacity: 0.7; }

.asr-bubble {
  position: absolute;
  left: -150px; top: 12px;
  width: max-content;
  min-width: 110px;
  max-width: 220px;
  background: rgba(255,255,255,0.92);
  backdrop-filter: blur(6px);
  border-radius: 14px;
  padding: 6px 12px;
  font-size: 12px;
  color: #5a4a3a;
  white-space: normal;
  word-break: normal;
  line-height: 1.5;
  z-index: 4;
}
.asr-bubble.listen { color: #c44536; font-weight: 600; }
.asr-bubble.fail   { color: #8a5a30; }

.bubble-close {
  margin-left: 6px;
  border: none; background: transparent;
  color: #aaa; font-size: 12px; font-weight: 700; line-height: 1;
  cursor: pointer;
  padding: 0 2px;
}
.bubble-close:hover { color: #c44536; }

.asr-panda {
  position: absolute;
  left: 88px; top: 12px;
  width: 40px; height: 40px;
  border-radius: 50%;
  overflow: hidden;
  border: 1.5px solid #d4a847;
  box-shadow: 0 2px 8px rgba(0,0,0,0.2);
  background: #fff8e8;
  z-index: 4;
  pointer-events: none;
}
.panda-img {
  width: 100%; height: 100%;
  object-fit: contain;
  display: block;
  animation: panda-tilt 2.4s ease-in-out infinite;
}
@keyframes panda-tilt {
  0%, 100% { transform: rotate(-3deg) scale(1); }
  50%      { transform: rotate(3deg)  scale(1.04); }
}

.panda-slide-enter-active, .panda-slide-leave-active {
  transition: transform 0.25s ease-out, opacity 0.2s;
}
.panda-slide-enter-from, .panda-slide-leave-to {
  transform: scale(0.8); opacity: 0;
}

.asr-panel {
  position: absolute;
  left: 0; top: 64px;
  width: 300px;
  background: var(--color-card, #fffaf3);
  border: 1px solid var(--color-border, #e8ddd0);
  border-radius: 10px;
  box-shadow: 0 6px 24px rgba(139,44,32,0.18);
  overflow: hidden;
  user-select: auto;
  z-index: 5;
}
.asr-panel-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 12px;
  background: linear-gradient(90deg, #fdf3ee, #fff);
  border-bottom: 1px solid var(--color-border, #e8ddd0);
}
.asr-panel-title {
  font-size: 13px; font-weight: 700;
  color: var(--color-primary, #c44536);
  letter-spacing: 0.5px;
}
.asr-close {
  width: 22px; height: 22px; border-radius: 50%;
  border: none; background: transparent;
  cursor: pointer; font-size: 16px; color: #888; line-height: 1;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.15s;
}
.asr-close:hover { background: rgba(0,0,0,0.06); color: var(--color-primary, #c44536); }

.tts-panel {
  position: absolute;
  left: 132px; top: 44px;
  width: 220px;
  box-sizing: border-box;
  background: #fffaf3;
  border: 1px solid #e8ddd0;
  border-radius: 10px;
  box-shadow: 0 6px 24px rgba(139,44,32,0.18);
  padding: 14px 14px 12px 14px;
  z-index: 6;
  overflow: hidden;
}
.tts-panel-title {
  font-size: 12px; font-weight: 700;
  color: #c44536;
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid #e8ddd0;
}
.tts-close {
  border: none; background: transparent;
  color: #888; font-size: 16px; cursor: pointer; line-height: 1;
}
.tts-close:hover { color: #c44536; }
.tts-row {
  display: flex; align-items: center; gap: 8px;
  margin-bottom: 9px;
}
.tts-row label {
  width: 26px; font-size: 11px; color: #666; flex-shrink: 0;
  letter-spacing: 1px;
}
.tts-row input[type=range] {
  flex: 1; accent-color: #c44536; height: 4px;
  min-width: 0;
}
.tts-row select {
  flex: 1; padding: 4px 6px; border-radius: 4px;
  border: 1px solid #ddd; font-size: 11px; background: #fff;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tts-val {
  width: 34px; text-align: right; font-size: 11px;
  color: #c44536; font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.tts-actions {
  display: flex; gap: 8px; margin-top: 14px;
}
.tts-test, .tts-reset {
  flex: 1; padding: 6px 0; border-radius: 6px; border: none;
  cursor: pointer; font-size: 11px; font-weight: 600; font-family: inherit;
}
.tts-test  { background: #c44536; color: #fff; }
.tts-test:hover  { opacity: 0.88; }
.tts-reset { background: #fff; color: #666; border: 1px solid #e0d6c7; }
.tts-reset:hover { background: #f5f0e8; }

.asr-panel-body { padding: 14px 14px 12px; }
.asr-live-text {
  flex: 1; min-width: 0;
  font-size: 12px;
}
.live-status { color: var(--color-primary, #c44536); font-weight: 600; }
.live-content {
  display: block; margin-top: 4px;
  color: var(--color-text, #333);
  word-break: break-all;
  line-height: 1.5;
}
.live-placeholder { color: #aaa; font-style: italic; }

.avp-stop-btn {
  padding: 4px 10px;
  border: 1px solid #c44536;
  border-radius: 14px;
  background: #fff;
  color: #c44536;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  font-family: inherit;
  white-space: nowrap;
  flex-shrink: 0;
}
.avp-stop-btn:hover { background: #c44536; color: #fff; }

.asr-soft-warn {
  font-size: 11px;
  color: #8a7a68;
  background: #faf6ef;
  border-radius: 5px;
  padding: 6px 10px;
  margin-bottom: 10px;
  line-height: 1.5;
}

.asr-manual-row {
  display: flex; gap: 0;
  border: 1px solid var(--color-border, #e0d6c7);
  border-radius: 6px;
  overflow: hidden;
  margin-bottom: 6px;
  background: #fff;
}
.asr-manual-row:focus-within { border-color: var(--color-primary, #c44536); }
.asr-manual-input {
  flex: 1; padding: 7px 10px;
  border: none; outline: none;
  font-size: 12px;
  background: transparent;
  font-family: inherit;
}
.asr-manual-input::placeholder { color: #bbb; }
.asr-manual-btn {
  padding: 0 14px;
  border: none;
  background: var(--color-primary, #c44536);
  color: #fff;
  font-size: 12px; font-weight: 600;
  cursor: pointer;
  font-family: inherit;
  transition: background 0.15s;
}
.asr-manual-btn:hover { background: #8b2c20; }
.asr-manual-hint {
  font-size: 10px;
  color: #b5a48e;
  line-height: 1.4;
}
</style>