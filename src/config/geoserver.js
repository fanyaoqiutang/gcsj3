/**
 * GeoServer 统一配置
 * 部署时只改这里，MapContainer.vue 只 import 不硬编码
 *
 * 注意：name 字段统一 <workspace>:<layerName>
 *   - scenic_points 名称字段为【名称】（中文）
 *   - subway_line / subway_station 名称字段为 name（英文）
 */
export const GEOSERVER_CONFIG = {
  // GeoServer 根地址（vite 代理 /geoserver → http://localhost:8080/geoserver）
  ROOT: '/geoserver',
  // 工作空间
  WORKSPACE: 'chengdu_tour',
  // WMS 服务地址（开发环境走 vite 代理绕开 CORS）
  WMS_URL: '/geoserver/chengdu_tour/wms',
  // WFS 服务地址（GetFeature 弹窗属性查询，开发环境走 vite 代理）
  WFS_URL: '/geoserver/chengdu_tour/wfs',
  // 地图初始加载范围（成都市区）
  INIT_EXTENT_WGS: [103.8, 30.4, 104.3, 30.8],
  // 视图约束范围（放宽至成都全域 + 周边，禁止拖出此边界）
  EXTENT_WGS: [103.2, 30.0, 104.8, 31.2],
  // 默认中心 + 默认缩放（复位按钮、页面初始化用）
  CENTER_WGS: [104.06, 30.57],
  DEFAULT_ZOOM: 11,
  MIN_ZOOM: 10,
  MAX_ZOOM: 17,
  // 图层清单（叠放顺序：底 → 顶，严格按要求）
  LAYERS: {
    WALK_ROAD:     { name: 'chengdu_tour:chengdu_walk_road',        label: '🚶 步行路网' },
    SUBWAY_LINE:   { name: 'chengdu_tour:chengdu_subway_line',       label: '🚇 地铁线路' },
    SUBWAY_STATION:{ name: 'chengdu_tour:chengdu_subway_station',    label: '📍 地铁站点' },
    SCENIC_POINT:  { name: 'chengdu_tour:chengdu_scenic_points',     label: '🏛️ 景点点位' }
  },
  // 名称字段（弹窗查询按图层区分）
  NAME_FIELD: {
    'chengdu_tour:chengdu_scenic_points':  '名称',
    'chengdu_tour:chengdu_subway_line':     'name',
    'chengdu_tour:chengdu_subway_station':  'name'
  }
}