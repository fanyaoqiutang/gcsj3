<!--
  【路线摘要面板】——单点规划/多景点规划 通用组件
  功能：总览摘要卡 + 分段节点清单（点击→地图定位+高亮路段）
  数据来源：props.scheme.routeGeoJson（LineString 坐标序列）+ props.scheme.spotList（景点序列）
  分段策略：自动从 spotList 匹配 GeoJSON 锚点索引；单点规划（仅起终点）时自动均分 4 段
-->
<template>
  <div class="route-summary">

    <!-- 🔹 方案头部（方案名 + 颜色标识） -->
    <div class="rs-head">
      <span class="rs-color" :style="{background: schemeColor}"></span>
      <strong class="rs-title">{{ scheme?.schemeName || '路线摘要' }}</strong>
    </div>

    <!-- 🔹 总览摘要卡 -->
    <div class="rs-overview">
      <div class="rs-ov-item">
        <div class="rs-ov-val">📏 {{ scheme?.totalDistance || '—' }}</div>
        <div class="rs-ov-label">总距离</div>
      </div>
      <div class="rs-ov-item">
        <div class="rs-ov-val">⏱️ {{ scheme?.totalTravelTime || '—' }}</div>
        <div class="rs-ov-label">预估时长</div>
      </div>
      <div class="rs-ov-item">
        <div class="rs-ov-val">🧭 {{ segments.length }}</div>
        <div class="rs-ov-label">路段数</div>
      </div>
    </div>

    <!-- 🔹 图例说明（虚线/实线含义） -->
    <div class="rs-legend">
      <div class="rs-legend-title">📐 线型含义</div>
      <div class="rs-legend-items">
        <div class="rs-legend-item">
          <span class="rs-legend-line solid walk"></span>
          <span>🚶 步行路段（实线）</span>
        </div>
        <div class="rs-legend-item">
          <span class="rs-legend-line solid metro"></span>
          <span>🚇 地铁段（粗线）</span>
        </div>
        <div class="rs-legend-item">
          <span class="rs-legend-line dashed transfer"></span>
          <span>🔄 步行↔地铁换乘（虚线）</span>
        </div>
      </div>
    </div>

    <!-- 🔹 分段节点清单 -->
    <div class="rs-segments-title">🚶 途经路段</div>
    <div class="rs-segments">
      <div
        v-for="seg in segments"
        :key="seg.idx"
        class="rs-seg"
        :class="{ active: activeSegIdx === seg.idx,
                  metro: seg.mode === 'metro',
                  transfer: seg.mode === 'transfer' }"
        @click="onSegClick(seg)"
        @mouseenter="onSegEnter(seg)"
        @mouseleave="onSegLeave"
      >
        <!-- 🆕 换乘段特殊显示 -->
        <div v-if="seg.mode === 'transfer'" class="rs-seg-transfer">
          🔄 {{ seg.transferNote || '步行换乘' }}
        </div>
        <!-- 普通段 -->
        <template v-else>
          <div class="rs-seg-from">
            <span class="rs-seg-dot from">●</span>
            <span>{{ seg.fromLabel }}</span>
          </div>
          <div class="rs-seg-arrow">
            <span class="rs-seg-dist">📍 {{ seg.distanceKm }}</span>
            <span class="rs-seg-mode">{{ seg.mode === 'metro' ? '🚇 地铁' : '🚶 步行' }}</span>
            <span class="rs-seg-arrow-head">➤</span>
          </div>
          <div class="rs-seg-to">
            <span class="rs-seg-dot to">●</span>
            <span>{{ seg.toLabel }}</span>
          </div>
        </template>
      </div>

      <div v-if="!segments.length" class="rs-empty">暂无路线分段～</div>
    </div>

    <!-- 🔹 起终点锚点（整段概览入口） -->
    <div v-if="segments.length >= 2" class="rs-foot">
      <button class="rs-foot-btn" @click="onFitFullRoute">🎯 查看完整路线</button>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { haversineKm } from '@/utils'

const props = defineProps({
  scheme:       { type: Object, default: null },
  mapRef:       { type: Object, default: null },
  schemeColor:  { type: String, default: '#e74c3c' },
  travelMode:   { type: String, default: 'walk' }
})

const activeSegIdx = ref(-1)

// ========== 从 GeoJSON LineString + spotList 自动推导分段 ==========

