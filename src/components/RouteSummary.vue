<!--
  【路线摘要面板 v2】—— 连续路段合并 + 隐藏 node id + 规避乱码
  核心策略：
    ① 后端返回的细粒度 segments → 前端按 mode 连续合并
    ② access/transfer 段映射为 walk（或换乘节点）
    ③ 地铁站点位统一兜底文字：地铁乘车点 / 地铁换乘节点 / 地铁下车点
    ④ 所有 node_id 形态字段（如 metro_123）全部隐藏，不渲染
-->
<template>
  <div class="route-summary">

    <!-- 🔹 方案头部 -->
    <div class="rs-head">
      <span class="rs-color" :style="{background: schemeColor}"></span>
      <strong class="rs-title">{{ scheme?.schemeName || '路线摘要' }}</strong>
      <button class="rs-collapse-btn" @click="collapsed = !collapsed">
        {{ collapsed ? '▶️' : '🔽' }}
      </button>
    </div>

    <!-- 🆕 🔹 面板顶部汇总卡（总距离 + 总耗时 + 换乘次数） -->
    <div class="rs-overview">
      <div class="rs-ov-item primary">
        <div class="rs-ov-icon">📏</div>
        <div class="rs-ov-body">
          <div class="rs-ov-val">{{ scheme?.totalDistance || '—' }}</div>
          <div class="rs-ov-label">总距离</div>
        </div>
      </div>
      <div class="rs-ov-item primary">
        <div class="rs-ov-icon">⏱️</div>
        <div class="rs-ov-body">
          <div class="rs-ov-val">{{ scheme?.totalTravelTime || '—' }}</div>
          <div class="rs-ov-label">预估耗时<span v-if="scheme?.hasStay" class="rs-ov-sub">（含停留 {{ scheme.totalTravelTimeWithStay }}）</span></div>
        </div>
      </div>
      <div v-if="scheme?.transferCount > 0" class="rs-ov-item accent">
        <div class="rs-ov-icon">🔄</div>
        <div class="rs-ov-body">
          <div class="rs-ov-val">{{ scheme.transferCount }}次</div>
          <div class="rs-ov-label">换乘</div>
        </div>
      </div>
      <div v-else class="rs-ov-item">
        <div class="rs-ov-icon">🧭</div>
        <div class="rs-ov-body">
          <div class="rs-ov-val">{{ mergedSegments.length }}</div>
          <div class="rs-ov-label">行程段</div>
        </div>
      </div>
    </div>

    <!-- 🔹 图例（国风配色） -->
    <div class="rs-legend">
      <div class="rs-legend-item">
        <span class="rs-legend-dot walk">●</span>
        <span>🚶 步行</span>
      </div>
      <div class="rs-legend-item">
        <span class="rs-legend-dot metro">●</span>
        <span>🚇 地铁</span>
      </div>
      <div class="rs-legend-item">
        <span class="rs-legend-dot transfer">●</span>
        <span>🔄 换乘</span>
      </div>
    </div>

    <!-- 🔹 聚合行程段列表（可折叠） -->
    <template v-if="!collapsed">
      <div class="rs-segments-title">🚶 行程明细</div>
      <div class="rs-segments">
        <div
          v-for="(seg, idx) in mergedSegments"
          :key="idx"
          class="rs-seg"
          :class="{
            active: activeSegIdx === idx,
            metro: seg.type === 'metro',
            transfer: seg.type === 'transfer',
            walk: seg.type === 'walk'
          }"
          @click="onSegClick(seg, idx)"
          @mouseenter="onSegEnter(seg)"
          @mouseleave="onSegLeave"
        >
          <!-- 🆕 换乘段：醒目卡片 -->
          <div v-if="seg.type === 'transfer'" class="rs-seg-transfer">
            <span class="rs-seg-type-icon">🔄</span>
            <div class="rs-seg-transfer-body">
              <div class="rs-seg-transfer-title">{{ seg.label }}</div>
              <div class="rs-seg-transfer-meta">
                📏 {{ seg.distDisplay }} · ⏱️ {{ seg.durationDisplay }}
              </div>
            </div>
          </div>

          <!-- 🆕 普通段（步行 / 地铁）：图标 + 名称 + 距离 + 时长 -->
          <template v-else>
            <div class="rs-seg-icon-box" :class="seg.type">
              <span>{{ seg.type === 'metro' ? '🚇' : '🚶' }}</span>
            </div>
            <div class="rs-seg-body">
              <div class="rs-seg-main">
                <span class="rs-seg-type-name">{{ seg.typeName }}</span>
                <span v-if="seg.stationHint" class="rs-seg-hint">{{ seg.stationHint }}</span>
              </div>
              <div class="rs-seg-meta-row">
                <span class="rs-seg-meta dist">📏 {{ seg.distDisplay }}</span>
                <span class="rs-seg-meta time">⏱️ {{ seg.durationDisplay }}</span>
              </div>
              <!-- 起始/结束节点标签（友好化，无 node id） -->
              <div v-if="seg.fromLabel || seg.toLabel" class="rs-seg-endpoints">
                <span v-if="seg.fromLabel" class="ep from">{{ seg.fromLabel }}</span>
                <span class="ep-arrow">→</span>
                <span v-if="seg.toLabel" class="ep to">{{ seg.toLabel }}</span>
              </div>
            </div>
            <span class="rs-seg-arrow">➤</span>
          </template>
        </div>

        <div v-if="!mergedSegments.length" class="rs-empty">暂无路线分段～</div>
      </div>

      <!-- 🔹 底部 CTA -->
      <div v-if="mergedSegments.length >= 1" class="rs-foot">
        <button class="rs-foot-btn" @click="onFitFullRoute">🎯 查看完整路线</button>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  scheme:       { type: Object, default: null },
  mapRef:       { type: Object, default: null },
  schemeColor:  { type: String, default: '#c44536' },
  travelMode:   { type: String, default: 'walk' }
})

