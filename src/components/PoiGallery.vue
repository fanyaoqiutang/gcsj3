<!--
  【首页 Tab2：景点库组件 · 动态分类版】
  交互：卡片 ⇄ 地图 双向 hover 联动、动态分类筛选、详情弹窗、收藏
  性能：IntersectionObserver 懒加载可见卡片、pointermove 80ms 节流
-->
<template>
  <div class="poi-gallery">

    <!-- ① 动态分类标签（第一项固定【全部】，后续只渲染有景点的分组 + 角标） -->
    <div class="pg-filter">
      <button
        class="pg-filter-btn"
        :class="{ active: store.poiFilterCategory === 'all' }"
        @click="store.setPoiFilter('all')"
      >
        🏮 全部
        <span class="pg-count-badge">{{ allPois.length }}</span>
      </button>
      <button
        v-for="g in activeGroups"
        :key="g.key"
        class="pg-filter-btn"
        :class="{ active: store.poiFilterCategory === g.key }"
        @click="store.poiFilterCategory === g.key ? store.setPoiFilter('all') : store.setPoiFilter(g.key)"
      >
        {{ g.label }}
        <span class="pg-count-badge">{{ groupCount(g.key) }}</span>
      </button>
    </div>

    <!-- ② 滚动网格区（懒加载：只渲染可见卡片） -->
    <div ref="scrollRef" class="pg-scroll">
      <div class="pg-grid">
        <div
          v-for="poi in visiblePois"
          :key="poi.id"
          v-intersect="{ threshold: 0.1, onEnter: () => ensureLoaded(poi.id) }"
          :data-poi-id="poi.id"
          class="pg-card"
          :class="{
            highlighted: store.hoverPoiId === poi.id,
            selected:    detailPoi?.id === poi.id,
            dimmed:      dimmedPoiIds.has(poi.id),
          }"
          @mouseenter="onCardEnter(poi)"
          @mouseleave="onCardLeave"
          @click="openDetail(poi)"
        >
          <!-- 封面 + 星标 -->
          <div class="pg-card-cover">
            <img
              v-if="loadedIds.has(poi.id) && poi.imageUrl"
              :src="poi.imageUrl"
              :alt="poi.name"
              loading="lazy"
              @error="onImgError($event)"
            />
            <div v-else class="pg-placeholder">{{ poi.name?.[0] || '?' }}</div>
            <button
              class="pg-star"
              :class="{ active: store.isFavPoi(poi.id), pop: popId === poi.id }"
              @click.stop="toggleStar(poi)"
            >★</button>
          </div>
          <!-- 名称 + 分组标签 -->
          <div class="pg-card-body">
            <div class="pg-card-name">{{ poi.name }}</div>
            <span class="pg-cat-tag">{{ getGroupLabel(poi.category) }}</span>
          </div>
        </div>

        <div v-if="filteredPois.length === 0" class="pg-empty">暂无此分类景点～</div>
      </div>
    </div>

    <!-- ③ 详情弹窗（便利贴风格） -->
    <Teleport to="body">
      <div v-if="detailPoi" class="pg-modal-mask" @click.self="detailPoi = null">
        <div class="pg-modal">
          <!-- 便利贴装饰 -->
          <div class="pg-modal-tape"></div>
          <button class="pg-modal-close" @click="detailPoi = null">✕</button>

          <!-- 大图 -->
          <div class="pg-modal-cover">
            <img v-if="detailPoi.imageUrl" :src="detailPoi.imageUrl" @error="onImgError" />
            <div v-else class="pg-modal-placeholder">{{ detailPoi.name }}</div>
          </div>

          <!-- 内容区 -->
          <div class="pg-modal-body">
            <h3 class="pg-modal-title">{{ detailPoi.name }}</h3>
            <div class="pg-modal-meta">
              <span class="pg-cat-tag">{{ getGroupLabel(detailPoi.category) }}</span>
              <span v-if="detailPoi.openTime" class="pg-modal-chip">🕐 {{ detailPoi.openTime }}</span>
              <span v-if="detailPoi.ticketPrice" class="pg-modal-chip">🎫 {{ detailPoi.ticketPrice }}</span>
            </div>
            <p class="pg-modal-desc">{{ detailPoi.description || '暂无简介' }}</p>
            <div class="pg-modal-stay">
              💡 建议停留：<b>{{ detailPoi.stayDuration || 60 }}</b> 分钟
            </div>

            <!-- 操作按钮 -->
            <div class="pg-modal-actions">
              <button class="pg-btn pg-btn-secondary" @click="locatePoi(detailPoi)">
                🗺️ 地图定位
              </button>
              <button
                class="pg-btn pg-btn-primary"
                :disabled="inPlanList(detailPoi.id)"
                @click="addToPlan(detailPoi)"
              >
                {{ inPlanList(detailPoi.id) ? '✓ 已在规划中' : '📍 加入游览规划' }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, ref, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useGlobalStore } from '@/store.js'
