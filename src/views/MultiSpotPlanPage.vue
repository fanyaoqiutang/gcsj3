<!-
  【页面 3：多景点游览规划 · 严格对齐总体设计文档】
  非多日/Day分组业务，是 TSP 多点串联游览
  左侧：批量添加 POI / TSP自动/手动排序 / 游览时长约束 / 出行模式 / 封闭道路
  右侧：双Tab（可拖拽景点列表 / 手账预览），多方案切换
  🔴 普通页面不暴露 Dijkstra/A* 算法名词
-->
<template>
  <div class="page-multi-spot">

    <!-- ========== 左侧参数面板 ========== -->
    <aside class="plan-left">

      <!-- POI 搜索 + 批量添加 -->
      <div class="sticky-card">
        <h3 class="card-title">🎯 景点选择</h3>

        <!-- 🔍 搜索框 -->
        <div class="poi-search">
          <input
            v-model="poiKeyword"
            type="text"
            placeholder="搜索景点名称或关键词…"
            class="poi-search-input"
          />
          <span v-if="poiKeyword" class="poi-search-clear" @click="poiKeyword=''">✕</span>
        </div>

        <!-- 过滤后的勾选列表 -->
        <div v-if="filteredPois.length" class="poi-check-list">
          <label v-for="p in filteredPois" :key="p.id" class="poi-check-item">
            <input type="checkbox"
              :checked="store.multiPoiList.some(x => x.id === p.id)"
              @change="togglePoi(p)" />
            <span class="poi-name">{{ p.name }}</span>
          </label>
        </div>

        <!-- 空态：搜不到 -->
        <div v-else class="poi-search-empty">
          {{ poiKeyword ? `没有找到包含「${poiKeyword}」的景点` : '暂无可用景点' }}
        </div>

        <!-- 已选数量提示 + 清空 -->
        <div v-if="store.multiPoiList.length" class="add-btn-row">
          <span class="add-count">已选 {{ store.multiPoiList.length }} 个</span>
          <button class="btn-secondary" style="flex:1;" @click="doClearAll">🗑️ 清空</button>
        </div>
      </div>

      <!-- 排序模式 -->
      <div class="sticky-card">
        <h3 class="card-title">🧭 游览规划方式</h3>
        <div class="mode-switch">
          <button class="mode-btn" :class="{active: sortMode==='tsp'}" @click="sortMode='tsp'">✨ 智能推荐最优路线</button>
          <button class="mode-btn" :class="{active: sortMode==='manual'}" @click="sortMode='manual'">✋ 自己选择游览顺序</button>
        </div>
        <div v-if="sortMode==='manual'" class="hint-row" style="margin-top:8px;">
          💡 规划完成后可在右侧调整景点顺序
        </div>
      </div>

      <!-- 时长约束（4.4 功能） -->
      <div class="sticky-card">
        <h3 class="card-title">⏱️ 游览时长约束</h3>
        <label class="switch-row">
          <input type="checkbox" v-model="enableDuration" />
          <span>启用时长智能推荐</span>
        </label>
        <div v-if="enableDuration" style="margin-top:8px;">
          <div class="input-row">
            <input type="number" v-model.number="timeLimit" min="30" step="10" />
            <span class="unit">分钟</span>
          </div>
          <div class="budget-presets">
            <button v-for="p in [120, 240, 360, 480]" :key="p" class="preset-btn" @click="timeLimit = p">{{ p }}min</button>
          </div>
          <div class="hint-row" style="margin-top:6px;">
            💡 系统会按"价值密度贪心"自动筛选景点，优先保留评分高+路线短的点
          </div>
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

      <!-- 封闭道路 -->
      <div class="sticky-card">
        <h3 class="card-title">🚧 动态路网仿真</h3>
        <select v-model="blockedSel" class="full-select">
          <option value="">不封闭</option>
          <option v-for="seg in store.blockedSegments" :key="seg.segmentId" :value="seg.segmentId">
            {{ seg.name }} · {{ seg.hint }}
          </option>
        </select>
      </div>

      <!-- 🆕 时长提示条（集中在规划按钮上方） -->
      <div v-if="enableDuration && durationWarn" class="duration-notice" :class="durationWarn.type">
        <!-- 手动模式超限：黄色提示 + 自动精简按钮 -->
        <template v-if="durationWarn.type === 'manual-overtime'">
          <div class="dn-row">
            <span class="dn-icon">⚠️</span>
            <span class="dn-text">预估总时长 <strong>{{ durationWarn.estimatedMin }}分钟</strong>，超过限制 <strong>{{ durationWarn.limitMin }}分钟</strong>，行程紧凑建议精简景点</span>
          </div>
          <button class="btn-prune" :disabled="loading" @click="handleAutoPrune">
            {{ loading ? '精简中...' : '🔧 自动精简景点（价值密度优先）' }}
          </button>
        </template>
        <!-- tsp 模式自动剔除：蓝色提示保留了多少 -->
        <template v-else-if="durationWarn.type === 'tsp-pruned'">
          <div class="dn-row">
            <span class="dn-icon">🔧</span>
            <span class="dn-text">为满足 {{ durationWarn.limitMin }}分钟 约束，系统已自动保留 <strong>{{ durationWarn.keptCount }}/{{ durationWarn.originalCount }}个景点</strong>（预估 {{ durationWarn.estimatedMin }}分钟）</span>
          </div>
        </template>
      </div>
      <!-- 🆕 失败提示（区分业务提示和服务报错） -->
      <div v-if="failedMessage" class="duration-notice failed">
        <div class="dn-row">
          <span class="dn-icon">🚫</span>
          <span class="dn-text">{{ failedMessage }}</span>
        </div>
      </div>

      <button class="btn-primary plan-btn" :disabled="(store.multiPoiList.length < 2) || loading || (enableDuration && (!timeLimit || timeLimit < 30))" @click="handlePlan">
        {{ loading ? '规划中...' : (store.multiPoiList.length < 2 ? '⚠️ 至少需要 2 个景点' : (enableDuration ? `⏱️ ${timeLimit}分钟时长推荐（${store.multiPoiList.length}个）` : `🎯 规划路线（${store.multiPoiList.length}个景点）`)) }}
      </button>
      <!-- 🆕 只剩 1 个景点时的醒目提示 -->
      <div v-if="store.multiPoiList.length === 1 && !enableDuration" class="duration-notice warn" style="margin-top:8px;">
        <span class="dn-text">⚠️ 规划路线至少需要 <strong>2 个景点</strong>，请再选一个吧</span>
      </div>
    </aside>

    <!-- ========== 中间地图 ========== -->
    <main class="plan-center">
      <MapContainer ref="mapRef" @poi-click="onPoiClick">
        <!-- 🆕 统一 POI 浮层弹窗（通过 Overlay 跟随地图点位） -->
        <template #poi-popup>
          <PoiPopupCard
            :poi-data="currentPoi"
            :visible="!!currentPoi"
            mode="multi-spot"
            :is-poi-added="isPoiAdded"
            @close="closePopup"
            @add-to-list="addPoiToList"
          />
        </template>
      </MapContainer>

      <!-- 🎯 右上角地图控件 -->
      <div class="map-controls">
        <button class="ctrl-btn" title="🎯 复位到成都" @click="handleResetView">🎯</button>
      </div>

      <div v-if="store.multiPoiList.length" class="poi-count-badge sticky-card">
        🎯 已选 <strong>{{ store.multiPoiList.length }}</strong> 个景点
      </div>
    </main>

    <!-- ========== 右侧3Tab结果 ========== -->
    <aside class="plan-right">
      <div class="right-tabs">
        <button class="tab-btn" :class="{active: store.multiRightTab==='list'}" @click="store.setMultiRightTab('list')">📋 点位列表</button>
        <button class="tab-btn" :class="{active: store.multiRightTab==='timeline'}" @click="store.setMultiRightTab('timeline')">⏳ 行程时间轴</button>
        <button class="tab-btn" :class="{active: store.multiRightTab==='journal'}" @click="store.setMultiRightTab('journal')">📖 路线预览</button>
      </div>

      <!-- Tab1：可拖拽点位列表（原有逻辑不动） -->
      <div v-show="store.multiRightTab==='list'" class="right-content">
        <div v-if="!schemeList.length" class="empty-card sticky-card">
          💡 勾选 2+ 景点后规划
        </div>
        <!-- 🆕 封闭路段影响提示条 -->
        <div v-if="blockedSel && blockedComparison" 
             class="blocked-notice sticky-card" 
             :class="blockedComparison.isAffected ? 'affected' : 'unaffected'">
          <template v-if="!blockedComparison.isAffected">
            <span class="bn-icon">✅</span>
            <span class="bn-text">所选封闭路段<strong>不在当前规划路径</strong>上，路线不受影响，已正常规划</span>
          </template>
          <template v-else>
            <span class="bn-icon">🚧</span>
            <span class="bn-text">封闭路段影响当前路径，以下提供<strong>原始路线</strong>与<strong>绕行路线</strong>对比</span>
          </template>
        </div>
        <div v-for="s in schemeList" :key="s.schemeId"
          class="scheme-card sticky-card"
          :class="{ active: store.currentSchemeId===s.schemeId }"
          @click="store.setCurrentScheme(s.schemeId)"
        >
          <!-- 🆕 部分失败警告（Tab1 点位列表也显示） -->
          <div v-if="s.isPartial && s.failedSegments?.length" class="partial-warn">
            <div class="pw-title">⚠️ 部分路段无路网覆盖</div>
            <div class="pw-list">
              <div v-for="(f, fi) in s.failedSegments" :key="fi" class="pw-item">
                「{{ f.fromName }}」→「{{ f.toName }}」
              </div>
            </div>
            <div class="pw-hint">💡 建议换地铁或去掉这些景点</div>
          </div>

          <div class="scheme-title">
            <span class="scheme-color" :style="{background: schemeColor(s)}"></span>
            <strong>{{ s.schemeName }}</strong>
            <span class="mode-pill" :class="s.routeMode==='metro' ? 'metro' : 'walk'">
              {{ s.routeMode==='metro' ? '🚇 地铁' : '🚶 步行' }}
            </span>
          </div>
          <div class="scheme-metrics">
            <span>📍 {{ s.totalDistance }}</span>
            <span>⏱️ {{ s.totalTravelTime }}</span>
            <span v-if="s.transferCount">🔄 换乘{{ s.transferCount }}次</span>
            <span v-if="s.hasStay" class="metric-with-stay">📌 含停留 {{ s.totalTravelTimeWithStay }}</span>
          </div>
          <div v-if="s.isSnapAdjusted" class="snap-warning">
            ⚠️ 部分景点偏离路网数据，接入段为直线估算
          </div>
          <!-- 🧭 手动模式：当前方案可拖拽排序 -->
          <draggable
            v-if="sortMode==='manual' && store.currentSchemeId===s.schemeId"
            v-model="s.spotList"
            item-key="spotId"
            class="spot-list draggable"
            ghost-class="drag-ghost"
            chosen-class="drag-chosen"
            animation="200"
            @end="(ev) => onSpotDragEnd(ev, s.schemeId)"
          >
            <template #item="{ element, index }">
              <li>
                <span class="spot-idx">{{ index+1 }}</span>
                <span class="spot-name">🖐️ {{ element.name }}</span>
                <span class="spot-stay">停留{{ element.stayMinutes }}min</span>
              </li>
            </template>
          </draggable>
          <!-- 非手动模式：只读列表 -->
          <ol v-else class="spot-list draggable">
            <li v-for="(sp, i) in s.spotList" :key="sp.spotId">
              <span class="spot-idx">{{ i+1 }}</span>
              <span class="spot-name">{{ sp.name }}</span>
              <span class="spot-stay">停留{{ sp.stayMinutes }}min</span>
            </li>
          </ol>
          <!-- 手动模式下，激活方案显示重算按钮 -->
          <button
            v-if="sortMode==='manual' && store.currentSchemeId===s.schemeId"
            class="btn-secondary regenerate-btn"
            :disabled="loading"
            @click="regenerateManual"
          >🔄 {{ loading ? '规划中...' : '按当前顺序重新规划' }}</button>
        </div>
      </div>

      <!-- Tab2：行程时间轴（新组件） -->
      <div v-show="store.multiRightTab==='timeline'" class="right-content timeline-wrap">
        <TripTimeline
          :scheme="currentScheme"
          :allSchemes="schemeList"
          :travelMode="travelMode"
          :mapRef="mapRef"
          :schemeColor="schemeColor"
        />
      </div>

      <!-- Tab3：路线预览（v2 便利贴 + 步行/地铁切换 + 通勤时长） -->
      <div v-show="store.multiRightTab==='journal'" class="right-content">
        <div v-if="!groupedSchemes.length" class="empty-card sticky-card">
          💡 规划后展示路线预览
        </div>
        <!-- 🔴 每张卡片 = 一种游览顺序，内部可切换出行方式 -->
        <div
          v-for="(group, gi) in groupedSchemes"
          :key="group.orderKey"
          class="journal-card"
          :class="{ active: store.currentSchemeId === activeVariant(group)?.schemeId }"
          :style="{ transform: `rotate(${(gi - 0.5) * 1.2}deg)` }"
          @click="onGroupClick(group)"
        >
          <!-- 🔴 卡片标题：【推荐路线 1/2】，优势标签 -->
          <div class="journal-head">
            <h4 class="journal-title">📌 推荐路线 {{ gi + 1 }}</h4>
            <!-- 🆕 自动识别的优势标签 -->
            <div class="journal-advantage">
              <span v-if="group.advantageTag === 'fastest'" class="adv-tag fastest">⚡ 省时优先</span>
              <span v-else-if="group.advantageTag === 'shortest'" class="adv-tag shortest">🎯 顺路少绕路</span>
              <span v-else-if="group.advantageTag === 'balanced'" class="adv-tag balanced">⚖️ 均衡选择</span>
            </div>
          </div>

          <!-- 🆕 出行方式切换器（步行 / 地铁）—— 仅左侧选地铁+步行时显示 -->
          <div v-if="travelMode === 'metro' && group.walkVariant && group.metroVariant" class="mode-tab-switch" @click.stop>
            <button
              class="mode-tab"
              :class="{ active: group.activeMode === 'walk' }"
              @click="setGroupMode(group, 'walk')"
            >🚶 步行</button>
            <button
              class="mode-tab"
              :class="{ active: group.activeMode === 'metro' }"
              @click="setGroupMode(group, 'metro')"
            >🚇 地铁</button>
          </div>

          <!-- 🆕 选中 variant 的实时数据 -->
          <template v-if="activeVariant(group)">
            <div class="journal-meta">
              📏 {{ activeVariant(group).totalDistance }} · ⏱️ {{ activeVariant(group).totalTravelTime }}
              <span v-if="activeVariant(group)?.transferCount > 0"> · 🔄 换乘{{ activeVariant(group)?.transferCount }}次</span>
              <span v-if="activeVariant(group)?.hasStay" class="journal-meta-sub"> · 📌 含停留 {{ activeVariant(group).totalTravelTimeWithStay }}</span>
            </div>

            <!-- 🆕 地铁绕行备注（地铁耗时比步行长 20%+ 时提示） -->
            <div
              v-if="group.metroVsWalkNote"
              class="metro-note"
            >💡 {{ group.metroVsWalkNote }}</div>

            <!-- 部分失败警告 -->
            <div
              v-if="activeVariant(group).isPartial && activeVariant(group).failedSegments?.length"
              class="partial-warn"
            >
              <div class="pw-title">⚠️ 该方案部分路段无路网覆盖</div>
              <div class="pw-list">
                <div v-for="(f, fi) in activeVariant(group).failedSegments" :key="fi" class="pw-item">
                  「{{ f.fromName }}」→「{{ f.toName }}」
                </div>
              </div>
              <div class="pw-hint">💡 建议换地铁或去掉这些景点</div>
            </div>

            <!-- 🆕 景点列表：补充通勤时长，区分停留 vs 路上 -->
            <ol class="journal-spots">
              <li v-for="(sp, k) in activeVariant(group).spotList" :key="sp.spotId" class="journal-spot">
                <div class="spot-main">
                  <span class="spot-num">{{ k + 1 }}</span>
                  <span class="spot-name">{{ sp.name }}</span>
                  <span v-if="sp.stayMinutes" class="spot-stay-badge">停留 {{ sp.stayMinutes }}min</span>
                </div>
                <!-- 🆕 段间通勤时长（从 segments 数组中取） -->
                <div
                  v-if="k < activeVariant(group).segments?.length"
                  class="spot-commute"
                >
                  <span class="commute-icon">➤</span>
                  <span class="commute-label">路上</span>
                  <span class="commute-time">{{ activeVariant(group).segments[k]?.durationMin || '—' }}分钟</span>
                  <span class="commute-dist">（{{ activeVariant(group).segments[k]?.distanceKm || '—' }}）</span>
                </div>
                <!-- 🆕 最后一个景点无通勤，标注终点 -->
                <div v-else-if="k === activeVariant(group).spotList.length - 1" class="spot-commute end">
                  <span class="commute-icon">🏁</span>
                  <span class="commute-label">终点</span>
                </div>
              </li>
            </ol>
          </template>

          <!-- 无 variant（某模式不可达）的占位 -->
          <div v-else class="journal-no-variant">
            😔 当前出行方式暂无路网可达
          </div>
        </div>
      </div>
    </aside>


  </div>