const activeSegIdx = ref(-1)
const collapsed = ref(false)

// =========================================================
// 🔴 核心：隐藏 node id + 地铁站点位兜底
// =========================================================

/** 判断字符串是否为 node id 形态（如 metro_123 / walk_node_ab12） */
function isNodeId(raw) {
  if (!raw || typeof raw !== 'string') return false
  return /^[a-z_]+_\d+$/.test(raw) || /^[a-z_]+_[a-f0-9]{6,}$/i.test(raw)
}

/** 把 node id / 乱码 全部替换为空（不渲染） */
function safeLabel(raw) {
  if (!raw) return ''
  if (isNodeId(raw)) return ''
  // 过滤明显乱码（含大量不可打印字符或异常符号）
  const cleaned = raw.replace(/[\uFFFD\u0000-\u001F\u007F\u200B-\u200D\uFEFF]/g, '')
  if (cleaned.length === 0) return ''
  // 如果包含异常字符过多（>30%），视为乱码
  const normalChars = (cleaned.match(/[\u4e00-\u9fa5a-zA-Z0-9\s\u3000-\u303f\uff00-\uffef.,-]/g) || []).length
  if (cleaned.length > 0 && normalChars / cleaned.length < 0.7) return ''

  // 🆕 激进乱码检测：短字符串（<=8字）若无任何友好特征（常见中文词/数字/字母），
  // 大概率是 UTF-8 被 GBK 错误解码产生的伪汉字组合（如「鑴偘賱釚」）
  if (cleaned.length <= 8) {
    // 友好特征：常见中文地名/交通词 / 数字 / 字母
    const hasFriendlyWord = /(公园|广场|路|街|站|地铁|公交|博物馆|馆|塔|寺|楼|桥|门|中心|医院|学校|大学|小区|花园|商场|酒店|村|镇|区|县|市|省|终点|起点|进站|出站)/.test(cleaned)
    const hasNumberOrLetter = /[0-9a-zA-Z]/.test(cleaned)
    if (!hasFriendlyWord && !hasNumberOrLetter) {
      // 再检测是否有 emoji（有 emoji 说明是 transferNote，不算纯乱码）
      const hasEmoji = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u.test(cleaned)
      if (!hasEmoji) return ''
    }
  }

  return cleaned.trim()
}

// =========================================================
// 🔴 核心：把后端细粒度 segments → 连续同类型合并
// =========================================================

