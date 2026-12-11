<template>
  <div ref="mapContainerRef" class="map-container">
    <div ref="popupOverlayRef" class="popup-overlay" :style="{ display: popupVisible ? 'block' : 'none' }">
      <slot name="poi-popup"></slot>
    </div>
  </div>
</template>

<script setup>
import { useGlobalStore } from '@/store'
import { ref, onMounted, onUnmounted } from 'vue'
import Map from 'ol/Map'
import View from 'ol/View'
import ImageLayer from 'ol/layer/Image'
import ImageWMS from 'ol/source/ImageWMS'
import 'ol/ol.css'
import Zoom from 'ol/control/Zoom'
import ScaleLine from 'ol/control/ScaleLine'
import VectorLayer from 'ol/layer/Vector'
import VectorSource from 'ol/source/Vector'
import Feature from 'ol/Feature'
import Point from 'ol/geom/Point'
import LineString from 'ol/geom/LineString'
import Style from 'ol/style/Style'
import Circle from 'ol/style/Circle'
import Fill from 'ol/style/Fill'
import Stroke from 'ol/style/Stroke'
import Text from 'ol/style/Text'
import Overlay from 'ol/Overlay'
// 🆕 水墨小游侠角色（用 ES import，Vite 对中文文件名更可靠）
import ROAMER_IMG from '../漫游.png'
import { wgs84ToWebMerc, webMercToWgs84 } from '@/utils'
import { mockPois } from '@/data/mockPois'
import { fetchScenicPois } from '@/api/scenicPois'
import { GEOSERVER_CONFIG } from '@/config/geoserver'

const store = useGlobalStore()
const mapContainerRef = ref(null)
const popupOverlayRef = ref(null)
const popupVisible = ref(false)
let mapInstance = null
let popupOverlay = null
const currentClickMode = ref('click-poi')  // ✅ 默认：首页就是点POI弹便利贴；单点规划页会自己setClickMode('pick-endpoint')

let poiMarkerLayer = null    // 🎯 本地 POI hitTest 载体（透明！永不画 style）
let poiInteractionLayer = null // 🎨 顶层交互反馈层：hover 高亮/筛选淡化/剔除标记
let startMarkerLayer = null
let endMarkerLayer = null
let planPoiMarkerLayer = null   // 🆕 编号 waypoint marker（多景点规划用）
let routeLayer = null
let blockedLayer = null
let detourLayer = null
let favMarkerLayer = null  // 🌟 收藏 POI 金色光晕层

let routeHighlightLayer = null // 📍 分段路线高亮（RouteSummary 点击节点联动）

let _persistHighlightId = null // 🔴 点击弹窗持久高亮：保持到关闭弹窗才清除

const startPoint = ref(null)
const endPoint = ref(null)
let activeRouteIdRef = null

const emit = defineEmits(['poi-click', 'points-picked', 'poi-hover'])

onMounted(async () => {
  initMap()
  // initMap() 里已用 mockPois 预填充 poiMarkerLayer（防止 WFS 延迟导致 hitTest 空白）
  // WFS 回来后覆盖
  try {
    const pois = await fetchScenicPois()
    renderPois(poiMarkerLayer, pois)
  } catch (e) {
    if (store.isDebugMode) console.warn('[MapContainer] WFS 拉 POI 失败，保留 mock:', e?.message)
  }
  window.addEventListener('resize', _onWindowResize)
  // 🔴 全局桥接：给 App.vue 语音指令 / 全局悬浮控件调用
  window.__mapBridge = {
    resetView,
    setLayerVisible,
    clearRouteAndMarkers,
    setClickMode,
    setEndpointMarker,
    fitToEndpoints,           // ✅ 引用独立函数（不再内联）
    fitToPoiList,             // ✅ 引用独立函数
    renderPlanPoiMarkers,
    clearPlanPoiMarkers
  }
})
onUnmounted(() => {
  window.removeEventListener('resize', _onWindowResize)
  // 🆕 先清 hover 相关的定时器和事件，再销毁 mapInstance
  _cleanupHoverHandlers()
  // 🔴 匿名 click handler 在 setTarget(null) 时自动解绑，无需单独清理
  if (mapInstance) { mapInstance.setTarget(null); mapInstance = null }
  if (window.__mapBridge?.resetView === resetView) window.__mapBridge = null
})
function _onWindowResize() {
  mapInstance?.updateSize()
  setTimeout(_clampViewToExtent, 100)
}

// GeoServer WMS 图层工厂
// 注意：不加 crossOrigin —— WMS 图片仅展示不需要 CORS，加了反而触发浏览器跨域检查
function createWmsLayer(layerId, layerName, label) {
  return new ImageLayer({
    source: new ImageWMS({
      url: GEOSERVER_CONFIG.WMS_URL,
      params: { LAYERS: layerName, FORMAT: 'image/png', transparent: true, VERSION: '1.3.0' },
      serverType: 'geoserver',
      cacheSize: 2048   // ✅ 本地缓存 WMS 图片，减少重复请求 GeoServer
    }),
    visible: true,
    transition: 0,      // ✅ 禁用默认 250ms 淡入淡出，visible 切换瞬间响应
    properties: { layerId, label }
  })
}

// 🔒 成都约束范围（全局，fit 钳制函数复用）
let _constrainedExtentMerc = null

