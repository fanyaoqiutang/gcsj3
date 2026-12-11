// =======================================================
// 【Pinia 全局状态管理 · v2 扩展】
// 持久化开关（localStorage）：isDebugMode、isSelectPointMode
// 临时业务状态（刷新清空）：selectedStart/End、multiPoiList、blockedSegmentId、currentSchemeId
//
// 关键约束：
//   · 关闭选点模式 → 自动清空起终点
//   · 所有业务页面通过 store 同步状态，方案切换时地图/列表/预览自动联动
// =======================================================

import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { mockBlockedSegments } from '@/data/mockDetour'
import { routeApi } from '@/api/route'

const LS_KEYS = {
  DEBUG:  'travelmap:isDebugMode',
  SELECT: 'travelmap:isSelectPointMode',
  FAV:    'travelmap:favPoiIds'
}
function loadLS(key, fb) { try { const v = localStorage.getItem(key); return v === null ? fb : JSON.parse(v) } catch { return fb } }

export const useGlobalStore = defineStore('global', () => {

  // ---------- 持久化开关 ----------
  const isDebugMode       = ref(loadLS(LS_KEYS.DEBUG, false))
  const isSelectPointMode = ref(loadLS(LS_KEYS.SELECT, false))

  // ---------- 收藏 POI（持久化，数组存 poiId） ----------
  const favPoiIds = ref(loadLS(LS_KEYS.FAV, []))

  // ---------- 起终点 ----------
  const selectedStart = ref(null)   // { name: string, lon: number, lat: number } | null
  const selectedEnd   = ref(null)

  // ---------- 多景点列表 ----------
  const multiPoiList = ref([])      // [{ id, name, lon, lat, stayMinutes }, ...]

  // ---------- 🔴 全局真实 POI 库（App.vue _initNlu 时从 Flask 拉取，单例缓存） ----------
  const globalPois = ref([])        // [{ id, name, lon, lat, stayDuration, description, ... }]
  const setGlobalPois = list => { globalPois.value = Array.isArray(list) ? list : [] }

  // ---------- 动态路网仿真 ----------
  const blockedSegmentId = ref(null) // 当前选中的封闭道路ID
  const blockedSegments  = ref(mockBlockedSegments) // 可选封闭路段字典

  // 🆕 初始化时从后端拉真实封闭路段，失败降级 mock
  async function initBlockedSegments() {
    try {
      const real = await routeApi.getBlockedSegments()
      if (Array.isArray(real) && real.length > 0) {
        blockedSegments.value = real
      }
    } catch (e) {
      console.warn('[store] blocked-segments 接口失败，用 mock 数据:', e)
    }
  }
  // 立刻初始化（不阻塞 UI）
  initBlockedSegments()

  // ---------- 方案切换 ----------
  const currentSchemeId = ref(null) // 当前高亮方案（用于地图图层/列表/预览同步）

  // ---------- 首页 Tab 切换（临时状态，刷新清空） ----------
  const currentHomeTab = ref('poi') // 'poi' | 'route' | 'multi' | 'layer'

  // ---------- 景点库：筛选分类 + 当前 hover（双向联动地图/卡片） ----------
  const poiFilterCategory = ref('all')   // 'all' | 'culture' | 'food' | 'nature' | 'halfday'
  const hoverPoiId = ref(null)           // 当前鼠标 hover 的 POI id（节流）

  // ---------- 多景点页右侧 Tab（临时状态，刷新清空） ----------
  const multiRightTab = ref('timeline') // 'list' | 'timeline' | 'journal'

  // ---------- 🔴 语音触发标记（App.vue handleIntent 设置，目标页消费后清空） ----------
  const voiceAutoPlan = ref(null)              // null | 'point' | 'multi'
  const voiceMultiPoiOrdered = ref(false)      // "先A再B" → 目标页 sortMode='manual'

  // 消费标记（一次性：读一次就清空）
  const consumeVoiceAutoPlan = () => { const v = voiceAutoPlan.value; voiceAutoPlan.value = null; return v }
  const consumeVoiceOrdered  = () => { const v = voiceMultiPoiOrdered.value; voiceMultiPoiOrdered.value = false; return v }

  // ---------- 持久化 watch ----------
  watch(isDebugMode,       v => localStorage.setItem(LS_KEYS.DEBUG,  JSON.stringify(v)))
  watch(isSelectPointMode, v => localStorage.setItem(LS_KEYS.SELECT, JSON.stringify(v)))
  watch(favPoiIds,         v => localStorage.setItem(LS_KEYS.FAV,   JSON.stringify(v)))
  watch(isSelectPointMode, v => { if (!v) { selectedStart.value = null; selectedEnd.value = null } })

  // ---------- Actions：开关 ----------
  const toggleDebug       = () => isDebugMode.value = !isDebugMode.value
  const toggleSelectPoint = () => isSelectPointMode.value = !isSelectPointMode.value

  // ---------- Actions：起终点 ----------
  const setSelectedStart = p => selectedStart.value = p  // 完整 POI 对象 {name, lon, lat}
  const setSelectedEnd   = p => selectedEnd.value   = p
  const clearEndpoints   = () => { selectedStart.value = null; selectedEnd.value = null }

  // ---------- Actions：多景点 ----------
  const addMultiPoi = p => { if (!multiPoiList.value.find(x => x.id === p.id)) multiPoiList.value.push({ stayMinutes: 30, ...p }) }
  const removeMultiPoi = id => { multiPoiList.value = multiPoiList.value.filter(p => p.id !== id) }
  const updateMultiPoiStay = (id, minutes) => {
    const p = multiPoiList.value.find(x => x.id === id); if (p) p.stayMinutes = minutes
  }
  const clearMultiPoi = () => { multiPoiList.value = [] }

  // ---------- Actions：封闭道路 ----------
  const setBlockedSegment = id => { blockedSegmentId.value = id }
  const clearBlockedSegment = () => { blockedSegmentId.value = null }

  // ---------- Actions：方案切换 ----------
  const setCurrentScheme = id => { currentSchemeId.value = id }
  const clearCurrentScheme = () => { currentSchemeId.value = null }

  // ---------- Actions：首页 Tab ----------
  const setCurrentHomeTab = tab => { if (['poi','route','multi','layer'].includes(tab)) currentHomeTab.value = tab }

  // ---------- Actions：收藏 POI ----------
  const toggleFavPoi = id => {
    const arr = favPoiIds.value
    const i = arr.indexOf(id)
    if (i >= 0) arr.splice(i, 1)
    else arr.push(id)
  }
  const isFavPoi = id => favPoiIds.value.includes(id)

  // ---------- Actions：景点库筛选 / hover ----------
  const setPoiFilter = c => { poiFilterCategory.value = c }
  const setHoverPoi = id => { hoverPoiId.value = id }

  // ---------- Actions：多景点页右侧 Tab ----------
  const setMultiRightTab = t => { if (['list','timeline','journal'].includes(t)) multiRightTab.value = t }

  // ---------- Helpers ----------
  const shouldPickEndpoint = () => isSelectPointMode.value
  const hasBothEndpoints   = () => !!(selectedStart.value && selectedEnd.value)
  const getBlockedSegment  = () => blockedSegments.value.find(s => s.segmentId === blockedSegmentId.value) || null
  const getMultiPoiCoords  = () => multiPoiList.value.map(p => [p.lon, p.lat])

  return {
    isDebugMode, isSelectPointMode,
    selectedStart, selectedEnd,
    multiPoiList,
    globalPois, setGlobalPois,
    blockedSegmentId, blockedSegments,
    currentSchemeId, currentHomeTab, favPoiIds, poiFilterCategory, hoverPoiId, multiRightTab,
    voiceAutoPlan, voiceMultiPoiOrdered,
    toggleDebug, toggleSelectPoint,
    setSelectedStart, setSelectedEnd, clearEndpoints,
    addMultiPoi, removeMultiPoi, updateMultiPoiStay, clearMultiPoi,
    setBlockedSegment, clearBlockedSegment, getBlockedSegment,
    setCurrentScheme, clearCurrentScheme, setCurrentHomeTab,
    toggleFavPoi, isFavPoi, setPoiFilter, setHoverPoi, setMultiRightTab,
    consumeVoiceAutoPlan, consumeVoiceOrdered,
    shouldPickEndpoint, hasBothEndpoints, getMultiPoiCoords
  }
})