/**
 * 将后端 mode 映射为「显示类型」
 *   walk  / access → walk（步行）
 *   metro          → metro（地铁）
 *   transfer       → transfer（换乘，独立段）
 */
function toDisplayMode(backendMode) {
  switch (backendMode) {
    case 'metro':    return 'metro'
    case 'transfer': return 'transfer'
    case 'access':   return 'walk'  // 接入段也算步行
    case 'walk':
    default:         return 'walk'
  }
}

/** 把后端原始 segments 转换为「标准聚合输入项」 */
function normalizeBackendSegs(rawSegs) {
  if (!Array.isArray(rawSegs) || rawSegs.length === 0) return []

  // 多景点 segments 格式：有 .primaryMode + .nodeSegments 嵌套
  const isMultiPoi = rawSegs.length > 0 && rawSegs[0].primaryMode != null

  const flat = []
  for (const s of rawSegs) {
    if (isMultiPoi) {
      // 多景点：从嵌套的 nodeSegments 拿 mode 细节
      const nodes = s.nodeSegments || []
      if (nodes.length > 0) {
        for (const n of nodes) {
          flat.push(_toStandardNodeSeg(n))
        }
      } else {
        // 无嵌套，直接按 primaryMode 当作一个节点级
        flat.push({
          mode: s.primaryMode || 'walk',
          distanceM: s.distanceM ?? 0,
          durationSec: s.durationMin != null ? s.durationMin * 60 : 0,
          coords: Array.isArray(s.coords) ? s.coords : [],
          fromLabel: safeLabel(s.fromLabel || s.fromName || ''),
          toLabel: safeLabel(s.toLabel || s.toName || ''),
          transferNote: s.transferNote || '',
          isSnapFix: !!s.isSnapFix,
        })
      }
    } else {
      // 单点规划：直接就是节点级
      flat.push(_toStandardNodeSeg(s))
    }
  }
  return flat
}

/** 把一个原始节点级后端 seg → 标准格式 */
function _toStandardNodeSeg(s) {
  return {
    mode: s.mode || s.primaryMode || 'walk',
    distanceM: s.distance_m ?? s.distanceM ?? 0,
    durationSec: s.time_sec != null ? s.time_sec : (s.durationMin != null ? s.durationMin * 60 : 0),
    coords: Array.isArray(s.coords) ? s.coords : [],
    fromLabel: safeLabel(s.fromLabel || s.fromName || s.from || ''),
    toLabel: safeLabel(s.toLabel || s.toName || s.to || ''),
    transferNote: s.transferNote || '',
    isSnapFix: !!s.isSnapFix,
  }
}

/**
 * 🔴 合并连续同类型段
 * 规则：
 *   - transfer 段独立成块（不与任何段合并）
 *   - 连续的 walk 段 → 合并
 *   - 连续的 metro 段 → 合并
 *   - walk ↔ transfer ↔ metro ↔ walk 这样的切换点才拆分
 */
