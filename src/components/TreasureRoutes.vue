<!--
  【首页 Tab3：宝藏路线组件】
  路线卡片：封面 + 迷你canvas缩略图 + 标题 + 时长标签
  交互：卡片原地展开/收起 → 分段行程 + 停留 + 避峰提示
  CTA：【导入行程】→ 写入 Pinia → 跳转 /multi-spot-plan
  样式：对齐 PoiGallery 的国风便利贴风格
-->
<template>
  <div class="tr-container">

    <!-- 筛选 chip -->
    <div class="tr-filter">
      <button
        v-for="c in categories"
        :key="c.key"
        class="tr-filter-btn"
        :class="{ active: filterCat === c.key }"
        @click="filterCat = c.key"
      >{{ c.label }}</button>
    </div>

    <!-- 滚动卡片列表 -->
    <div ref="scrollRef" class="tr-scroll">

      <div
        v-for="route in filteredRoutes"
        :key="route.id"
        class="tr-route-card"
        :class="{ expanded: expandedId === route.id }"
      >
        <!-- 卡片顶部：封面 + 迷你canvas缩略图 -->
        <div class="tr-cover">
          <img :src="route.coverImage" :alt="route.title" loading="lazy" />
          <!-- 右下角半透明 canvas 缩略图 -->
          <canvas
            :ref="el => setThumbRef(el, route.id)"
            class="tr-thumb"
            width="80" height="60"
          ></canvas>
        </div>

        <!-- 卡片 header -->
        <div class="tr-header">
          <span class="tr-title">{{ route.title }}</span>
          <span class="tr-meta">⏳ {{ route.totalDuration }} · 📍 {{ route.spotCount }}点</span>
        </div>

        <!-- 展开按钮 -->
        <button
          class="tr-expand-btn"
          @click="toggleExpand(route.id)"
        >
          {{ expandedId === route.id ? '收起 ▲' : '展开详情 ▼' }}
        </button>

        <!-- 展开区域 -->
        <div v-show="expandedId === route.id" class="tr-body">

          <div class="tr-subtitle">{{ route.subtitle }}</div>

          <!-- 分段行程 -->
          <div class="tr-segments">
            <div
              v-for="(poi, i) in route.pois"
              :key="poi.id + '-' + i"
              class="tr-seg"
            >
              <span class="tr-seg-idx">{{ i + 1 }}</span>
              <div class="tr-seg-info">
                <div class="tr-seg-name">{{ poi.name }}</div>
                <div class="tr-seg-stay">⏱️ 建议停留 {{ poi.stayDuration }}min</div>
              </div>
              <!-- 节点间小连线 -->
              <div v-if="i < route.pois.length - 1" class="tr-seg-line">
                <span class="tr-seg-dist">📍 {{ segDistance(route.pois[i], route.pois[i+1]) }}</span>
              </div>
            </div>
          </div>

          <!-- 避峰提示 -->
          <div v-if="route.tips?.length" class="tr-tips">
            <div class="tr-tips-title">💡 避峰提示</div>
            <div v-for="(tip, i) in route.tips" :key="i" class="tr-tip-item">{{ tip }}</div>
          </div>

          <!-- CTA：导入行程 -->
          <button class="tr-import-btn" @click="onImportRoute(route)">
            🧭 导入行程 · 自动规划
          </button>
        </div>
      </div>

      <div v-if="filteredRoutes.length === 0" class="tr-empty">暂无此分类路线～</div>

    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useGlobalStore } from '@/store'
import { mockTreasureRoutes } from '@/data/mockTreasureRoutes'
import { haversineKm } from '@/utils'

const store = useGlobalStore()
const router = useRouter()

const filterCat = ref('all')
const expandedId = ref(null)
const thumbRefs = {}
const scrollRef = ref(null)

const categories = [
  { key: 'all',     label: '全部' },
  { key: 'culture', label: '🏯 人文' },
  { key: 'nature',  label: '🐼 自然' },
  { key: 'food',    label: '🍜 美食' }
]
const filteredRoutes = computed(() =>
  filterCat.value === 'all'
    ? mockTreasureRoutes
    : mockTreasureRoutes.filter(r => r.category === filterCat.value)
)

