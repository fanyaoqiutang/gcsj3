<!--
  【多景点游览 · Tab2：行程时间轴】
  纵向国风时间轴：节点卡片（景点+停留+打卡提示） + 节点间距标注（距离+出行方式）
  交互：点击节点 → 地图飞到对应 POI 并高亮
  数据来源：props.scheme（当前选中方案）、props.allSchemes（方案列表，用于顶部方案切换 chip）
-->
<template>
  <div class="trip-timeline">

    <!-- 顶部方案 chip 条（当有多方案时显示） -->
    <div v-if="allSchemes?.length > 1" class="tt-scheme-bar">
      <div
        v-for="s in allSchemes"
        :key="s.schemeId"
        class="tt-scheme-chip"
        :class="{ active: scheme?.schemeId === s.schemeId }"
        :style="{ borderColor: schemeColor(s.schemeId), color: schemeColor(s.schemeId) }"
        @click="onSwitchScheme(s)"
      >{{ s.schemeName }}</div>
    </div>

    <!-- 方案总览信息条 -->
    <div v-if="scheme" class="tt-summary">
      <span>📏 {{ scheme.totalDistance }}</span>
      <span>⏱️ {{ scheme.totalTravelTime }}</span>
      <span v-if="scheme.transferCount">🔄 {{ scheme.transferCount }}次换乘</span>
    </div>

    <!-- 🧭 路线漫游控件（仅当有 spotList 时显示） -->
    <div v-if="scheme?.spotList?.length > 1" class="tt-roam-bar">
      <button class="tt-roam-btn play" @click="onRoamToggle">
        {{ roamState === 'playing' ? '⏸ 暂停' : roamState === 'paused' ? '▶ 继续' : '▶ 漫游' }}
      </button>
      <button class="tt-roam-btn reset" @click="onRoamReset" :disabled="roamState === 'idle'">
        🔄 重置
      </button>
      <span class="tt-roam-progress" v-if="roamState !== 'idle'">
        📍 {{ roamDisplayText }}
      </span>
      <span v-if="roamState === 'playing'" class="tt-roam-dot"></span>
    </div>

    <!-- 纵向时间轴（核心） -->
    <div v-if="scheme?.spotList?.length" class="tt-axis">

      <!-- 贯穿的红色竖线 -->
      <div class="tt-axis-line"></div>

      <template v-for="(spot, i) in scheme.spotList" :key="spot.spotId">

        <!-- 节点卡片 -->
        <div class="tt-node" :data-spot-id="spot.spotId">
          <!-- 左侧圆形节点（带颜色） -->
          <div
            class="tt-node-dot"
            :style="{ '--dot-color': schemeColor(scheme.schemeId) }"
          >
            <span class="tt-node-dot-num">{{ i + 1 }}</span>
          </div>

          <!-- 节点卡片 -->
        <div
          class="tt-node-card"
          :class="{
            sticky: i === 0 || i === scheme.spotList.length - 1,
            roaming: roamState !== 'idle' && roamIdx === i
          }"
          @click="onSpotClick(spot)"
        >
            <!-- 卡片头部 -->
            <div class="tt-node-head">
              <span class="tt-node-name">{{ spot.name }}</span>
              <span v-if="spot.stayMinutes > 0" class="tt-node-stay">⏱️ {{ spot.stayMinutes }}min</span>
              <span v-else class="tt-node-stay free">📍 途经</span>
            </div>
            <!-- 打卡提示（mock） -->
            <div class="tt-node-tip">{{ getTip(spot) }}</div>
          </div>
        </div>

        <!-- 节点之间的间距标注（距离 + 出行方式） -->
        <div
          v-if="i < scheme.spotList.length - 1"
          class="tt-seg"
        >
          <div class="tt-seg-badge">
            <span class="tt-seg-dist">
              📍 {{ segDistance(scheme.spotList[i], scheme.spotList[i+1]) }}
            </span>
            <span class="tt-seg-mode">
              {{ travelMode === 'metro' ? '🚇 地铁' : '🚶 步行' }}
              <span v-if="scheme.transferCount && i < scheme.transferCount" class="transfer-tag">换</span>
            </span>
          </div>
        </div>

      </template>

      <!-- 时间轴底部印章装饰 -->
      <div class="tt-axis-end">蓉·行迹</div>
    </div>

    <!-- 空态 -->
    <div v-else class="tt-empty">
      <div class="tt-empty-icon">🗺️</div>
      <div class="tt-empty-text">请先规划路线～</div>
    </div>
  </div>