</template>

<script setup>
import { ref, watch, computed, onMounted, onUnmounted, onActivated } from 'vue'
import draggable from 'vuedraggable'
import MapContainer from '@/components/MapContainer.vue'
import PoiPopupCard from '@/components/PoiPopupCard.vue'
import TripTimeline from '@/components/TripTimeline.vue'
import { useGlobalStore } from '@/store'
import { routeApi } from '@/api/route'
import { speak, stopSpeak } from '@/utils/speech'
import { searchPois } from '@/utils/intentParser'

const store = useGlobalStore()
const mapRef = ref(null)
// ✅ 不再单独拉 POI —— App.vue 启动时 _initNlu() 已 fetchScenicPois → store.globalPois + initIntentParser
// searchPois 内部用 intentParser._poiList（同一数据源）

// 🔴 消费语音触发标记 + 监听全局事件（keep-alive 每次进页都执行）
function _consumeVoiceAndMaybePlan() {
  const autoPlan = store.consumeVoiceAutoPlan?.()
  const ordered  = store.consumeVoiceOrdered?.()
  if (ordered) {
    sortMode.value = 'manual'
    console.log('[MultiSpot] 📋 语音指定按顺序（preservedOrder=true）')
  }

  // ⭐ 关键：路由跳转后 watch 可能还没触发（时序问题），这里手动高亮 + fit 确保视觉对齐
  if (store.multiPoiList.length > 0) {
    const pois = store.multiPoiList  // 完整对象（带 id+name），双保险匹配
    const coords = pois.map(p => ({ lon: p.lon, lat: p.lat, name: p.name }))
    console.log('[MultiSpot] 🎨 手动触发高亮 + fit, pois=', pois.map(p => p.name))
    setTimeout(() => {
      mapRef.value?.dimOtherPoiMarkers?.(pois)
      if (coords.length >= 2) mapRef.value?.fitToPoiList?.(coords)
    }, 300)
  }

  if (autoPlan === 'multi' && store.multiPoiList.length >= 2) {
    console.log('[MultiSpot] 🚀 语音触发自动规划 handlePlan()')
    setTimeout(() => handlePlan(), 1200)  // 等高亮+fit 先渲染完
  }
}

