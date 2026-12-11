
import { USE_MOCK, http } from './index'
import { buildMockSchemeList, buildMockMultiPoiSchemeList } from '@/data/mockSchemeList'

/** 本地距离格式化（避免依赖 mock 文件的非导出函数） */
const fmtDistance = (m) => {
  if (m == null) return '—'
  if (m < 1000) return `${Math.round(m)}m`
  return `${(m / 1000).toFixed(1)}km`
}

/** 🆕 时长格式化：≤60min → X分钟；>60min → X小时Y分钟 */
const fmtDuration = (min) => {
  if (min == null) return '—'
  const total = Number(min)
  if (total < 60) return `${Math.round(total)}分钟`
  const h = Math.floor(total / 60)
  const m = Math.round(total % 60)
  return m > 0 ? `${h}小时${m}分钟` : `${h}小时`
}

// ============ 适配器函数（后端返回 → 前端 schemeList 格式） ============

/** 后端 /api/route/plan → 前端 { schemeList }（统一 schemeList 格式，支持封闭绕行对比） */
function adaptPlanResponse(data, startMeta, endMeta) {
  if (!data?.schemeList) return { schemeList: [] }
  return {
    schemeList: data.schemeList.map((s, idx) => {
      const coords = s.geojson?.features?.[0]?.geometry?.coordinates || []
      const distanceM = s.total_distance_m ?? 0
      const durationMin = s.total_time_min ?? 0
      const props = s.geojson?.features?.[0]?.properties || {}
      return {
        schemeId:       `scheme-${String.fromCharCode(65 + idx)}`,
        schemeName:     s.schemeName || (idx === 0 ? '推荐路线' : `方案${idx + 1}`),
        isBlocked:      !!s.isBlocked,
        totalDistance:  fmtDistance(distanceM),
        totalDistanceM: distanceM,
        totalTravelTime:  fmtDuration(durationMin),
        totalDurationMin: durationMin,
        transferCount:  s.transitCount ?? props.transitCount ?? 0,
        spotList: [
          { spotId: 'start', name: startMeta?.name || '起点',
            lon: startMeta?.lon ?? coords[0]?.[0], lat: startMeta?.lat ?? coords[0]?.[1], stayMinutes: 0 },
          { spotId: 'end',   name: endMeta?.name   || '终点',
            lon: endMeta?.lon   ?? coords.at(-1)?.[0], lat: endMeta?.lat ?? coords.at(-1)?.[1], stayMinutes: 0 },
        ],
        routeGeoJson: s.geojson,
        pathPoints:   coords,
        segments:     s.segments || [],
        algorithmName: s.algorithmName || 'astar',
        backendCalcMs: s.backendCalcMs ?? s.backend_calc_ms,
        expandNodeCount: null,
        isSnapAdjusted: !!s.isSnapAdjusted,
        snapWarnings:   s.snapWarnings || [],
        startSnapDistanceM: s.startSnapDistanceM || 0,
        endSnapDistanceM:   s.endSnapDistanceM || 0,
      }
    })
  }
}

/** 后端 /api/route/multi-poi → 前端 { schemeList } 并做字段归一化 */
function adaptMultiPoiResponse(data, poiFullList = []) {
  if (!data?.schemeList) return { schemeList: [], blockedComparison: null }
  return {
    // 🆕 保留后端的封闭对比信息：{ isAffected, blockedSegmentId }
    blockedComparison: data.blockedComparison || null,
    schemeList: data.schemeList.map((s, idx) => {
      const coords = s.geojson?.features?.[0]?.geometry?.coordinates || []
      const order = s.visit_order || []
      const spotList = order.length
        ? order.map((oi, i) => {
            const poi = poiFullList[oi]
            const coord = poi?.lon != null ? [poi.lon, poi.lat] : coords[Math.min(
              Math.round((i / Math.max(order.length - 1, 1)) * (coords.length - 1)),
              coords.length - 1)]
            return {
              spotId:    poi?.id || `poi_${oi}`,
              name:      poi?.name || `景点${oi + 1}`,
              lon:       coord[0], lat: coord[1],
              stayMinutes: poi?.stayDuration ?? 30,
            }
          })
        : []
      const distanceM = s.total_distance_m ?? 0
      const durationMin = s.total_time_min ?? 0
      const totalStayMin = spotList.reduce((sum, sp) => sum + (sp.stayMinutes || 0), 0)
      const totalMinWithStay = durationMin + totalStayMin
      const routeMode = s.routeMode || 'walk'
      return {
        schemeId:         s.schemeId || `scheme-${idx + 1}`,
        schemeName:       s.schemeName || `方案${idx + 1}`,
        isBlocked:        !!s.isBlocked,
        routeMode,
        totalDistance:    fmtDistance(distanceM),
        totalDistanceM:   distanceM,
        totalTravelTime:  fmtDuration(durationMin),
        totalDurationMin: durationMin,
        // 🆕 含停留的总时长（后端不算停留，前端 spotList 累加）
        totalStayMin,                        // 数字：所有景点停留之和
        totalMinWithStay,                    // 数字：移动 + 停留
        totalTravelTimeWithStay: fmtDuration(totalMinWithStay), // 格式化好
        hasStay:    totalStayMin > 0,
        transferCount:    s.transitCount ?? 0,
        spotList,
        routeGeoJson:     s.geojson,
        pathPoints:       coords,
        segments:         s.segments || [],
        isPartial:        !!s.isPartial,
        failedSegments:   s.failedSegments || [],
        algorithmName:    s.tsp_algorithm || s.algorithmName || 'astar',
        backendCalcMs:    s.backend_calc_ms ?? s.backendCalcMs,
        expandNodeCount:  null,
      }
    })
  }
}