/** 在 coords 中找最接近 spot 的坐标索引 */
function findAnchorIdx(coords, spot) {
  if (!spot) return -1
  let bestIdx = -1, bestDist = Infinity
  coords.forEach((c, i) => {
    const dLon = c[0] - spot.lon, dLat = c[1] - spot.lat
    const dist = dLon*dLon + dLat*dLat
    if (dist < bestDist) { bestDist = dist; bestIdx = i }
  })
  return bestIdx
}

/** 计算两点 haversine 距离并格式化 */
function segDistanceKm(c1, c2) {
  if (!c1 || !c2) return '—'
  const km = haversineKm(c1, c2)
  if (km < 0.1) return `${Math.round(km * 1000)}m`
  return `${km.toFixed(1)}km`
}

/** 从完整 GeoJSON 按节点对切片 → 给单点规划节点级 segments 补 coords */
function _buildCoordsForNodeSeg(gi, segFromNode, segToNode, segIdx, segCount) {
  const gj = props.scheme?.routeGeoJson || props.scheme?.geojson || props.scheme?.routeGeoJSON
  const allCoords = gi || gj?.features?.[0]?.geometry?.coordinates
  if (!Array.isArray(allCoords) || allCoords.length < 2) return null

  // 如果后端直接传了 coords（多景点规划），优先用
  if (Array.isArray(segFromNode)) return segFromNode  // 多景点的 coords 就是完整段

  // 否则（单点规划节点级）：尝试按 node id 匹配 GeoJSON 坐标序列里的首尾
  // 简化做法：均分整条 GeoJSON coords
  const N = allCoords.length
  const a = Math.round((N - 1) * segIdx / segCount)
  const b = Math.round((N - 1) * (segIdx + 1) / segCount)
  return allCoords.slice(a, Math.max(a + 2, b + 1))
}

/** 核心：生成显示用的分段数组 */
const segments = computed(() => {
  // 🔴 优先读后端 / mock 给的 scheme.segments（真实路网距离时长）
  const backendSegs = props.scheme?.segments
  if (Array.isArray(backendSegs) && backendSegs.length > 0) {
    const segCount = backendSegs.length
    return backendSegs.map((s, i) => {
      // 🆕 兼容两种 segments 格式：
      //   单点规划 → 节点级 segments（有 .mode='metro'/'walk'/'transfer'，无 .coords）
      //   多景点   → 景点级 segments（有 .primaryMode='metro'/'walk'，有 .coords）
      const nodeMode = s.mode               // 节点级 .mode
      const spotMode = s.primaryMode        // 景点级 .primaryMode
      const resolvedMode = spotMode || nodeMode || 'walk'

      // 🆕 coords：优先用后端直接给的（多景点），没有就从完整 GeoJSON 切片补上
      let coords = s.coords
      if (!Array.isArray(coords) || coords.length === 0) {
        coords = _buildCoordsForNodeSeg(s.coords, s.from, s.to, i, segCount)
      }

      // 🆕 fromLabel / toLabel：自动友好化
      const _friendlyLabel = (raw) => {
        if (!raw) return ''
        const isNodeId = /^[a-z]+_[a-f0-9]+$/i.test(raw)
        if (isNodeId) return ''
        return raw
      }
      const fromLabel = _friendlyLabel(s.fromLabel) || s.fromName || ''
      const toLabel   = _friendlyLabel(s.toLabel)   || s.toName   || ''
      const finalFrom = fromLabel || s.fromName || (nodeMode === 'metro' ? '地铁站' : '步行节点')
      const finalTo   = toLabel   || s.toName   || (nodeMode === 'metro' ? '地铁站' : '步行节点')

      return {
        idx: i,
        coords: coords,
        fromLabel: finalFrom,
        toLabel:   finalTo,
        distanceKm: s.distanceKm != null ? s.distanceKm
          : (s.distance_m != null ? fmtSegDist(s.distance_m)
          : (s.distanceM != null ? fmtSegDist(s.distanceM) : '—')),
        distanceM: s.distanceM ?? s.distance_m,
        durationMin: s.durationMin,
        mode: resolvedMode,
        hasMetro: s.hasMetro || nodeMode === 'metro',
        hasTransfer: s.hasTransfer || nodeMode === 'transfer',
        transferCount: s.transferCount || 0,
        nodeSegments: s.nodeSegments || [],
        transferNote: s.transferNote,
      }
    })
  }

  // 兜底：从 GeoJSON + spotList 自算（避免后端没给时崩）
  const gj = props.scheme?.routeGeoJson
  const spotList = props.scheme?.spotList || []
  if (!gj?.features?.length) return []
  const coords = gj.features[0].geometry.coordinates
  if (coords.length < 2) return []

  const validSpots = spotList.filter(s => s?.lon && s?.lat)
  if (validSpots.length >= 2) {
    const anchors = validSpots.map(s => findAnchorIdx(coords, s))
    const sorted = [...new Set(anchors)].sort((a,b) => a-b)
    if (sorted.length >= 2) {
      const result = []
      for (let i = 0; i < sorted.length - 1; i++) {
        const a = sorted[i], b = sorted[i+1]
        result.push({
          idx: i,
          coords: coords.slice(a, b + 1),
          fromLabel: validSpots[spotList.indexOf(spotList.find(s => findAnchorIdx(coords, s) === a))]?.name || '起',
          toLabel:   validSpots[spotList.indexOf(spotList.find(s => findAnchorIdx(coords, s) === b))]?.name || '终',
          distanceKm: segDistanceKm(coords[a], coords[b])
        })
      }
      return result
    }
  }

  // 单点规划 / 无 spotList：均分 4 段
  const N = coords.length
  const segCount = Math.min(4, Math.max(2, N - 1))
  const result = []
  for (let i = 0; i < segCount; i++) {
    const a = Math.round((N - 1) * i / segCount)
    const b = Math.round((N - 1) * (i + 1) / segCount)
    result.push({
      idx: i,
      coords: coords.slice(a, b + 1),
      fromLabel: i === 0 ? '起点' : `途经 ${i}`,
      toLabel:   i === segCount - 1 ? '终点' : `途经 ${i + 1}`,
      distanceKm: segDistanceKm(coords[a], coords[b])
    })
  }
  return result
})