function segDistance(a, b) {
  if (!a?.lon || !b?.lon) return '— km'
  const km = haversineKm([a.lon, a.lat], [b.lon, b.lat])
  if (km < 0.1) return `${Math.round(km * 1000)}m`
  return `${km.toFixed(1)}km`
}

function setThumbRef(el, id) {
  if (el) {
    thumbRefs[id] = el
    nextTick(() => renderThumb(id))
  }
}

function renderThumb(routeId) {
  const canvas = thumbRefs[routeId]
  if (!canvas) return
  const route = mockTreasureRoutes.find(r => r.id === routeId)
  if (!route?.pois?.length) return

  const ctx = canvas.getContext('2d')
  const W = canvas.width, H = canvas.height

  ctx.clearRect(0, 0, W, H)
  ctx.fillStyle = 'rgba(255,253,247,0.85)'
  ctx.fillRect(0, 0, W, H)

  const lons = route.pois.map(p => p.lon)
  const lats = route.pois.map(p => p.lat)
  const minLon = Math.min(...lons), maxLon = Math.max(...lons)
  const minLat = Math.min(...lats), maxLat = Math.max(...lats)
  const lonRange = maxLon - minLon || 0.01
  const latRange = maxLat - minLat || 0.01

  const pad = 6
  const toXY = (lon, lat) => ({
    x: pad + ((lon - minLon) / lonRange) * (W - 2 * pad),
    y: pad + ((maxLat - lat) / latRange) * (H - 2 * pad)
  })

  ctx.beginPath()
  ctx.setLineDash([3, 2])
  ctx.strokeStyle = '#9c3838'
  ctx.lineWidth = 1.5
  route.pois.forEach((p, i) => {
    const { x, y } = toXY(p.lon, p.lat)
    if (i === 0) ctx.moveTo(x, y)
    else ctx.lineTo(x, y)
  })
  ctx.stroke()
  ctx.setLineDash([])

  route.pois.forEach((p, i) => {
    const { x, y } = toXY(p.lon, p.lat)
    ctx.beginPath()
    const r = i === 0 || i === route.pois.length - 1 ? 3.5 : 2.5
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fillStyle = i === 0 ? '#27ae60'
                  : i === route.pois.length - 1 ? '#e74c3c'
                  : '#888'
    ctx.fill()
    ctx.strokeStyle = '#fff'
    ctx.lineWidth = 1
    ctx.stroke()
  })
}

function toggleExpand(id) {
  expandedId.value = expandedId.value === id ? null : id
}

function onImportRoute(route) {
  store.clearMultiPoi()
  route.pois.forEach(p => {
    store.addMultiPoi({
      id: p.id,
      name: p.name,
      lon: p.lon,
      lat: p.lat,
      stayMinutes: p.stayDuration
    })
  })
  store.setMultiRightTab('timeline')
  router.push({ path: '/multi-spot-plan' })
}

onMounted(() => {
  nextTick(() => {
    mockTreasureRoutes.forEach(r => renderThumb(r.id))
  })
})

watch(filterCat, () => {
  nextTick(() => filteredRoutes.value.forEach(r => renderThumb(r.id)))
})
</script>

<style scoped>
.tr-container { display:flex; flex-direction:column; height:100%; }

.tr-filter {
  display:flex; flex-wrap:wrap; gap:3px;
  margin-bottom:8px; padding-bottom:6px;
  border-bottom:1px dashed var(--color-border);
}
.tr-filter-btn {
  padding:3px 7px; border:1px solid var(--color-border);
  background:transparent; font-size:10px; color:#777;
  cursor:pointer; border-radius:2px; transition:all 0.15s;
}
.tr-filter-btn:hover { color:var(--color-primary); border-color:var(--color-primary); }
.tr-filter-btn.active {
  background:var(--color-primary); color:#fff; border-color:var(--color-primary);
}