function initMap() {
  // 视图约束范围 WGS84 → WebMerc（严格 [minLon,minLat,maxLon,maxLat]）
  const cWgs = GEOSERVER_CONFIG.EXTENT_WGS
  _constrainedExtentMerc = [
    ...wgs84ToWebMerc([cWgs[0], cWgs[1]]),
    ...wgs84ToWebMerc([cWgs[2], cWgs[3]])
  ]
  const centerMerc = wgs84ToWebMerc(GEOSERVER_CONFIG.CENTER_WGS)

  // ========== 🔴 GeoServer WMS 图层（从底到顶严格按要求顺序） ==========
  const wmsWalkRoad      = createWmsLayer('gs-walk-road',      GEOSERVER_CONFIG.LAYERS.WALK_ROAD.name,      GEOSERVER_CONFIG.LAYERS.WALK_ROAD.label)
  const wmsSubwayLine    = createWmsLayer('gs-subway-line',    GEOSERVER_CONFIG.LAYERS.SUBWAY_LINE.name,    GEOSERVER_CONFIG.LAYERS.SUBWAY_LINE.label)
  const wmsSubwayStation = createWmsLayer('gs-subway-station', GEOSERVER_CONFIG.LAYERS.SUBWAY_STATION.name, GEOSERVER_CONFIG.LAYERS.SUBWAY_STATION.label)
  const wmsScenicPoint   = createWmsLayer('gs-scenic-point',   GEOSERVER_CONFIG.LAYERS.SCENIC_POINT.name,   GEOSERVER_CONFIG.LAYERS.SCENIC_POINT.label)

  // ========== 本地 POI hitTest 载体 + 极淡视觉 ==========
  // GeoServer WMS 负责景点点位渲染（棕色文字+小圆点）。
  // 本地层用极淡色圆点兜底：hover 前几乎看不见，hover 时 poiInteractionLayer 高亮接管视觉，
  // 点本地未命中还会触发 queryWfsAtPoint 兜底查 GeoServer。
  poiMarkerLayer = new VectorLayer({
    source: new VectorSource(), visible: true,
    properties: { layerId: 'poi-marker', label: 'POI交互点', _isPoiLayer: true },
    style: new Style({   // 极淡棕色，仅兜底，hover/视觉全交给 poiInteractionLayer
      image: new Circle({
        radius: 4, fill: new Fill({ color: 'rgba(120,80,40,0.08)' }),
        stroke: new Stroke({ color: 'rgba(120,80,40,0.15)', width: 1 })
      })
    })
  })

  startMarkerLayer = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'start-marker', label: '起点Marker' } })
  endMarkerLayer   = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'end-marker', label: '终点Marker' } })
  planPoiMarkerLayer = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'plan-poi-marker', label: '规划途经点Marker' } })

  routeLayer       = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'route', label: '多方案路线' } })
  blockedLayer     = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'blocked', label: '封闭路段' } })
  detourLayer      = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'detour', label: '绕行路线' } })
  favMarkerLayer      = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'fav-marker', label: '收藏光晕' } })

  routeHighlightLayer = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'route-highlight', label: '分段高亮' } })
  // 🔴 顶层 POI 交互反馈：hover 高亮/筛选淡化/剔除标记（所有视觉反馈都画这里，不再改 poi-marker Feature style）
  poiInteractionLayer = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'poi-interaction', label: 'POI交互反馈' } })

  mapInstance = new Map({
    target: mapContainerRef.value,
    view: new View({
      center: centerMerc,
      zoom: GEOSERVER_CONFIG.DEFAULT_ZOOM,
      minZoom: GEOSERVER_CONFIG.MIN_ZOOM,
      maxZoom: GEOSERVER_CONFIG.MAX_ZOOM,
      extent: _constrainedExtentMerc,   // 🔴 成都约束范围
      constrainExtent: true              // 🔴 强制限制用户拖拽/缩放不超出
    }),
    layers: [
      // 🔴 GeoServer WMS 底图层（底 → 顶）
      wmsWalkRoad, wmsSubwayLine, wmsSubwayStation, wmsScenicPoint,
      // 本地 hitTest 载体 + 业务层
      poiMarkerLayer, routeLayer, detourLayer, blockedLayer,
      routeHighlightLayer,
      // 🔴 顶层交互反馈 + 起终点（视觉上必须在最上面）
      poiInteractionLayer, favMarkerLayer, startMarkerLayer, endMarkerLayer, planPoiMarkerLayer
    ],
    controls: [new Zoom(), new ScaleLine({ units: 'metric' })]
})

  popupOverlay = new Overlay({
    element: popupOverlayRef.value,
    autoPan: false,   // ❌ 关掉：不要每次 setPosition 就偷偷平移地图
    positioning: 'bottom-center',
    stopEvent: true,
    offset: [0, -10]
  })
  mapInstance.addOverlay(popupOverlay)

// ========== 🔴 关键：填充 poiMarkerLayer（hitTest 载体） ==========
  // GeoServer WMS 是图片图层，forEachFeatureAtPixel 无法命中图片
  // 必须有本地 VectorLayer + Feature 才能实现点 POI → 弹窗
  // renderPois() 函数已在下方定义，样式设为空（透明），视觉由 GeoServer SLD 控制
  renderPois(poiMarkerLayer, mockPois)
  console.log('[MapContainer] ✅ poiMarkerLayer 已注入', mockPois.length, '个 mock POI，hitTest 生效')

  registerMapClickHandlers(poiMarkerLayer)
  registerPoiHoverThrottle(poiMarkerLayer)
  if (store.isDebugMode) console.log('[MapContainer] GeoServer WMS 初始化完成')
}

/** 渲染本地 POI marker（WFS 回来后覆盖 mock，避免重复） */
function renderPois(layer, pois) {
  layer.getSource().clear()   // ✅ 先清再放，防止 WFS + mock 重复
  const features = pois.map(poi => {
    if (poi.lon == null || poi.lat == null) return null
    const coordMerc = wgs84ToWebMerc([poi.lon, poi.lat])
    const feature = new Feature({ geometry: new Point(coordMerc) })
    feature.setId(poi.id)
    feature.set('poiData', poi)
    return feature
  }).filter(Boolean)
  layer.getSource().addFeatures(features)
  console.log('[MapContainer] ✅ poiMarkerLayer:', features.length, '个 POI 要素注入完成')
}

// 🌟 pointermove：cursor 切换 + 内部临时高亮（hover 画、移开消，不留残留）
let _lastHoverPoiId = null
let _hoverTimer = null
let _hoverPointerMoveHandler = null   // 🆕 保存 handler 引用用于卸载时 remove
let _hoverPointerLeaveHandler = null  // 🆕 保存 handler 引用