</template>

<script setup>
import { computed, watch, ref, onUnmounted, nextTick } from 'vue'
import { useGlobalStore } from '@/store'
import { mockPois } from '@/data/mockPois'
import { haversineKm } from '@/utils'

const props = defineProps({
  scheme: { type: Object, default: null },          // 当前选中方案
  allSchemes: { type: Array, default: () => [] },   // 所有方案列表
  travelMode: { type: String, default: 'walk' },     // 'walk' | 'metro'
  mapRef: { type: Object, default: null },
  schemeColor: { type: Function, default: () => '#e74c3c' }
})

const store = useGlobalStore()

// ========== 🧭 漫游状态机 ==========
const ROAM_STATE = { IDLE:'idle', PLAYING:'playing', PAUSED:'paused', DONE:'done' }
const roamState = ref(ROAM_STATE.IDLE)
const roamIdx = ref(-1)             // 当前到达/停留的节点索引（-1=未开始）
let _rafId = null                   // rAF id（节流动画）
let _roamPauseTimer = null          // 节点停留定时器
let _roamProgress = null            // 段内插值进度对象：{ fromIdx, toIdx, t:0~1, startTime }
const SPEED_PER_DEG = 0.003         // 速度：每度 0.003 / ms → 约 80ms 走 0.00024°（约 27m）
const STAY_MS_LONG = 1500           // 非途经点停留
const STAY_MS_SHORT = 400           // 途经点短停留

// 漫游进度显示文本
const roamDisplayText = computed(() => {
  const list = props.scheme?.spotList || []
  if (roamIdx.value >= 0 && roamIdx.value < list.length) {
    return `${roamIdx.value + 1} / ${list.length}`
  }
  if (roamState.value === ROAM_STATE.DONE) return '完成 ✅'
  return ''
})

// 构建 POI description 查找表
const poiMap = computed(() => Object.fromEntries(
  mockPois.map(p => [p.id, p.description])
))

// 打卡提示：优先从 mockPois 取，起点/终点特殊处理
function getTip(spot) {
  if (spot.spotId === 'start') return '🏁 起点出发，准备好蓉城一日游'
  const desc = poiMap.value[spot.spotId]
  if (desc) return desc.length > 28 ? desc.slice(0, 28) + '…' : desc
  // 地铁站点等非 POI
  if (spot.name?.includes('地铁')) return '🚇 换乘站，注意上下客方向'
  return '漫步蓉城，感受市井烟火'
}

// 计算相邻两个 spot 之间的距离（km，保留1位小数）
function segDistance(a, b) {
  if (!a?.lon || !a?.lat || !b?.lon || !b?.lat) return '— km'
  const km = haversineKm([a.lon, a.lat], [b.lon, b.lat])
  if (km < 0.1) return `${Math.round(km * 1000)}m`
  return `${km.toFixed(1)}km`
}

// ========== 点击节点 → 地图飞 + 高亮 ==========
let _lastHighlightId = null
function onSpotClick(spot) {
  const lon = spot.lon, lat = spot.lat
  if (!lon || !lat) return

  // 先清除上一个 highlight
  if (_lastHighlightId && _lastHighlightId !== spot.spotId) {
    props.mapRef?.resetPoiMarkers?.()
  }

  // flyTo（所有点都飞，不只是 POI）
  props.mapRef?.flyToPoi?.(lon, lat)

  // POI 类型节点额外高亮
  if (spot.spotId && spot.spotId.startsWith('poi_')) {
    props.mapRef?.highlightPoiMarker?.(spot.spotId)
    _lastHighlightId = spot.spotId
  } else {
    _lastHighlightId = null
  }
}

// ========== 顶部 chip 切换方案 ==========
function onSwitchScheme(s) {
  store.setCurrentScheme(s.schemeId)
}

