<template>
  <div class="page-point-plan">

    <!-- ========== 左侧参数面板 ========== -->
    <aside class="plan-left">

      <!-- 起终点（搜索 + 地图拾取） -->
      <div class="sticky-card">
        <h3 class="card-title">📍 起终点</h3>

        <!-- 🔍 起点搜索 -->
        <div class="endpoint-search-block">
          <div class="endpoint-label-row">
            <span class="endpoint-dot start"></span><span>起点</span>
            <button v-if="store.selectedStart" class="ep-clear-btn" @click="clearEp('start')">✕</button>
          </div>
          <div class="ep-input-wrap" :class="{active: activeField==='start'}">
            <input
              v-model="kwStart"
              type="text"
              placeholder="输入景点名或坐标…"
              @focus="activeField='start'"
              @blur="onBlurField"
              @keydown.enter="onEnterSearch('start')"
            />
            <div v-if="activeField==='start' && kwStart && kwStart.trim().length >= 1 && matchedPois('start').length" class="ep-dropdown">
              <div
                v-for="p in matchedPois('start').slice(0,6)"
                :key="p.id"
                class="ep-dropdown-item"
                @mousedown.prevent="applyPoi('start', p)"
              >
                <span class="ep-d-name">{{ p.name }}</span>
                <span class="ep-d-sub">{{ p.category }}</span>
              </div>
            </div>
          </div>

          <div class="ep-coord-hint">{{ store.selectedStart ? format(store.selectedStart) : '未设置' }}</div>
        </div>

        <!-- 🔍 终点搜索 -->
        <div class="endpoint-search-block">
          <div class="endpoint-label-row">
            <span class="endpoint-dot end"></span><span>终点</span>
            <button v-if="store.selectedEnd" class="ep-clear-btn" @click="clearEp('end')">✕</button>
          </div>
          <div class="ep-input-wrap" :class="{active: activeField==='end'}">
            <input
              v-model="kwEnd"
              type="text"
              placeholder="输入景点名或坐标…"
              @focus="activeField='end'"
              @blur="onBlurField"
              @keydown.enter="onEnterSearch('end')"
            />
            <div v-if="activeField==='end' && kwEnd && kwEnd.trim().length >= 1 && matchedPois('end').length" class="ep-dropdown">
              <div
                v-for="p in matchedPois('end').slice(0,6)"
                :key="p.id"
                class="ep-dropdown-item"
                @mousedown.prevent="applyPoi('end', p)"
              >
                <span class="ep-d-name">{{ p.name }}</span>
                <span class="ep-d-sub">{{ p.category }}</span>
              </div>
            </div>
          </div>
          <div class="ep-coord-hint">{{ store.selectedEnd ? format(store.selectedEnd) : '未设置' }}</div>
        </div>

        <div class="btn-row">
          <button v-if="!store.isSelectPointMode" class="btn-secondary flex1" @click="store.toggleSelectPoint()">📍 开启选点</button>
          <button v-else class="btn-secondary flex1" @click="store.toggleSelectPoint()">退出选点</button>
          <button class="btn-secondary flex1" @click="doClearAll">🗑️ 清空</button>
        </div>
      </div>

      <!-- 出行模式 -->
      <div class="sticky-card">
        <h3 class="card-title">🚶 出行方式</h3>
        <div class="mode-switch">
          <button class="mode-btn" :class="{active: travelMode==='walk'}" @click="travelMode='walk'">🚶 纯步行</button>
          <button class="mode-btn" :class="{active: travelMode==='metro'}" @click="travelMode='metro'">🚇 地铁+步行</button>
        </div>
      </div>

      <!-- 动态路网仿真（封闭道路选择） -->
      <div class="sticky-card">
        <h3 class="card-title">🚧 动态路网仿真</h3>
        <div class="hint-row">模拟选择封闭路段，查看绕行规划效果</div>
        <select v-model="blockedSel" class="full-select">
          <option value="">不封闭（正常路网）</option>
          <option v-for="seg in store.blockedSegments" :key="seg.segmentId" :value="seg.segmentId">
            {{ seg.name }} · {{ seg.hint }}
          </option>
        </select>
      </div>

      <button class="btn-primary plan-btn" :disabled="!store.hasBothEndpoints() || loading" @click="handlePlan">
        {{ loading ? '规划中...' : '🎯 规划路线' }}
      </button>
    </aside>

    <!-- ========== 中间地图（真实 OpenLayers） ========== -->
    <main class="plan-center">
      <MapContainer
        ref="mapRef"
        @points-picked="onPointsPicked"
        @poi-click="onPoiClick"
      >
        <!-- 🆕 统一 POI 浮层弹窗（通过 Overlay 跟随地图点位） -->
        <template #poi-popup>
          <PoiPopupCard
            :poi-data="currentPoi"
            :visible="!!currentPoi"
            mode="point-plan"
            @close="closePopup"
            @set-start="() => setPoiAs('start')"
            @set-end="() => setPoiAs('end')"
          />
        </template>
      </MapContainer>

      <!-- 🎯 右上角地图控件：仅保留复位 -->
      <div class="map-controls">
        <button class="ctrl-btn" title="🎯 复位到成都" @click="handleResetView">🎯</button>
      </div>

      <!-- 选点模式提示条（贴地图顶部） -->
      <div v-if="store.isSelectPointMode" class="pick-hint">
        📍 选点模式：在地图上点击「起点」位置 → 再点击「终点」位置
      </div>
    </main>

    <!-- ========== 右侧结果面板 ========== -->
    <aside class="plan-right">
      <div class="right-tabs">
        <button class="tab-btn" :class="{active: rightTab==='list'}" @click="rightTab='list'">📋 点位序列</button>
        <button class="tab-btn" :class="{active: rightTab==='journal'}" @click="rightTab='journal'">📖 路线预览</button>
      </div>

      <!-- Tab1：点位序列 -->
      <div v-if="rightTab==='list'" class="right-content">
        <div v-if="!schemeList.length" class="empty-card sticky-card">
          💡 拾取起终点后点击「规划路线」
        </div>
        <template v-for="s in schemeList" :key="s.schemeId">
          <div class="scheme-card sticky-card" :class="{ active: store.currentSchemeId===s.schemeId }" @click="store.setCurrentScheme(s.schemeId)">
            <div class="scheme-title">
              <span class="scheme-color" :style="{background: schemeColor(s)}"></span>
              <strong>{{ s.schemeName }}</strong>
            </div>
            <div class="scheme-metrics">
              <span>📍 {{ s.totalDistance }}</span>
              <span>⏱️ {{ s.totalTravelTime }}</span>
              <span v-if="s.transferCount > 0">🔄 换乘{{ s.transferCount }}次</span>
            </div>
            <div v-if="s.isSnapAdjusted" class="snap-warning">
              ⚠️ 路网数据未覆盖此区域（起点偏差{{ Math.round(s.startSnapDistanceM) }}m，终点偏差{{ Math.round(s.endSnapDistanceM) }}m），接入段为直线估算
            </div>
            <ul class="spot-list">
              <li v-for="(sp, i) in s.spotList" :key="sp.spotId">{{ i+1 }}. {{ sp.name }}</li>
            </ul>
          </div>
        </template>
      </div>

      <!-- Tab2：路线预览（手账卡片样式 + 路线摘要面板） -->
      <div v-else class="right-content">
        <div v-if="!schemeList.length" class="empty-card sticky-card">
          💡 规划后展示路线预览
        </div>
        <div v-for="(s, i) in schemeList" :key="s.schemeId"
          class="journal-card" :class="{ active: store.currentSchemeId===s.schemeId }"
          :style="{transform: `rotate(${(i-0.5)*1.2}deg)`}"
          @click="store.setCurrentScheme(s.schemeId)"
        >
          <h4 style="font-size:13px; color:var(--color-primary); font-weight:700;">{{ s.schemeName }}</h4>
          <div class="journal-meta">
            📏 {{ s.totalDistance }} · ⏱️ {{ s.totalTravelTime }}
            <span v-if="s.transferCount>0"> · 🔄 换乘{{ s.transferCount }}次</span>
          </div>
          <div v-if="travelMode==='metro'" class="journal-tag">🚇 地铁+步行</div>
          <div v-if="blockedSel" class="journal-tag warn">⚠️ 封闭道路仿真已启用</div>
          <ol class="journal-spots">
            <li v-for="sp in s.spotList" :key="sp.spotId">{{ sp.name }}</li>
          </ol>
        </div>

        <!-- 路线摘要面板（跟随当前激活方案） -->
        <div v-if="activeScheme" class="rs-wrapper">
          <RouteSummary
            :scheme="activeScheme"
            :mapRef="mapRef"
            :schemeColor="schemeColor(activeScheme)"
            :travelMode="travelMode"
          />
        </div>
      </div>
    </aside>


  </div>
