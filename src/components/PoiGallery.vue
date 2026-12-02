<!--
  【首页 Tab2：景点库组件】
  交互：卡片 ⇄ 地图 双向 hover 联动、筛选、收藏 + 金色光晕 + 回弹动画
  性能：pointermove 80ms 节流、watch 用 flush:'post'、v-show 而非频繁 v-if
-->
<template>
  <div class="poi-gallery">

    <!-- 筛选标签（顶部） -->
    <div class="pg-filter">
      <button
        v-for="c in categories"
        :key="c.key"
        class="pg-filter-btn"
        :class="{ active: store.poiFilterCategory === c.key }"
        @click="store.setPoiFilter(c.key)"
      >{{ c.label }}</button>
    </div>

    <!-- 网格卡片滚动区 -->
    <div ref="scrollRef" class="pg-scroll">
      <div class="pg-grid">
        <div
          v-for="poi in filteredPois"
          :key="poi.id"
          :data-poi-id="poi.id"
          class="pg-card"
          :class="{
            highlighted: store.hoverPoiId === poi.id,
            dimmed:      dimmedPoiIds.has(poi.id),
            entering:    enteringIds.has(poi.id)
          }"
          @mouseenter="onCardEnter(poi)"
          @mouseleave="onCardLeave(poi)"
        >
          <!-- 封面 -->
          <div class="pg-card-cover">
            <img :src="poi.imageUrl" :alt="poi.name" loading="lazy" />
            <!-- 星标收藏（右上） -->
            <button
              class="pg-star"
              :class="{ active: store.isFavPoi(poi.id), pop: popId === poi.id }"
              @click.stop="toggleStar(poi)"
              :title="store.isFavPoi(poi.id) ? '取消收藏' : '收藏'"
            >★</button>
          </div>

          <!-- 名称 + 分类标签 -->
          <div class="pg-card-body">
            <div class="pg-card-name">{{ poi.name }}</div>
            <span class="pg-cat-tag">{{ getCategoryLabel(poi.category) }}</span>
          </div>
        </div>

        <div v-if="filteredPois.length === 0" class="pg-empty">
          暂无此分类景点～
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useGlobalStore } from '@/store.js'
import { POI_CATEGORIES } from '@/data/mockPois.js'
import { fetchScenicPois } from '@/api/scenicPois'

const allPois = ref([])
const loading = ref(false)

const props = defineProps({
  mapRef: { type: Object, default: null }   // 父组件 HomePage 传 MapContainer ref
})

const store = useGlobalStore()
const scrollRef = ref(null)
const popId = ref(null)                      // 当前回弹动画的 POI id
const enteringIds = ref(new Set())           // 进入动画中的卡片 id

// 分类配置（从 mockPois 导出）
const categories = POI_CATEGORIES
const catLabelMap = Object.fromEntries(categories.map(c => [c.key, c.label.replace(/^[^\u4e00-\u9fa5]+/, '')]))
function getCategoryLabel(key) { return catLabelMap[key] || key }

// 筛选后 POI
const filteredPois = computed(() => {
  const c = store.poiFilterCategory
  const src = allPois.value
  if (c === 'all') return src
  if (c === 'halfday') return src.filter(p => p.stayDuration <= 120)
  return src.filter(p => p.category === c)
})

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
  if (store.hoverPoiId) return // hover 期间不覆盖
  const shownIds = filteredPois.value.map(p => p.id)
  props.mapRef?.dimOtherPoiMarkers?.(shownIds)
}

// ========== 筛选切换 → 卡片淡入淡出 + 地图同步 ==========
let _prevFilter = 'all'
watch(() => store.poiFilterCategory, (val) => {
  // 标记新进入的卡片（触发 .entering 动画类）
  const newIds = filteredPois.value.map(p => p.id)
  enteringIds.value = new Set(newIds)
  setTimeout(() => enteringIds.value = new Set(), 450)
  _prevFilter = val
  // 地图分层淡化
  nextTick(applyDim)
})

