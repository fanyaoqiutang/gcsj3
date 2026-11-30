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
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted, onUnmounted } from 'vue'
import { useGlobalStore } from '@/store'
import { routerProgress as progress } from '@/router'
import { hasASR, hasTTS, startListen, stopListen, stopSpeak, speak, commandFeedback, getTtsSettings, saveTtsSettings, listVoices } from '@/utils/speech'
const store = useGlobalStore()

// ========== ASR 状态 ==========
const asrActive = ref(false)
const asrLive   = ref('')
const asrHidden = computed(() => !hasASR())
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
  if (micDragging.value || _dragStart?.moved) return  // 拖动不算点击
  toggleListen()
}

function toggleListen() {
  if (asrActive.value) {
    stopListen(); asrActive.value = false; asrLive.value = ''
    return
  }
  stopSpeak()  // 互斥：先停 TTS
  const r = startListen({
    onPartial: (t) => { asrLive.value = t },
    onMatched: (action) => {
      asrLive.value = ''
      handleCommand(action)
      stopListen(); asrActive.value = false
    },
    onStatus: (msg) => { if (!msg) asrLive.value = '' }
  })
  if (r.ok) asrActive.value = true
  else {
    asrLive.value = ''
    console.warn('[ASR]', r.reason)
  }
}

// ========== 指令分发 ==========
function handleCommand(action) {
  const fb = commandFeedback(action)
  // 语音反馈
  if (hasTTS()) speak(fb, {}, { profile: 'feedback' })
  // 分发到 store
  if (action === 'layer:metro:on')  store.setLayerVisible?.('metro', true)
  if (action === 'layer:metro:off') store.setLayerVisible?.('metro', false)
  if (action === 'layer:poi:on')    store.setLayerVisible?.('poi', true)
  if (action === 'layer:poi:off')   store.setLayerVisible?.('poi', false)
  if (action === 'layer:all:off')   ['metro','poi','walk','subway-line','subway-station'].forEach(l => store.setLayerVisible?.(l, false))
  if (action === 'route:clear')     store.clearRouteAndMarkers?.()
  if (action === 'map:reset')       window.__mapBridge?.resetView?.()
}

// 提供给子组件 MapContainer 注册自己
onMounted(() => {
  window.__mapBridge = window.__mapBridge || {}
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
  transform: scale(var(--page-transition-scale, 0.96));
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
  border-radius: 6px;
  padding: 6px 12px;
  font-size: 12px; color: var(--color-text, #333);
  min-width: 140px; max-width: 240px;
  box-shadow: 0 2px 6px rgba(0,0,0,0.1);
}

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