function registerPoiHoverThrottle(poiLayer) {
  // 🆕 用命名函数而不是匿名，才能 remove
  _hoverPointerMoveHandler = (evt) => {
    // ✅ 主动拦截：POI 交互层关了 / mapInstance 已销毁 → 彻底不处理
    if (!mapInstance || !poiLayer?.getVisible()) return
    if (_hoverTimer) return  // 节流：80ms
    _hoverTimer = setTimeout(() => {
      _hoverTimer = null
      // 🆕 二次空值保护：定时器触发时 mapInstance 可能已被卸载
      if (!mapInstance) return
      const hit = mapInstance.forEachFeatureAtPixel(evt.pixel, f => f, { layerFilter: l => l === poiLayer })
      const id = hit ? hit.getId() : null
      mapInstance.getTargetElement().style.cursor = id ? 'pointer' : ''
      if (id !== _lastHoverPoiId) {
        _lastHoverPoiId = id
        if (id) highlightPoiMarker(id)
        else _softResetPoiMarkers()
        emit('poi-hover', id)
      }
    }, 80)
  }
  mapInstance.on('pointermove', _hoverPointerMoveHandler)

  _hoverPointerLeaveHandler = () => {
    if (_hoverTimer) { clearTimeout(_hoverTimer); _hoverTimer = null }
    if (_lastHoverPoiId) { _lastHoverPoiId = null; _softResetPoiMarkers() }
    if (mapInstance?.getTargetElement()) {
      mapInstance.getTargetElement().style.cursor = ''
    }
  }
  mapInstance.getTargetElement().addEventListener('pointerleave', _hoverPointerLeaveHandler)
}

// 🆕 卸载清理：onUnmounted 调这个
function _cleanupHoverHandlers() {
  if (_hoverTimer) { clearTimeout(_hoverTimer); _hoverTimer = null }
  if (mapInstance && _hoverPointerMoveHandler) {
    mapInstance.un('pointermove', _hoverPointerMoveHandler)
    _hoverPointerMoveHandler = null
  }
  if (mapInstance?.getTargetElement() && _hoverPointerLeaveHandler) {
    mapInstance.getTargetElement().removeEventListener('pointerleave', _hoverPointerLeaveHandler)
    _hoverPointerLeaveHandler = null
  }
}

function registerMapClickHandlers(poiLayer) {
  mapInstance.on('click', (evt) => {
    if (!poiLayer?.getVisible()) return
    const coordWgs = webMercToWgs84(evt.coordinate)

    if (currentClickMode.value === 'click-poi') {
      const hitPoi = mapInstance.forEachFeatureAtPixel(evt.pixel, f => f, { layerFilter: l => l === poiLayer })
      if (hitPoi) {
        const poiData = hitPoi.get('poiData')
        if (poiData) {
          showPopupAt(poiData.lon, poiData.lat)
          setPersistHighlight(hitPoi.getId())
          emit('poi-click', poiData)
        }
        return
      }
      clearPersistHighlight()
      hidePopup()
      queryWfsAtPoint(coordWgs).then(feat => {
        if (feat) {
          showPopupAt(feat.lon, feat.lat)
          const wfsId = `wfs_${feat.id}`
          setPersistHighlight(wfsId)
          emit('poi-click', feat)
        }
      })
      return
    }

    if (currentClickMode.value === 'pick-endpoint') {
      hidePopup()
      handleEndpointPick(coordWgs)
      return
    }
  })
}

// ========== 🛰️ WFS GetFeature 查询（GeoServer 实时属性） ==========
/**
 * 在指定经纬度查询 GeoServer 上的景点/地铁站点
 * @param {[number,number]} coordWgs [lon, lat]
 * @returns {Promise<Object|null>} 标准化后的 POI 对象，null 表示无结果
 */
async function queryWfsAtPoint(coordWgs) {
  const [lon, lat] = coordWgs
  // 查询半径（度，约 50m）
  const tol = 0.0005
  const bbox = `${lon - tol},${lat - tol},${lon + tol},${lat + tol}`
  // 合并查询景点 + 地铁站点
  const typeNames = `${GEOSERVER_CONFIG.LAYERS.SCENIC_POINT.name},${GEOSERVER_CONFIG.LAYERS.SUBWAY_STATION.name}`
  const url = `${GEOSERVER_CONFIG.WFS_URL}?service=WFS&version=1.1.0&request=GetFeature&typeName=${typeNames}&outputFormat=application/json&bbox=${bbox}`

  try {
    const res = await fetch(url, { credentials: 'omit' })
    if (!res.ok) return null
    const gj = await res.json()
    if (!gj.features || gj.features.length === 0) return null

    const f = gj.features[0]
    const layerName = f.id?.split('.')[0] || ''
    const nameField = GEOSERVER_CONFIG.NAME_FIELD[layerName] || 'name'
    const props = f.properties || {}

    return {
      id: `wfs_${f.id}`,
      name: props[nameField] || props['名称'] || props['name'] || '未知',
      lon,
      lat,
      layer: layerName,
      description: props.description || props['描述'] || '',
      stayDuration: props.stayMinutes || props['停留'] || null,
      imageUrl: props.imageUrl || props['图片'] || null
    }
  } catch (e) {
    if (store.isDebugMode) console.warn('[MapContainer] WFS 查询失败（CORS？GeoServer 未启动？）:', e)
    return null
  }
}

function handleEndpointPick(coordGcj) {
  const coordMerc = wgs84ToWebMerc(coordGcj)
  if (!startPoint.value) {
    startPoint.value = coordGcj
    renderEndpointMarker(startMarkerLayer, coordMerc, 'start')
  } else if (!endPoint.value) {
    endPoint.value = coordGcj
    renderEndpointMarker(endMarkerLayer, coordMerc, 'end')
  } else {
    clearRouteAndMarkers()
    startPoint.value = coordGcj
    renderEndpointMarker(startMarkerLayer, coordMerc, 'start')
  }
  emit('points-picked', { start: startPoint.value, end: endPoint.value })
}