// ========== 地图 POI hover → 卡片上浮 + 滚动定位 ==========
let _scrollTimer = null
watch(() => store.hoverPoiId, (id) => {
  if (!id) return
  if (_scrollTimer) clearTimeout(_scrollTimer)
  _scrollTimer = setTimeout(() => scrollToCard(id), 30) // 节流滚动
})

function scrollToCard(id) {
  const el = scrollRef.value?.querySelector(`[data-poi-id="${id}"]`)
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}

// ========== 星标收藏 + 回弹动画 + 金色光晕 ==========
function toggleStar(poi) {
  store.toggleFavPoi(poi.id)
  popId.value = poi.id
  setTimeout(() => popId.value = null, 360) // 回弹动画时长
}

// 收藏列表变化 → 地图渲染金色光晕 + 防抖
let _favTimer = null
watch(() => store.favPoiIds, (ids) => {
  if (_favTimer) clearTimeout(_favTimer)
  _favTimer = setTimeout(() => props.mapRef?.renderFavMarkers?.(ids), 60)
}, { deep: true })

// ========== 生命周期 ==========
onMounted(async () => {
  // ① 拉 GeoServer WFS POI（失败自动降级 mockPois）
  loading.value = true
  allPois.value = await fetchScenicPois()
  loading.value = false
  // ② 地图分层淡化
  setTimeout(() => applyDim(), 500)
})
onUnmounted(() => {
  props.mapRef?.resetPoiMarkers?.()
  props.mapRef?.renderFavMarkers?.([])
})
</script>

<style scoped>
/* 容器填满 Tab body */
.poi-gallery { display:flex; flex-direction:column; height:100%; }

/* 顶部筛选标签 */
.pg-filter {
  display:flex; flex-wrap:wrap; gap:4px;
  margin-bottom:10px; padding-bottom:8px;
  border-bottom:1px dashed var(--color-border);
}
.pg-filter-btn {
  padding:4px 8px; border:1px solid var(--color-border);
  background:transparent; font-size:11px; color:#666;
  cursor:pointer; border-radius:2px; transition:all 0.15s;
}
.pg-filter-btn:hover { color:var(--color-primary); border-color:var(--color-primary); }
.pg-filter-btn.active {
  background:var(--color-primary); color:#fff; border-color:var(--color-primary);
}

/* 滚动区 */
.pg-scroll { flex:1; overflow-y:auto; overflow-x:hidden; padding-right:2px; }

/* 2 列网格卡片（适应 210px 宽的 Tab 面板） */
.pg-grid {
  display:grid; grid-template-columns:repeat(2, 1fr); gap:8px;
}

/* 单张卡片 */
.pg-card {
  background:var(--color-card); border:1px solid var(--color-border);
  border-radius:var(--radius-card); overflow:hidden;
  transition: transform 0.2s, box-shadow 0.2s, opacity 0.25s;
  cursor:pointer; font-size:11px;
}
.pg-card:hover { box-shadow: var(--shadow-card); }

/* hover 时：卡片上浮 + 其他淡化（通过 highlighted / dimmed class 控制） */
.pg-card.highlighted {
  transform: translateY(-3px) scale(1.02);
  box-shadow: 0 4px 14px rgba(156,56,56,0.25);
  border-color: var(--color-primary);
  z-index: 2;
}
.pg-card.dimmed { opacity: 0.28; filter: grayscale(0.6); pointer-events:none; }

/* 筛选淡入动画 */
.pg-card.entering { animation: pgFadeIn 0.35s ease-out both; }
@keyframes pgFadeIn {
  from { opacity:0; transform:translateY(6px); }
  to   { opacity:1; transform:translateY(0); }
}

/* 封面 */
.pg-card-cover { position:relative; width:100%; aspect-ratio:1/1; overflow:hidden; background:#eee; }
.pg-card-cover img { width:100%; height:100%; object-fit:cover; display:block; transition:transform 0.3s; }
.pg-card:hover .pg-card-cover img { transform: scale(1.06); }

/* 星标按钮 */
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

/* 卡片底部 body */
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
</style>