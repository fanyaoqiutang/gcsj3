// =======================================================
// 銆愯矾绾胯鍒?API 路 涓ユ牸瀵归綈鍚庣鎺ュ彛濂戠害銆?
// 鍚庣杩斿洖缁撴瀯锛歿 schemeList: [{ 鏂规A }, { 鏂规B }, ...] }
// 姣忎釜鏂规鍖呭惈涓ゅ瀛楁闆嗗悎锛?
//   鈶?鏅€氫笟鍔″瓧娈?鈥斺€?鎵€鏈夐〉闈㈠彲瑙侊紙schemeId/schemeName/totalDistance/totalTravelTime/transferCount/spotList/routeGeoJson锛?
//   鈶?绠楁硶鎬ц兘瀛楁 鈥斺€?浠?DevPerformancePage 娓叉煋锛坅lgorithmName/backendCalcMs/expandNodeCount锛?
//
// 馃敶 鑱旇皟鏃朵粎闇€鎶?USE_MOCK 鍒嗘敮鏇挎崲涓?http.post锛屼笟鍔￠€昏緫闆舵敼鍔?
// =======================================================

import { USE_MOCK, http } from './index'
import { buildMockSchemeList, buildMockMultiPoiSchemeList } from '@/data/mockSchemeList'

/** 本地距离格式化（避免依赖 mock 文件的非导出函数） */
const fmtDistance = (m) => {
  if (m == null) return '—'
  if (m < 1000) return `${Math.round(m)}m`
  return `${(m / 1000).toFixed(1)}km`
}

// ============ 适配器函数（后端返回 → 前端 schemeList 格式） ============

/** 后端 /api/route/plan → 前端 { schemeList: [scheme] } */
function adaptPlanResponse(data, startMeta, endMeta) {
  if (!data) return { schemeList: [] }
  const coords = data.geojson?.features?.[0]?.geometry?.coordinates || []
  const distanceM = data.metrics?.distance ?? 0
  const durationMin = data.metrics?.duration ?? 0

  const scheme = {
    schemeId: 'scheme-A',
    schemeName: '推荐路线',
    totalDistance:    fmtDistance(distanceM),
    totalDistanceM:   distanceM,
    totalTravelTime:  `${durationMin}分钟`,
    totalDurationMin: durationMin,
    transferCount:    data.metrics?.transitCount ?? 0,
    spotList: [
      { spotId: 'start', name: startMeta?.name || '起点',
        lon: startMeta?.lon ?? coords[0]?.[0], lat: startMeta?.lat ?? coords[0]?.[1], stayMinutes: 0 },
      { spotId: 'end',   name: endMeta?.name   || '终点',
        lon: endMeta?.lon   ?? coords.at(-1)?.[0], lat: endMeta?.lat ?? coords.at(-1)?.[1], stayMinutes: 0 },
    ],
    routeGeoJson:  data.geojson,
    pathPoints:    coords,
    segments:      data.segments || [],
    algorithmName: data.algorithmName || 'astar',
    backendCalcMs:  data.backendCalcMs,
    expandNodeCount: null,   // 后端暂未返回，前端 Dev 页显示 '—'
  }
  return { schemeList: [scheme] }
}

/** 后端 /api/route/multi-poi → 前端 { schemeList } 并做字段归一化 */
function adaptMultiPoiResponse(data, poiFullList = []) {
  if (!data?.schemeList) return { schemeList: [] }
  return {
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
      return {
        schemeId:         s.schemeId || `scheme-${idx + 1}`,
        schemeName:       s.schemeName || `方案${idx + 1}`,
        totalDistance:    fmtDistance(distanceM),
        totalDistanceM:   distanceM,
        totalTravelTime:  `${durationMin}分钟`,
        totalDurationMin: durationMin,
        transferCount:    s.transitCount ?? 0,
        spotList,
        routeGeoJson:     s.geojson,
        pathPoints:       coords,
        segments:         s.segments || [],
        isPartial:        !!s.isPartial,             // 🆕 部分路段无路网
        failedSegments:   s.failedSegments || [],     // 🆕 哪些段失败了
        algorithmName:    s.tsp_algorithm || s.algorithmName || 'astar',
        backendCalcMs:    s.backend_calc_ms ?? s.backendCalcMs,
        expandNodeCount:  null,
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
}