/** 格式化米数为 km/m（供后端 segments 用） */
function fmtSegDist(m) {
  if (m == null) return '—'
  if (m < 1000) return `${Math.round(m)}m`
  return `${(m / 1000).toFixed(1)}km`
}

// ========== 点击分段 → 地图定位 + 高亮 ==========
function onSegClick(seg) {
  activeSegIdx.value = seg.idx
  // 🆕 空值保护：没有 coords 就只锁定样式，不调地图
  if (!seg?.coords || !Array.isArray(seg.coords) || seg.coords.length < 2) return
  // 叠加高亮段（MapContainer 已实现 highlightRouteSegment）
  props.mapRef?.highlightRouteSegment?.(seg.coords, props.schemeColor)
  // flyTo 段中点
  const midIdx = Math.floor(seg.coords.length / 2)
  props.mapRef?.flyToPoi?.(seg.coords[midIdx][0], seg.coords[midIdx][1])
}

// ========== hover 预览高亮（空值保护，避免 transfer 段崩） ==========
function onSegEnter(seg) {
  if (!seg?.coords || !Array.isArray(seg.coords) || seg.coords.length < 2) return
  props.mapRef?.highlightRouteSegment?.(seg.coords, props.schemeColor)
}
function onSegLeave() {
  if (activeSegIdx.value === -1) {
    props.mapRef?.clearRouteSegmentHighlight?.()
  } else {
    const lockedSeg = segments.value.find(s => s.idx === activeSegIdx.value)
    if (lockedSeg?.coords && Array.isArray(lockedSeg.coords) && lockedSeg.coords.length >= 2) {
      props.mapRef?.highlightRouteSegment?.(lockedSeg.coords, props.schemeColor)
    } else {
      props.mapRef?.clearRouteSegmentHighlight?.()
    }
  }
}

// ========== 查看完整路线 ==========
function onFitFullRoute() {
  props.mapRef?.fitAllRoutes?.()
  activeSegIdx.value = -1
  props.mapRef?.clearRouteSegmentHighlight?.()
}

// ========== 方案变化 → 清除分段高亮 ==========
watch(() => props.scheme?.schemeId, () => {
  activeSegIdx.value = -1
  props.mapRef?.clearRouteSegmentHighlight?.()
})
</script>

<style scoped>
.route-summary {
  font-size:12px;
}

/* 🔹 方案头部 */
.rs-head {
  display:flex; align-items:center; gap:8px;
  margin-bottom:8px; padding-bottom:6px;
  border-bottom:1px dashed var(--color-border);
}
.rs-color {
  width:10px; height:10px; border-radius:50%; flex-shrink:0;
}
.rs-title { color:var(--color-primary); font-size:13px; }