function renderEndpointMarker(layer, coordMerc, type, label = '') {
  layer.getSource().clear()
  const color = type === 'start' ? '#27ae60' : '#e74c3c'
  const letter = type === 'start' ? 'A' : 'B'

  // ① 外层发光 halo（大圆点半透明）
  const halo = new Feature({ geometry: new Point(coordMerc) })
  halo.setStyle(new Style({
    image: new Circle({ radius: 22, fill: new Fill({ color: color + '44' }), stroke: new Stroke({ color: color + '88', width: 2 }) })
  }))

  // ② 主 marker：圆 + 中心 A/B 字母（✅ 永远显示字母，不受 label 影响）
  const main = new Feature({ geometry: new Point(coordMerc) })
  main.setStyle(new Style({
    image: new Circle({ radius: 14, fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 3 }) }),
    text: new Text({
      text: letter,                          // ✅ 固定 A/B，不是 label
      font: 'bold 14px sans-serif',          // 圆内字母，不需要 offsetY
      fill: new Fill({ color: '#fff' }),
      stroke: new Stroke({ color, width: 2 }) // 深色描边防止在底图上看不清
    })
  }))

  // ③ POI 名标签（独立 labelFeat，和 waypoint 保持一致）
  const features = [halo, main]
  if (label) {
    const labelFeat = new Feature({ geometry: new Point(coordMerc) })
    const displayLabel = label.length > 8 ? label.slice(0, 8) + '…' : label
    labelFeat.setStyle(new Style({
      text: new Text({
        text: displayLabel,
        offsetY: -28,
        font: 'bold 12px sans-serif',
        fill: new Fill({ color: '#222' }),
        stroke: new Stroke({ color: '#fff', width: 3 }),
        overflow: true
      })
    }))
    features.push(labelFeat)
  }

  layer.getSource().addFeatures(features)
}

// 🆕 多景点规划：渲染编号 waypoint marker
function renderPlanPoiMarkers(pois, orderOverride = null) {
  if (!planPoiMarkerLayer) return
  planPoiMarkerLayer.getSource().clear()
  if (!pois?.length) return

  const ordered = orderOverride || pois
  ordered.forEach((poi, idx) => {
    const coordMerc = wgs84ToWebMerc([poi.lon, poi.lat])
    const num = String(idx + 1)

    // 外圈 halo
    const halo = new Feature({ geometry: new Point(coordMerc) })
    halo.setStyle(new Style({
      image: new Circle({ radius: 24, fill: new Fill({ color: '#3498db33' }), stroke: new Stroke({ color: '#3498db', width: 2 }) })
    }))

    // 主编号圆（最后一个 = 终点，用红色）
    const isLast = idx === ordered.length - 1
    const color = isLast && ordered.length > 1 ? '#e74c3c' : '#3498db'
    const main = new Feature({ geometry: new Point(coordMerc) })
    main.setStyle(new Style({
      image: new Circle({ radius: 14, fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 3 }) }),
      text: new Text({
        text: num,
        offsetY: 1, font: 'bold 14px sans-serif',
        fill: new Fill({ color: '#fff' }), overflow: true
      })
    }))

    // POI 名称标签
    const labelFeat = new Feature({ geometry: new Point(coordMerc) })
    labelFeat.setStyle(new Style({
      text: new Text({
        text: poi.name || ('点 ' + num),
        offsetY: -26,
        font: 'bold 12px sans-serif',
        fill: new Fill({ color: '#222' }),
        stroke: new Stroke({ color: '#fff', width: 3 }),
        overflow: true
      })
    }))

    planPoiMarkerLayer.getSource().addFeatures([halo, main, labelFeat])
  })
}

function clearPlanPoiMarkers() {
  planPoiMarkerLayer?.getSource().clear()
}

// ============= 🔴 视图适配（抽成独立函数，__mapBridge 和 defineExpose 共用） =============
function fitToEndpoints(startWgs, endWgs) {
  if (!mapInstance) return
  const s = wgs84ToWebMerc([startWgs.lon, startWgs.lat])
  const e = wgs84ToWebMerc([endWgs.lon, endWgs.lat])
  const ext = [Math.min(s[0], e[0]), Math.min(s[1], e[1]), Math.max(s[0], e[0]), Math.max(s[1], e[1])]
  mapInstance.getView().fit(ext, { padding: [80, 80, 120, 80], maxZoom: 14 })
}

function fitToPoiList(poisOrCoords) {
  if (!mapInstance || !poisOrCoords?.length) return
  // 兼容两种传法：POI 对象数组 [{lon,lat}] 或 坐标数组 [[lon,lat]]
  const coords = poisOrCoords[0]?.lon != null
    ? poisOrCoords.map(p => wgs84ToWebMerc([p.lon, p.lat]))
    : poisOrCoords.map(c => wgs84ToWebMerc(c))
  const xs = coords.map(c => c[0]), ys = coords.map(c => c[1])
  const ext = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
  mapInstance.getView().fit(ext, { padding: [80, 80, 120, 80], maxZoom: 15 })
}

/** 🔴 暴露给父组件的起终点 marker 接口（from window.__mapBridge 抽出） */
function setEndpointMarker(which, lonWgs, latWgs, label = '') {
  const coordMerc = wgs84ToWebMerc([lonWgs, latWgs])
  const layer = which === 'start' ? startMarkerLayer : endMarkerLayer
  renderEndpointMarker(layer, coordMerc, which, label)
}