// 🔴 onMounted：设 click-poi 模式
onMounted(async () => {
  mapRef.value?.setClickMode?.('click-poi')
  // ✅ 不再自己拉 POI —— store.globalPois 已同步
  _consumeVoiceAndMaybePlan()
})

// 🔴 keep-alive 缓存时每次进页都执行（App.vue 已在 multi-spot-plan 页时用事件）
onActivated(() => _consumeVoiceAndMaybePlan())

// 🔴 全局事件：App.vue 已在 multi-spot-plan 页时 dispatch
window.addEventListener('intent:auto-plan-multi', _consumeVoiceAndMaybePlan)

// 🆕 语音「清除路线」→ 和页面 🗑️ 清空按钮完全一致：景点列表 + 方案 + 路线 + marker 全清
function _onClearRoute() {
  doClearAll()  // 直接复用！行为 100% 一致
}
window.addEventListener('intent:clear-route', _onClearRoute)

onUnmounted(() => {
  window.removeEventListener('intent:auto-plan-multi', _consumeVoiceAndMaybePlan)
  window.removeEventListener('intent:clear-route', _onClearRoute)
  mapRef.value?.resetPoiMarkers?.()
})

const sortMode = ref('tsp')
const travelMode = ref('walk')
const timeLimit = ref(240)
const enableDuration = ref(false)
const blockedSel = ref('')
const loading = ref(false)
const schemeList = ref([])
const blockedComparison = ref(null)  // 🆕 保存后端封闭对比：{ isAffected, blockedSegmentId }
const durationWarn = ref(null)      // 🆕 时长超限提示：{ type: 'manual-overtime'|'all-failed', estimatedMin, limitMin, removedIds }
const failedMessage = ref('')       // 🆕 服务端返回的业务失败提示（与网络错误区分）