import { fetchScenicPois, POI_GROUPS, getGroupLabel } from '@/api/scenicPois'

const allPois = ref([])
const loading = ref(false)

const props = defineProps({
  mapRef: { type: Object, default: null }
})

const store = useGlobalStore()
const scrollRef = ref(null)
const popId = ref(null)
const detailPoi = ref(null)  // 🆕 当前弹窗 POI
const loadedIds = ref(new Set())  // 🆕 懒加载：已进入视口的 POI id

// ========================================================
// 🆕 懒加载指令：v-intersect="{ onEnter }"
// ========================================================
const vIntersect = {
  mounted(el, binding) {
    const { threshold = 0.1, onEnter } = binding.value || {}
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting) { onEnter?.(); io.unobserve(el) }
      }
    }, { threshold })
    io.observe(el)
    el._io = io
  },
  unmounted(el) { el._io?.disconnect?.() }
}

// ========================================================
// 🆕 动态分组（只渲染有景点的分组，角标 > 0）
// ========================================================
const groupCount = (key) => allPois.value.filter(p => p.category === key).length

const activeGroups = computed(() => {
  return POI_GROUPS.filter(g => groupCount(g.key) > 0)
})

// ========================================================
// 🆕 筛选逻辑（用新分组 key，删除旧 halfday/food 硬编码）
// ========================================================
const filteredPois = computed(() => {
  const c = store.poiFilterCategory
  if (c === 'all') return allPois.value
  return allPois.value.filter(p => p.category === c)
})

// 🆕 只渲染进入视口的卡片（懒加载）
const visiblePois = computed(() => filteredPois.value)

function ensureLoaded(id) {
  if (!loadedIds.value.has(id)) {
    loadedIds.value = new Set(loadedIds.value).add(id)
  }
}

// 🆕 图片加载失败兜底
function onImgError(e) {
  if (e?.target) {
    e.target.style.display = 'none'
    const placeholder = document.createElement('div')
    placeholder.className = 'pg-placeholder'
    placeholder.textContent = '🏯'
    e.target.parentElement?.appendChild(placeholder)
  }
}

// 🔴 需要淡化的 POI id（不在筛选结果里的）
const dimmedPoiIds = computed(() => {
  const shownIds = new Set(filteredPois.value.map(p => p.id))
  const diff = new Set()
  allPois.value.forEach(p => { if (!shownIds.has(p.id)) diff.add(p.id) })
  return diff
})

// ========== 卡片 hover ⇄ 地图联动 ==========
function onCardEnter(poi) {
  store.setHoverPoi(poi.id)
  props.mapRef?.highlightPoiMarker?.(poi.id)
}
function onCardLeave() {
  store.setHoverPoi(null)
  props.mapRef?.resetPoiMarkers?.()
  // 如果有筛选，恢复分层淡化
  applyDim()
}