// ========== 🆕 多方案路线（按 segments 分段渲染不同线型） ==========
function addRouteOption(option) {
  const source = routeLayer.getSource()
  // 🔴 先移除所有该 optionId 的旧 Feature（原来只移一个，现在移全部）
  source.getFeatures().filter(f => f.get('optionId') === option.optionId).forEach(f => source.removeFeature(f))

  // 🆕 优先用传进来的 segments 分段渲染（后端单点/多景点都返回带 mode+coords 的 segments）
  if (Array.isArray(option.segments) && option.segments.length > 0) {
    option.segments.forEach((seg, i) => {
      const segCoords = seg.coords || seg.geometry?.coordinates || []
      if (!Array.isArray(segCoords) || segCoords.length < 2) return
      const coordsMerc = segCoords.map(c => wgs84ToWebMerc(c))
      const feature = new Feature({ geometry: new LineString(coordsMerc) })
      feature.set('optionId', option.optionId)
      feature.set('segMode', seg.mode || seg.primaryMode || 'walk')  // 🆕 兼容单点.mode / 多景点.primaryMode
      feature.set('segIdx', i)
      feature.setStyle(buildSegStyle(feature.get('segMode'), true))
      source.addFeature(feature)
    })
  } else {
    // 🔴 兜底：没传 segments 就用整条 coordinates（兼容旧逻辑）
    const coordsMerc = option.coordinates.map(c => wgs84ToWebMerc(c))
    const feature = new Feature({ geometry: new LineString(coordsMerc) })
    feature.set('optionId', option.optionId)
    feature.set('segMode', option.mode || 'walk')
    feature.setStyle(buildSegStyle(feature.get('segMode'), true))
    source.addFeature(feature)
  }
}
function removeRouteOption(optionId) {
  routeLayer.getSource().getFeatures().filter(f => f.get('optionId') === optionId)
    .forEach(f => routeLayer.getSource().removeFeature(f))
}
function setActiveRoute(id) {
  activeRouteIdRef = id
  if (!routeLayer) return
  routeLayer.getSource().getFeatures().forEach(f => {
    const isActive = f.get('optionId') === id
    const segMode = f.get('segMode') || 'walk'
    f.setStyle(buildSegStyle(segMode, isActive))
  })
}
/** 🆕 按段 mode 构建线型 —— 完全匹配图例定义
 *  walk    → 绿色实线（#27ae60）
 *  metro   → 蓝色粗实线（#3498db）
 *  transfer→ 橙色虚线（#e67e22）
 */
function buildSegStyle(segMode, isActive) {
  let color, width, lineDash
  if (segMode === 'metro') {
    color = '#3498db';   // 地铁蓝
    width = isActive ? 8 : 5
    lineDash = undefined // 粗实线
  } else if (segMode === 'transfer') {
    color = '#e67e22';   // 换乘橙
    width = isActive ? 5 : 3
    lineDash = [8, 6]    // 虚线
  } else {               // walk
    color = '#27ae60';   // 步行绿
    width = isActive ? 5 : 3
    lineDash = undefined // 实线
  }
  return new Style({
    stroke: new Stroke({
      color: hexWithAlpha(color, isActive ? 1 : 0.4),
      width, lineCap: 'round', lineJoin: 'round', lineDash
    }),
    zIndex: isActive ? 10 : 5
  })
}
function hexWithAlpha(hex, alpha) {
  const r = parseInt(hex.slice(1,3),16), g = parseInt(hex.slice(3,5),16), b = parseInt(hex.slice(5,7),16)
  return `rgba(${r},${g},${b},${alpha})`
}
/** 把视图范围钳制在成都约束边界内 + resolution 夹在 minZoom~maxZoom */
function _clampViewToExtent() {
  if (!mapInstance || !_constrainedExtentMerc) return
  const view = mapInstance.getView()
  const size = mapInstance.getSize()
  const curCenter = view.getCenter()
  let curRes = view.getResolution()

  // 🔴 ① resolution 钳制：确保 fit 后缩放在 [MIN_ZOOM, MAX_ZOOM] 内
  //     OpenLayers resolution 越小 = 缩放越大
  const maxRes = view.getResolutionForZoom(GEOSERVER_CONFIG.MIN_ZOOM)
  const minRes = view.getResolutionForZoom(GEOSERVER_CONFIG.MAX_ZOOM)
  if (curRes > maxRes) curRes = maxRes   // 太往外了 → 拉近
  if (curRes < minRes) curRes = minRes   // 太往里了 → 拉远
  if (curRes !== view.getResolution()) view.setResolution(curRes)

  // 🔴 ② 中心钳制：保证视图 extent 四个边不超出约束范围
  const halfW = curRes * size[0] / 2
  const halfH = curRes * size[1] / 2
  const [xMin, yMin, xMax, yMax] = _constrainedExtentMerc
  const clampedCenter = [
    Math.max(xMin + halfW, Math.min(xMax - halfW, curCenter[0])),
    Math.max(yMin + halfH, Math.min(yMax - halfH, curCenter[1]))
  ]
  view.setCenter(clampedCenter)
}
function fitAllRoutes() {
  const ext = routeLayer.getSource().getExtent()
  if (!ext || !ext.every(v => v !== Infinity)) return
  // 🔴 不写死 maxZoom，让 View 构造时的 maxZoom 接管
  mapInstance.getView().fit(ext, { padding:[60,60,60,60], duration:500, constrainResolution: true })
  setTimeout(_clampViewToExtent, 550)
}