// ========== 勾选联动地图 POI 高亮/淡化 ==========
// 选中景点 → 突出显示 + 其余淡化；清空 → 全部还原（视角不自动跳转）
watch(() => store.multiPoiList.map(p => p.id), () => {
  schemeList.value = []
  blockedComparison.value = null
  durationWarn.value = null
  // 每次勾选变化 → 同步地图高亮（dimOtherPoiMarkers 内部已处理空数组 = 清除）
  setTimeout(() => {
    mapRef.value?.dimOtherPoiMarkers?.(store.multiPoiList)
  }, 0)
}, { deep: true, immediate: true })

// ========== POI 悬浮卡片 ==========
const showPoiPopup = ref(false)
const currentPoi = ref(null)
const isPoiAdded = computed(() =>
  currentPoi.value ? store.multiPoiList.some(p => p.id === currentPoi.value.id) : false
)
function onPoiClick(poiData) { currentPoi.value = poiData; showPoiPopup.value = true }
function closePopup() { currentPoi.value = null; showPoiPopup.value = false; mapRef.value?.clearPersistHighlight?.() }
function addPoiToList() {
  if (!currentPoi.value || isPoiAdded.value) return
  store.addMultiPoi({
    id: currentPoi.value.id,
    name: currentPoi.value.name,
    lon: currentPoi.value.lon,
    lat: currentPoi.value.lat,
    stayMinutes: currentPoi.value.stayDuration || 30
  })
}

// ========== TTS 播报 ==========
const ttsSpeaking = ref(false)
function toggleSpeakPoi() {
  if (ttsSpeaking.value) {
    stopSpeak(); ttsSpeaking.value = false; return
  }
  if (!currentPoi.value) return
  const p = currentPoi.value
  const r = speak(`欢迎来到${p.name}。${p.description || ''}。建议停留${p.stayDuration || 30}分钟。`, {
    onEnd: () => ttsSpeaking.value = false
  }, { profile: 'poi' })
  if (r.ok) ttsSpeaking.value = true
}

// 🔍 POI 搜索 —— 统一调 intentParser.searchPois() 复用同一套模糊匹配
const poiKeyword = ref('')
const filteredPois = computed(() => {
  const rawKw = poiKeyword.value.trim()
  if (!rawKw) return store.globalPois  // ✅ 空关键词显示全部 —— 用 store 共享数据
  // searchPois 内部处理：别名映射 → 只过滤符号 → 打分排序 → Top20
  return searchPois(rawKw, 20).map(r => r.poi)
})

// =========================================================
// 🔴 Tab3 路线预览：按游览顺序分组 + 步行/地铁切换
// =========================================================

/** 计算一个组的「顺序唯一 key」：用 visit_order 数组拼接 */
function orderKeyOf(scheme) {
  const vo = scheme?.visit_order
  if (Array.isArray(vo)) return 'vo:' + vo.join('-')
  if (Array.isArray(scheme?.spotList)) {
    return 'sl:' + scheme.spotList.map(s => s.spotId || s.name).join('|')
  }
  return 'sid:' + (scheme?.schemeId || 'unknown')
}

/** 🔴 把后端 schemeList（最多 4 个：2启发式×2mode）
 *  按游览顺序分组 → 每组内含 walk + metro 两个 variant */
const groupedSchemes = computed(() => {
  const raw = schemeList.value
  if (!raw || !raw.length) return []

  const bucketMap = new Map()
  for (const s of raw) {
    const key = orderKeyOf(s)
    if (!bucketMap.has(key)) bucketMap.set(key, [])
    bucketMap.get(key).push(s)
  }

  const groups = []
  for (const [key, schemes] of bucketMap) {
    const walkVariant = schemes.find(s => s.routeMode === 'walk') || null
    const metroVariant = schemes.find(s => s.routeMode === 'metro') || null

    const hasWalk = !!walkVariant
    const hasMetro = !!metroVariant
    let activeMode = travelMode.value
    if ((activeMode === 'walk' && !hasWalk) || (activeMode === 'metro' && !hasMetro)) {
      activeMode = hasWalk ? 'walk' : (hasMetro ? 'metro' : null)
    }

    // 自动识别优势标签
    let advantageTag = 'balanced'
    let metroVsWalkNote = ''

    if (walkVariant && metroVariant) {
      const walkTime = walkVariant.total_time_min || 0
      const metroTime = metroVariant.total_time_min || 0
      const walkDist = walkVariant.total_distance_m || 0
      const metroDist = metroVariant.total_distance_m || 0

      const timeRatio = metroTime > 0 ? walkTime / metroTime : 1
      const distRatio = metroDist > 0 ? walkDist / metroDist : 1

      if (Math.abs(timeRatio - 1) > 0.15) advantageTag = 'fastest'
      if (Math.abs(distRatio - 1) > 0.2) advantageTag = 'shortest'

      if (metroTime > walkTime * 1.2) {
        metroVsWalkNote = '景点位置分散，地铁绕行距离较长，建议步行更省时'
      } else if (metroDist > walkDist * 1.3) {
        metroVsWalkNote = '该顺序下地铁绕行较远，步行路线更紧凑'
      }
    } else if (walkVariant && !metroVariant) {
      advantageTag = 'shortest'
    } else if (!walkVariant && metroVariant) {
      advantageTag = 'fastest'
    }

    groups.push({
      orderKey: key,
      walkVariant,
      metroVariant,
      activeMode,
      advantageTag,
      metroVsWalkNote,
    })
  }

  return groups
})

/** 取组内当前选中的 variant（加空值保护） */
function activeVariant(group) {
  if (!group) return null
  return group.activeMode === 'walk' ? group.walkVariant : group.metroVariant
}

/** 切换组内步行/地铁 */
function setGroupMode(group, mode) {
  if (mode === 'walk' && !group.walkVariant) return
  if (mode === 'metro' && !group.metroVariant) return
  group.activeMode = mode
  const targetScheme = mode === 'walk' ? group.walkVariant : group.metroVariant
  if (targetScheme) store.setCurrentScheme(targetScheme.schemeId)
}

/** 点击卡片整体 → 激活当前 variant */
function onGroupClick(group) {
  const v = activeVariant(group)
  if (v) store.setCurrentScheme(v.schemeId)
}

// 当前选中的方案（给时间轴组件用）
const currentScheme = computed(() =>
  schemeList.value.find(s => s.schemeId === store.currentSchemeId) || schemeList.value[0] || null
)

// ========== 🔴 后端 schemeName 清洗（移除专业术语） ==========
watch(schemeList, list => {
  if (list?.length > 0) {
    const bucketKeyToIdx = new Map()
    for (const s of list) {
      const key = orderKeyOf(s)
      if (!bucketKeyToIdx.has(key)) bucketKeyToIdx.set(key, bucketKeyToIdx.size)
      const orderIdx = bucketKeyToIdx.get(key)
      const modeTag = s.routeMode === 'metro' ? '·地铁' : ''
      const manualTag = s.schemeId?.includes('manual') ? '·按用户顺序' : ''
      s.schemeName = `推荐路线${orderIdx + 1}${modeTag}${manualTag}`
    }
  }
}, { flush: 'sync' })

// ========== 🔴 左侧出行方式切换 → 自动重规划 ==========
watch(travelMode, () => {
  if (!store.multiPoiList.length || !schemeList.value.length) return
  setTimeout(() => { handlePlan() }, 0)
})

