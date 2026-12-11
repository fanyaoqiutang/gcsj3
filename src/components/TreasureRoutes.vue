<!--
  【首页 Tab3：宝藏路线组件】
  路线卡片：封面 + 迷你canvas缩略图 + 标题 + 时长标签
  交互：卡片原地展开/收起 → 分段行程 + 停留 + 避峰提示
  CTA：【导入行程】→ 写入 Pinia → 跳转 /multi-spot-plan
  样式：对齐 PoiGallery 的国风便利贴风格
-->
<template>
  <div class="tr-container">

    <!-- ① 动态筛选标签（路线主题，和景点库 PoiGallery 样式统一） -->
    <div class="tr-filter">
      <button
        class="tr-filter-btn"
        :class="{ active: filterCat === 'all' }"
        @click="filterCat = 'all'"
      >
        🏮 全部
        <span class="tr-count-badge">{{ filteredRoutes.length }}</span>
      </button>
      <button
        v-for="c in activeCategories"
        :key="c.key"
        class="tr-filter-btn"
        :class="{ active: filterCat === c.key }"
        @click="filterCat = c.key"
      >
        {{ c.label }}
        <span class="tr-count-badge">{{ categoryCount(c.key) }}</span>
      </button>
    </div>

    <!-- 滚动卡片列表 -->
    <div ref="scrollRef" class="tr-scroll">

      <div
        v-for="route in filteredRoutes"
        :key="route.id"
        class="tr-route-card"
        :class="{ expanded: expandedId === route.id }"
      >
        <!-- 🆕 封面式主体：封面图 + 半透明遮罩叠加标题/时长/简介 -->
        <div class="tr-cover" @click="toggleExpand(route.id)">
          <img :src="route.coverImage" :alt="route.title" loading="lazy" />
          <!-- 渐变遮罩（从上到下淡出，标题清晰可读） -->
          <div class="tr-cover-mask"></div>
          <!-- 遮罩上叠加文字 -->
          <div class="tr-cover-info">
            <span class="tr-cat-badge">{{ categoryLabel(route.category) }}</span>
            <h3 class="tr-title-overlay">{{ route.title }}</h3>
            <div class="tr-meta-overlay">⏳ {{ route.totalDuration }} · 📍 {{ route.spotCount }} 点</div>
            <p class="tr-sub-overlay">{{ route.subtitle }}</p>
          </div>
          <!-- 右下角 canvas 缩略图 -->
          <canvas
            :ref="el => setThumbRef(el, route.id)"
            class="tr-thumb"
            width="80" height="60"
          ></canvas>
          <!-- 展开箭头指示 -->
          <div class="tr-expand-indicator">
            {{ expandedId === route.id ? '点击收起 ▲' : '点击展开 ▼' }}
          </div>
        </div>

        <!-- 🆕 展开详情面板（独立在封面下方，同一时间只展开一条） -->
        <transition name="tr-expand">
          <div v-if="expandedId === route.id" class="tr-body">

            <!-- 有序景点清单（紧凑排版） -->
            <div class="tr-segments">
              <template v-for="(poi, i) in route.pois" :key="poi.id + '-' + i">
                <div class="tr-seg">
                  <span class="tr-seg-idx">{{ i + 1 }}</span>
                  <div class="tr-seg-info">
                    <div class="tr-seg-main">
                      <span class="tr-seg-name">{{ poi.name }}</span>
                      <span class="tr-seg-stay">{{ poi.stayDuration }}min</span>
                    </div>
                  </div>
                </div>
                <!-- 🆕 间距：独立成一条淡色横向提示条，嵌在序号正下方 -->
                <div v-if="i < route.pois.length - 1" class="tr-seg-dist-row">
                  <span class="tr-seg-dist-dot"></span>
                  <span class="tr-seg-dist-label">📍 距下一站 {{ segDistance(route.pois[i], route.pois[i+1]) }}</span>
                </div>
              </template>
            </div>

            <!-- 避峰提示框 -->
            <div v-if="route.tips?.length" class="tr-tips">
              <div class="tr-tips-title">💡 避峰提示</div>
              <div v-for="(tip, i) in route.tips" :key="i" class="tr-tip-item">{{ tip }}</div>
            </div>

            <!-- 底部固定 CTA -->
            <button
              class="tr-import-btn"
              :disabled="importingId === route.id"
              @click.stop="onImportRoute(route)"
            >
              {{ importingId === route.id ? '🧭 导入中...' : '🧭 导入行程 · 自动规划' }}
            </button>
          </div>
        </transition>
      </div>

      <div v-if="filteredRoutes.length === 0" class="tr-empty">暂无此分类路线～</div>

    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useGlobalStore } from '@/store'
import { fetchScenicPois } from '@/api/scenicPois'
import { mockTreasureRoutes } from '@/data/mockTreasureRoutes'
import { haversineKm } from '@/utils'

const MAX_POIS_IN_ROUTE = 8  // 🆕 景点数量上限

const store = useGlobalStore()
const router = useRouter()