/* 🔹 总览三卡 */
.rs-overview {
  display:flex; gap:6px;
  margin-bottom:10px;
}
.rs-ov-item {
  flex:1; text-align:center;
  background: var(--color-tab-bg);
  border:1px solid var(--color-border);
  border-radius: var(--radius-card);
  padding:6px 2px;
}
.rs-ov-val {
  font-size:12px; font-weight:700;
  color: var(--color-primary);
  line-height:1.3;
}
.rs-ov-label {
  font-size:10px; color:#846f5b; margin-top:2px;
}

/* 🔹 分段清单 */
/* 🆕 图例说明 */
.rs-legend {
  margin: 8px 0 12px;
  padding: 8px 10px;
  background: linear-gradient(135deg, #fafafa 0%, #f0f0f0 100%);
  border:1px solid var(--color-border);
  border-radius: var(--radius-card);
}
.rs-legend-title { font-size:11px; font-weight:700; color:#666; margin-bottom:6px; }
.rs-legend-items { display:flex; flex-direction:column; gap:4px; }
.rs-legend-item { display:flex; align-items:center; gap:8px; font-size:11px; color:#666; }
.rs-legend-line {
  width:30px; height:0; display:inline-block; border-top:2px solid;
}
.rs-legend-line.solid.walk    { border-color:#27ae60; border-top-style:solid; }
.rs-legend-line.solid.metro   { border-color:#3498db; border-top-style:solid; border-top-width:3px; }
.rs-legend-line.dashed.transfer { border-color:#e67e22; border-top-style:dashed; }

/* 🆕 换乘段（单独卡片） */
.rs-seg-transfer {
  padding:8px 10px;
  background: linear-gradient(135deg, #fff8f0 0%, #ffeed8 100%);
  border:1px dashed #e67e22;
  border-radius: var(--radius-card);
  font-size:12px; font-weight:600; color:#b75900;
  text-align:center;
}
.rs-seg.metro { border-left:3px solid #3498db; background: linear-gradient(135deg, #fff 0%, #eaf4fd 100%); }
.rs-seg.transfer { background: transparent; border:none; padding:4px 0; }

.rs-segments-title {
  font-size:11px; font-weight:600; color:#666;
  margin-bottom:4px; padding-left:2px;
}
.rs-segments { display:flex; flex-direction:column; gap:4px; }

.rs-seg {
  padding:7px 9px;
  background:#fff;
  border:1px solid var(--color-border);
  border-radius: var(--radius-card);
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s, transform 0.15s;
}
.rs-seg:hover {
  border-color: var(--color-primary);
  box-shadow: 0 1px 4px rgba(156,56,56,0.15);
}
.rs-seg.active {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px rgba(156,56,56,0.15), 0 2px 8px rgba(156,56,56,0.2);
  transform: translateX(2px);
  background: linear-gradient(135deg, #fff 0%, rgba(255,235,230,0.45) 100%);
}

/* 起终点 */
.rs-seg-from, .rs-seg-to {
  display:flex; align-items:center; gap:5px;
  font-size:12px; color:#333; font-weight:600;
}
.rs-seg-dot { font-size:8px; }
.rs-seg-dot.from { color:#27ae60; }
.rs-seg-dot.to   { color:#e74c3c; }

/* 中间箭头（距离 + 方式） */
.rs-seg-arrow {
  display:flex; align-items:center; gap:8px;
  padding:3px 0 3px 10px; margin: 2px 0 2px 6px;
  border-left: 1px dashed var(--color-border);
  font-size:10px; color:#846f5b;
  position:relative;
}
.rs-seg-arrow-head { color: var(--color-primary); font-size:11px; }
.rs-seg-dist { font-weight:600; color: var(--color-primary); }
.rs-seg-mode { color:#666; }

/* 🔹 地铁段特殊样式 */
.rs-seg.metro { border-left: 3px solid #4285F4; background: linear-gradient(90deg, rgba(66,133,244,0.08), transparent); }
.rs-seg.transfer { border-left: 3px dashed #FF9800; background: linear-gradient(90deg, rgba(255,152,0,0.08), transparent); }
.rs-seg-transfer { padding: 4px 0; font-size: 12px; color: #FF9800; font-weight: 600; }

/* 🔹 底部 CTA */
.rs-foot { margin-top:8px; }
.rs-foot-btn {
  width:100%; padding:6px;
  border:1px dashed var(--color-border);
  background:transparent;
  font-size:11px; color:#846f5b;
  cursor:pointer;
  border-radius: var(--radius-btn);
  transition:all 0.15s;
}
.rs-foot-btn:hover {
  color: var(--color-primary);
  border-color: var(--color-primary);
  background: var(--color-tab-bg);
}

.rs-empty { text-align:center; color:#aaa; padding:12px; font-size:11px; }
</style>