// ========== 封闭 + 绕行 ==========
function renderBlockedSegment(s) {
  blockedLayer.getSource().clear(); detourLayer.getSource().clear()
  // 🆕 兼容多种后端返回格式：
  //   s.geometry.coordinates  (mock 格式)
  //   s.geojson → 字符串需 parse（PostGIS geojson 字段）
  //   s.geojson → 对象带 .coordinates
  let coords = null
  if (s?.geometry?.coordinates) {
    coords = s.geometry.coordinates
  } else if (typeof s?.geojson === 'string') {
    try { coords = JSON.parse(s.geojson).coordinates } catch(e) {}
  } else if (s?.geojson?.coordinates) {
    coords = s.geojson.coordinates
  }
  if (!coords || !Array.isArray(coords) || coords.length < 2) {
    console.warn('[renderBlockedSegment] 无有效坐标，跳过渲染:', s?.segmentId)
    return
  }
  const mercCoords = coords.map(c => wgs84ToWebMerc(c))
  const f = new Feature({ geometry: new LineString(mercCoords) })
  f.set('segmentId', s.segmentId)
  f.set('blockedName', s.name || '封闭路段')

  // 🆕 双层样式：底层粗红虚线 + 上层半透明警示条 + 中间文字标签
  const midIdx = Math.floor(mercCoords.length / 2)
  const midCoord = mercCoords[midIdx] || mercCoords[0]

  const labelFeat = new Feature({ geometry: new Point(midCoord) })
  labelFeat.setStyle(new Style({
    image: new Circle({ radius: 12, fill: new Fill({ color: '#e74c3c' }), stroke: new Stroke({ color: '#fff', width: 2 }) }),
    text: new Text({
      text: '🚧',
      font: 'bold 14px sans-serif',
      offsetY: -2,
      fill: new Fill({ color: '#fff' }),
    }),
    zIndex: 50
  }))

  f.setStyle([
    // 底层：粗实色条（增加视觉存在感）
    new Style({ stroke: new Stroke({ color: 'rgba(231,76,60,0.25)', width: 14, lineCap: 'round' }), zIndex: 40 }),
    // 中层：醒目红色虚线
    new Style({ stroke: new Stroke({ color: '#e74c3c', width: 6, lineCap: 'round', lineDash: [10, 6] }), zIndex: 41 }),
  ])
  blockedLayer.getSource().addFeature(f)
  blockedLayer.getSource().addFeature(labelFeat)
}
function clearBlockedAndDetour() { blockedLayer?.getSource().clear(); detourLayer?.getSource().clear() }

// ========== 🌟 POI 高亮 / 淡化 / 收藏光晕（景点库双向联动） ==========
function getPoiLayer() {
  return mapInstance.getLayers().getArray().find(l => l.get('layerId') === 'poi-marker')
}
/** 取 poi-marker 所有 Feature（顶层交互反馈需要它们的坐标） */
function _getAllPoiFeatures() {
  return getPoiLayer()?.getSource().getFeatures() || []
}
/** 🔴 精准清除：只删 featureId 以指定前缀开头的，不动其他 */
function _clearFeaturesByPrefix(prefix) {
  if (!poiInteractionLayer) return
  const src = poiInteractionLayer.getSource()
  const toRemove = []
  src.forEachFeature(f => {
    const fid = f.getId()
    if (typeof fid === 'string' && fid.startsWith(prefix)) toRemove.push(f)
  })
  toRemove.forEach(f => src.removeFeature(f))
}

/** ✅ 软重置：只清 hover 临时高亮（__hover_），保留持久高亮（__persist_）和金色光晕（__halo_） */
function _softResetPoiMarkers() {
  _clearFeaturesByPrefix('__hover_')
}

/** ✅ 硬重置：彻底清空交互层（页面卸载/模式切换用） */
function resetPoiMarkers() {
  poiInteractionLayer?.getSource().clear()
}

/** 🔴 画一个暗红圈的样式（hover 和 persist 共用） */
function _redCircleFeature(coord, fid) {
  const feat = new Feature({ geometry: new Point(coord) })
  feat.setId(fid)
  feat.setStyle([
    new Style({ image: new Circle({ radius: 16, fill: new Fill({ color: 'rgba(200,66,56,0.25)' }), stroke: new Stroke({ color: '#c84238', width: 2 }) }), zIndex: 10 }),
    new Style({ image: new Circle({ radius: 9, fill: new Fill({ color: '#c84238' }), stroke: new Stroke({ color: '#fff', width: 2 }) }), zIndex: 11 })
  ])
  return feat
}

/** ✅ 设置持久高亮（点击 POI 弹窗时）—— 只替换 __persist_ 前缀的 */
function setPersistHighlight(id) {
  _persistHighlightId = id
  _clearFeaturesByPrefix('__persist_')
  if (!id || !poiInteractionLayer) return
  const target = _getAllPoiFeatures().find(f => f.getId() === id)
  if (!target) return
  const coord = target.getGeometry().getCoordinates()
  poiInteractionLayer.getSource().addFeature(_redCircleFeature(coord, '__persist_' + id))
}

/** ✅ 清除持久高亮（关闭弹窗时）—— 只删 __persist_ 前缀的 */
function clearPersistHighlight() {
  _persistHighlightId = null
  _clearFeaturesByPrefix('__persist_')
}