// ========== 封闭道路 → MapContainer 渲染红色高亮 ==========
watch(blockedSel, v => {
  v ? store.setBlockedSegment(v) : store.clearBlockedSegment()
  if (v) {
    const seg = store.blockedSegments.find(s => s.segmentId === v)
    if (seg) mapRef.value?.renderBlockedSegment(seg)
  } else {
    mapRef.value?.clearBlockedAndDetour?.()
  }
})

// ========== 方案切换 → MapContainer 路线高亮联动 ==========
watch(() => store.currentSchemeId, id => {
  if (!id) return
  mapRef.value?.setActiveRoute?.(id)
})

// ========== 规划完成 → MapContainer 多方案分色渲染 ==========
watch(schemeList, list => {
  try {
    // 空数组：清干净所有路线 + marker + 漫游状态
    if (!list.length) {
      mapRef.value?.clearAll?.()
      mapRef.value?.clearPlanPoiMarkers?.()
      store.clearCurrentScheme()
      return
    }
    // 正常：先清空旧路线，再逐条渲染
    if (!store.currentSchemeId) store.setCurrentScheme(list[0].schemeId)
    mapRef.value?.clearAll?.()
    // 🆕 渲染编号 waypoint marker（根据实际规划出的顺序）
    const firstScheme = list[0]
    const orderedSpots = firstScheme.spotList?.map((s, i) => ({
      name: s.name || store.multiPoiList[i]?.name || `点${i+1}`,
      lon: s.lon,
      lat: s.lat
    })) || store.multiPoiList.map((p, i) => ({ name: p.name || `点${i+1}`, lon: p.lon, lat: p.lat }))
    mapRef.value?.renderPlanPoiMarkers?.(orderedSpots)
    list.forEach(scheme => {
      const gj = scheme.routeGeoJson
      if (!gj?.features?.[0]?.geometry?.coordinates) return
      const coords = gj.features[0].geometry.coordinates
      // 🆕 多景点 segments 是景点级，每个里面有 nodeSegments（节点级，有 mode+coords）
      // 把所有节点级 segments 展平，让地图能按 walk/metro/transfer 分段渲染
      const nodeSegs = []
      if (Array.isArray(scheme.segments)) {
        scheme.segments.forEach(spotSeg => {
          const nested = spotSeg.nodeSegments
          if (Array.isArray(nested) && nested.length > 0) {
            // 优先用后端嵌套的节点级 seg（最精细，有准确的 mode）
            nested.forEach(ns => nodeSegs.push({
              mode: ns.mode, coords: ns.coords,
              fromName: ns.fromName, toName: ns.toName
            }))
          } else if (Array.isArray(spotSeg.coords) && spotSeg.coords.length >= 2) {
            // 没嵌套就用景点级 seg 自己的 coords 和 primaryMode
            nodeSegs.push({
              mode: spotSeg.primaryMode || spotSeg.mode || 'walk',
              coords: spotSeg.coords,
              fromName: spotSeg.fromName || spotSeg.fromLabel,
              toName: spotSeg.toName || spotSeg.toLabel
            })
          }
        })
      }
      mapRef.value?.addRouteOption?.({
        optionId: scheme.schemeId,
        mode: travelMode.value,
        color: schemeColor(scheme),
        coordinates: coords,
        segments: nodeSegs  // 🆕 展平后的节点级分段，按段渲染线型
      })
    })
    setTimeout(() => mapRef.value?.fitAllRoutes?.(), 100)
  } catch (e) {
    console.warn('[MultiSpot] 路线渲染异常（不影响规划结果）:', e)
  }
})

function togglePoi(p) {
  const exists = store.multiPoiList.find(x => x.id === p.id)
  if (exists) store.removeMultiPoi(p.id)
  else store.addMultiPoi({ id: p.id, name: p.name, lon: p.lon, lat: p.lat, stayMinutes: p.stayDuration || 30 })
}

function schemeColor(s) {
  const id = typeof s === 'string' ? s : s.schemeId
  const mode = typeof s === 'string' ? null : s.routeMode
  const walkColors = { 'multi-A': '#e74c3c', 'multi-B': '#e67e22', 'multi-manual': '#c0392b' }
  const metroColors = { 'multi-A': '#3498db', 'multi-B': '#9b59b6', 'multi-manual': '#2980b9' }
  if (mode === 'metro') return metroColors[id] || '#9b59b6'
  const c = walkColors[id]
  if (c) return c
  if (id?.includes('-walk')) return '#e74c3c'
  if (id?.includes('-metro')) return '#3498db'
  return '#888'
}

/** 🆕 预估总时长 = 移动时间（路线）+ 所有景点停留时间 */
function calcEstimatedTotalDuration(scheme) {
  if (!scheme) return 0
  const moveMin = scheme.totalDurationMin || 0
  const stayMin = store.multiPoiList.reduce((sum, p) => sum + (p.stayMinutes || p.stayDuration || 30), 0)
  return Math.round(moveMin + stayMin)
}

/** 🆕 价值密度贪心：逐步剔除「单景点占时长最多」的点，直到剩余景点预估时长 ≤ limitMin
 *  价值密度 = 1 / stayMinutes（停留时间越长越容易被优先剔除）
 *  如果有评分字段，密度 = rating / stayMinutes（评分低 + 停留长 → 先踢）
 */
function greedyRemoveByDensity(maxRetries = 8) {
  const original = [...store.multiPoiList]
  let removedIds = []
  for (let retry = 0; retry < maxRetries; retry++) {
    if (store.multiPoiList.length < 2) break
    // 每轮正常规划一次拿移动时间
    const currentCoords = store.getMultiPoiCoords()
    // 估算：用平均景点间距离 * 数量的比例放大 / 或直接调一次 planMultiPoiRoute
    // 简化：先用 store.multiPoiList 中 stayMinutes 最大的（价值密度最低）那个剔除
    const poiDensity = store.multiPoiList.map(p => ({
      p,
      stayMin: p.stayMinutes || p.stayDuration || 30,
      density: 1 / (p.stayMinutes || p.stayDuration || 30),  // 密度 = 每 1 分钟停留价值
    }))
    // 价值密度最低 → 先踢（停留最长且无评分加分的）
    poiDensity.sort((a, b) => a.density - b.density)
    const worst = poiDensity[0]
    removedIds.push(worst.p.id)
    store.removeMultiPoi(worst.p.id)
  }
  return { remaining: [...store.multiPoiList], removedIds, originalCount: original.length }
}