// ========== 🧭 漫游核心逻辑 ==========
function onRoamToggle() {
  if (roamState.value === ROAM_STATE.IDLE || roamState.value === ROAM_STATE.DONE) {
    startRoam()
  } else if (roamState.value === ROAM_STATE.PLAYING) {
    pauseRoam()
  } else if (roamState.value === ROAM_STATE.PAUSED) {
    resumeRoam()
  }
}
function startRoam() {
  const list = props.scheme?.spotList
  if (!list || list.length < 2) return
  _cancelAllRoamTimers()
  roamIdx.value = -1
  _roamProgress = null
  roamState.value = ROAM_STATE.PLAYING
  props.mapRef?.createRoamMarker?.(list[0].lon, list[0].lat)
  _stepToNextSpot()
}
function pauseRoam() {
  roamState.value = ROAM_STATE.PAUSED
  if (_rafId) { cancelAnimationFrame(_rafId); _rafId = null }
  if (_roamPauseTimer) { clearTimeout(_roamPauseTimer); _roamPauseTimer = null }
}
function resumeRoam() {
  roamState.value = ROAM_STATE.PLAYING
  // 如果停留在节点（_roamProgress 为 null），继续下一步停留或前进
  if (_roamProgress === null && roamIdx.value >= 0) {
    scheduleNextStepOrDone()
  } else {
    tickRoam() // 继续段内插值
  }
}
function onRoamReset() {
  _cancelAllRoamTimers()
  props.mapRef?.clearRoamMarker?.()
  roamState.value = ROAM_STATE.IDLE
  roamIdx.value = -1
  _roamProgress = null
}
function _cancelAllRoamTimers() {
  if (_rafId) { cancelAnimationFrame(_rafId); _rafId = null }
  if (_roamPauseTimer) { clearTimeout(_roamPauseTimer); _roamPauseTimer = null }
}

// 到达/停留当前节点后，决定停多久 → 到点后前进
function _stepToNextSpot() {
  const list = props.scheme.spotList
  roamIdx.value += 1
  // 同步更新 marker 到当前节点（停留期间显示在节点上）
  const cur = list[roamIdx.value]
  if (cur) props.mapRef?.updateRoamMarker?.(cur.lon, cur.lat)

  // 时间轴滚动到当前节点
  nextTick(() => _scrollToRoamNode(roamIdx.value))

  // 已到终点 → 完成
  if (roamIdx.value >= list.length - 1) {
    roamState.value = ROAM_STATE.DONE
    return
  }

  // 停留：途经点短停，非途经点长停
  const stayMs = cur.stayMinutes > 0 ? STAY_MS_LONG : STAY_MS_SHORT
  scheduleNextStepOrDone(stayMs)
}
function scheduleNextStepOrDone(delay = 0) {
  _roamPauseTimer = setTimeout(() => {
    if (roamState.value !== ROAM_STATE.PLAYING) return
    _roamPauseTimer = null
    _startSegment()
  }, delay)
}

// 启动段内插值：从 roamIdx → roamIdx+1
function _startSegment() {
  const list = props.scheme.spotList
  const from = list[roamIdx.value]
  const to = list[roamIdx.value + 1]
  const dLon = to.lon - from.lon, dLat = to.lat - from.lat
  const totalDelta = Math.sqrt(dLon*dLon + dLat*dLat) || 0.001
  const segDurationMs = totalDelta / SPEED_PER_DEG
  _roamProgress = { fromIdx: roamIdx.value, toIdx: roamIdx.value + 1, startTime: performance.now(), durationMs: segDurationMs }
  tickRoam()
}

// rAF 节流的段内插值动画（OpenLayers 内部批渲染，rAF 天然 60fps 节流）
function tickRoam() {
  if (roamState.value !== ROAM_STATE.PLAYING || !_roamProgress) return
  const list = props.scheme.spotList
  const { fromIdx, toIdx, startTime, durationMs } = _roamProgress
  const from = list[fromIdx], to = list[toIdx]
  let t = Math.min(1, (performance.now() - startTime) / durationMs)
  // 用 easeInOutCubic 让移动更自然
  t = t < 0.5 ? 4*t*t*t : 1 - Math.pow(-2*t + 2, 3) / 2
  const lon = from.lon + (to.lon - from.lon) * t
  const lat = from.lat + (to.lat - from.lat) * t
  props.mapRef?.updateRoamMarker?.(lon, lat)

  if (t >= 1) {
    _roamProgress = null
    _stepToNextSpot()
  } else {
    _rafId = requestAnimationFrame(tickRoam)
  }
}

