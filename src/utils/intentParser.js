/**
 * ============================================================
 * 【自然语言意图解析器 · NLU Lite】
 * 把游客的口语输入 → 结构化意图 + 槽位
 *
 * 示例：
 *   "从宽窄巷子到锦里"  → { intent: 'plan-route', slots: { start: poi, end: poi } }
 *   "去锦里、宽窄巷子、武侯祠" → { intent: 'multi-poi', slots: { pois: [...] } }
 *   "先去锦里，再去宽窄" → { intent: 'multi-poi', slots: { pois: [...], ordered: true } }
 *   "只有半天时间" → { intent: 'time-budget', slots: { minutes: 240 } }
 *   "打开地铁" → { intent: 'layer-control', slots: { target: 'metro', action: 'on' } }
 * ============================================================
 */

// 👇 需要在模块初始化时注入 POI 数据源，避免循环依赖
let _poiList = []

/**
 * 注入 POI 列表（启动时调一次）
 * @param {Array<{id, name, lon, lat, ...}>} list
 */
export function initIntentParser(poiList) {
  _poiList = poiList || []
}

/** 获取 POI 列表 */
export function getPoiList() {
  return _poiList
}

// ========== POI 模糊匹配 ==========
// 用户说"熊猫基地" → 实际 POI 名"大熊猫繁育研究基地"
const POI_ALIAS = {
  '熊猫基地': '大熊猫繁育研究基地',
  '大熊猫基地': '大熊猫繁育研究基地',
  '熊猫': '大熊猫繁育研究基地',
  '锦里': '锦里古街',
  '宽窄': '宽窄巷子',
  '武侯祠': '武侯祠博物馆',
  '杜甫草堂': '杜甫草堂博物馆',
  '草堂': '杜甫草堂博物馆',
  '春熙路': '春熙路商圈',
  '太古里': '太古里方所',
  '方所': '太古里方所',
  '合江亭': '合江亭',
  '九眼桥': '合江亭',   // 近似
}

/** 根据名称（或别名）匹配 POI */
export function matchPoi(name) {
  if (!name) return null
  const trimmed = name.trim()
  // 1. 完全匹配（含别名 → 真名）
  const realName = POI_ALIAS[trimmed] || trimmed
  let hit = _poiList.find(p => p.name === realName || p.name === trimmed)
  if (hit) return hit
  // 2. 包含匹配（用户说"熊猫基地"，POI 里"大熊猫繁育研究基地"包含"熊猫"）
  hit = _poiList.find(p => p.name.includes(trimmed) || trimmed.includes(p.name))
  if (hit) return hit
  // 3. 别名的反向包含
  for (const [alias, real] of Object.entries(POI_ALIAS)) {
    if (trimmed.includes(alias) || alias.includes(trimmed)) {
      hit = _poiList.find(p => p.name === real)
      if (hit) return hit
    }
  }
  return null
}

// ========== ASR 容错层 ==========
const ASR_FIXES = [
  ['复方喂', '复位'], ['复位喂', '复位'], ['付胃', '复位'], ['复胃', '复位'],
  ['清处', '清除'], ['清出', '清除'], ['陆县', '路线'], ['路现', '路线'],
  ['地贴', '地铁'], ['铁贴', '地铁'], ['關閉', '关闭'], ['打開', '打开'],
  ['關必', '关闭'], ['打凯', '打开'], ['從', '从'], ['到道', '到'],
  ['個', '个'], ['時', '时'], ['鐘頭', '钟头'],
]
const ASR_NOISE = ['最后影响', '最后一项', '最后一场', '嗯那', '啊那', '对吧']

function normalizeText(text) {
  let t = text.trim()
  t = t.replace(/[\s\p{P}]+/gu, '')
  ASR_FIXES.sort((a, b) => b[0].length - a[0].length)
  for (const [w, r] of ASR_FIXES) { if (t.includes(w)) t = t.split(w).join(r) }
  for (const noise of ASR_NOISE) { if (t.endsWith(noise)) t = t.slice(0, -noise.length) }
  return t
}

// ========== 意图正则 ==========
// 🎯 优先级：plan-route/multi-poi（大意图）→ 其余（小意图可共存）
const INTENT_PATTERNS = [
  { name: 'plan-route', extract: extractPlanRoute },
  { name: 'multi-poi',  extract: extractMultiPoi },
  { name: 'time-budget', extract: extractTimeBudget },
  {
    name: 'layer-control',
    patterns: [
      { re: /(打开|开启|显示).{0,6}(地铁|线路)/i, slot: { target: 'metro', action: 'on' } },
      { re: /(关闭|隐藏).{0,6}(地铁|线路)/i, slot: { target: 'metro', action: 'off' } },
      { re: /(打开|开启|显示).{0,6}(景点|poi|兴趣点|点位)/i, slot: { target: 'poi', action: 'on' } },
      { re: /(关闭|隐藏).{0,6}(景点|poi|兴趣点|点位)/i, slot: { target: 'poi', action: 'off' } },
      { re: /(关闭|隐藏).{0,4}所有.{0,4}图层/i, slot: { target: 'all', action: 'off' } },
    ],
  },
  {
    name: 'map-control',
    patterns: [
      { re: /地图.{0,4}(复位|重置|还原|回到|复方)/i, slot: { action: 'reset' } },
      { re: /(回到|返回).{0,4}(成都|市中心)/i, slot: { action: 'reset' } },
      { re: /(清除|清空|删除|移除).{0,4}(路线|路径|轨迹|陆县|路现)/i, slot: { action: 'clear-route' } },
    ],
  },
  {
    name: 'travel-mode',
    patterns: [
      { re: /(坐地铁|乘地铁|地铁)/i, slot: { mode: 'metro' } },
      { re: /(步行|走路|徒步|公交)/i, slot: { mode: 'walk' } },
    ],
  },
]