async function handlePlan() {
  loading.value = true
  durationWarn.value = null
  failedMessage.value = ''
  try {
    if (!enableDuration.value) {
      // ========== 路径 A：正常模式（无时长约束） ==========
      if (store.multiPoiList.length < 2) return
      const res = await routeApi.planMultiPoiRoute({
        poiCoords: store.getMultiPoiCoords(),
        poiNames:  store.multiPoiList.map(p => p.name || ''),
        poiFullList: store.multiPoiList,
        mode: travelMode.value,
        blockedSegmentId: blockedSel.value || null,
        preservedOrder: sortMode.value === 'manual'
      })
      schemeList.value = res.schemeList
      blockedComparison.value = res.blockedComparison || null
      const defaultScheme = res.schemeList.find(s => !s.isBlocked) || res.schemeList[0]
      store.setCurrentScheme(defaultScheme?.schemeId || '')

    } else if (sortMode.value === 'tsp') {
      // ========== 路径 B：智能推荐 + 时长约束 → 贪心自动剔除 ==========
      let scheme = await _planOnce()
      if (!scheme) return

      let estimatedMin = calcEstimatedTotalDuration(scheme)
      if (estimatedMin <= timeLimit.value) {
        // ✅ 时长够，直接返回
        return
      }

      // 🔴 超限：贪心剔除低价值景点 + 重规划
      const _snapshot = store.multiPoiList.map(p => ({ ...p }))  // 🆕 快照，用于失败时恢复
      const origCount = _snapshot.length
      for (let retry = 0; retry < 8; retry++) {
        if (store.multiPoiList.length < 2) break
        // 踢一个停留最长的
        const sorted = [...store.multiPoiList].sort(
          (a, b) => (b.stayMinutes || b.stayDuration || 30) - (a.stayMinutes || a.stayDuration || 30)
        )
        store.removeMultiPoi(sorted[0].id)
        // 重规划剩余的
        scheme = await _planOnce()
        if (!scheme) return
        estimatedMin = calcEstimatedTotalDuration(scheme)
        if (estimatedMin <= timeLimit.value) break
      }

      // 全踢完还超限？恢复原始景点 + 给清晰提示
      if (store.multiPoiList.length < 2) {
        // 🔁 恢复规划前的快照，让用户自己调整（改时长或换景点）
        store.multiPoiList = _snapshot
        schemeList.value = []
        blockedComparison.value = null
        failedMessage.value = `⚠️ 在 ${timeLimit.value} 分钟约束下，即使只保留 2 个最顺路的景点也赶不及。请：① 放宽时长限制 ② 换成更紧凑的景点 ③ 关闭时长约束`
        return
      }

      if (store.multiPoiList.length < origCount) {
        const removedNames = store.multiPoiList.length
        durationWarn.value = {
          type: 'tsp-pruned',
          estimatedMin,
          limitMin: timeLimit.value,
          keptCount: store.multiPoiList.length,
          originalCount: origCount,
        }
      }

    } else {
      // ========== 路径 C：自己选顺序 + 时长约束 → 保留全部，仅提示 ==========
      let scheme = await _planOnce()
      if (!scheme) return

      const estimatedMin = calcEstimatedTotalDuration(scheme)
      if (estimatedMin > timeLimit.value) {
        durationWarn.value = {
          type: 'manual-overtime',
          estimatedMin,
          limitMin: timeLimit.value,
        }
      }
    }
  } catch (e) {
    console.error('[handlePlan] 异常:', e)
    failedMessage.value = e?.response?.data?.error || e.message || '规划失败'
  } finally { loading.value = false }
}

/** 🆕 内部：按当前 store 状态做一次 multi-poi 规划，返回第一个可用 scheme（或 null） */
async function _planOnce() {
  if (store.multiPoiList.length < 2) return null
  const res = await routeApi.planMultiPoiRoute({
    poiCoords: store.getMultiPoiCoords(),
    poiNames:  store.multiPoiList.map(p => p.name || ''),
    poiFullList: store.multiPoiList,
    mode: travelMode.value,
    blockedSegmentId: blockedSel.value || null,
    preservedOrder: sortMode.value === 'manual'
  })
  schemeList.value = res.schemeList
  blockedComparison.value = res.blockedComparison || null
  const defaultScheme = res.schemeList.find(s => !s.isBlocked) || res.schemeList[0]
  store.setCurrentScheme(defaultScheme?.schemeId || '')
  return defaultScheme || null
}

// ========== 手动拖拽排序：拖拽结束只调 spotList，不立即重算路线 ==========
function onSpotDragEnd(ev, schemeId) {
  const scheme = schemeList.value.find(s => s.schemeId === schemeId)
  if (!scheme) return
  // 更新 spotList 顺序（vuedraggable 已直接修改了数组，但我们要确保 routeGeoJson 后续同步）
  schemeList.value = [...schemeList.value]
}

// ========== 手动模式：按用户拖完的新顺序重新规划 ==========
// 🗑️ 完整清空：景点列表 + 方案 + 路线 + 地图 marker
function doClearAll() {
  store.clearMultiPoi()
  store.clearCurrentScheme()
  blockedSel.value = ''
  poiKeyword.value = ''
  schemeList.value = []
  mapRef.value?.clearAll?.()
}

// 🎯 仅复位视角到成都中心 + 关闭弹窗
function handleResetView() {
  closePopup?.()
  mapRef.value?.resetView?.()
}

// 右上角 ⟳ 按钮：清空 + 复位视角
function handleRefresh() {
  closePopup?.()
  doClearAll()
  mapRef.value?.resetView?.()
}

async function regenerateManual() {
  if (!currentScheme.value) return
  loading.value = true
  try {
    const coords = currentScheme.value.spotList.map(s => [s.lon, s.lat])
    const res = await routeApi.planMultiPoiRoute({
      poiCoords: coords,
      poiNames:  currentScheme.value.spotList.map(s => s.name || ''),  // 🆕 传 POI 名字
      poiFullList: currentScheme.value.spotList,
      mode: travelMode.value,
      blockedSegmentId: blockedSel.value || null,
      preservedOrder: true
    })
    schemeList.value = res.schemeList
    store.setCurrentScheme(res.schemeList[0].schemeId)
  } finally { loading.value = false }
}
</script>

<style scoped>
.page-multi-spot { width:100%; height:100%; display:flex; padding:16px; gap:16px; }
.plan-left { width:280px; display:flex; flex-direction:column; gap:12px; overflow-y:auto; flex-shrink:0; }
.plan-center { flex:1; background:var(--color-card); border:1px solid var(--color-border); border-radius:var(--radius-card); overflow:hidden; }
.plan-right { width:320px; display:flex; flex-direction:column; overflow-y:auto; flex-shrink:0; }

