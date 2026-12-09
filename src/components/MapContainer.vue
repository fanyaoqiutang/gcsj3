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
import Icon from 'ol/style/Icon'
import RegularShape from 'ol/style/RegularShape'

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
    // 🆕 端点 marker（语音 plan-route 用）
    setEndpointMarker(which, lonWgs, latWgs) {
      const coordMerc = wgs84ToWebMerc([lonWgs, latWgs])
      const layer = which === 'start' ? startMarkerLayer : endMarkerLayer
      renderEndpointMarker(layer, coordMerc, which)
    },
    // 🆕 把视图 fit 到两个端点中间
    fitToEndpoints(startWgs, endWgs) {
      if (!mapInstance) return
      const s = wgs84ToWebMerc([startWgs.lon, startWgs.lat])
      const e = wgs84ToWebMerc([endWgs.lon, endWgs.lat])
      const ext = [Math.min(s[0], e[0]), Math.min(s[1], e[1]), Math.max(s[0], e[0]), Math.max(s[1], e[1])]
      mapInstance.getView().fit(ext, { padding: [80, 80, 120, 80], maxZoom: 14 })
    },
    // 🆕 fit 到多个 POI
    fitToPoiList(pois) {
      if (!mapInstance || !pois?.length) return
      const coords = pois.map(p => wgs84ToWebMerc([p.lon, p.lat]))
      const xs = coords.map(c => c[0]), ys = coords.map(c => c[1])
      const ext = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
      mapInstance.getView().fit(ext, { padding: [80, 80, 120, 80], maxZoom: 15 })
    },
    // 🆕 多景点规划 waypoint marker
    renderPlanPoiMarkers,
    clearPlanPoiMarkers
  }
})
onUnmounted(() => {
  window.removeEventListener('resize', _onWindowResize)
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
      serverType: 'geoserver'
    }),
    visible: true,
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
    autoPan: { animation: { duration: 250 } },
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

function createPoiStyle(opacity = 1, radius = 9) {
  return new Style({
    image: new Circle({
      radius,
      fill: new Fill({ color: hexWithAlpha('#e74c3c', opacity) }),
      stroke: new Stroke({ color: hexWithAlpha('#fff', opacity), width: 2 })
    })
  })
}