function mergeConsecutiveSegs(normalizedSegs) {
  if (!normalizedSegs.length) return []

  const result = []
  let buffer = null  // 当前正在累积的聚合块

  const flush = () => {
    if (buffer) {
      result.push(buffer)
      buffer = null
    }
  }

  for (const seg of normalizedSegs) {
    const dispMode = toDisplayMode(seg.mode)

    // transfer 段：先 flush 前面累积的，再单独 push
    if (dispMode === 'transfer') {
      flush()
      // 🆕 transferNote 里的站名也可能是乱码，用 safeLabel 过滤后再兜底
      let label = seg.transferNote || ''
      // 把 transferNote 里的乱码站名片段（冒号/空格后的内容）安全化
      // 格式如 "🚇 从 鑴偘賱釚 出站步行" 或 "🚶 步行到 鑴偘賱釚 进站"
      const cleanNote = label.replace(/([\u4e00-\u9fa5]{2,8})/g, (m) => {
        const safe = safeLabel(m)
        return safe || ''  // safe 返回空则用空串替换
      }).replace(/\s+/g, ' ').trim()
      result.push({
        type: 'transfer',
        distanceM: seg.distanceM,
        durationSec: seg.durationSec,
        coords: seg.coords,
        label: cleanNote || '步行换乘',
      })
      continue
    }

    // walk / metro：看 buffer 类型是否一致
    if (buffer && buffer.type === dispMode) {
      // 合并：距离累加、时长累加、coords 拼接
      buffer.distanceM += seg.distanceM
      buffer.durationSec += seg.durationSec
      if (Array.isArray(seg.coords) && seg.coords.length > 0) {
        if (Array.isArray(buffer.coords) && buffer.coords.length > 0) {
          // 避免重复首尾点
          const last = buffer.coords[buffer.coords.length - 1]
          const first = seg.coords[0]
          if (last[0] === first[0] && last[1] === first[1]) {
            buffer.coords = buffer.coords.concat(seg.coords.slice(1))
          } else {
            buffer.coords = buffer.coords.concat(seg.coords)
          }
        } else {
          buffer.coords = seg.coords.slice()
        }
      }
      // 更新 toLabel
      buffer.toLabel = seg.toLabel || buffer.toLabel
    } else {
      // 类型切换 → flush 旧的，开新 buffer
      flush()
      buffer = {
        type: dispMode,  // 'walk' | 'metro'
        distanceM: seg.distanceM,
        durationSec: seg.durationSec,
        coords: Array.isArray(seg.coords) ? seg.coords.slice() : [],
        fromLabel: seg.fromLabel,
        toLabel: seg.toLabel,
      }
    }
  }
  flush()
  return result
}

// =========================================================
// 🔴 顶部汇总 + 聚合行程段（最终渲染数据）
// =========================================================

/** 辅助：格式化距离 */
function fmtDistance(m) {
  if (m == null || m <= 0) return '0m'
  if (m < 1000) return `${Math.round(m)}m`
  return `${(m / 1000).toFixed(1)}km`
}

/** 辅助：格式化时长（优先分，超长转小时+分） */
function fmtDuration(sec) {
  if (sec == null || sec <= 0) return '—'
  const min = sec / 60
  if (min < 60) return `${Math.round(min)}分钟`
  const h = Math.floor(min / 60)
  const m = Math.round(min % 60)
  return `${h}小时${m}分钟`
}

/** 🔴 最终聚合后的行程段列表（UI 直接消费） */
const mergedSegments = computed(() => {
  const backendSegs = props.scheme?.segments
  if (!Array.isArray(backendSegs) || backendSegs.length === 0) {
    // 兜底：从 GeoJSON 生成一个占位段
    const gj = props.scheme?.routeGeoJson || props.scheme?.geojson
    const coords = gj?.features?.[0]?.geometry?.coordinates
    if (!Array.isArray(coords) || coords.length < 2) return []
    // 计算 haversine 距离
    let totalM = 0
    for (let i = 0; i < coords.length - 1; i++) {
      const [lon1, lat1] = coords[i]
      const [lon2, lat2] = coords[i + 1]
      const km = haversineKm([lon1, lat1], [lon2, lat2])
      totalM += km * 1000
    }
    return [{
      type: props.travelMode === 'metro' ? 'metro' : 'walk',
      typeName: props.travelMode === 'metro' ? '地铁' : '步行',
      distanceM: totalM,
      durationSec: props.scheme?.totalDurationMin != null ? props.scheme.totalDurationMin * 60 : totalM / 1.4,
      coords,
      fromLabel: '起点',
      toLabel: '终点',
      distDisplay: fmtDistance(totalM),
      durationDisplay: fmtDuration(props.scheme?.totalDurationMin != null ? props.scheme.totalDurationMin * 60 : totalM / 1.4),
      stationHint: '',
    }]
  }

  const normalized = normalizeBackendSegs(backendSegs)
  const merged = mergeConsecutiveSegs(normalized)

  // 后处理：添加 typeName / 兜底文字 / 格式化显示
  return merged.map((seg, idx) => {
    if (seg.type === 'transfer') {
      return {
        type: 'transfer',
        label: seg.label || '步行换乘',
        distanceM: seg.distanceM,
        durationSec: seg.durationSec,
        coords: seg.coords,
        distDisplay: fmtDistance(seg.distanceM),
        durationDisplay: fmtDuration(seg.durationSec),
      }
    }

    // walk / metro
    let typeName = seg.type === 'metro' ? '地铁乘车' : '步行'
    let stationHint = ''

    // 🆕 地铁：根据索引推断「乘车点 / 换乘节点 / 下车点」
    if (seg.type === 'metro') {
      stationHint = _inferMetroHint(merged, idx)
    }

    // 🆕 端点标签：友好化兜底（替换掉 node id 和乱码）
    const { fromLabel, toLabel } = _finalizeEndpointLabels(seg, merged, idx)

    return {
      type: seg.type,  // 'walk' | 'metro'
      typeName,
      distanceM: seg.distanceM,
      durationSec: seg.durationSec,
      coords: seg.coords,
      fromLabel,
      toLabel,
      distDisplay: fmtDistance(seg.distanceM),
      durationDisplay: fmtDuration(seg.durationSec),
      stationHint,
    }
  })
})