/** 后端 /api/route/recommend-by-duration → 前端 { schemeList } */
function adaptDurationRecommend(data) {
  if (!data?.schemeList) return { schemeList: [] }
  return {
    schemeList: data.schemeList.map((s, idx) => {
      const coords = s.geojson?.features?.[0]?.geometry?.coordinates || []
      const includedPois = s.includedPois || []
      const spotList = includedPois.map(p => ({
        spotId:    `poi_${p.gid}`,
        name:      p.name,
        lon:       p.lon,
        lat:       p.lat,
        stayMinutes: p.stay_min,
      }))
      const durationMin = s.total_time_min ?? 0
      const totalStayMin = spotList.reduce((sum, sp) => sum + (sp.stayMinutes || 0), 0)
      const totalMinWithStay = durationMin + totalStayMin
      return {
        schemeId:         s.schemeId || `duration-${idx + 1}`,
        schemeName:       s.schemeName || `时长推荐方案${idx + 1}`,
        totalDistance:    fmtDistance(s.total_distance_m ?? 0),
        totalDistanceM:   s.total_distance_m ?? 0,
        totalTravelTime:  fmtDuration(durationMin),
        totalDurationMin: durationMin,
        // 🆕 含停留
        totalStayMin,
        totalMinWithStay,
        totalTravelTimeWithStay: fmtDuration(totalMinWithStay),
        hasStay:    totalStayMin > 0,
        transferCount:    s.transitCount ?? 0,
        spotList,
        routeGeoJson:     s.geojson,
        pathPoints:       coords,
        segments:         s.segments || [],
        algorithmName:    s.algorithmName || 'greedy-density',
        backendCalcMs:    s.backend_calc_ms ?? s.backendCalcMs,
        durationExtra: {
          totalStayMin:      s.totalStayMin,
          totalMoveMin:      s.totalMoveMin,
          budgetUsedPercent: s.budgetUsedPercent,
          budgetMaxMin:      s.budgetMaxMin,
          includedPois:      includedPois,
          excludedPois:      s.excludedPois || [],
          message:           s.message,
        },
      }
    })
  }
}

// ============ API 导出 ============
export const routeApi = {
  async planRoute(params) {
    if (USE_MOCK) {
      return new Promise(resolve => {
        setTimeout(() => {
          resolve(buildMockSchemeList(
            params.startPoi || params.origin,
            params.endPoi   || params.destination,
            params.mode || 'walk',
            params.blockedSegmentId || null
          ))
        }, 400)
      })
    }
    // 真实后端
    const body = {
      origin: params.startPoi
        ? [params.startPoi.lon, params.startPoi.lat]
        : params.origin,
      destination: params.endPoi
        ? [params.endPoi.lon, params.endPoi.lat]
        : params.destination,
      mode: params.mode || 'walk',
      algorithm: params.algorithm || 'astar',
      blockedSegmentId: params.blockedSegmentId || null,
    }
    const res = await http.post('/api/route/plan', body)
    return adaptPlanResponse(res.data, params.startPoi, params.endPoi)
  },

  async planMultiPoiRoute(params) {
    if (USE_MOCK) {
      return new Promise(resolve => {
        setTimeout(() => {
          resolve(buildMockMultiPoiSchemeList(
            params.poiCoords,
            params.mode || 'walk',
            params.preservedOrder || false,
            params.poiFullList || []
          ))
        }, 500)
      })
    }
    const body = {
      poiCoords: params.poiCoords,
      poiNames:  params.poiNames || [],  // 🆕 传 POI 名字给后端
      mode: params.mode || 'walk',
      preservedOrder: params.preservedOrder || false,
      blockedSegmentId: params.blockedSegmentId || null,
    }
    const res = await http.post('/api/route/multi-poi', body)
    return adaptMultiPoiResponse(res.data, params.poiFullList || [])
  },

  /** 🆕 新增：查询可封闭路段（后端已有，前端之前没封装） */
  async getBlockedSegments() {
    if (USE_MOCK) return []
    const res = await http.get('/api/route/blocked-segments')
    return res.data || []
  },

  /** 4.4 时长约束路线推荐 */
  async recommendByDuration(params) {
    if (USE_MOCK) {
      return new Promise(resolve => {
        setTimeout(() => {
          resolve({ schemeList: [] })
        }, 300)
      })
    }
    const body = {
      maxDurationMin: params.maxDurationMin,
      origin: params.origin || null,
      mode: params.mode || 'walk',
      candidatePoiIds: params.candidatePoiIds || null,
    }
    const res = await http.post('/api/route/recommend-by-duration', body)
    return adaptDurationRecommend(res.data)
  },
}