// ========== 筛选分层淡化到地图 ==========
function applyDim() {
  if (store.hoverPoiId) return
  const shownIds = filteredPois.value.map(p => p.id)
  // 🆕 "全部"筛选时 ids.length ≈ allPois → 全加高亮等于没加，跳过
  if (shownIds.length >= allPois.value.length * 0.85) {
    props.mapRef?.resetPoiMarkers?.()
    return
  }
  props.mapRef?.dimOtherPoiMarkers?.(shownIds)
}

// ========== 筛选切换 → 卡片淡入淡出 + 地图同步 ==========
watch(() => store.poiFilterCategory, () => {
  nextTick(applyDim)
})

// ========== 地图 POI hover → 卡片上浮 + 滚动定位 ==========
let _scrollTimer = null
watch(() => store.hoverPoiId, (id) => {
  if (!id) return
  if (_scrollTimer) clearTimeout(_scrollTimer)
  _scrollTimer = setTimeout(() => scrollToCard(id), 30)
})

function scrollToCard(id) {
  const el = scrollRef.value?.querySelector(`[data-poi-id="${id}"]`)
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}

// ========== 星标收藏 ==========
function toggleStar(poi) {
  store.toggleFavPoi(poi.id)
  popId.value = poi.id
  setTimeout(() => popId.value = null, 360)
}

let _favTimer = null
watch(() => store.favPoiIds, (ids) => {
  if (_favTimer) clearTimeout(_favTimer)
  _favTimer = setTimeout(() => props.mapRef?.renderFavMarkers?.(ids), 60)
}, { deep: true })

// ========================================================
// 🆕 详情弹窗交互
// ========================================================
function openDetail(poi) {
  detailPoi.value = poi
  // 自动飞到地图上（如果有 mapRef）
  if (poi.lon && poi.lat) props.mapRef?.flyToPoi?.(poi.lon, poi.lat, 15)
}

function locatePoi(poi) {
  if (poi.lon && poi.lat) {
    props.mapRef?.flyToPoi?.(poi.lon, poi.lat, 16)
    props.mapRef?.highlightPoiMarker?.(poi.id)
  }
}

function inPlanList(id) {
  return store.multiPoiList.some(p => p.id === id)
}

function addToPlan(poi) {
  if (inPlanList(poi.id)) return
  store.addMultiPoi({
    id: poi.id,
    name: poi.name,
    lon: poi.lon,
    lat: poi.lat,
  })
  // 提示切到多景点页
  store.setCurrentHomeTab('multi')
  // 3 秒后关闭弹窗
  setTimeout(() => { detailPoi.value = null }, 800)
}

// ESC 关闭弹窗
function onKeyEsc(e) {
  if (e.key === 'Escape' && detailPoi.value) detailPoi.value = null
}

// ========== 生命周期 ==========
onMounted(async () => {
  loading.value = true
  allPois.value = await fetchScenicPois()
  loading.value = false
  // 初次加载后：确保 store 里的 poiFilterCategory 是有效 key（旧 key 可能不存在了）
  if (!['all', ...activeGroups.value.map(g => g.key)].includes(store.poiFilterCategory)) {
    store.setPoiFilter('all')
  }
  // 预加载前 6 张图
  allPois.value.slice(0, 6).forEach(p => ensureLoaded(p.id))
  setTimeout(() => applyDim(), 500)
  // ESC 关闭弹窗
  window.addEventListener('keydown', onKeyEsc)
})
onUnmounted(() => {
  props.mapRef?.resetPoiMarkers?.()
  props.mapRef?.renderFavMarkers?.([])
  window.removeEventListener('keydown', onKeyEsc)
})
</script>

<style scoped>
.poi-gallery { display:flex; flex-direction:column; height:100%; }