/** 🆕 地铁段的兜底提示文字（乘车点 / 换乘节点 / 下车点） */
function _inferMetroHint(allMerged, metroIdx) {
  // 找到这个 metro 段前后的类型
  const prevSeg = metroIdx > 0 ? allMerged[metroIdx - 1] : null
  const nextSeg = metroIdx < allMerged.length - 1 ? allMerged[metroIdx + 1] : null

  // 如果前后有 transfer，说明是换乘中间段
  const prevIsTransfer = prevSeg && prevSeg.type === 'transfer'
  const nextIsTransfer = nextSeg && nextSeg.type === 'transfer'

  if (prevIsTransfer && nextIsTransfer) {
    return '地铁换乘节点'
  } else if (!prevIsTransfer && !nextIsTransfer) {
    // 独立地铁段（一头或两头接 walk）
    if (!prevSeg || prevSeg.type === 'walk') return '地铁乘车点'
    if (!nextSeg || nextSeg.type === 'walk') return '地铁下车点'
    return '地铁乘车点'
  } else if (prevIsTransfer) {
    return '地铁换乘节点'
  } else if (nextIsTransfer) {
    return '地铁换乘节点'
  }
  return '地铁乘车点'
}

/** 🆕 把 seg 的 from/to 标签做最终兜底（过滤 node id + 乱码后用通用词） */
function _finalizeEndpointLabels(seg, all, idx) {
  // walk 的起点 → 兜底「起点」，终点 → 兜底「终点」
  // metro 的起点 → 已在 stationHint 里体现，这里不显示站名
  let from = safeLabel(seg.fromLabel) || ''
  let to = safeLabel(seg.toLabel) || ''

  // 第一段 walk 的起点 → 用 POI 名
  if (idx === 0 && seg.type === 'walk' && !from) {
    from = props.scheme?.spotList?.[0]?.name || '起点'
  }
  // 最后一段 walk 的终点
  if (idx === all.length - 1 && seg.type === 'walk' && !to) {
    to = props.scheme?.spotList?.at(-1)?.name || '终点'
  }

  return { fromLabel: from, toLabel: to }
}

// ========== 交互：点击 / hover ==========
function onSegClick(seg, idx) {
  activeSegIdx.value = idx
  if (!seg?.coords || !Array.isArray(seg.coords) || seg.coords.length < 2) return
  props.mapRef?.highlightRouteSegment?.(seg.coords, props.schemeColor)
  const mid = Math.floor(seg.coords.length / 2)
  props.mapRef?.flyToPoi?.(seg.coords[mid][0], seg.coords[mid][1])
}
function onSegEnter(seg) {
  if (!seg?.coords || !Array.isArray(seg.coords) || seg.coords.length < 2) return
  props.mapRef?.highlightRouteSegment?.(seg.coords, props.schemeColor)
}
function onSegLeave() {
  if (activeSegIdx.value === -1) {
    props.mapRef?.clearRouteSegmentHighlight?.()
  } else {
    const locked = mergedSegments.value[activeSegIdx.value]
    if (locked?.coords?.length >= 2) {
      props.mapRef?.highlightRouteSegment?.(locked.coords, props.schemeColor)
    } else {
      props.mapRef?.clearRouteSegmentHighlight?.()
    }
  }
}
function onFitFullRoute() {
  props.mapRef?.fitAllRoutes?.()
  activeSegIdx.value = -1
  props.mapRef?.clearRouteSegmentHighlight?.()
}