.tr-scroll { flex:1; overflow-y:auto; padding-right:2px; }

.tr-route-card {
  background:var(--color-card); border:1px solid var(--color-border);
  border-radius:var(--radius-card); overflow:hidden;
  margin-bottom:10px; transition:box-shadow 0.2s, border-color 0.2s;
  cursor:default;
}
.tr-route-card:hover { box-shadow: var(--shadow-card); }
.tr-route-card.expanded {
  border-color:var(--color-primary);
  box-shadow: 0 2px 8px rgba(156,56,56,0.15);
}

.tr-cover {
  position:relative; width:100%; aspect-ratio:16/9; overflow:hidden; background:#eee;
}
.tr-cover img { width:100%; height:100%; object-fit:cover; display:block; transition:transform 0.3s; }
.tr-route-card:hover .tr-cover img { transform: scale(1.04); }

.tr-thumb {
  position:absolute; right:6px; bottom:6px;
  border:1px solid var(--color-border);
  border-radius:3px;
  box-shadow: 0 1px 3px rgba(0,0,0,0.2);
  opacity: 0.9;
}

.tr-header {
  display:flex; flex-direction:column; gap:2px;
  padding:6px 8px 4px;
}
.tr-title {
  font-size:12px; font-weight:600;
  color:var(--color-primary);
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
}
.tr-meta { font-size:10px; color:#846f5b; }

.tr-expand-btn {
  width:100%; padding:5px; border:none;
  border-top:1px dashed var(--color-border);
  background:transparent; font-size:11px; color:#846f5b;
  cursor:pointer; transition:background 0.15s, color 0.15s;
  letter-spacing: 1px;
}
.tr-expand-btn:hover {
  background: var(--color-tab-bg); color: var(--color-primary);
}

.tr-body {
  padding:8px;
  border-top:1px solid var(--color-border);
  background: linear-gradient(to bottom, var(--color-card) 0%, #faf5e9 100%);
}
.tr-subtitle {
  font-size:11px; color:#666; line-height:1.5;
  margin-bottom:8px; padding-bottom:6px;
  border-bottom:1px dashed var(--color-border);
}

.tr-segments { margin-bottom:8px; }
.tr-seg {
  position:relative;
  display:flex; gap:6px; align-items:flex-start;
  padding:5px 0;
}
.tr-seg-idx {
  width:14px; height:14px; border-radius:50%;
  background:var(--color-primary); color:#fff;
  font-size:9px; font-weight:700;
  display:flex; align-items:center; justify-content:center; flex-shrink:0;
}
.tr-seg-info { flex:1; min-width:0; }
.tr-seg-name {
  font-size:11px; font-weight:600; color:#333;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
}
.tr-seg-stay { font-size:10px; color:#888; }

.tr-seg-line {
  margin-left: 6px;
  padding: 2px 0 2px 0;
  border-left: 1px dashed var(--color-border);
  margin-top: -2px;
  margin-bottom: -2px;
}
.tr-seg-dist {
  display:block; font-size:10px; color:#846f5b;
  padding-left: 6px; margin-top: -1px;
}

.tr-tips {
  background: rgba(240, 204, 144, 0.25);
  border:1px dashed var(--color-tape);
  border-radius: 2px;
  padding:6px 8px;
  margin-bottom:10px;
}
.tr-tips-title { font-size:10px; font-weight:600; color:#846f5b; margin-bottom:3px; }
.tr-tip-item {
  font-size:10px; color:#666; line-height:1.5;
  padding: 1px 0;
}

.tr-import-btn {
  width:100%; padding:8px;
  border:none;
  background: var(--color-primary);
  color:#fff; font-size:12px; font-weight:600;
  border-radius: var(--radius-btn);
  cursor:pointer; transition: background 0.15s, transform 0.1s;
}
.tr-import-btn:hover { background: #8a2e2e; }
.tr-import-btn:active { transform: scale(0.98); }

.tr-empty { text-align:center; color:#aaa; padding:30px 0; font-size:12px; }
</style>