.card-title { font-size:13px; font-weight:600; color:var(--color-primary); margin:0 0 10px; padding-bottom:6px; border-bottom:1px dashed var(--color-border); }
.hint-row { font-size:11px; color:#999; margin-bottom:8px; line-height:1.5; }

/* 🔍 搜索框 */
.poi-search { position:relative; margin-bottom:8px; }
.poi-search-input {
  width:100%; padding:6px 26px 6px 10px;
  border:1px solid var(--color-border);
  border-radius:var(--radius-btn);
  font-size:12px;
  background:#fff;
  box-sizing:border-box;
  outline:none;
  transition:border-color 0.15s;
}
.poi-search-input:focus { border-color:var(--color-primary); }
.poi-search-clear {
  position:absolute; right:8px; top:50%; transform:translateY(-50%);
  color:#aaa; font-size:11px; cursor:pointer;
}
.poi-search-clear:hover { color:#e74c3c; }

.poi-check-list { max-height:140px; overflow-y:auto; }
.poi-search-empty {
  font-size:11px; color:#aaa; text-align:center;
  padding:14px 0;
}

.add-count {
  font-size:11px; color:var(--color-primary); margin-right:6px;
  align-self:center;
}
.poi-check-item { display:flex; align-items:center; gap:6px; font-size:12px; padding:3px 0; cursor:pointer; }
.poi-check-item input { accent-color: var(--color-primary); }
.poi-check-item .poi-name { flex:1; color:#333; }
.add-btn-row { margin-top:8px; }

.mode-switch { display:flex; gap:6px; }
.switch-row { display:flex; align-items:center; gap:8px; font-size:12px; color:#555; cursor:pointer; }
.switch-row input { margin:0; }
.mode-btn { flex:1; padding:8px; border:1px solid var(--color-border); background:#fff; border-radius:var(--radius-btn); font-size:11px; cursor:pointer; }
.mode-btn.active { background:var(--color-primary); color:#fff; border-color:var(--color-primary); }

.input-row { display:flex; align-items:center; gap:6px; }
.input-row input { flex:1; padding:6px 8px; border:1px solid var(--color-border); border-radius:var(--radius-btn); font-size:13px; }
.input-row .unit { font-size:12px; color:#666; }
.budget-presets { display:flex; gap:4px; flex-wrap:wrap; margin-top:8px; }
.preset-btn { padding:2px 8px; border:1px solid var(--color-border); background:#fff; border-radius:10px; font-size:11px; cursor:pointer; color:#666; }
.preset-btn:hover { border-color:var(--color-primary); color:var(--color-primary); }

.full-select { width:100%; padding:7px; border:1px solid var(--color-border); border-radius:var(--radius-btn); font-size:12px; background:#fff; }

.plan-btn { margin-top:auto; padding:12px; font-size:14px; }

/* ========== 🆕 时长智能推荐提示条 ========== */
.duration-notice {
  padding: 10px 12px;
  margin-bottom: 10px;
  border-radius: 6px;
  border: 1px solid transparent;
  font-size: 12px;
  line-height: 1.5;
}
.duration-notice.manual-overtime {
  border-color: #ffc107;
  background: linear-gradient(135deg, #fff8e1 0%, #fff 100%);
}
.duration-notice.tsp-pruned {
  border-color: #90caf9;
  background: linear-gradient(135deg, #e3f2fd 0%, #fff 100%);
}
.duration-notice.failed {
  border-color: #f5c6c6;
  background: linear-gradient(135deg, #fdecea 0%, #fff 100%);
}
.duration-notice .dn-row {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}
.duration-notice .dn-icon {
  font-size: 14px;
  flex-shrink: 0;
}
.duration-notice.manual-overtime .dn-text {
  color: #8a6d3b;
}
.duration-notice.tsp-pruned .dn-text {
  color: #1565c0;
}
.duration-notice.failed .dn-text {
  color: #a94442;
}
.duration-notice .dn-text strong {
  font-weight: 700;
}
.btn-prune {
  margin-top: 8px;
  width: 100%;
  padding: 7px 10px;
  border: 1px solid #ffc107;
  background: #fff3cd;
  color: #856404;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
  font-weight: 600;
  transition: background 0.15s;
}
.btn-prune:hover:not(:disabled) {
  background: #ffeeba;
}
.btn-prune:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.right-tabs { display:flex; border-bottom:1px solid var(--color-border); flex-shrink:0; }
.tab-btn { flex:1; padding:8px; border:none; background:transparent; font-size:12px; cursor:pointer; color:#666; border-bottom:2px solid transparent; }
.tab-btn.active { background:var(--color-tab-bg); color:var(--color-primary); font-weight:600; border-bottom-color:var(--color-primary); }
.right-content { flex:1; overflow-y:auto; padding-top:8px; }
.right-content.timeline-wrap { padding-top:0; overflow:hidden; display:flex; flex-direction:column; }
.right-content.timeline-wrap > :deep(*) { flex:1; min-height:0; overflow-y:auto; }

.empty-card { text-align:center; color:#888; font-size:12px; }
/* 🆕 封闭路段影响提示条 */
.blocked-notice {
  padding: 10px 14px !important;
  margin-top: 8px;
  border-radius: 6px;
}
.blocked-notice.unaffected {
  border: 1px solid #b8d4e8;
  background: linear-gradient(135deg, #eaf4fd 0%, #fff 100%);
}
.blocked-notice.affected {
  border: 1px solid #f5c6c6;
  background: linear-gradient(135deg, #fdecea 0%, #fff 100%);
}
.blocked-notice .bn-icon {
  font-size: 16px;
  margin-right: 6px;
}
.blocked-notice.unaffected .bn-text {
  font-size: 12px;
  color: #3a7ca5;
  line-height: 1.5;
}
.blocked-notice.affected .bn-text {
  font-size: 12px;
  color: #a94442;
  line-height: 1.5;
}
.blocked-notice .bn-text strong {
  font-weight: 700;
}
.scheme-card { margin-top:8px; cursor:pointer; transition:all 0.15s; }
.scheme-card.active { border-color:var(--color-primary); box-shadow:0 0 0 1px var(--color-primary); }
.scheme-title { display:flex; align-items:center; gap:8px; font-size:13px; margin-bottom:4px; }
.scheme-title strong { color:var(--color-text); }
.mode-pill { font-size:10px; padding:2px 8px; border-radius:10px; font-weight:600; flex-shrink:0; }
.mode-pill.walk  { background:#fdecea; color:#c0392b; }
.mode-pill.metro { background:#eaf4fd; color:#2980b9; }
.scheme-color { width:12px; height:12px; border-radius:50%; flex-shrink:0; }
.scheme-metrics { font-size:11px; color:#666; margin:4px 0; display:flex; gap:10px; flex-wrap:wrap; }
.snap-warning { font-size:11px; color:#a05a1c; background:#fff3cd; border:1px solid #ffc107; border-radius:4px; padding:6px 8px; margin:6px 0; line-height:1.4; }

.spot-list.draggable { list-style:none; padding:0; margin:6px 0 0; font-size:12px; }
.spot-list.draggable li {
  display:flex; align-items:center; gap:6px; padding:4px 6px; margin-bottom:2px;
  border:1px solid var(--color-border); border-radius:2px; background:#fff;
  cursor: grab; transition: transform 0.15s, box-shadow 0.15s;
}
.spot-list.draggable li:active { cursor: grabbing; }
.drag-ghost { background: rgba(156,56,56,0.15) !important; border: 1px dashed var(--color-primary) !important; opacity: 0.5; }
.drag-chosen { box-shadow: 0 4px 12px rgba(156,56,56,0.3); transform: scale(1.02); z-index: 10; position: relative; }
.regenerate-btn { margin-top: 8px; width: 100%; padding: 7px; font-size: 12px; }
.spot-idx { width:18px; height:18px; border-radius:50%; background:var(--color-primary); color:#fff; font-size:10px; font-weight:700; display:flex; align-items:center; justify-content:center; flex-shrink:0; }
.spot-name { flex:1; color:#333; }
.spot-stay { color:#888; font-size:11px; }

/* 🆕 封闭路段影响提示条 */
.blocked-notice {
  padding: 10px 14px !important;
  margin-top: 8px;
  border-radius: 6px;
  border: 1px solid #e8e0d5;
  background: linear-gradient(135deg, #f8f3ec 0%, #fff 100%);
}
.blocked-notice .bn-icon {
  font-size: 16px;
  margin-right: 6px;
}
.blocked-notice .bn-text {
  font-size: 12px;
  color: #555;
  line-height: 1.5;
}
.blocked-notice .bn-text strong {
  color: var(--color-primary, #c44536);
}

.journal-card { margin-top:12px; cursor:pointer; transition:transform 0.15s; }
.journal-card.active { box-shadow:0 0 0 2px var(--color-primary); }
.journal-card:hover { transform:rotate(0deg) translateY(-2px) !important; }
.journal-card h4 { font-size:13px; color:var(--color-primary); font-weight:700; margin:0; }
.journal-meta { font-size:11px; color:#888; margin:4px 0 6px; }
.journal-tags { margin-bottom:6px; }
.journal-tag { display:inline-block; font-size:10px; padding:1px 6px; border-radius:2px; background:var(--color-tab-bg); color:#666; margin-right:4px; margin-bottom:4px; }
.journal-tag.warn { background:#fdecea; color:#e74c3c; }
.journal-spots { list-style:none; padding:0; margin:0; font-size:12px; color:#555; }
.journal-spots li { padding:3px 0; border-bottom:1px dotted var(--color-border); }
.journal-spots li:last-child { border-bottom:none; }
.journal-stay { color:#888; font-size:11px; margin-left:4px; }

/* 景点计数角标 */
.poi-count-badge {
  position:absolute; bottom:16px; left:16px;
  padding:8px 14px;
  font-size:12px; color:#666;
  z-index:10;
}
.poi-count-badge strong { color:var(--color-primary); font-size:14px; }
/* plan-center 需要 position:relative 让 poi-count-badge / map-controls 绝对定位 */
.plan-center { position:relative; }

/* 右上角地图控件（🎯 复位 + ⟳ 清空） */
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

/* ========== POI 弹窗 + 朗读 ========== */
.poi-popup { position: absolute; right: 18px; bottom: 60px; width: 280px; z-index: 10; background: #faf5ee; border: 1px solid #d4a574; border-radius: 10px; padding: 14px; box-shadow: 0 6px 20px rgba(100,60,40,.2); }
.poi-popup .popup-close { position: absolute; top: 6px; right: 10px; border: none; background: transparent; font-size: 16px; cursor: pointer; color: #888; }
.poi-img { width: 100%; height: 120px; border-radius: 6px; overflow: hidden; margin-bottom: 8px; }
.poi-img img { width: 100%; height: 100%; object-fit: cover; }
.poi-title-row { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; }
.poi-title { font-size: 16px; color: #4a2c1a; flex: 1; }
.poi-desc { font-size: 12px; color: #6b4a38; line-height: 1.5; margin-bottom: 8px; }
.poi-meta { font-size: 12px; color: #8b6f5e; margin-bottom: 10px; }
.tts-btn { background: transparent; border: 1px solid #d4a574; border-radius: 50%; width: 28px; height: 28px; cursor: pointer; font-size: 14px; display: flex; align-items: center; justify-content: center; transition: all .2s; }
.tts-btn:hover { background: #c44536; color: #fff; }
.tts-btn.speaking { background: #c44536; color: #fff; animation: tts-pulse 1.2s infinite; }
@keyframes tts-pulse { 0%,100% { transform: scale(1); } 50% { transform: scale(1.15); } }

/* =========================================================
   🆕 Journal v2 样式 —— 便利贴风 + 国风配色
   ========================================================= */

/* 卡片头部：标题 + 优势标签 */
.journal-head {
  display: flex; justify-content: space-between;
  align-items: center; margin-bottom: 6px;
}
.journal-title {
  font-size: 14px; color: var(--color-primary, #c44536);
  font-weight: 700; margin: 0;
}
.journal-advantage {
  flex-shrink: 0;
}

/* 🔴 优势标签（自动识别） */
.adv-tag {
  display: inline-block; font-size: 10px;
  padding: 2px 8px; border-radius: 10px;
  font-weight: 600; white-space: nowrap;
}
.adv-tag.fastest   { background: #fdecea; color: #c0392b; border: 1px solid #e74c3c; }
.adv-tag.shortest  { background: #eafaf1; color: #27ae60; border: 1px solid #5b8c5a; }
.adv-tag.balanced  { background: var(--color-tab-bg, #f8f3ec); color: #846f5b; border: 1px solid var(--color-border, #e8e0d5); }

/* 🆕 出行方式切换器（胶囊 tab） */
.mode-tab-switch {
  display: flex; gap: 2px; margin-bottom: 8px;
  background: var(--color-tab-bg, #f8f3ec);
  border: 1px solid var(--color-border, #e8e0d5);
  border-radius: 14px;
  padding: 2px;
}
.mode-tab {
  flex:1; padding: 5px 8px;
  border: none; background: transparent;
  font-size: 11px; cursor: pointer;
  border-radius: 12px;
  color: #846f5b; font-weight: 500;
  transition: all 0.15s;
}
.mode-tab:hover { color: var(--color-primary); }
.mode-tab.active {
  background: #fff; color: var(--color-primary, #c44536);
  box-shadow: 0 1px 3px rgba(0,0,0,0.08);
  font-weight: 700;
}

/* 🆕 地铁绕行备注 */
.metro-note {
  font-size: 10px; padding: 6px 8px;
  background: #fef9e7; border: 1px dashed #f39c12;
  border-radius: 3px; color: #8b6914;
  line-height: 1.5; margin-bottom: 8px;
}

/* 🆕 景点列表：景点 + 停留 + 通勤三段 */
.journal-spots {
  list-style: none; padding: 0; margin: 0;
  font-size: 12px; color: #555;
}
.journal-spot {
  padding: 6px 0;
  border-bottom: 1px dotted var(--color-border, #e8e0d5);
}
.journal-spot:last-child { border-bottom: none; }

.spot-main {
  display: flex; align-items: center; gap: 6px;
}
.spot-num {
  width: 18px; height: 18px; border-radius: 50%;
  background: var(--color-primary, #c44536);
  color: #fff; font-size: 10px; font-weight: 700;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.spot-name { flex: 1; color: #333; font-weight: 500; }
.spot-stay-badge {
  font-size: 10px; padding: 1px 6px;
  background: var(--color-tab-bg, #f8f3ec);
  color: #846f5b; border-radius: 8px;
  border: 1px solid var(--color-border, #e8e0d5);
  flex-shrink: 0;
}

/* 🆕 段间通勤行 */
.spot-commute {
  display: flex; align-items: center; gap: 4px;
  margin-top: 4px; margin-left: 24px; /* 与景点名对齐（留 num 的位置） */
  font-size: 10px; color: #846f5b;
  padding: 2px 0 2px 8px;
  border-left: 1px dashed var(--color-border, #e8e0d5);
}
.spot-commute .commute-icon {
  font-size: 9px; color: #5b8c5a;
}
.spot-commute .commute-label {
  color: #846f5b;
}
.spot-commute .commute-time {
  color: var(--color-primary, #c44536); font-weight: 600;
}
.spot-commute .commute-dist {
  color: #aaa; font-size: 10px;
}
.spot-commute.end {
  color: #c44536; border-left-color: #c44536;
}

/* 无 variant 占位 */
.journal-no-variant {
  text-align: center; font-size: 11px; color: #aaa;
  padding: 16px; background: #fafafa;
  border-radius: 4px; margin-top: 8px;
}

/* journal-card active 联动（组内 variant 切换时卡片也高亮） */
.journal-card.active {
  box-shadow: 0 0 0 2px var(--color-primary, #c44536), 0 4px 12px rgba(196,69,54,0.15);
  transform: rotate(0deg) !important;
}
</style>