</template>

<script setup>
import { ref, watch, computed, onMounted, onUnmounted } from 'vue'
import MapContainer from '@/components/MapContainer.vue'
import PoiPopupCard from '@/components/PoiPopupCard.vue'
import RouteSummary from '@/components/RouteSummary.vue'
import { useGlobalStore } from '@/store'
import { routeApi } from '@/api/route'
import { wgs84ToWebMerc } from '@/utils'
import { speak, stopSpeak } from '@/utils/speech'
import { searchPois } from '@/utils/intentParser'

const store = useGlobalStore()
const mapRef = ref(null)
// ✅ 不再单独拉 POI —— App.vue 启动时 _initNlu() 已 fetchScenicPois → store.globalPois + initIntentParser
// searchPois 内部用 intentParser._poiList（同一数据源）

// ========== 页面初始化 ==========
onMounted(async () => {
  // 🔴 默认 click-poi：点地图 POI → 弹窗 → 🔊 朗读可见
  mapRef.value?.setClickMode?.('click-poi')
  // ✅ 不再自己拉 POI —— store.globalPois 和 intentParser._poiList 已同步（App.vue _initNlu 完成）

  // ========== 🔴 语音触发消费 ==========
  const autoPlan = store.consumeVoiceAutoPlan?.()
  console.log('[PointPlan] 🎙️ 语音标记 autoPlan=', autoPlan,
              'hasBoth=', store.hasBothEndpoints())

  if (autoPlan === 'point' && store.hasBothEndpoints()) {
    setTimeout(() => {
      console.log('[PointPlan] 🚀 语音触发自动规划 handlePlan()')
      handlePlan()
    }, 600)
  }
})