const filterCat   = ref('all')
const expandedId  = ref(null)
const importingId  = ref(null)   // 🆕 导入中的路线 id
const thumbRefs   = {}
const scrollRef   = ref(null)

// 🆕 路线主题分类（和需求对齐）
const ALL_CATEGORIES = [
  { key: 'humanities', label: '🏯 人文古迹游' },
  { key: 'nature',     label: '⛰️ 自然风光游' },
  { key: 'food',       label: '🍜 美食休闲游' }
]
// 只有存在该分类路线才渲染（避免空分类）
const activeCategories = computed(() =>
  ALL_CATEGORIES.filter(c => mockTreasureRoutes.some(r => r.category === c.key))
)
function categoryCount(key) {
  return mockTreasureRoutes.filter(r => r.category === key).length
}
function categoryLabel(key) {
  return ALL_CATEGORIES.find(c => c.key === key)?.label.split(' ')[0] || '📍'
}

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

async function onImportRoute(route) {
  // 🆕 校验 1：景点数量上限
  if (route.pois.length > MAX_POIS_IN_ROUTE) {
    alert(`⚠️ 该路线共 ${route.pois.length} 个景点，超过单次规划上限（${MAX_POIS_IN_ROUTE} 个）。\n请拆分后再导入。`)
    return
  }

  // 🆕 校验 2：点位数据异常检测
  const validPois = route.pois.filter(p => p.lon && p.lat && p.name)
  if (validPois.length < 2) {
    alert('⚠️ 有效点位不足 2 个，无法生成路线。')
    return
  }
  if (validPois.length < route.pois.length) {
    alert(`⚠️ 有 ${route.pois.length - validPois.length} 个景点坐标缺失，将跳过这些点位。`)
  }

  try {
    importingId.value = route.id

    // 🆕 先加载真实景点库，按 name 匹配找到真实 POI id
    // 确保导入后多景点规划页面的勾选框能正确同步
    const realPois = await fetchScenicPois()
    // 构建 name → realPoi 的映射（用 name 模糊匹配，兼容前后空白）
    const nameMap = new Map()
    realPois.forEach(rp => {
      const key = (rp.name || '').trim()
      if (key) nameMap.set(key, rp)
    })

    store.clearMultiPoi()
    validPois.forEach(p => {
      const trimmedName = (p.name || '').trim()
      const matched = nameMap.get(trimmedName)
      // 优先用真实 POI 的 id（保证勾选框同步），找不到再 fallback 到 mock id
      const poiId = matched?.id || p.id || `tr_${route.id}_${Math.random().toString(36).slice(2, 7)}`
      store.addMultiPoi({
        id: poiId,
        name: matched?.name || p.name,
        lon: matched?.lon ?? p.lon,
        lat: matched?.lat ?? p.lat,
        stayMinutes: matched?.stayDuration ?? p.stayDuration ?? 30
      })
    })

    // 🆕 自动触发多景点规划 + 打开路线预览
    store.setMultiRightTab('journal')
    store.setCurrentHomeTab('multi')
    await router.push({ path: '/multi-spot-plan' })
  } catch (err) {
    console.error('[TreasureRoutes] 导入失败:', err)
    alert('❌ 导入失败，请刷新页面重试。')
  } finally {
    importingId.value = null
  }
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
  display:flex; flex-wrap:wrap; gap:6px;
  margin-bottom:10px; padding-bottom:8px;
  border-bottom:1px dashed var(--color-border);
}
.tr-filter-btn {
  position:relative; padding:4px 10px; border:1px solid var(--color-border);
  background:transparent; font-size:11px; color:#777;
  cursor:pointer; border-radius:10px; transition:all 0.2s;
  display:inline-flex; align-items:center; gap:4px;
}
.tr-filter-btn:hover { color:var(--color-primary); border-color:var(--color-primary); background:rgba(156,56,56,0.04); }
.tr-filter-btn.active {
  background:var(--color-primary); color:#fff; border-color:var(--color-primary);
}
.tr-count-badge {
  display:inline-block; min-width:16px; padding:0 5px; height:14px; line-height:14px;
  font-size:9px; font-weight:600; border-radius:7px;
  background:rgba(0,0,0,0.12); color:inherit;
  margin-left:2px;
}
.tr-filter-btn.active .tr-count-badge { background:rgba(255,255,255,0.28); }

.tr-scroll { flex:1; overflow-y:auto; padding-right:2px; }

/* 🆕 卡片整体：封面 + 展开面板 */
.tr-route-card {
  background:var(--color-card); border:1px solid var(--color-border);
  border-radius:var(--radius-card); overflow:hidden;
  margin-bottom:14px;
  transition:box-shadow 0.25s, border-color 0.25s, transform 0.25s;
  cursor:default;
}
.tr-route-card:hover {
  box-shadow: 0 6px 18px rgba(156,56,56,0.15);
  transform: translateY(-3px);
}
.tr-route-card.expanded {
  border-color:var(--color-primary);
  box-shadow: 0 4px 16px rgba(156,56,56,0.2);
}