/** 🔴 hover 高亮 —— 只替换 __hover_ 前缀的，不动 __persist_ 也不动 __halo_ */
function highlightPoiMarker(id) {
  _clearFeaturesByPrefix('__hover_')
  if (!id || !poiInteractionLayer) return
  const target = _getAllPoiFeatures().find(f => f.getId() === id)
  if (!target) return
  const coord = target.getGeometry().getCoordinates()
  poiInteractionLayer.getSource().addFeature(_redCircleFeature(coord, '__hover_' + id))
}
/** 只给选中的叠加金色光晕 —— 同时支持 id + name 匹配（id 可能来自 mock/flask/gs 三套） */
function dimOtherPoiMarkers(idsOrPois) {
  if (!poiInteractionLayer) { console.warn('[dimOtherPoiMarkers] ❌ poiInteractionLayer 不存在！'); return }
  _clearFeaturesByPrefix('__halo_')
  if (!idsOrPois || idsOrPois.length === 0) return

  // ⭐ 构造匹配集合：id + name 双保险
  const idSet = new Set()
  const nameSet = new Set()
  for (const item of idsOrPois) {
    if (typeof item === 'string') idSet.add(item)
    else if (item) {
      if (item.id)   idSet.add(String(item.id))
      if (item.name) nameSet.add(item.name)
    }
  }
  const allF = _getAllPoiFeatures()
  console.log('[dimOtherPoiMarkers] input:', idsOrPois.length, 'pois → layer:', allF.length, 'features · nameSet:', [...nameSet])

  let matched = 0
  allF.forEach(f => {
    const fid = String(f.getId())
    const poiData = f.get('poiData') || {}
    const fname = (poiData.name || '').trim()
    // 三层匹配：id 精确 / name 精确 / name 互相包含
    let hit = idSet.has(fid) || nameSet.has(fname)
    if (!hit && fname) {
      for (const n of nameSet) {
        if (n && (fname.includes(n) || n.includes(fname))) { hit = true; break }
      }
    }
    if (!hit) return
    matched++
    const coord = f.getGeometry().getCoordinates()
    const haloFeature = new Feature({ geometry: new Point(coord) })
    haloFeature.setId('__halo_' + fid)
    haloFeature.setStyle([
      // 外圈：扩散淡金色（告诉用户这个 POI 被选中了）
      new Style({ image: new Circle({ radius: 22, fill: new Fill({ color: 'rgba(241,196,15,0.35)' }), stroke: new Stroke({ color: '#f1c40f', width: 2, lineDash: [4, 3] }) }), zIndex: 12 }),
      new Style({ image: new Circle({ radius: 12, fill: new Fill({ color: '#f1c40f' }), stroke: new Stroke({ color: '#fff', width: 3 }) }), zIndex: 13 })
    ])
    poiInteractionLayer.getSource().addFeature(haloFeature)
  })
  // ⚡⚡⚡ 延迟一帧强制重绘：解决 keep-alive + transition 导致的 canvas 不刷新
  // 同步 changed() 可能被 Vue transition 的 opacity 过渡吞掉，下一个宏任务才能稳定
  setTimeout(() => {
    try {
      poiInteractionLayer.getSource().changed()
      poiInteractionLayer.changed()
      mapInstance?.renderSync()
    } catch (_) {}
  }, 16)  // ~1 帧
  if (matched === 0 && allF.length > 0) {
    const sample = allF.slice(0, 3).map(f => (f.get('poiData') || {}).name)
    console.warn('[dimOtherPoiMarkers] ⚠️ 0 matched！nameSet=', [...nameSet], '示例 feature name=', sample)
  }
  console.log('[dimOtherPoiMarkers] ✅ matched:', matched, '/', idsOrPois.length)
}
/** 收藏 POI 金色光晕标记（叠加在 fav-marker 层） */
function renderFavMarkers(favIds) {
  favMarkerLayer.getSource().clear()
  if (!favIds || favIds.length === 0) return
  const set = new Set(favIds)
  getPoiLayer()?.getSource().getFeatures().forEach(f => {
    if (!set.has(f.getId())) return
    const coord = f.getGeometry().getCoordinates()
    favMarkerLayer.getSource().addFeature(new Feature({
      geometry: new Point(coord),
      // 双层金色光晕：外圈扩散 + 内圈实心
      style: [
        new Style({ image: new Circle({ radius: 18, fill: new Fill({ color: 'rgba(241,196,15,0.3)' }), stroke: new Stroke({ color: '#f1c40f', width: 2, lineDash:[4,2] }) }), zIndex: 3 }),
        new Style({ image: new Circle({ radius: 13, fill: new Fill({ color: '#f1c40f' }), stroke: new Stroke({ color: '#fff', width: 2 }) }), zIndex: 4 })
      ]
    }))
  })
}

// ========== 🔶 第九阶段：剔除景点高亮 ==========
// ========== 清除 / 暴露 ==========
function clearRouteAndMarkers() {
  // ✅ 完全清空本次规划结果 —— 和 MultiSpotPlanPage.doClearAll() 按钮行为一致
  // 清路线矢量
  routeLayer?.getSource().clear()
  // 清 waypoint 编号 1/2/3（规划结果的一部分）
  planPoiMarkerLayer?.getSource().clear()
  // 清起终点 A/B marker
  startMarkerLayer?.getSource().clear()
  endMarkerLayer?.getSource().clear()
  // 清封闭路段高亮
  clearBlockedAndDetour?.()

  // ❌ 不动这些 —— 非规划结果（景点状态/全局配置）
  // poiInteractionLayer 保留（POI hover/光晕/淡化是景点状态，不是路线结果）
  // favMarkerLayer 保留（收藏 marker 是景点状态）
  // poiMarkerLayer / WMS 图层 保留（原始 POI 点位层）
  // 图层开关、视野 不动

  activeRouteIdRef = null
  // ✅ 彻底清空起终点坐标（规划结果的一部分）
  startPoint.value = null
  endPoint.value = null
}
/** 单独清一个端点的 marker（start / end），供 PointPlanPage 单点清空 */
function clearEndpointMarker(which) {
  if (which === 'start') {
    startMarkerLayer?.getSource().clear()
    startPoint.value = null
  } else if (which === 'end') {
    endMarkerLayer?.getSource().clear()
    endPoint.value = null
  }
}
// clearAll 是 clearRouteAndMarkers 的别名（页面统一调 clearAll）
const clearAll = clearRouteAndMarkers

function setClickMode(mode) {
  if (['pick-endpoint', 'click-poi'].includes(mode)) {
    currentClickMode.value = mode
  }
  if (mode !== 'click-poi') clearPersistHighlight()
}
function flyToPoi(lon, lat, targetZoom = 15) {
  if (!mapInstance) return
  const zoom = Math.max(GEOSERVER_CONFIG.MIN_ZOOM, Math.min(GEOSERVER_CONFIG.MAX_ZOOM, targetZoom))
  mapInstance.getView().animate({ center: wgs84ToWebMerc([lon, lat]), zoom, duration: 600 })
  setTimeout(_clampViewToExtent, 650)
}

// ========== 🧭 路线漫游标记（Overlay + 水墨小游侠 + 呼吸动效） ==========
let _roamOverlay = null
let _roamEl = null

function createRoamMarker(lon, lat) {
  if (!mapInstance) return
  const coord = wgs84ToWebMerc([lon, lat])
  if (_roamOverlay) { mapInstance.removeOverlay(_roamOverlay); _roamOverlay = null }
  _roamEl = document.createElement('div')
  _roamEl.className = 'roamer-overlay'
  _roamEl.innerHTML = `
    <div class="roamer-circle">
      <img src="${ROAMER_IMG}" class="roamer-img" alt="">
    </div>
  `
  _roamOverlay = new Overlay({
    element: _roamEl, positioning: 'bottom-center', stopEvent: false, offset: [0, 0],
    insertFirst: false
  })
  mapInstance.addOverlay(_roamOverlay)
  _roamOverlay.setPosition(coord)
}