// 🔴 全局事件：App.vue 已在 point-plan 页时触发
function _onAutoPlanPoint() {
  if (store.hasBothEndpoints()) handlePlan()
}
window.addEventListener('intent:auto-plan-point', _onAutoPlanPoint)

// 🆕 语音「清除路线」→ 完全复用 doClearAll()，和页面 🗑️ 清空按钮行为 100% 一致
function _onClearRoute() {
  doClearAll()
}
window.addEventListener('intent:clear-route', _onClearRoute)

onUnmounted(() => {
  window.removeEventListener('intent:auto-plan-point', _onAutoPlanPoint)
  window.removeEventListener('intent:clear-route', _onClearRoute)
})

// 🔍 起终点搜索状态
const kwStart = ref('')
const kwEnd = ref('')
const activeField = ref('')  // 'start' | 'end' | ''  — 当前聚焦哪个输入框

// POI 模糊匹配（加相关度排序 + 中文关键词清洗）
function matchedPois(which) {
  const rawKw = (which === 'start' ? kwStart.value : kwEnd.value).trim()
  if (!rawKw) return []
  // 🆕 清洗：去掉常见噪声词 + 提取有效关键词
  const kw = _cleanKeyword(rawKw)
  if (!kw) return []
  const kwLower = kw.toLowerCase()

  // 🆕 打分排序
  const scored = []
  for (const p of allPois.value) {
    let score = 0
    const nameL = (p.name || '').toLowerCase()
    const descL = (p.description || '').toLowerCase()
    const catL  = (p.category || '').toLowerCase()
    const typeL = (p.type || '').toLowerCase()

    if (nameL === kwLower)        score += 100  // 精确匹配
    if (nameL.startsWith(kwLower)) score += 60  // 前缀匹配
    if (nameL.includes(kwLower))   score += 30  // name 包含
    if (typeL.includes(kwLower))   score += 20  // type（原始分类）包含
    if (descL.includes(kwLower))   score += 10  // description 包含
    if (catL.includes(kwLower))    score += 5   // category（归一化）包含

    if (score > 0) scored.push({ p, score })
  }
  // 降序排列，去掉尾部低分
  scored.sort((a, b) => b.score - a.score)
  return scored.slice(0, 15).map(s => s.p)  // 最多 15 条
}