.tr-cover {
  position:relative; width:100%; aspect-ratio:16/10; overflow:hidden; background:#d4c8a8;
  cursor:pointer;
}
.tr-cover img { width:100%; height:100%; object-fit:cover; display:block; transition:transform 0.4s ease; }
.tr-route-card:hover .tr-cover img { transform: scale(1.06); }

/* 🆕 渐变遮罩（从底部纯黑 → 顶部透明，保证文字可读性） */
.tr-cover-mask {
  position:absolute; inset:0;
  background: linear-gradient(
    to top,
    rgba(0,0,0,0.78) 0%,
    rgba(0,0,0,0.45) 45%,
    rgba(0,0,0,0.12) 75%,
    rgba(0,0,0,0) 100%
  );
  pointer-events:none;
}

/* 🆕 遮罩上叠加的文字层 */
.tr-cover-info {
  position:absolute; left:0; right:0; bottom:32px; padding:0 14px;
  pointer-events:none;  /* 让点击穿透到 .tr-cover */
  color:#fff;
}
.tr-cat-badge {
  display:inline-block; font-size:10px; padding:2px 8px;
  background:rgba(255,255,255,0.22); backdrop-filter:blur(4px);
  border:1px solid rgba(255,255,255,0.35); border-radius:10px;
  margin-bottom:6px; letter-spacing:1px;
}
.tr-title-overlay {
  margin:0; font-size:16px; font-weight:700;
  color:#fff;
  text-shadow:0 2px 6px rgba(0,0,0,0.5);
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
  line-height:1.3;
}
.tr-meta-overlay {
  font-size:11px; color:rgba(255,255,255,0.85);
  margin:4px 0;
}
.tr-sub-overlay {
  font-size:11px; color:rgba(255,255,255,0.75); line-height:1.4;
  margin:0;
  display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical;
  overflow:hidden;
}

/* 🆕 展开箭头指示 */
.tr-expand-indicator {
  position:absolute; right:10px; bottom:8px;
  font-size:9px; color:rgba(255,255,255,0.85);
  background:rgba(0,0,0,0.3); padding:2px 8px; border-radius:8px;
  backdrop-filter:blur(2px);
}

.tr-thumb {
  position:absolute; right:8px; top:8px;
  border:1px solid rgba(255,255,255,0.4);
  border-radius:3px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.3);
  opacity: 0.85;
  z-index:2;
}

.tr-header {
  display:flex; flex-direction:column; gap:4px;
  padding:10px 12px 6px;
}
.tr-title-row {
  display:flex; align-items:center; gap:6px; flex-wrap:wrap;
}
.tr-title {
  font-size:13px; font-weight:600;
  color:var(--color-primary);
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; flex:1;
}
.tr-cat-tag {
  font-size:9px; padding:1px 6px;
  background:rgba(156,56,56,0.1); color:var(--color-primary);
  border-radius:3px; font-weight:500; flex-shrink:0;
}
.tr-meta { font-size:11px; color:#846f5b; }

/* 🆕 展开面板：封面下方独立区域 */
.tr-body {
  padding:12px 14px 14px;
  background: linear-gradient(to bottom, #fdf8ec 0%, var(--color-card) 100%);
  border-top:1px solid var(--color-border);
}

.tr-segments { margin-bottom:10px; }
.tr-seg {
  position:relative;
  display:flex; gap:8px; align-items:center;
  padding:4px 0;
}
.tr-seg-idx {
  width:18px; height:18px; border-radius:50%;
  background:var(--color-primary); color:#fff;
  font-size:10px; font-weight:700;
  display:flex; align-items:center; justify-content:center; flex-shrink:0;
}
.tr-seg-info { flex:1; min-width:0; }
.tr-seg-main {
  display:flex; align-items:center; justify-content:space-between; gap:8px;
}
.tr-seg-name {
  font-size:12px; font-weight:600; color:#333;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
}
.tr-seg-stay {
  font-size:10px; color:#846f5b;
  background:rgba(156,56,56,0.08);
  padding:1px 7px; border-radius:8px;
  white-space:nowrap; flex-shrink:0;
}

/* 🆕 间距条：嵌在序号正下方的淡色提示 */
.tr-seg-dist-row {
  display:flex; align-items:center; gap:4px;
  padding:0 0 0 26px;  /* 左对齐序号右侧 */
  margin:2px 0;
}
.tr-seg-dist-dot {
  width:4px; height:4px; border-radius:50%;
  background:#c4b59a; flex-shrink:0;
}
.tr-seg-dist-label {
  font-size:10px; color:#b5a288;
  letter-spacing:0.3px;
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
  width:100%; padding:9px;
  border:none;
  background: var(--color-primary);
  color:#fff; font-size:12px; font-weight:600;
  border-radius: var(--radius-btn);
  cursor:pointer; transition: background 0.15s, transform 0.1s;
}
.tr-import-btn:hover:not(:disabled) { background: #8a2e2e; }
.tr-import-btn:active:not(:disabled) { transform: scale(0.98); }
.tr-import-btn:disabled {
  background: #ccc; cursor:not-allowed;
}

.tr-empty { text-align:center; color:#aaa; padding:30px 0; font-size:12px; }
</style>