/**
 * 景点 POI 数据来源（GeoServer WFS GetFeature）
 *
 * 数据源：GeoServer chengdu_scenic_points 图层
 *   - 工作空间：chengdu_tour
 *   - 坐标系：EPSG:4326
 *   - 名称字段：【名称】（中文）
 *
 * 降级策略：WFS 失败 → 返回 import 的 mockPois，页面不空白不崩溃
 * 性能：单例 Promise（避免多个组件同时 onMounted 时重复请求）
 *
 * TODO（后续 PostGIS 迁移）：
 *   把 fetchWfsScenicPois() 里的 fetch URL 换成后端 REST 接口即可，
 *   消费方代码全部不用动
 */
import { http } from '@/api/index'
import { GEOSERVER_CONFIG } from '@/config/geoserver'
import { mockPois } from '@/data/mockPois'

// ---------- 单例缓存（避免重复请求） ----------
let _cachedPromise = null

/** 拉取全部景点 POI（主: Flask 后端 → 降级 WFS → 降级 mock） */
export function fetchScenicPois() {
  if (_cachedPromise) return _cachedPromise
  _cachedPromise = _fetchFlaskPois()
    .then(data => {
      return data
    })
    .catch(err => {
      _cachedPromise = null
      console.warn('[scenicPois] Flask /api/poi/list 失败，尝试 GeoServer WFS：', err?.message)
      return _fetchWfsScenicPois()
        .catch(err2 => {
          console.warn('[scenicPois] WFS 也失败，降级 mockPois：', err2?.message)
          return mockPois
        })
    })
  return _cachedPromise
}

/** 强制刷新（跳过缓存） */
export function refreshScenicPois() {
  _cachedPromise = null
  return fetchScenicPois()
}

// ---------- 🆕 主：Flask 后端 /api/poi/list ----------
function _fetchFlaskPois() {
  return http.get('/api/poi/list', { timeout: 5000 })
    .then(res => {
      const list = res.data
      if (!Array.isArray(list) || !list.length) throw new Error('Flask 返回空数组')
      return list.map(_flaskPoiToProject)
    })
}

/** Flask /api/poi 字段 → 项目 POI 标准结构（scenic_spot 新表） */
function _flaskPoiToProject(r, idx) {
  return {
    id: r.id ? `poi_flask_${r.id}` : `poi_flask_${idx}`,
    rawId: r.id,
    name: r.name || `景点${idx + 1}`,
    category: _normalizeCategory(r.type),
    type: r.type || '',
    address: r.address || '',
    stayDuration: 60,
    crowdIndex: 3,
    lon: Number(r.lon),
    lat: Number(r.lat),
    imageUrl: r.image_url || null,
    description: r.intro || '',
    openTime: r.open_time || '',
    ticketPrice: r.ticket_price || ''
  }
}

// ---------- 内部：真实 WFS 请求 ----------
function _fetchWfsScenicPois() {
  const typeName = GEOSERVER_CONFIG.LAYERS.SCENIC_POINT.name
  const url = `${GEOSERVER_CONFIG.WFS_URL}?service=WFS&version=1.1.0&request=GetFeature&typeName=${typeName}&outputFormat=application/json`

  // 8 秒超时（GeoServer 没启动或网络问题时快速降级）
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
      return gj.features.map(_featureToPoi)
    })
    .catch(err => {
      clearTimeout(timer)
      throw err
    })
}

/** GeoJSON Feature → 项目 POI 标准结构 */
function _featureToPoi(f, idx) {
  const props = f.properties || {}
  const coords = f.geometry?.coordinates || [null, null]
  const [lon, lat] = coords

  // 字段兜底（GeoServer 字段名可能是中文或英文，按优先级匹配）
  const name = props['名称'] ?? props['name'] ?? props['NAME'] ?? props['Name'] ?? `景点${idx + 1}`
  const category = props['分类'] ?? props['category'] ?? props['类型'] ?? 'culture'
  const stayDuration = Number(props['停留时长'] ?? props['stayDuration'] ?? props['stay_minutes'] ?? 60)
  const crowdIndex = Number(props['人流指数'] ?? props['crowdIndex'] ?? props['crowd'] ?? 3)
  const description = props['描述'] ?? props['description'] ?? ''
  const imageUrl = props['图片'] ?? props['imageUrl'] ?? props['image_url'] ?? null
  // ✅ 新增：地址 + 原始类型（朗读模板用）
  const address = props['地址'] ?? props['address'] ?? props['Address'] ?? props['location'] ?? ''
  const type = props['类型'] ?? props['type'] ?? props['TYPE'] ?? category ?? ''

  // category 归一化到项目约定的 5 个 key（匹配 POI_CATEGORIES）
  const normalizedCategory = _normalizeCategory(category, stayDuration)

  return {
    id: `poi_gs_${f.id || idx}`,
    name,
    category: normalizedCategory,
    type,
    address,
    stayDuration,
    crowdIndex: Math.min(5, Math.max(1, crowdIndex)),
    lon,
    lat,
    imageUrl,
    description,
    openTime: props['开放时间'] ?? props['open_time'] ?? props['openTime'] ?? '',
    ticketPrice: props['门票'] ?? props['ticket_price'] ?? props['ticketPrice'] ?? ''
  }
}

/** GeoServer 分类 → 项目约定分类（5选1） */
function _normalizeCategory(raw, stayDuration) {
  const s = String(raw).toLowerCase()
  if (['culture', '文化', '古迹', '人文'].some(k => s.includes(k))) return 'culture'
  if (['food', '美食', '小吃', '餐饮'].some(k => s.includes(k))) return 'food'
  if (['nature', '自然', '风景', '生态'].some(k => s.includes(k))) return 'nature'
  // 没匹配到 → 按时长推断（半日打卡 ≤ 120 分钟）
  return stayDuration <= 120 ? 'halfday' : 'culture'
}