/** 🆕 关键词清洗：去掉地名后缀、标点等噪声 */
function _cleanKeyword(raw) {
  if (!raw) return ''
  // 去掉标点
  let s = raw.replace(/[\s\/\\\(\)（）\[\]【】,，。.、;:：；!?！？]/g, '')
  // 去掉常见地名后缀（用户可能只输关键词，但去掉更准）
  const suffixes = ['博物馆', '景区', '风景区', '公园', '广场', '古镇', '遗址', '馆', '寺', '庙', '祠', '阁', '楼', '堂', '院', '林', '园', '中心', '基地', '街区', '驿站', '故居', '纪念馆', '艺术馆', '动物园', '植物园', '水族馆', '乐园', '游乐场', '度假村', '温泉', '酒店', '客栈', '小吃街', '老街', '古城', '小镇', '乐园', '花园', '山庄']
  // 保留原词（去掉后缀可能过度），但如果原词太长（>6字），尝试去掉后缀
  if (s.length > 6) {
    for (const suf of suffixes) {
      if (s.endsWith(suf) && s.length > suf.length + 2) {
        s = s.slice(0, -suf.length)
        break
      }
    }
  }
  return s
}

// 应用选中的 POI 到起终点
function applyPoi(which, poi) {
  if (which === 'start') {
    store.setSelectedStart({ name: poi.name, lon: poi.lon, lat: poi.lat })
    kwStart.value = poi.name
  } else {
    store.setSelectedEnd({ name: poi.name, lon: poi.lon, lat: poi.lat })
    kwEnd.value = poi.name
  }
  activeField.value = ''
  mapRef.value?.flyToPoi(poi.lon, poi.lat, 16)
  // 🆕 地图立刻显示端点 marker + POI 名称
  mapRef.value?.setEndpointMarker?.(which, poi.lon, poi.lat, poi.name)
}

// 按回车：尝试解析坐标字符串；否则取第一个匹配 POI
function onEnterSearch(which) {
  const kw = (which === 'start' ? kwStart.value : kwEnd.value).trim()
  if (!kw) return
  // 坐标模式：104.053,30.663 或 104.053 30.663 或 [104.053,30.663]
  const coordMatch = kw.match(/^\s*\[?\s*(-?\d+\.\d+)\s*[,\s]\s*(-?\d+\.\d+)\s*\]?\s*$/)
  if (coordMatch) {
    const lon = parseFloat(coordMatch[1])
    const lat = parseFloat(coordMatch[2])
    if (lon > 73 && lon < 135 && lat > 18 && lat < 54) {  // 中国范围
      if (which === 'start') store.setSelectedStart({ name: '起点', lon, lat })
      else store.setSelectedEnd({ name: '终点', lon, lat })
      activeField.value = ''
      mapRef.value?.flyToPoi(lon, lat, 15)
      mapRef.value?.setEndpointMarker?.(which, lon, lat, which === 'start' ? '起点' : '终点')
      return
    }
  }
  // POI 模式：取第一个匹配
  const first = matchedPois(which)[0]
  if (first) applyPoi(which, first)
}

