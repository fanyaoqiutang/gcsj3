# 成都文旅智能导览系统 🗺️ 🎙️

> 工程实践 3 —— 基于 Vue 3 + Flask + GeoServer 的多景点智能游览规划平台
> 支持语音/文字自然语言交互、多图层 GIS 可视化、A\*/Dijkstra/TSP 路径规划算法

---

## 目录

- [技术栈](#技术栈)
- [项目结构](#项目结构)
- [快速启动](#快速启动)
- [数据与坐标系](#数据与坐标系)
- [架构概览](#架构概览)
- [功能模块](#功能模块)
- [NLU 意图解析](#nlu-意图解析)
- [GeoServer 图层](#geoserver-图层)
- [API 接口](#api-接口)
- [开发约定](#开发约定)
- [清理记录](#清理记录)

---

## 技术栈

| 层级 | 技术 | 版本 |
|------|------|------|
| 前端框架 | Vue 3 (Composition API) | ^3.4 |
| 构建工具 | Vite | ^5.2 |
| 状态管理 | Pinia | ^2.3 |
| 路由 | Vue Router | ^4.6 |
| 地图引擎 | OpenLayers | ^9.2 |
| 拖拽排序 | vuedraggable | ^4.1 |
| HTTP | Axios | ^1.7 |
| 后端框架 | Flask | 3.x |
| 后端算法 | NetworkX + GeoPandas + Shapely | - |
| 地图服务 | GeoServer (WMS / WFS) | 2.2x |
| 语音识别 | MediaRecorder + FunASR 离线后端 / webkitSpeechRecognition | - |
| 语音合成 | Web Speech API (TTS) | 浏览器原生 |
| 空间数据 | PostGIS（主）/ SHP（ETL 导入） | - |

---

## 项目结构

---

## 快速启动

### 1. 安装依赖

```bash
# Python 后端（推荐清华源加速）
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 重写依赖（环境变更后）
pip freeze > requirements.txt

# Node 前端
npm install
```

### 2. 确保外部服务运行

| 服务 | 地址 | 说明 |
|------|------|------|
| GeoServer | http://localhost:8080/geoserver | 工作空间：`chengdu_tour` |
| PostGIS | 见 `back/config.py` | 路网 + POI + 地铁数据 |
| FunASR | 随 Flask `/api/asr/transcribe` | 首次启动 Flask 需 ~30-60s 加载模型 |

### 3. 启动后端

```bash
python app.py
# → Flask 监听 http://localhost:5000
# → 健康检查：curl http://localhost:5000/api/health
```

### 4. 启动前端

```bash
npm run dev
# → Vite 监听 http://localhost:5173（自动打开浏览器）
# → /api/*       代理到 Flask 5000
# → /geoserver/* 代理到 GeoServer 8080
```

### 5. 构建 & 部署

```bash
npm run build       # 产物输出到 dist/
npm run preview     # 本地预览生产构建
```

---

## 数据与坐标系

### 数据源约定

- 本项目原始 GIS 数据（SHP）**不入 git**，通过分享文件获取
- SHP 文件由 `back/etl/import_shp.py` 导入 PostGIS，GeoServer 从 PostGIS 读取发布
- 前端 `data/` 目录仅保留 mock JS 文件，不含任何原始 GIS 文件

### 坐标系约定

| 数据类型 | EPSG | 说明 |
|----------|------|------|
| PostGIS 原始数据 | **EPSG:4326 (WGS84)** | 全部 SHP 源数据统一 WGS84 |
| OpenLayers 地图内部 | EPSG:3857 (Web Mercator) | 渲染时自动投影转换 |
| 前端 API 传参 | WGS84 `[lon, lat]` | 与后端统一，`geo.js` 提供转换函数 |

### 坐标转换工具

```js
import { wgs84ToWebMerc, webMercToWgs84, wgs84ToGcj02, haversineKm } from '@/utils/geo'

wgs84ToWebMerc([104.06, 30.57])   # → [x, y] Web Mercator
webMercToWgs84([...])              # 反向
wgs84ToGcj02([104.06, 30.57])      # WGS84 → 国测局 GCJ-02（高德/腾讯地图）
haversineKm([lon1, lat1], [lon2, lat2])  # 球面距离（km）
```

---

## 架构概览

### 关键设计原则

1. **单一 POI 数据源**：App.vue 启动时调 `fetchScenicPois()` 拉一次 → 同时同步到 `store.globalPois` 和 `intentParser._poiList`，所有页面搜索、语音意图、模糊匹配共用这一份数据，避免重复拉取和 ID/name 不一致
2. **三级降级**：Flask `/api/poi/list` → GeoServer WFS GetFeature → 内置 mockPois，任何一级挂了都不影响前端
3. **意图解析统一入口**：所有语音和文字输入 → `parseIntents(text)` → `handleIntent(intent)`，一条干净链路覆盖全部 7 类意图；旧的正则 `COMMAND_RULES` + `handleCommand` 已删除
4. **三个清除操作独立**：`clear-route`（仅清路线）≠ 清空景点按钮（只清 multiPoiList）≠ 地图复位（resetView）

---

## 功能模块

### 4.1 首页 (`/` HomePage)

- 地图总览 + GeoServer 全图层加载（步行路网 / 地铁线路 / 地铁站点 / 景点点位）
- Tab 切换：景点 / 路线 / 多景点 / 图层控制
- POI 卡片流（7 组分类筛选）+ 地图双向联动（hover 同步高亮）
- 宝藏路线推荐卡（mock 数据）

### 4.2 单点规划 (`/point-plan` PointPlanPage)

- A/B 起终点 POI 搜索（复用 `searchPois` 统一模糊匹配 + 别名）
- 选中后 POI 在地图上显示样式；规划后叠加 A/B 字母标识
- 多方案对比（A* / Dijkstra）+ 封闭道路绕行开关
- 方案卡片切换时地图路线 + Marker + 摘要同步联动

### 4.3 多景点规划 (`/multi-spot-plan` MultiSpotPlanPage)

- 景点勾选加入列表（黄色高亮，视角不自动跳转）
- 停留时长 / 顺序调整（拖拽排序）
- TSP 规划：贪心 / 最近邻 / 2-opt 三种算法
- 封闭绕行对比、时长预算约束、出行模式（步行 / 地铁+步行）
- 2 个景点和 3+ 景点保持一致的 A/B/C 数字样式

### 4.4 语音交互（全局 App.vue 内嵌）

| 通道 | 策略 |
|------|------|
| 🎙️ MediaRecorder + FunASR | **优先**（离线、长语音、国内稳定） |
| 🔊 webkitSpeechRecognition | Chrome/Edge 原生兜底 |
| 📝 文本输入框 | 语音全部挂时自动唤起 |
| 🔔 TTS 播报 | Web Speech API（4 种 profile：poi / feedback / narration / default） |

### 4.5 开发者调试页 (`/dev-performance`)

- 调试模式守卫（Pinia store `isDebugMode`）
- A* / Dijkstra 算法性能对比可视化
- LLM 实验解读辅助

---

## NLU 意图解析

位置：`src/utils/intentParser.js`

### 支持的 7 类意图

| 意图 | 触发示例 | 消费位置 |
|------|----------|----------|
| `plan-route` | "从宽窄巷子到锦里" / "锦里到武侯祠" | App.vue → 自动跳转 multi-spot-plan 并规划 |
| `multi-poi` | "去锦里、宽窄、武侯祠" / "先去锦里再去宽窄" | App.vue → 自动跳转 multi-spot-plan 并规划 |
| `clear-route` | "清除路线" / "删掉路线" / "路线清空" | App.vue → `bridge.clearRouteAndMarkers()` + dispatch `intent:clear-route` |
| `layer-control` | "打开地铁线路" / "关闭步行路网" / "隐藏所有图层" | App.vue → `bridge.setLayerVisible()` |
| `map-control` | "地图复位" / "回到成都" | App.vue → `bridge.resetView()` |
| `travel-mode` | "坐地铁" / "步行" | App.vue → `store.setTravelMode()` |
| `time-budget` | "只有半天时间" / "2小时够吗" | App.vue → `store.setTimeBudget()` |

### layer-control 细分（5 类图层独立控制）

| target | 中文示例 | 对应 GeoServer 图层 ID |
|--------|----------|----------------------|
| `metro` | 地铁线路 | `gs-subway-line` + `gs-subway-station` |
| `metro-station` | 地铁站点 | `gs-subway-station` |
| `poi` | 景点点位 | `gs-scenic-point` + `poi-marker` |
| `walk` | 步行路网 | `gs-walk-road` |
| `poi-interact` | POI 交互层 | `poiInteractionLayer` |
| `all` | 所有图层 | 遍历全部关闭 |

### 意图优先级

### POI 模糊匹配 `searchPois(keyword)`

统一被页面搜索框和语音意图复用：

1. **完全匹配 100 分** → **开头匹配 80 分** → **内部包含 30-50 分**
2. 关键词类型匹配 +15 分
3. 碎片兜底：关键词所有中文字命中 name（不要求连续）25 分
4. 别名表：`宽窄` → `宽窄巷子`、`锦里` → `锦里古街`、`熊猫基地` → `成都大熊猫繁育研究基地` 等
5. 描述兜底最低 5 分

---

## GeoServer 图层

位置：`src/config/geoserver.js`

| GeoServer 图层名 | WMS layer id | 前端引用常量 | 说明 |
|-------------------|--------------|--------------|------|
| `chengdu_tour:chengdu_walk_road` | `gs-walk-road` | `LAYERS.WALK_ROAD` | 步行路网 |
| `chengdu_tour:chengdu_subway_line` | `gs-subway-line` | `LAYERS.SUBWAY_LINE` | 地铁线路 |
| `chengdu_tour:chengdu_subway_station` | `gs-subway-station` | `LAYERS.SUBWAY_STATION` | 地铁站点 |
| `chengdu_tour:chengdu_scenic_points` | `gs-scenic-point` | `LAYERS.SCENIC_POINT` | 景点点位（可 WFS 查询弹窗） |

### 视图约束

- 初始中心：成都 (104.06°, 30.57°)，初始缩放 11
- 约束边界：[103.2, 30.0, 104.8, 31.2]（成都全域 + 周边）
- 缩放限制：10 ~ 17

---

## API 接口

### Flask 后端（`/api/*`）

| 路径 | 方法 | 说明 | 前端调用 |
|------|------|------|----------|
| `/api/health` | GET | 健康检查 + 图规模 | DevPerformancePage |
| `/api/route/plan` | POST | A→B 单点路径规划 | `routeApi.planRoute()` |
| `/api/route/multi-poi` | POST | 多景点 TSP 规划 | `routeApi.planMultiPoiRoute()` |
| `/api/route/blocked-segments` | GET | 可封闭路段列表 | `routeApi.getBlockedSegments()` |
| `/api/route/recommend-by-duration` | POST | 时长约束路线推荐 | `routeApi.recommendByDuration()` |
| `/api/poi/list` | GET | 景点 POI 全量列表 | `fetchScenicPois()` |
| `/api/recommend/*` | - | 宝藏路线推荐 | （mock） |
| `/api/llm/analyze` | POST | LLM 实验解读 | `llmApi.analyze()` |
| `/api/asr/transcribe` | POST | FunASR 离线语音转写 | `speech.js` 内部 |

### 前端 API 层（`src/api/`）

```js
import { routeApi } from '@/api/route'
import { fetchScenicPois, POI_GROUPS } from '@/api/scenicPois'
import { llmApi } from '@/api/llm'

// 联调开关
import { USE_MOCK, http } from '@/api/index'
USE_MOCK = false  // 真实后端；true = 纯 mock 数据
```

### GeoServer WMS/WFS

```bash
# WMS 图像图层（所有底图）
GET /geoserver/chengdu_tour/wms?service=WMS&request=GetMap&...

# WFS 要素查询（POI 弹窗属性）
GET /geoserver/chengdu_tour/wfs?service=WFS&request=GetFeature&\
    typeName=chengdu_tour:chengdu_scenic_points&outputFormat=application/json
```

---

## 开发约定

### 路径别名

```js
// vite.config.js 配置了 @ → ./src
import { store } from '@/store'
import { searchPois } from '@/utils/intentParser'
import { GEOSERVER_CONFIG } from '@/config/geoserver'
```

### Mock 开关

`src/api/index.js` 顶部 `USE_MOCK`：
- `true` = 前端全部用内置 mock 数据，后端 Flask 和 GeoServer 可不启动
- `false` = 走真实后端 + GeoServer（默认值）

### Pinia Store 使用规范

所有页面共享 `store.js` 定义的状态，**不要**在子组件里重新拉 POI 或重复维护自己的列表：

```js
import { useGlobalStore } from '@/store'
const store = useGlobalStore()

store.globalPois     // 全局 POI 库（唯一数据源）
store.multiPoiList   // 多景点列表（所有页面共用）
store.selectedStart  // 起终点
store.selectedEnd
store.voiceAutoPlan  // 语音触发标记（消费后自动清空）
```

### NLU 初始化顺序（关键！）

App.vue 启动时 **必须先拉 POI 再初始化解析器**，否则意图匹配会失败：

```js
const realPois = await fetchScenicPois()
initIntentParser(realPois)          // 注入 POI 池
store.globalPois = realPois          // 同步到 store
```

### 语音链路（唯一入口）

### GeoServer 图层管理（mapBridge）

所有图层操作通过 `window.__mapBridge`（MapContainer.vue 通过 `defineExpose` 注入）：

```js
bridge.setLayerVisible(layerId, visible)   // 开关图层
bridge.clearRouteAndMarkers()               // 仅清路线
bridge.resetView()                          // 地图复位
bridge.fitToEndpoints(a, b)                 // 视角 fit A/B
bridge.fitToPoiList([...])                  // 视角 fit 多个 POI
bridge.dimOtherPoiMarkers(highlightList)   // POI 高亮 + 其他淡化
```

### 组件命名

| 类型 | 后缀 | 示例 |
|------|------|------|
| 页面级路由视图 | `Page.vue` | `PointPlanPage.vue` |
| 业务组件 | `.vue` | `MapContainer.vue` |
| 工具模块 | `.js` | `geo.js` / `speech.js` / `intentParser.js` |

### 调试模式

```js
// DevTools 控制台执行：
useGlobalStore().toggleDebug()   // 切换调试模式
```

开启后 `/dev-performance` 路由守卫放行，右上角出现调试面板。

---