// ========== 提取函数 ==========

function extractTimeBudget(text) {
  // "半天" = 4h = 240min, "一天" = 10h, "2小时", "30分钟"
  const halfDay = /(半天|半日)/.test(text)
  const wholeDay = /(一天|整日|全天)/.test(text)
  const nHours = text.match(/(\d+)\s*(?:小时|钟头|个小时|h)/i)
  const nMins = text.match(/(\d+)\s*(?:分钟|分)/)
  if (nMins) return { minutes: parseInt(nMins[1]) }
  if (nHours) return { minutes: parseInt(nHours[1]) * 60 }
  if (halfDay) return { minutes: 240 }
  if (wholeDay) return { minutes: 600 }
  return null
}

/** 从文本中提取两个 POI 作为起终点 */
function extractPlanRoute(text) {
  // 🆕 先剥离出行模式干扰词和前缀，避免被当成 POI 名
  const cleaned = text.replace(/^(步行|走路|徒步|坐地铁|乘地铁|地铁|公交|开车|打车|我想|想去|想|要)/g, '').trim()

  // 🎯 优先用更精确的模式（包含"从"字，不易误匹配）
  const m1 = cleaned.match(/从(.+?)出发?(?:到|去|前往|走向|到达)(.+)/) ||
             cleaned.match(/^(.+?)到(.+)/) ||
             cleaned.match(/(.+?)—(.+)/) ||
             cleaned.match(/(.+?)→(.+)/)
  if (m1) {
    const startRaw = m1[1].trim().replace(/^(从|向|到)/, '').trim()
    const endRaw   = m1[2].trim()
    const start = matchPoi(startRaw)
    const end   = matchPoi(endRaw)
    console.log('[plan-route] 尝试:', JSON.stringify(startRaw), '→', JSON.stringify(endRaw), '匹配结果:', start?.name, '→', end?.name)
    if (start && end && start.id !== end.id) {
      return { start, end, ordered: true }
    }
  }
  return null
}

/** 提取多个 POI + 顺序 */
function extractMultiPoi(text) {
  // 步骤 1：尝试按顺序词拆分 "先A再B然后C"
  const orderedSplit = text.split(/先|再|然后|接着|之后|最后|第一|第二|第三|首先|其次|然后/i)
    .filter(s => s.trim().length > 0)

  // 步骤 2：在每段里找 POI
  let pois = []
  let ordered = orderedSplit.length > 1

  if (ordered) {
    for (const segment of orderedSplit) {
      const poi = extractOneOrManyPois(segment)
      pois.push(...poi)
    }
  } else {
    // 没顺序词 → 按分隔符拆分
    pois = extractOneOrManyPois(text)
  }

  // 去重（保留首次出现）
  const seen = new Set()
  pois = pois.filter(p => {
    if (seen.has(p.id)) return false
    seen.add(p.id)
    return true
  })

  if (pois.length >= 1) {
    return { pois, ordered }
  }
  return null
}

/** 在一段文本里找所有 POI */
function extractOneOrManyPois(text) {
  const results = []
  const cleaned = text.replace(/(成都|我|想去|想|要|去|逛|看看|参观|游玩)/g, '')
  // 尝试逐个 POI 名匹配
  for (const poi of _poiList) {
    if (cleaned.includes(poi.name)) {
      results.push(poi)
      continue
    }
    // 别名匹配
    for (const [alias, real] of Object.entries(POI_ALIAS)) {
      if (cleaned.includes(alias) && real === poi.name) {
        results.push(poi)
        break
      }
    }
  }
  return results
}

// ========== 主入口：多意图解析 ==========
export function parseIntents(text) {
  if (!text || typeof text !== 'string') return []
  const raw = text.trim()
  if (!raw) return []
  const t = normalizeText(raw)
  console.log('[意图解析] 📥 原始:', JSON.stringify(raw), '→ 归一化:', JSON.stringify(t))

  const results = []
  const seen = new Set()
  for (const rule of INTENT_PATTERNS) {
    let slot = null
    if (rule.patterns) {
      for (const p of rule.patterns) {
        if (p.re.test(t)) { slot = { ...p.slot }; break }
      }
    } else if (rule.extract) {
      slot = rule.extract(t)
    }
    if (slot && !seen.has(rule.name)) {
      seen.add(rule.name)
      const result = { intent: rule.name, slots: slot, raw: t }
      results.push(result)
      console.log('[意图解析] ✅', rule.name, slot)
    }
  }
  if (results.length === 0) console.warn('[意图解析] ❌ 无法识别:', t)
  return results
}

/** 兼容旧接口（单意图，返回第一个） */
export function parseIntent(text) {
  const arr = parseIntents(text)
  return arr.length > 0 ? arr[0] : null
}