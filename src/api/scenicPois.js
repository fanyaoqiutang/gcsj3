/**
 * 景点 POI 数据来源（主：Flask /api/poi/list → 降级 GeoServer WFS → 降级 mock）
 *
 * 🆕 核心改动：
 *   · POI_GROUPS：7 组分组映射表（人文古迹/文博展馆/公园绿地/自然风光/游乐体验/休闲街区/通用景点）
 *   · getGroupOfType(rawType) 匹配 type 到分组 key
 *   · getGroupLabel(key) 返回分组中文名（卡片标签用）
 */
import { http } from '@/api/index'
import { GEOSERVER_CONFIG } from '@/config/geoserver'
import { mockPois } from '@/data/mockPois'

// ========================================================
// 🆕 核心分组映射表（用户给定的 7 组）
// ========================================================
export const POI_GROUPS = [
  { key: 'humanities',    label: '🏯 人文古迹', types: ['人文古迹','古村古镇','人文','纪念地','烈士陵园','宗教景区','地标建筑','纪念馆'] },
  { key: 'museum',        label: '🏛️ 文博展馆', types: ['博物馆','展览馆','美术馆','陈列馆','科技馆'] },
  { key: 'park',          label: '🌳 公园绿地', types: ['休闲公园','城市公园','公园','广场','文化公园','植物园','森林公园'] },
  { key: 'nature',        label: '⛰️ 自然风光', types: ['自然风光','自然景观','度假景区','风景区'] },
  { key: 'entertainment', label: '🎢 游乐体验', types: ['主题乐园','游乐场','水上乐园','海洋馆','动物园','滑雪景区','温泉景区','影视基地'] },
  { key: 'street',        label: '🏮 休闲街区', types: ['休闲街区','人文街区','美食街区'] },
  { key: 'unknown',       label: '📍 通用景点', types: ['景点','周边游','更多景点'] },
]

/** 原始 type 字符串 → 分组 key */
export function getGroupOfType(rawType) {
  if (!rawType) return 'unknown'
  const s = String(rawType)
  for (const g of POI_GROUPS) {
    for (const kw of g.types) {
      if (s.includes(kw)) return g.key
    }
  }
  return 'unknown'
}

/** 分组 key → 分组中文名 */
export function getGroupLabel(key) {
  return POI_GROUPS.find(g => g.key === key)?.label || '📍 通用景点'
}

// ========================================================
// 单例缓存
// ========================================================
let _cachedPromise = null

export function fetchScenicPois() {
  if (_cachedPromise) return _cachedPromise
  _cachedPromise = _fetchFlaskPois()
    .catch(err => {
      console.warn('[scenicPois] Flask 失败，尝试 WFS：', err?.message)
      _cachedPromise = null
      return _fetchWfsScenicPois()
        .catch(err2 => {
          console.warn('[scenicPois] WFS 也失败，降级 mockPois')
          _cachedPromise = null
          return mockPois
        })
    })
  return _cachedPromise
}

export function refreshScenicPois() {
  _cachedPromise = null
  return fetchScenicPois()
}

// ========================================================
// 主：Flask 后端 /api/poi/list
// ========================================================
function _fetchFlaskPois() {
  return http.get('/api/poi/list', { timeout: 5000 })
    .then(res => {
      const list = res.data
      if (!Array.isArray(list) || !list.length) throw new Error('Flask 返回空数组')
      return list.map((r, idx) => ({
        id:          r.id ? `poi_flask_${r.id}` : `poi_flask_${idx}`,
        rawId:       r.id,
        name:        r.name || `景点${idx + 1}`,
        category:    getGroupOfType(r.type),
        rawType:     r.type || '',
        address:     r.address || '',
        stayDuration: 60,
        crowdIndex:  3,
        lon:         Number(r.lon),
        lat:         Number(r.lat),
        imageUrl:    r.image_url || null,
        description: r.intro || '',
        openTime:    r.open_time || '',
        ticketPrice: r.ticket_price || ''
      }))
    })
}

// ========================================================
// 降级：GeoServer WFS
// ========================================================
function _fetchWfsScenicPois() {
  const typeName = GEOSERVER_CONFIG.LAYERS.SCENIC_POINT.name
  const url = `${GEOSERVER_CONFIG.WFS_URL}?service=WFS&version=1.1.0&request=GetFeature&typeName=${typeName}&outputFormat=application/json`

  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), 8000)

  return fetch(url, { signal: ctrl.signal })
    .then(res => {
      clearTimeout(timer)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      return res.json()
    })
    .then(gj => {
      if (!gj.features?.length) throw new Error('GeoJSON 无要素')
      return gj.features.map((f, idx) => {
        const props = f.properties || {}
        const coords = f.geometry?.coordinates || [null, null]
        const [lon, lat] = coords

        const name   = props['名称'] ?? props['name'] ?? `景点${idx + 1}`
        const type   = props['类型'] ?? props['type'] ?? ''
        const addr   = props['地址'] ?? props['address'] ?? ''
        const desc   = props['描述'] ?? props['description'] ?? ''
        const img    = props['图片'] ?? props['imageUrl'] ?? null
        const stay   = Number(props['停留时长'] ?? props['stay_minutes'] ?? 60)
        const crowd  = Number(props['人流指数'] ?? 3)

        return {
          id:          `poi_gs_${f.id || idx}`,
          name,
          category:    getGroupOfType(type),
          rawType:     type,
          address:     addr,
          stayDuration: stay,
          crowdIndex:  Math.min(5, Math.max(1, crowd)),
          lon:         Number(lon),
          lat:         Number(lat),
          imageUrl:    img,
          description: desc,
          openTime:    props['开放时间'] ?? '',
          ticketPrice: props['门票'] ?? ''
        }
      })
    })
    .catch(err => {
      clearTimeout(timer)
      throw err
    })
}