watch(() => props.scheme?.schemeId, () => {
  activeSegIdx.value = -1
  props.mapRef?.clearRouteSegmentHighlight?.()
})
</script>

<style scoped>
/* =========================================================
   国风配色体系（与页面现有 CSS 变量保持一致）
   主色：var(--color-primary, #c44536) 朱砂红
   辅色：#5b8c5a 翠绿 / #4a79a5 青花蓝 / #b75900 赭石橙
   中性：#846f5b 水墨褐
   ========================================================= */

.route-summary { font-size:12px; }

/* 🔹 方案头部 */
.rs-head {
  display:flex; align-items:center; gap:8px;
  margin-bottom:10px; padding-bottom:8px;
  border-bottom:1px dashed var(--color-border);
}
.rs-color {
  width:10px; height:10px; border-radius:50%; flex-shrink:0;
}
.rs-title { color:var(--color-primary, #c44536); font-size:13px; font-weight:700; flex:1; }
.rs-collapse-btn {
  border:none; background:transparent; cursor:pointer;
  font-size:12px; padding:2px 4px; color:#846f5b;
  border-radius:4px;
}
.rs-collapse-btn:hover { background:var(--color-tab-bg, #f8f3ec); color:var(--color-primary); }

/* 🔹 顶部汇总卡 */
.rs-overview {
  display:flex; gap:6px; margin-bottom:10px;
}
.rs-ov-item {
  flex:1;
  background: var(--color-card, #fff);
  border:1px solid var(--color-border, #e8e0d5);
  border-radius: var(--radius-card, 4px);
  padding:8px 6px;
  display:flex; gap:6px; align-items:center;
}
.rs-ov-item.primary {
  border-color: rgba(196, 69, 54, 0.3);
  background: linear-gradient(135deg, #fff 0%, rgba(196,69,54,0.04) 100%);
}
.rs-ov-item.accent {
  border-color: rgba(183, 89, 0, 0.3);
  background: linear-gradient(135deg, #fff 0%, rgba(183,89,0,0.04) 100%);
}
.rs-ov-icon { font-size:16px; flex-shrink:0; }
.rs-ov-body { display:flex; flex-direction:column; min-width:0; }
.rs-ov-val {
  font-size:13px; font-weight:700;
  color: var(--color-primary, #c44536);
  line-height:1.2; white-space:nowrap;
}
.rs-ov-label {
  font-size:10px; color:#846f5b; margin-top:2px;
}
.rs-ov-label .rs-ov-sub { color:#aaa; font-size:9px; margin-left:2px; }

/* 🔹 图例（简约国风） */
.rs-legend {
  display:flex; gap:10px; margin-bottom:10px;
  padding:6px 10px;
  background: var(--color-tab-bg, #f8f3ec);
  border:1px solid var(--color-border, #e8e0d5);
  border-radius: var(--radius-card, 4px);
  flex-wrap:wrap;
}
.rs-legend-item { display:flex; align-items:center; gap:5px; font-size:11px; color:#846f5b; }
.rs-legend-dot { font-size:8px; line-height:1; }
.rs-legend-dot.walk    { color:#5b8c5a; }
.rs-legend-dot.metro   { color:#4a79a5; }
.rs-legend-dot.transfer { color:#b75900; }

/* 🔹 分段标题 + 列表 */
.rs-segments-title {
  font-size:11px; font-weight:600; color:#846f5b;
  margin-bottom:6px; padding-left:2px;
}
.rs-segments { display:flex; flex-direction:column; gap:6px; }

/* 🔹 行程段卡片（walk / metro / transfer 三种类型） */
.rs-seg {
  display:flex; gap:8px;
  padding:8px 10px;
  background:#fff;
  border:1px solid var(--color-border, #e8e0d5);
  border-radius: var(--radius-card, 4px);
  cursor:pointer;
  transition: border-color 0.15s, box-shadow 0.15s, transform 0.15s;
  position:relative;
}
.rs-seg:hover {
  border-color: var(--color-primary, #c44536);
  box-shadow: 0 2px 8px rgba(196,69,54,0.12);
}
.rs-seg.active {
  border-color: var(--color-primary, #c44536);
  box-shadow: 0 0 0 2px rgba(196,69,54,0.15), 0 2px 10px rgba(196,69,54,0.18);
  transform: translateX(2px);
  background: linear-gradient(135deg, #fff 0%, rgba(196,69,54,0.05) 100%);
}

/* 步行段：翠绿左边框 */
.rs-seg.walk {
  border-left: 3px solid #5b8c5a;
  background: linear-gradient(90deg, rgba(91,140,90,0.05), #fff 40%);
}
/* 地铁段：青花蓝左边框 */
.rs-seg.metro {
  border-left: 3px solid #4a79a5;
  background: linear-gradient(90deg, rgba(74,121,165,0.06), #fff 40%);
}
/* 换乘段：赭石橙虚线 */
.rs-seg.transfer {
  border-left: 3px dashed #b75900;
  background: linear-gradient(90deg, rgba(183,89,0,0.06), #fff 40%);
}

/* 图标盒子 */
.rs-seg-icon-box {
  width:32px; height:32px; border-radius:6px;
  display:flex; align-items:center; justify-content:center;
  font-size:18px; flex-shrink:0;
  background:#fff;
  border:1px solid var(--color-border, #e8e0d5);
}
.rs-seg-icon-box.walk  { border-color:#5b8c5a; }
.rs-seg-icon-box.metro { border-color:#4a79a5; }

/* 主体内容 */
.rs-seg-body { flex:1; min-width:0; display:flex; flex-direction:column; gap:3px; }
.rs-seg-main { display:flex; align-items:center; gap:6px; }
.rs-seg-type-name {
  font-size:13px; font-weight:600;
  color: var(--color-primary, #c44536);
}
.rs-seg-hint {
  font-size:10px; padding:1px 6px;
  background: var(--color-tab-bg, #f8f3ec);
  color:#846f5b; border-radius:8px;
  border:1px solid var(--color-border, #e8e0d5);
}

.rs-seg-meta-row { display:flex; gap:10px; font-size:11px; color:#846f5b; }
.rs-seg-meta.dist { color: var(--color-primary, #c44536); font-weight:600; }
.rs-seg-meta.time { color:#4a79a5; }

.rs-seg-endpoints {
  display:flex; align-items:center; gap:6px;
  font-size:11px; color:#846f5b;
}
.rs-seg-endpoints .ep.from { color:#5b8c5a; font-weight:500; }
.rs-seg-endpoints .ep.to   { color:#c44536; font-weight:500; }
.rs-seg-endpoints .ep-arrow { color:#aaa; }

/* 右侧箭头 */
.rs-seg-arrow {
  font-size:12px; color: var(--color-primary, #c44536);
  align-self:center; flex-shrink:0;
}

/* 换乘段特殊样式（整行卡片） */
.rs-seg-transfer {
  display:flex; gap:8px; align-items:center;
  width:100%; padding:8px 12px;
  background: linear-gradient(135deg, #fff8ed 0%, #fdecd2 100%);
  border:1px dashed #b75900;
  border-radius: var(--radius-card, 4px);
  font-weight:600; color:#8b4513;
}
.rs-seg-type-icon { font-size:16px; }
.rs-seg-transfer-body { flex:1; display:flex; flex-direction:column; gap:2px; }
.rs-seg-transfer-title { font-size:12px; }
.rs-seg-transfer-meta { font-size:11px; color:#8b6914; font-weight:normal; }

/* 🔹 底部 CTA */
.rs-foot { margin-top:8px; }
.rs-foot-btn {
  width:100%; padding:7px;
  border:1px dashed var(--color-border, #e8e0d5);
  background:transparent;
  font-size:11px; color:#846f5b;
  cursor:pointer;
  border-radius: var(--radius-btn, 2px);
  transition:all 0.15s;
}
.rs-foot-btn:hover {
  color: var(--color-primary, #c44536);
  border-color: var(--color-primary, #c44536);
  background: var(--color-tab-bg, #f8f3ec);
}

.rs-empty { text-align:center; color:#c0b4a3; padding:20px; font-size:11px; }
</style>