// 🌟 pointermove：cursor 切换 + 内部临时高亮（hover 画、移开消，不留残留）
let _lastHoverPoiId = null
let _hoverTimer = null
function registerPoiHoverThrottle(poiLayer) {
  mapInstance.on('pointermove', evt => {
    // ✅ 主动拦截：POI 交互层关了就彻底不处理（cursor、hover 高亮全部停）
    if (!poiLayer?.getVisible()) return
    if (_hoverTimer) return  // 节流：80ms
    _hoverTimer = setTimeout(() => {
      _hoverTimer = null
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
  })
  // ✅ pointerleave：鼠标移出地图区域时，强制清高亮（防止边界残留）
  mapInstance.getTargetElement().addEventListener('pointerleave', () => {
    if (_lastHoverPoiId) { _lastHoverPoiId = null; _softResetPoiMarkers() }
    mapInstance.getTargetElement().style.cursor = ''
  })
}

// 🔶 第九阶段：筛选后剔除景点样式（灰色虚线圆圈 + 叉号覆盖）
function createRemovedPoiStyle() {
  return new Style({
    image: new Circle({
      radius: 12,
      fill: new Fill({ color: 'rgba(149,165,166,0.4)' }),
      stroke: new Stroke({ color: '#7f8c8d', width: 2, lineDash: [4, 3] })
    })
  })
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
  const displayText = label || letter

  // 外层发光 halo（大圆点半透明）
  const halo = new Feature({ geometry: new Point(coordMerc) })
  halo.setStyle(new Style({
    image: new Circle({ radius: 22, fill: new Fill({ color: color + '44' }), stroke: new Stroke({ color: color + '88', width: 2 }) })
  }))

  // 主 marker
  const main = new Feature({ geometry: new Point(coordMerc) })
  main.setStyle(new Style({
    image: new Circle({ radius: 14, fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 3 }) }),
    text: new Text({
      text: displayText.length > 6 ? displayText.slice(0, 6) + '…' : displayText,
      offsetY: -24,
      font: 'bold 13px sans-serif',
      fill: new Fill({ color: '#222' }),
      stroke: new Stroke({ color: '#fff', width: 3 }),
      overflow: true
    })
  }))

  layer.getSource().addFeatures([halo, main])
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
function setRouteVisibility(optionId, visible) {
  routeLayer.getSource().getFeatures().filter(f => f.get('optionId') === optionId).forEach(f => {
    const isActive = f.get('optionId') === activeRouteIdRef
    f.setStyle(visible ? buildSegStyle(f.get('segMode') || 'walk', isActive) : new Style({ geometry: undefined }))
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
  const f = new Feature({ geometry: new LineString(coords.map(c => wgs84ToWebMerc(c))) })
  f.set('segmentId', s.segmentId)
  f.setStyle(new Style({ stroke: new Stroke({ color:'#e74c3c', width:8, lineCap:'butt', lineDash:[12,8] }) }))
  blockedLayer.getSource().addFeature(f)
}
function renderDetourRoute(gj) {
  detourLayer.getSource().clear()
  const fs = gj.features.map(ft => {
    const f = new Feature({ geometry: new LineString(ft.geometry.coordinates.map(c => wgs84ToWebMerc(c))) })
    f.setStyle(new Style({ stroke: new Stroke({ color:'#9b59b6', width:7, lineCap:'round', lineJoin:'round', lineDash:[4,2] }) }))
    return f
  })
  detourLayer.getSource().addFeatures(fs)
  const ext = detourLayer.getSource().getExtent()
  if (ext && ext.every(v => v !== Infinity)) {
    // 🔴 不写死 maxZoom，让 View 构造时的 maxZoom 接管
    mapInstance.getView().fit(ext, { padding:[80,80,80,80], duration:600, constrainResolution: true })
    setTimeout(_clampViewToExtent, 650)
  }
}
function clearBlockedAndDetour() { blockedLayer?.getSource().clear(); detourLayer?.getSource().clear() }

// ========== 🌟 POI 高亮 / 淡化 / 收藏光晕（景点库双向联动） ==========
const ORIGINAL_POI_OPACITY = 1
const DIM_POI_OPACITY     = 0.25
const HIGHLIGHT_RADIUS    = 13
const DIM_RADIUS          = 7

function getPoiLayer() {
  return mapInstance.getLayers().getArray().find(l => l.get('layerId') === 'poi-marker')
}
/** 取 poi-marker 所有 Feature（顶层交互反馈需要它们的坐标） */
function _getAllPoiFeatures() {
  return getPoiLayer()?.getSource().getFeatures() || []
}
/** 在 poiInteractionLayer 画交互反馈 Feature */
function _addInteractionFeature(coordMerc, style, poiId) {
  if (!poiInteractionLayer) return
  const f = new Feature({ geometry: new Point(coordMerc) })
  f.setStyle(style)
  if (poiId) f.setId('interaction_' + poiId)
  poiInteractionLayer.getSource().addFeature(f)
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
/** 只给选中的叠加金色光晕 —— 只替换 __halo_ 前缀的，保留暗红 __hover_ 高亮 */
function dimOtherPoiMarkers(ids) {
  if (!poiInteractionLayer) return
  _clearFeaturesByPrefix('__halo_')
  if (!ids || ids.length === 0) return
  const set = new Set(ids)
  _getAllPoiFeatures().forEach(f => {
    if (!set.has(f.getId())) return
    const coord = f.getGeometry().getCoordinates()
    const haloFeature = new Feature({ geometry: new Point(coord) })
    haloFeature.setId('__halo_' + f.getId())
    haloFeature.setStyle([
      new Style({ image: new Circle({ radius: 20, fill: new Fill({ color: 'rgba(241,196,15,0.25)' }), stroke: new Stroke({ color: '#f1c40f', width: 2, lineDash: [4, 3] }) }), zIndex: 5 }),
      new Style({ image: new Circle({ radius: 14, fill: new Fill({ color: 'transparent' }), stroke: new Stroke({ color: '#f1c40f', width: 3 }) }), zIndex: 6 })
    ])
    poiInteractionLayer.getSource().addFeature(haloFeature)
  })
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
/**
 * 高亮被时长约束剔除的 POI（灰色虚线标记）
 * @param {Array<string>} removedPoiIds
 */
/** 高亮被时长约束剔除的 POI（灰色虚线标记，画在顶层 poiInteractionLayer） */
function highlightRemovedPois(removedPoiIds) {
  if (!removedPoiIds || !removedPoiIds.length || !poiInteractionLayer) return
  const set = new Set(removedPoiIds)
  // 先清除之前的剔除标记
  poiInteractionLayer.getSource().getFeatures().forEach(f => {
    if (f.get('isRemoved')) poiInteractionLayer.getSource().removeFeature(f)
  })
  _getAllPoiFeatures().forEach(f => {
    if (set.has(f.getId())) {
      const coord = f.getGeometry().getCoordinates()
      const ghostImg = new Circle({
        radius: 14, fill: new Fill({ color: 'rgba(149,165,166,0.3)' }), stroke: new Stroke({ color: '#7f8c8d', width: 2, lineDash: [4, 3] })
      })
      const feat = new Feature({ geometry: new Point(coord) })
      feat.setStyle(new Style({ image: ghostImg, zIndex: 5 }))
      feat.set('isRemoved', true)
      poiInteractionLayer.getSource().addFeature(feat)
    }
  })
  if (store.isDebugMode) console.log('[MapContainer] 高亮剔除景点:', removedPoiIds)
}

/** 清除剔除高亮 */
function clearRemovedPoiHighlights() {
  if (!poiInteractionLayer) return
  poiInteractionLayer.getSource().getFeatures().forEach(f => {
    if (f.get('isRemoved')) poiInteractionLayer.getSource().removeFeature(f)
  })
}

// ========== 清除 / 暴露 ==========
function clearRouteAndMarkers() {
  startMarkerLayer?.getSource().clear(); endMarkerLayer?.getSource().clear()
  routeLayer?.getSource().clear(); clearBlockedAndDetour()
  // 🔴 清除顶层交互反馈（hover/筛选淡化/剔除/收藏）
  poiInteractionLayer?.getSource().clear()
  favMarkerLayer?.getSource().clear()
  // ❌ 不再自动清 planPoiMarkerLayer —— waypoint 高亮是独立的，由 clearPlanPoiMarkers 单独控制
  startPoint.value = null; endPoint.value = null; activeRouteIdRef = null
  // multiPickPoints.value = []  // 多点选点功能暂未上线，注释掉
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

// ========== 🧭 路线漫游标记（Overlay 方式 + CSS 呼吸动效） ==========
let _roamOverlay = null
let _roamEl = null
let _roamLastCoord = null
let _roamTrailLayer = null

function createRoamMarker(lon, lat) {
  if (!mapInstance) return
  const coord = wgs84ToWebMerc([lon, lat])
  _roamLastCoord = coord

  // 脚印拖尾层
  if (!_roamTrailLayer) {
    _roamTrailLayer = new VectorLayer({ source: new VectorSource(), visible: true, properties: { layerId: 'roam-trail', label: '漫游脚印', zIndex: 15 } })
    mapInstance.addLayer(_roamTrailLayer)
  } else {
    _roamTrailLayer.getSource().clear()
  }

  // Overlay 方式：圆形裁剪容器 + 水墨小游侠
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
  const coord = wgs84ToWebMerc([lon, lat])
  _roamOverlay.setPosition(coord)
  if (_roamLastCoord && _roamEl) {
    const dx = coord[0] - _roamLastCoord[0]
    const dy = coord[1] - _roamLastCoord[1]
    const dist = Math.hypot(dx, dy)
    if (dist > 250) {
      _roamTrailLayer?.getSource()?.addFeature(new Feature({ geometry: new Point(_roamLastCoord), style: new Style({ image: new Circle({ radius: 5, fill: new Fill({ color: 'rgba(60,40,20,0.28)' }) }), zIndex: 14 }) }))
      _roamLastCoord = coord
    }
  }
}

function clearRoamMarker() {
  if (_roamOverlay && mapInstance) { mapInstance.removeOverlay(_roamOverlay); _roamOverlay = null }
  _roamEl = null; _roamLastCoord = null
  _roamTrailLayer?.getSource()?.clear()
}
function setClickMode(mode) {
  if (['pick-endpoint', 'click-poi'].includes(mode)) {
    currentClickMode.value = mode
  }
  if (mode !== 'click-poi') clearPersistHighlight()
}
function flyToPoi(lon, lat, targetZoom = 15) {
  if (!mapInstance) return
  // 🔴 zoom 夹在配置的 minZoom/maxZoom 之间
  const zoom = Math.max(GEOSERVER_CONFIG.MIN_ZOOM, Math.min(GEOSERVER_CONFIG.MAX_ZOOM, targetZoom))
  mapInstance.getView().animate({ center: wgs84ToWebMerc([lon, lat]), zoom, duration: 600 })
  setTimeout(_clampViewToExtent, 650)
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
function panPopupIntoView(lon, lat) {
  // 将 OpenLayers Overlay 自动平移到中心偏下，保证弹窗不被侧边栏挡住
  const coordMerc = wgs84ToWebMerc([lon, lat])
  mapInstance.getView().animate({
    center: coordMerc,
    duration: 400,
    // 🔶 加上 offset：左栏310px + 右栏340px = 地图中心要偏移 (340-310)/2 = 15px？其实 flex 居中就好
    // 简单做法：flyToPoi 已经能保证点位可见，autoPan 用 OpenLayers 原生方式
  })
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
  clearRouteAndMarkers, clearAll, clearEndpointMarker,
  // 封闭道路仿真
  renderBlockedSegment, clearBlockedAndDetour,
  // POI 交互反馈层（PoiGallery / TripTimeline / RouteSummary 依赖）
  flyToPoi, highlightPoiMarker, resetPoiMarkers,
  dimOtherPoiMarkers, renderFavMarkers,
  // 🔴 持久高亮（点击弹窗保持到关闭才清除）
  setPersistHighlight, clearPersistHighlight,
  // 漫游 marker（TripTimeline 路线漫游控件驱动）
  createRoamMarker, updateRoamMarker, clearRoamMarker,
  // 🆕 多景点规划 waypoint marker
  renderPlanPoiMarkers, clearPlanPoiMarkers,
  // 🆕 RouteSummary 分段点击联动（高亮 + 清除）
  highlightRouteSegment, clearRouteSegmentHighlight,
  // 🆕 地图点位 Overlay 弹窗
  showPopupAt, hidePopup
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