function clearEp(which) {
  if (which === 'start') { store.selectedStart = null; kwStart.value = ''; mapRef.value?.clearEndpointMarker('start') }
  else { store.selectedEnd = null; kwEnd.value = ''; mapRef.value?.clearEndpointMarker('end') }
  // 端点一改，路线也该作废
  schemeList.value = []
  store.setCurrentScheme('')
  mapRef.value?.clearAll?.()
}

// 🎯 仅复位视角到成都中心 + 关闭弹窗
function handleResetView() {
  closePopup?.()
  mapRef.value?.resetView?.()
}

// 🗑️ 完整清空：起终点 + 搜索框 + 路线 + 复位视角
function doClearAll() {
  store.clearEndpoints()
  kwStart.value = ''
  kwEnd.value = ''
  activeField.value = ''
  schemeList.value = []
  store.setCurrentScheme('')
  blockedSel.value = ''
  mapRef.value?.clearAll?.()
}

// 右上角 ⟳ 按钮：清空 + 复位视角
function handleRefresh() {
  closePopup?.()
  doClearAll()
  mapRef.value?.resetView?.()
}

function onBlurField() {
  setTimeout(() => activeField.value = '', 150)  // 让 mousedown.prevent 有机会执行
}

const travelMode = ref('walk')
const blockedSel = ref('')
const rightTab = ref('list')
const loading = ref(false)
const schemeList = ref([])

// 🆕 切换出行方式 / 封闭道路 → 自动重规划，保证左右同步
watch(travelMode,     () => { if (store.selectedStart && store.selectedEnd) handlePlan() })
watch(blockedSel,     () => { if (store.selectedStart && store.selectedEnd) handlePlan() })


// 🔴 watch store.isSelectPointMode → 用户手动切选点模式
watch(() => store.isSelectPointMode, (on) => {
  if (on) {
    mapRef.value?.setClickMode?.('pick-endpoint')
  } else {
    mapRef.value?.setClickMode?.('click-poi')
  }
}, { immediate: true })

// ========== MapContainer → store 起终点联动 ==========
function onPointsPicked({ start, end }) {
  // MapContainer pick-endpoint 模式下会依次 emit 两次 points-picked
  // start/end 都是 [lon, lat] (WGS84)，这里包成完整 POI 对象（name 兜底用起点/终点）
  if (start) store.setSelectedStart({ name: '起点', lon: start[0], lat: start[1] })
  if (end)   store.setSelectedEnd({ name: '终点', lon: end[0], lat: end[1] })
}
// ========== POI 悬浮卡片 ==========
const showPoiPopup = ref(false)
const currentPoi = ref(null)
function onPoiClick(poiData) {
  currentPoi.value = poiData
  showPoiPopup.value = true
}
function closePopup() { currentPoi.value = null; showPoiPopup.value = false; mapRef.value?.clearPersistHighlight?.() }

// ========== TTS 播报 ==========
const ttsSpeaking = ref(false)
function toggleSpeakPoi() {
  if (ttsSpeaking.value) {
    stopSpeak(); ttsSpeaking.value = false; return
  }
  if (!currentPoi.value) return
  const p = currentPoi.value
  const text = `景点：${p.name}。${p.description || ''}。建议停留 ${p.stayDuration || 30} 分钟。`
  const r = speak(text, { onEnd: () => ttsSpeaking.value = false }, { profile: 'poi' })
  if (r.ok) ttsSpeaking.value = true
}

function setPoiAs(which) {
  if (!currentPoi.value) return
  const poi = { name: currentPoi.value.name, lon: currentPoi.value.lon, lat: currentPoi.value.lat }
  if (which === 'start') store.setSelectedStart(poi)
  else store.setSelectedEnd(poi)
  showPoiPopup.value = false
}