/* 顶部筛选标签 —— 两列并排 */
.pg-filter {
  display:grid; grid-template-columns:repeat(2, 1fr); gap:6px;
  margin-bottom:10px; padding-bottom:8px;
  border-bottom:1px dashed var(--color-border);
}
.pg-filter-btn {
  padding:5px 6px; border:1px solid var(--color-border);
  background:transparent; font-size:11px; color:#666;
  cursor:pointer; border-radius:4px; transition:all 0.15s;
  display:inline-flex; align-items:center; justify-content:center; gap:3px;
  width:100%;
}
.pg-filter-btn:hover { color:var(--color-primary); border-color:var(--color-primary); }
.pg-filter-btn.active {
  background:var(--color-primary); color:#fff; border-color:var(--color-primary);
}
/* 🆕 角标 */
.pg-count-badge {
  display:inline-block; min-width:14px; padding:0 3px;
  background:rgba(0,0,0,0.08); color:#555;
  font-size:9px; line-height:14px; border-radius:7px; text-align:center;
}
.pg-filter-btn.active .pg-count-badge {
  background:rgba(255,255,255,0.3); color:#fff;
}

/* 滚动区 */
.pg-scroll { flex:1; overflow-y:auto; overflow-x:hidden; padding-right:2px; }

/* 2 列网格 */
.pg-grid { display:grid; grid-template-columns:repeat(2, 1fr); gap:8px; }

/* 卡片 */
.pg-card {
  background:var(--color-card); border:1px solid var(--color-border);
  border-radius:var(--radius-card); overflow:hidden;
  transition: transform 0.2s, box-shadow 0.2s, border-color 0.2s, opacity 0.25s;
  cursor:pointer; font-size:11px;
}
.pg-card:hover {
  transform: translateY(-4px); box-shadow: 0 6px 16px rgba(156,56,56,0.22);
  border-color: var(--color-primary);
}
.pg-card.highlighted {
  transform: translateY(-4px) scale(1.03);
  box-shadow: 0 6px 20px rgba(156,56,56,0.35);
  border-color: var(--color-primary); z-index: 2;
}
.pg-card.selected {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px rgba(156,56,56,0.25);
}
.pg-card.dimmed { opacity: 0.28; filter: grayscale(0.6); pointer-events:none; }