function updateRoamMarker(lon, lat) {
  if (!_roamOverlay) return
  _roamOverlay.setPosition(wgs84ToWebMerc([lon, lat]))
}

function clearRoamMarker() {
  if (_roamOverlay && mapInstance) { mapInstance.removeOverlay(_roamOverlay); _roamOverlay = null }
  _roamEl = null
}

// ========== 📍 分段路线高亮（RouteSummary 点击联动） ==========
/** 高亮某段路线（叠加一层加粗彩色线段） */
function highlightRouteSegment(coordsWgs, color = '#e74c3c') {
  if (!routeHighlightLayer) return
  routeHighlightLayer.getSource().clear()
  if (!coordsWgs || !Array.isArray(coordsWgs) || coordsWgs.length < 2) return
  const coordsMerc = coordsWgs.map(c => wgs84ToWebMerc(c))
  const feature = new Feature({ geometry: new LineString(coordsMerc) })
  feature.setStyle(new Style({
    stroke: new Stroke({
      color: hexWithAlpha(color, 0.9),
      width: 10,
      lineCap: 'round',
      lineJoin: 'round',
    }),
    zIndex: 100,
  }))
  routeHighlightLayer.getSource().addFeature(feature)
}
/** 清除分段高亮 */
function clearRouteSegmentHighlight() {
  routeHighlightLayer?.getSource().clear()
}
/** 复位视图：彻底重置到成都中心 + zoom，清除 fit 残留锁定 */
function resetView() {
  if (!mapInstance) return
  const centerMerc = wgs84ToWebMerc(GEOSERVER_CONFIG.CENTER_WGS)
  const view = mapInstance.getView()
  // 🔴 OL View 没有 setView 方法，用 animate + 直接 setCenter/setZoom
  view.animate({ center: centerMerc, zoom: GEOSERVER_CONFIG.DEFAULT_ZOOM, duration: 300 })
  view.setCenter(centerMerc)
  view.setZoom(GEOSERVER_CONFIG.DEFAULT_ZOOM)
  setTimeout(() => { mapInstance?.updateSize(); _clampViewToExtent() }, 50)
}

/** 按 layerId 设置图层显隐 —— 各图层独立控制，互不耦合 */
function setLayerVisible(layerId, visible) {
  if (!mapInstance) return
  mapInstance.getLayers().forEach(layer => {
    if (layer.get('layerId') === layerId) layer.setVisible(visible)
  })
  // ✅ 关 POI 交互层时：仅清交互反馈（hover 高亮/弹窗/语音），不动 WMS 景点点位
  if (layerId === 'poi-marker' && !visible) {
    resetPoiMarkers()
    clearBlockedAndDetour()
  }
}

function showPopupAt(lon, lat) {
  if (!popupOverlay) return
  const coordMerc = wgs84ToWebMerc([lon, lat])
  popupOverlay.setPosition(coordMerc)
  popupVisible.value = true
}
function hidePopup() {
  popupVisible.value = false
  popupOverlay?.setPosition(undefined)
}

defineExpose({
  resetView,
  setClickMode,
  setLayerVisible,
  // 路线相关
  addRouteOption, setActiveRoute, fitAllRoutes,
  // 起终点 / 清空
  clearRouteAndMarkers, clearAll, clearEndpointMarker, setEndpointMarker,
  // 封闭道路仿真
  renderBlockedSegment, clearBlockedAndDetour,
  // POI 交互反馈层
  flyToPoi, highlightPoiMarker, resetPoiMarkers,
  dimOtherPoiMarkers, renderFavMarkers,
  // 持久高亮
  setPersistHighlight, clearPersistHighlight,
  // 漫游 marker
  createRoamMarker, updateRoamMarker, clearRoamMarker,
  // 多景点规划 waypoint
  renderPlanPoiMarkers, clearPlanPoiMarkers,
  // RouteSummary 分段点击联动
  highlightRouteSegment, clearRouteSegmentHighlight,
  // 地图点位 Overlay 弹窗
  showPopupAt, hidePopup,
  // 🔴 视图适配（之前只在 __mapBridge 里，defineExpose 缺失！）
  fitToEndpoints, fitToPoiList
})
</script>

<style scoped>
.map-container {
  width: 100%; height: 100%;
  position: relative;   /* ✅ OpenLayers 需要 relative 定位基准 */
  overflow: hidden;     /* ✅ 防止地图瓦片溢出挤压侧边 */
  /* ❌ 不要加 padding / border / margin —— 任何外层装饰由父容器承担 */
}

.popup-overlay {
  position: absolute;
  transform: translate(-50%, -100%);
  pointer-events: auto;
  z-index: 1000;
}

</style>

<!-- ========== 🧭 水墨小游侠漫游标记（非 scoped！JS 动态创建 DOM 必须全局样式） ========== -->
<style>
/* 外层容器：锚点在底部中心，自带投影 */
.roamer-overlay {
  position: relative;
  pointer-events: none;
  z-index: 9999 !important;
}
/* 底部柔和投影（地图不随缩放变形，投影用像素值固定） */
.roamer-overlay::after {
  content: '';
  position: absolute;
  bottom: -4px;
  left: 50%;
  transform: translateX(-50%);
  width: 32px; height: 8px;
  background: rgba(40, 20, 0, 0.28);
  border-radius: 50%;
  filter: blur(3px);
}
/* 圆形裁剪容器：浅米底色 + 朱砂红描边 */
.roamer-circle {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: #f8f2e4;
  border: 2px solid #c0392b;
  box-shadow: 0 2px 8px rgba(0,0,0,0.18);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  transform-origin: 50% 96%;
  animation: roamer-breathe 2.4s ease-in-out infinite;
}
/* 角色图片：居中在圆内，保持正立 */
.roamer-img {
  height: 40px;
  width: auto;
  display: block;
}
/* 呼吸微动 */
@keyframes roamer-breathe {
  0%, 100% { transform: scale(1); }
  50%      { transform: scale(1.06); }
}
</style>