// ========== 封闭道路 → MapContainer 渲染红色高亮 + 🆕 自动重规划 ==========
watch(blockedSel, v => {
  v ? store.setBlockedSegment(v) : store.clearBlockedSegment()
  if (v) {
    const seg = store.blockedSegments.find(s => s.segmentId === v)
    if (seg) mapRef.value?.renderBlockedSegment(seg)
  } else {
    mapRef.value?.clearBlockedAndDetour?.()
  }
  // 🆕 如果已有起终点，自动重新规划（绕行效果立刻可见）
  if (store.hasBothEndpoints()) {
    handlePlan()
  }
})

// ========== 方案切换 → MapContainer 路线高亮联动 ==========
watch(() => store.currentSchemeId, id => {
  if (!id) return
  schemeList.value.forEach(s => {
    // schemeList 渲染时已调用 addRouteOption，这里只切换 active
    mapRef.value?.setActiveRoute?.(id)
  })
})

// ========== 规划完成 → MapContainer 分色渲染多方案路线 ==========
watch(schemeList, list => {
  try {
    // 空数组：清干净所有路线 + 方案
    if (!list.length) {
      mapRef.value?.clearAll?.()
      store.setCurrentScheme('')
      return
    }
    // 正常：先清空旧路线，再逐条渲染
    if (!store.currentSchemeId) store.setCurrentScheme(list[0].schemeId)
    mapRef.value?.clearAll?.()
    // 🔴 clearAll 会清掉 start/end marker，这里重画回来
    if (store.selectedStart) {
      mapRef.value?.setEndpointMarker?.('start', store.selectedStart.lon, store.selectedStart.lat, store.selectedStart.name || '起点')
    }
    if (store.selectedEnd) {
      mapRef.value?.setEndpointMarker?.('end', store.selectedEnd.lon, store.selectedEnd.lat, store.selectedEnd.name || '终点')
    }
    list.forEach(scheme => {
      const gj = scheme.routeGeoJson
      if (!gj?.features?.[0]?.geometry?.coordinates) return
      const coords = gj.features[0].geometry.coordinates
      // 🆕 单点规划的 segments 是节点级（有 mode='walk'/'metro'/'transfer' + coords），直接传
      const segList = Array.isArray(scheme.segments) ? scheme.segments : []
      mapRef.value?.addRouteOption?.({
        optionId: scheme.schemeId,
        mode: travelMode.value,
        color: schemeColor(scheme),
        coordinates: coords,
        segments: segList  // 🆕 把后端返回的分段传给地图，按段渲染线型
      })
    })
    setTimeout(() => mapRef.value?.fitAllRoutes?.(), 100)
  } catch (e) {
    console.warn('[PointPlan] 路线渲染异常（不影响规划结果）:', e)
  }
})

const activeScheme = computed(() => schemeList.value.find(s => s.schemeId === store.currentSchemeId) || null)

function format(poi) {
  if (!poi) return '—'
  // 兼容两种来源：POI 对象 {lon, lat} 或兜底坐标数组 [lon, lat]
  const lon = poi.lon ?? poi[0]; const lat = poi.lat ?? poi[1]
  const name = poi.name
  return name ? `${name} (${lon.toFixed(3)}, ${lat.toFixed(3)})` : `${lon.toFixed(3)}, ${lat.toFixed(3)}`
}
function schemeColor(s) {
  const id = typeof s === 'string' ? s : s.schemeId
  const blocked = typeof s === 'string' ? false : !!s.isBlocked
  if (blocked) return '#f39c12'
  const map = { 'scheme-A': '#27ae60', 'scheme-B': '#e74c3c', 'scheme-C': '#3498db' }
  return map[id] || '#888'
}