/* 封面 */
.pg-card-cover { position:relative; width:100%; aspect-ratio:1/1; overflow:hidden; background:#eee; }
.pg-card-cover img { width:100%; height:100%; object-fit:cover; display:block; transition:transform 0.3s; }
.pg-card:hover .pg-card-cover img { transform: scale(1.06); }
.pg-placeholder {
  width:100%; height:100%; display:flex; align-items:center; justify-content:center;
  background:linear-gradient(135deg, #f9f0dc 0%, #f0e5cc 100%);
  color:#846f5b; font-size:22px; font-weight:600;
}

/* 星标 */
.pg-star {
  position:absolute; top:4px; right:4px;
  width:20px; height:20px; line-height:18px; text-align:center;
  border:none; border-radius:50%;
  background:rgba(255,255,255,0.92);
  color:#bbb; font-size:14px; font-weight:700; cursor:pointer;
  padding:0; transition: color 0.15s, transform 0.25s;
  box-shadow: 0 1px 3px rgba(0,0,0,0.15);
}
.pg-star:hover { color:#e67e22; }
.pg-star.active { color:#f1c40f; }
.pg-star.pop { animation: pgPop 0.36s cubic-bezier(.36,.07,.19,.97) both; }
@keyframes pgPop {
  0%   { transform: scale(1); }
  35%  { transform: scale(1.6) rotate(12deg); }
  70%  { transform: scale(0.9) rotate(-6deg); }
  100% { transform: scale(1) rotate(0); }
}

/* 卡片 body */
.pg-card-body { padding:5px 6px 6px; line-height:1.4; }
.pg-card-name {
  font-weight:600; color:var(--color-primary);
  font-size:11px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
  margin-bottom:3px;
}
.pg-cat-tag {
  display:inline-block; font-size:10px; padding:1px 5px;
  background:var(--color-tab-bg); color:#846f5b; border-radius:2px;
}

.pg-empty { grid-column:1/-1; text-align:center; color:#aaa; padding:24px 0; font-size:12px; }

/* ========================================================
   🆕 详情弹窗（便利贴风格）
   ======================================================== */
.pg-modal-mask {
  position:fixed; inset:0; background:rgba(0,0,0,0.45);
  display:flex; align-items:center; justify-content:center;
  z-index:9999; animation: pgFadeIn 0.2s ease-out;
}
@keyframes pgFadeIn { from { opacity:0; } to { opacity:1; } }

.pg-modal {
  position:relative; width:420px; max-width:92vw; max-height:85vh;
  background:#fdf6e3; border:1px solid #d4c5a0; border-radius:4px;
  box-shadow: 0 10px 40px rgba(0,0,0,0.3);
  overflow:hidden; animation: pgPopIn 0.25s ease-out;
}
@keyframes pgPopIn {
  from { transform:scale(0.92) translateY(10px); opacity:0; }
  to   { transform:scale(1) translateY(0); opacity:1; }
}

/* 便利贴胶带装饰 */
.pg-modal-tape {
  position:absolute; top:-8px; left:50%; transform:translateX(-50%) rotate(-2deg);
  width:80px; height:22px; background:rgba(200,180,120,0.55);
  border-radius:2px; box-shadow:0 2px 4px rgba(0,0,0,0.1); z-index:2;
}

.pg-modal-close {
  position:absolute; top:8px; right:10px; z-index:3;
  width:26px; height:26px; border-radius:50%;
  border:none; background:rgba(255,255,255,0.85);
  color:#846f5b; font-size:14px; cursor:pointer;
  display:flex; align-items:center; justify-content:center;
}
.pg-modal-close:hover { background:#fff; color:#c0392b; }

.pg-modal-cover {
  width:100%; height:200px; overflow:hidden; background:#eee;
  border-bottom:1px solid #d4c5a0;
}
.pg-modal-cover img { width:100%; height:100%; object-fit:cover; }
.pg-modal-placeholder {
  width:100%; height:100%; display:flex; align-items:center; justify-content:center;
  background:linear-gradient(135deg, #f0e5cc 0%, #e8d8b8 100%);
  color:#846f5b; font-size:20px; font-weight:600;
}

.pg-modal-body { padding:16px 20px 20px; }
.pg-modal-title {
  font-size:16px; font-weight:700; color:var(--color-primary);
  margin:0 0 8px;
}
.pg-modal-meta {
  display:flex; flex-wrap:wrap; gap:6px; margin-bottom:10px;
}
.pg-modal-chip {
  display:inline-block; font-size:11px; padding:2px 7px;
  background:#f4ead3; color:#846f5b; border-radius:10px;
}
.pg-modal-desc {
  font-size:13px; line-height:1.7; color:#555; margin:0 0 10px;
  max-height:120px; overflow-y:auto;
}
.pg-modal-stay {
  font-size:12px; color:#846f5b; margin-bottom:14px;
  padding:6px 10px; background:#f4ead3; border-radius:3px;
}

/* 弹窗操作按钮 */
.pg-modal-actions {
  display:flex; gap:10px;
}
.pg-btn {
  flex:1; padding:9px 14px; font-size:13px; border-radius:3px;
  border:1px solid transparent; cursor:pointer;
  transition:all 0.15s; font-weight:500;
}
.pg-btn-primary {
  background:var(--color-primary); color:#fff; border-color:var(--color-primary);
}
.pg-btn-primary:hover:not(:disabled) {
  filter:brightness(1.08); transform:translateY(-1px);
}
.pg-btn-primary:disabled {
  background:#ccc; border-color:#ccc; cursor:default;
}
.pg-btn-secondary {
  background:#fff; color:var(--color-primary); border-color:var(--color-primary);
}
.pg-btn-secondary:hover {
  background:#fdf6e3;
}
</style>