// 时间轴滚动到当前漫游节点
let _scrollThrottle = null
function _scrollToRoamNode(idx) {
  if (_scrollThrottle) return
  _scrollThrottle = setTimeout(() => {
    _scrollThrottle = null
    const axisEl = document.querySelector('.tt-axis')
    if (!axisEl) return
    const nodeEl = axisEl.querySelector(`[data-spot-idx="${idx}"]`) ||
                   Array.from(axisEl.querySelectorAll('.tt-node'))[idx]
    if (nodeEl) nodeEl.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, 30)
}

// ========== 切换 Tab / 切换方案时，重置 POI 高亮 + 清除漫游 ==========
watch(() => store.multiRightTab, (tab) => {
  if (tab !== 'timeline') {
    props.mapRef?.resetPoiMarkers?.()
    _lastHighlightId = null
    onRoamReset() // 切走 Tab 时停止漫游
  }
})
watch(() => store.currentSchemeId, () => {
  props.mapRef?.resetPoiMarkers?.()
  _lastHighlightId = null
  onRoamReset() // 切方案时停止漫游
})

// 组件卸载时清理
onUnmounted(() => {
  _cancelAllRoamTimers()
  props.mapRef?.clearRoamMarker?.()
})
</script>

<style scoped>
/* ========== 整体容器 ========== */
.trip-timeline {
  display:flex; flex-direction:column;
  padding: 4px 0 8px;
  height:100%;
}

/* ========== 顶部方案 chip 条 ========== */
.tt-scheme-bar {
  display:flex; gap:6px; margin-bottom:8px;
  flex-wrap:wrap;
}
.tt-scheme-chip {
  padding: 3px 10px;
  font-size:11px; border-radius:10px;
  border:1px solid var(--color-border);
  background:#fff; cursor:pointer;
  transition:all 0.15s;
  color:#666;
}
.tt-scheme-chip:hover { background:var(--color-tab-bg); }
.tt-scheme-chip.active {
  border-width:2px; font-weight:600;
  box-shadow: 0 1px 3px rgba(0,0,0,0.08);
}

/* ========== 方案总览 ========== */
.tt-summary {
  display:flex; gap:12px; padding:8px 10px;
  font-size:11px; color:#666;
  background: var(--color-tab-bg);
  border:1px solid var(--color-border);
  border-radius: var(--radius-card);
  margin-bottom:12px;
  flex-wrap:wrap;
}

/* ========== 纵向时间轴核心 ========== */
.tt-axis {
  position:relative;
  padding: 4px 0 40px 24px;
  flex:1; overflow-y:auto;
}

/* 贯穿红色竖线 */
.tt-axis-line {
  position:absolute;
  left: 8px; top: 22px; bottom: 42px;
  width: 2px;
  background: linear-gradient(to bottom, var(--color-primary) 0%, var(--color-primary) 60%, var(--color-border) 100%);
  opacity: 0.85;
}

/* ========== 节点 ========== */
.tt-node {
  position: relative;
  display:flex; align-items:flex-start;
  margin-bottom: 0;
}

/* 圆形节点（在线上） */
.tt-node-dot {
  position: absolute;
  left: -20px; top: 6px;
  width: 18px; height: 18px;
  border-radius: 50%;
  background: #fff;
  border: 2px solid var(--dot-color, var(--color-primary));
  box-shadow: 0 0 0 3px rgba(255,255,255,0.9), 0 1px 3px rgba(0,0,0,0.15);
  display:flex; align-items:center; justify-content:center;
  z-index: 2;
}
.tt-node-dot-num {
  font-size: 10px; font-weight:700;
  color: var(--dot-color, var(--color-primary));
  line-height: 1;
}

/* 节点卡片 */
.tt-node-card {
  flex:1;
  background: var(--color-card);
  border:1px solid var(--color-border);
  border-radius: var(--radius-card);
  padding: 8px 10px;
  cursor: pointer;
  transition: box-shadow 0.15s, border-color 0.15s, transform 0.15s;
  margin-bottom: 4px;
}
.tt-node-card:hover {
  border-color: var(--color-primary);
  box-shadow: 0 2px 8px rgba(156,56,56,0.2);
  transform: translateX(2px);
}
/* 起点/终点特殊样式 */
.tt-node-card.sticky {
  background: linear-gradient(135deg, var(--color-card) 0%, var(--color-tab-bg) 100%);
  border-left: 3px solid var(--color-primary);
}

/* 卡片内部 */
.tt-node-head {
  display:flex; align-items:center; gap:6px;
  margin-bottom: 4px;
  flex-wrap: wrap;
}
.tt-node-name {
  font-size: 12px; font-weight: 600;
  color: var(--color-primary);
}
.tt-node-stay {
  font-size: 10px; color: #846f5b;
  background: var(--color-tab-bg);
  padding: 1px 6px; border-radius: 2px;
}
.tt-node-stay.free {
  background: transparent; color: #999; font-style: italic;
}
.tt-node-tip {
  font-size: 11px; color: #666; line-height: 1.5;
  padding-top: 3px; border-top: 1px dashed var(--color-border);
}

/* ========== 节点间距标注 ========== */
.tt-seg {
  padding: 4px 0 4px 0;
  margin: 2px 0;
  position: relative;
}
.tt-seg-badge {
  display: flex; align-items: center; gap: 10px;
  padding: 4px 14px;
  font-size: 10px;
  color: #846f5b;
  background: rgba(233,220,184,0.4);
  border-radius: 12px;
  position: relative;
}
/* 三角指示（指向左侧时间轴线） */
.tt-seg-badge::before {
  content: '';
  position: absolute;
  left: -5px; top: 50%;
  transform: translateY(-50%);
  width: 0; height: 0;
  border-top: 5px solid transparent;
  border-bottom: 5px solid transparent;
  border-right: 5px solid rgba(233,220,184,0.4);
}
.tt-seg-dist { font-weight: 600; color: var(--color-primary); }
.tt-seg-mode { color: #666; }
.transfer-tag {
  display:inline-block; padding:0 4px; margin-left:2px;
  font-size:9px; background:#f9e79f; color:#7d6608;
  border-radius:2px;
}

/* ========== 🧭 漫游控件 ========== */
.tt-roam-bar {
  display:flex; align-items:center; gap:6px;
  padding:6px 8px;
  background: var(--color-tab-bg);
  border:1px solid var(--color-border);
  border-radius: var(--radius-card);
  margin-bottom:10px; flex-wrap:wrap;
}
.tt-roam-btn {
  padding:4px 10px; font-size:11px;
  border:1px solid var(--color-border); background:#fff;
  border-radius:2px; cursor:pointer;
  transition:all 0.15s; color:#555;
}
.tt-roam-btn:hover:not(:disabled) { color:var(--color-primary); border-color:var(--color-primary); }
.tt-roam-btn:disabled { opacity:0.45; cursor:not-allowed; }
.tt-roam-btn.play {
  background: var(--color-primary); color:#fff; border-color: var(--color-primary);
}
.tt-roam-btn.play:hover:not(:disabled) { background:#8a2e2e; }
.tt-roam-progress {
  font-size:11px; color:#846f5b; font-weight:600;
}
.tt-roam-dot {
  width:6px; height:6px; border-radius:50%;
  background:#27ae60;
  animation: blink 1s ease-in-out infinite;
}
@keyframes blink { 50% { opacity: 0.2; } }

/* 漫游中的节点高亮 */
.tt-node-card.roaming {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px rgba(156,56,56,0.18), 0 2px 8px rgba(156,56,56,0.25);
  transform: translateX(3px);
  background: linear-gradient(135deg, #fff 0%, rgba(255,235,230,0.6) 100%);
}

/* ========== 底部印章装饰 ========== */
.tt-axis-end {
  position:absolute; right: 8px; bottom: 0;
  font-size: 11px; font-weight: 700;
  color: var(--color-primary); opacity: 0.35;
  padding: 3px 5px;
  border: 1px solid var(--color-primary);
  border-radius: 2px;
  transform: rotate(-6deg);
  line-height: 1;
}

/* ========== 空态 ========== */
.tt-empty {
  flex:1; display:flex; flex-direction:column;
  align-items:center; justify-content:center;
  color: #aaa; padding: 40px 20px;
}
.tt-empty-icon { font-size: 40px; margin-bottom: 10px; opacity: 0.5; }
.tt-empty-text { font-size: 12px; }
</style>