async function handlePlan() {
  if (!store.hasBothEndpoints()) return
  loading.value = true
  try {
    const res = await routeApi.planRoute({
      startPoi: store.selectedStart,   // 完整 POI 对象 {name, lon, lat}
      endPoi:   store.selectedEnd,
      mode: travelMode.value,
      blockedSegmentId: blockedSel.value || null
    })
    schemeList.value = res.schemeList
    store.setCurrentScheme(res.schemeList[0].schemeId)
  } finally { loading.value = false }
}
</script>

<style scoped>
.page-point-plan { width:100%; height:100%; display:flex; padding:16px; gap:16px; }
.plan-left { width:280px; display:flex; flex-direction:column; gap:12px; overflow-y:auto; flex-shrink:0; }
.plan-center { flex:1; background:var(--color-card); border:1px solid var(--color-border); border-radius:var(--radius-card); overflow:hidden; }
.plan-right { width:320px; display:flex; flex-direction:column; overflow-y:auto; flex-shrink:0; }

.card-title { font-size:13px; font-weight:600; color:var(--color-primary); margin:0 0 10px; padding-bottom:6px; border-bottom:1px dashed var(--color-border); }
.hint-row { font-size:11px; color:#999; margin-bottom:8px; line-height:1.5; }
.endpoint-row { display:flex; align-items:center; gap:6px; font-size:12px; padding:3px 0; }
.endpoint-dot { width:10px; height:10px; border-radius:50%; flex-shrink:0; }
.endpoint-dot.start { background:#27ae60; }
.endpoint-dot.end { background:#e74c3c; }
.endpoint-label { width:32px; color:#666; }
/* 📍 起终点搜索区块 */
.endpoint-search-block { margin-bottom:12px; }
.endpoint-label-row { display:flex; align-items:center; gap:6px; font-size:12px; color:#555; margin-bottom:4px; }
.ep-clear-btn { margin-left:auto; border:none; background:none; color:#aaa; font-size:12px; cursor:pointer; padding:0 4px; }
.ep-clear-btn:hover { color:#e74c3c; }

.ep-input-wrap { position:relative; }
.ep-input-wrap input {
  width:100%; padding:7px 10px; font-size:12px; box-sizing:border-box;
  border:1px solid var(--color-border); border-radius:var(--radius-btn);
  background:#fff; outline:none; transition:border-color 0.15s;
}
.ep-input-wrap.active input,
.ep-input-wrap input:focus { border-color:var(--color-primary); box-shadow:0 0 0 2px rgba(156,56,56,0.1); }

.ep-dropdown {
  position:absolute; left:0; right:0; top:calc(100% + 2px); z-index:100;
  max-height:220px; overflow-y:auto;
  background:#fff; border:1px solid var(--color-border); border-radius:var(--radius-btn);
  box-shadow:0 4px 12px rgba(0,0,0,0.12);
}
.ep-dropdown-item {
  padding:6px 10px; font-size:12px; cursor:pointer;
  border-bottom:1px solid #f5f5f5; display:flex; justify-content:space-between; align-items:center;
}
.ep-dropdown-item:last-child { border-bottom:none; }
.ep-dropdown-item:hover { background:rgba(156,56,56,0.08); }
.ep-d-name { color:#333; font-weight:500; }
.ep-d-sub { color:#999; font-size:10px; }

.ep-coord-hint { font-size:10px; color:#aaa; margin-top:3px; }

.endpoint-val { flex:1; color:#333; font-family:monospace; font-size:11px; }
.btn-row { display:flex; gap:6px; margin-top:8px; }
.flex1 { flex:1; }
.mode-switch { display:flex; gap:6px; }
.mode-btn { flex:1; padding:8px; border:1px solid var(--color-border); background:#fff; border-radius:var(--radius-btn); font-size:12px; cursor:pointer; }
.mode-btn.active { background:var(--color-primary); color:#fff; border-color:var(--color-primary); }
.full-select { width:100%; padding:7px; border:1px solid var(--color-border); border-radius:var(--radius-btn); font-size:12px; background:#fff; }
.plan-btn { margin-top:auto; padding:12px; font-size:14px; }

.right-tabs { display:flex; border-bottom:1px solid var(--color-border); flex-shrink:0; }
.tab-btn { flex:1; padding:8px; border:none; background:transparent; font-size:12px; cursor:pointer; color:#666; border-bottom:2px solid transparent; }
.tab-btn.active { background:var(--color-tab-bg); color:var(--color-primary); font-weight:600; border-bottom-color:var(--color-primary); }
.right-content { flex:1; overflow-y:auto; padding-top:8px; }

.empty-card { text-align:center; color:#888; font-size:12px; }
.rs-wrapper {
  margin-top:12px; padding:10px;
  background:#fff;
  border:1px solid var(--color-border);
  border-radius: var(--radius-card);
}
.scheme-card { margin-top:8px; cursor:pointer; transition:all 0.15s; }
.scheme-card.active { border-color:var(--color-primary); box-shadow:0 0 0 1px var(--color-primary); }
.scheme-title { display:flex; align-items:center; gap:8px; font-size:13px; color:var(--color-text); margin-bottom:4px; }
.scheme-color { width:12px; height:12px; border-radius:50%; flex-shrink:0; }
.scheme-metrics { font-size:11px; color:#666; margin:4px 0; display:flex; gap:10px; flex-wrap:wrap; }
.snap-warning { font-size:11px; color:#a05a1c; background:#fff3cd; border:1px solid #ffc107; border-radius:4px; padding:6px 8px; margin:6px 0; line-height:1.4; }
.spot-list { list-style:none; padding:0; margin:6px 0 0; font-size:12px; color:#555; }
.spot-list li { padding:2px 0; }

.journal-card { margin-top:12px; cursor:pointer; transition:transform 0.15s; }
.journal-card.active { box-shadow:0 0 0 2px var(--color-primary); }
.journal-card:hover { transform:rotate(0deg) translateY(-2px) !important; }
.journal-meta { font-size:11px; color:#888; margin:4px 0 8px; }
.journal-tag { display:inline-block; font-size:10px; padding:1px 6px; border-radius:2px; background:var(--color-tab-bg); color:#666; margin-right:4px; margin-bottom:4px; }
.journal-tag.warn { background:#fdecea; color:#e74c3c; }
.journal-spots { list-style:none; padding:0; margin:6px 0 0; font-size:12px; color:#555; }
.journal-spots li { padding:3px 0; border-bottom:1px dotted var(--color-border); }
.journal-spots li:last-child { border-bottom:none; }

/* 选点模式提示条 */
.pick-hint {
  position:absolute; top:10px; left:50%; transform:translateX(-50%);
  background:rgba(156,56,56,0.92); color:#fff;
  padding:6px 18px; border-radius:2px;
  font-size:12px; font-weight:600;
  box-shadow:0 2px 8px rgba(156,56,56,0.3);
  z-index:10;
}
/* plan-center 需要 position:relative 让 pick-hint / map-controls 绝对定位 */
.plan-center { position:relative; }

/* 右上角地图控件（🎯 复位） */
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

/* ========== POI 弹窗喇叭按钮 ========== */
.poi-title-row {
  display:flex; align-items:center; justify-content:space-between;
  margin:4px 0 6px;
}
.poi-title-row h3 { margin:0; }
.tts-btn {
  width:26px; height:26px; border-radius:50%;
  border:1px solid var(--color-primary, #c44536);
  background:#fff; cursor:pointer; font-size:12px;
  display:flex; align-items:center; justify-content:center;
  transition:all 0.15s;
}
.tts-btn:hover { background:var(--color-primary, #c44536); color:#fff; }
.tts-btn.speaking {
  background:var(--color-primary, #c44536); color:#fff;
  animation: tts-breathe 1.4s ease-in-out infinite;
}
@keyframes tts-breathe {
  0%,100% { transform:scale(1); }
  50%     { transform:scale(1.12); }
}
</style>