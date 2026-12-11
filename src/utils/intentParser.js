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
  if (Array.isArray(poiList) && poiList.length > 0) {
    _poiList = poiList
  }
}

/** 获取 POI 列表 */
export function getPoiList() {
  return _poiList
}

// ========== POI 别名表 ==========
// 只放「俗称与正式名称差异很大」的高频叫法，不追求覆盖全部 216 个
// 通用模糊匹配由 searchPois() 统一兜底
const POI_ALIAS = {
  '熊猫基地': '成都大熊猫繁育研究基地',
  '大熊猫基地': '成都大熊猫繁育研究基地',
  '锦里': '锦里古街',
  '宽窄': '宽窄巷子',
  '武侯祠': '武侯祠博物馆',
  '杜甫草堂': '杜甫草堂博物馆',
  '草堂': '杜甫草堂博物馆',
  '春熙路': '春熙路商圈',
  '太古里': '太古里方所',
  '方所': '太古里方所',
  '九眼桥': '合江亭',
}

/**
 * 通用 POI 模糊搜索（页面搜索框 + 语音/文字意图共用）
 * @param {string} keyword 关键词
 * @param {number} [limit=20] 返回条数上限
 * @returns {Array<{poi: object, score: number}>} 按得分降序的带分数数组
 */
export function searchPois(keyword, limit = 20) {
  if (!keyword || typeof keyword !== 'string') return []

  // 🔵 Step 1: 过滤空白和全部标点（包括关键分隔符，matchPoi 内部彻底清洗）
  const kw = keyword.trim().replace(/[\s\/\\\(\)（）\[\]【】,，。.、;：；!?！？~～·—→]+/g, '')
  if (!kw) return []

  // 🔵 Step 2: 准备搜索关键词列表 —— 原名 + 别名映射名（不替换！两轮独立搜）
  const kwLower = kw.toLowerCase()
  const searchTerms = [kwLower]                                    // 永远用原名搜
  const aliasRealName = POI_ALIAS[kw]                               // 别名映射名（如果有）
  if (aliasRealName && aliasRealName !== kw) {
    searchTerms.push(aliasRealName.toLowerCase())                    // 额外加别名真名
  }

  // 🔵 Step 3: 正向打分 —— 遍历每个 POI
  const scored = []
  const seenIds = new Set()

  for (const p of _poiList) {
    if (!p?.name || seenIds.has(p.id)) continue
    const nameL = (p.name || '').toLowerCase()
    const typeL = (p.type || p.category || '').toLowerCase()
    const descL = (p.description || '').toLowerCase()
    let bestScore = 0

    // === 对每个搜索词（原名 + 别名真名）分别打分，取最高 ===
    for (const term of searchTerms) {
      let score = 0

      // 🥇 完全匹配（100）
      if (nameL === term) {
        score = 100
      // 🥈 开头匹配（80）
      } else if (nameL.startsWith(term)) {
        score = 80
      // 🥉 内部包含（按关键词占名称比重）
      } else if (nameL.includes(term)) {
        score = Math.max(30, Math.round(50 * (term.length / Math.max(nameL.length, 1))))
      }

      // 类型匹配加分（少量）
      if (score > 0 && typeL && typeL.includes(term)) score += 15

      // 🎯 碎片兜底：关键词所有中文字都命中 name（不要求连续）
      if (score === 0) {
        const chars = [...new Set(term.split('').filter(c => /[\u4e00-\u9fa5]/.test(c)))]
        if (chars.length >= 2) {
          const hitChars = chars.filter(c => nameL.includes(c)).length
          if (hitChars === chars.length) score = 25
        }
      }

      // 描述兜底（最低分）
      if (score === 0 && descL && descL.includes(term)) score = 5

      bestScore = Math.max(bestScore, score)
    }

    // === 反向别名加分: POI 名在别名表的真名里，且用户输入命中了对应的别名 key ===
    if (bestScore === 0 || bestScore < 90) {
      for (const [alias, real] of Object.entries(POI_ALIAS)) {
        const realL = real.toLowerCase()
        const aliasL = alias.toLowerCase()
        // POI 名 === 某个别名的真名 且 (原名包含别名 or 别名包含原名)
        if (nameL === realL && (kwLower.includes(aliasL) || aliasL.includes(kwLower))) {
          bestScore = Math.max(bestScore, kwLower === aliasL ? 95 : 85)
          break
        }
      }
    }

    if (bestScore > 0) {
      scored.push({ poi: p, score: bestScore })
      seenIds.add(p.id)
    }
  }

  // 🔵 Step 4: 降序，取 Top N
  scored.sort((a, b) => b.score - a.score)
  return scored.slice(0, limit)
}

/** 根据名称（或别名）匹配单一 POI —— 内部调 searchPois 取第一名 */
export function matchPoi(name) {
  if (!name) return null
  const results = searchPois(name, 1)
  if (results.length > 0) {
    const best = results[0]
    console.log('[matchPoi] ✅', JSON.stringify(name), '→', best.poi.name, `(得分 ${best.score})`)
    return best.poi
  }
  console.warn('[matchPoi] ❌ 未找到:', JSON.stringify(name), '| POI 池:', _poiList.length)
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
  // 🆕 分步清洗（兼容所有浏览器，不用 ES2024 嵌套字符类）
  // 第一步：删所有空白
  t = t.replace(/[\s]+/g, '')
  // 第二步：只保留 字母 + 数字 + 关键分隔符（，、, — →），其余标点全删
  // 这些关键分隔符是 multi-poi 顿号拆 和 plan-route →/— 连接的锚点
  t = t.replace(/[^\p{L}\p{N}，、,—→]+/gu, '')
  ASR_FIXES.sort((a, b) => b[0].length - a[0].length)
  for (const [w, r] of ASR_FIXES) { if (t.includes(w)) t = t.split(w).join(r) }
  for (const noise of ASR_NOISE) { if (t.endsWith(noise)) t = t.slice(0, -noise.length) }
  return t
}

// ========== 意图正则 ==========
// 🎯 语义优先级：
//   plan-route > multi-poi（互斥）
//   clear-route / layer-control / map-control（独立图层/操作，互不冲突）
//   time-budget / travel-mode（属性类，可与大意图共存）
const INTENT_PATTERNS = [
  { name: 'plan-route', extract: extractPlanRoute },
  { name: 'multi-poi',  extract: extractMultiPoi },
  { name: 'clear-route',
    patterns: [
      // 动词在前: "清除路线" / "清空路线" / "删掉路线" / "取消路线"
      { re: /(清除|清空|删除|删掉|移除|取消|撤掉|去掉).{0,4}(路线|路径|轨迹|陆县|路现|线路)/i },
      // 宾语倒装: "路线清除" / "路线清空" / "路线取消"
      { re: /^(路线|路径|轨迹|线路).{0,2}(清除|清空|删除|删掉|移除|取消|撤掉|去掉)/i },
    ],
  },
  {
    name: 'layer-control',
    patterns: [
      // ⚠️ 顺序关键！长词放前面 —— 否则 "地铁站点" 会被 "地铁" 误匹配

      // 1️⃣ 地铁站点（最具体）
      { re: /(打开|开启|显示).{0,6}(地铁站点|地铁站)/i, slot: { target: 'metro-station', action: 'on' } },
      { re: /(关闭|隐藏).{0,6}(地铁站点|地铁站)/i, slot: { target: 'metro-station', action: 'off' } },

      // 2️⃣ 地铁线路（含站点）—— 只匹配 "地铁线路" / "地铁线" / 单独 "地铁"
      //   用 (?<!站点) 负向后顾：如果后面紧跟 "站点"，不算这条
      { re: /(打开|开启|显示).{0,6}(地铁线路|地铁线|地铁)(?!站点)/i, slot: { target: 'metro', action: 'on' } },
      { re: /(关闭|隐藏).{0,6}(地铁线路|地铁线|地铁)(?!站点)/i, slot: { target: 'metro', action: 'off' } },

      // 3️⃣ 景点点位（先匹配 "景点点位"，再匹配单独 "景点"）
      { re: /(打开|开启|显示).{0,6}(景点点位|景点|poi|兴趣点|点位|POI)/i, slot: { target: 'poi', action: 'on' } },
      { re: /(关闭|隐藏).{0,6}(景点点位|景点|poi|兴趣点|点位|POI)/i, slot: { target: 'poi', action: 'off' } },

      // 4️⃣ 步行路网
      { re: /(打开|开启|显示).{0,6}(步行路网|步行路径|步道|步行线)/i, slot: { target: 'walk', action: 'on' } },
      { re: /(关闭|隐藏).{0,6}(步行路网|步行路径|步道|步行线)/i, slot: { target: 'walk', action: 'off' } },

      // 5️⃣ POI 交互层
      { re: /(打开|开启|显示).{0,6}(poi交互层|交互层|弹窗层|交互)/i, slot: { target: 'poi-interact', action: 'on' } },
      { re: /(关闭|隐藏).{0,6}(poi交互层|交互层|弹窗层|交互)/i, slot: { target: 'poi-interact', action: 'off' } },

      // 6️⃣ 全部图层
      { re: /(关闭|隐藏).{0,4}所有.{0,4}图层/i, slot: { target: 'all', action: 'off' } },
    ],
  },
  {
    name: 'map-control',
    patterns: [
      { re: /地图.{0,4}(复位|重置|还原|回到|复方)/i, slot: { action: 'reset' } },
      { re: /(回到|返回).{0,4}(成都|市中心)/i, slot: { action: 'reset' } },
    ],
  },
  { name: 'time-budget', extract: extractTimeBudget },
  {
    name: 'travel-mode',
    patterns: [
      // 🆕 用负向前瞻排除「打开/关闭/显示/隐藏」开头的句子 —— 那是 layer-control 的活
      { re: /^(?!.*(打开|开启|关闭|隐藏|显示)).*?(坐地铁|乘地铁|乘公共交通)/i, slot: { mode: 'metro' } },
      { re: /^(?!.*(打开|开启|关闭|隐藏|显示)).*?(步行|走路|徒步|公交)/i, slot: { mode: 'walk' } },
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
// 🎯 拆分优先级：顿号/逗号/—/→ 标点 > 先/再/然后 顺序词 > 按和/与/还有 连词
function extractMultiPoi(text) {
  // 🆕 Step 1: 先按关键标点拆（normalizeText 保留了 ，、,—→）
  let segments = text
    .split(/[、,，—→\s和与及还有以及\/]+/)
    .map(s => s.trim())
    .filter(s => s.length > 0)

  // 🆕 Step 2: 再用顺序词对每段二次拆分 "先A再B然后C"
  let ordered = false
  if (segments.some(s => /先|再|然后|接着|之后|最后|第一|第二|第三|首先|其次/i.test(s))) {
    ordered = true
    const expanded = []
    for (const seg of segments) {
      const sub = seg.split(/先|再|然后|接着|之后|最后|第一|第二|第三|首先|其次/i)
        .map(s => s.trim())
        .filter(s => s.length > 0)
      expanded.push(...sub)
    }
    segments = expanded
  }

  // 🆕 Step 3: 每个片段单独调 matchPoi（内部自己清洗 + 模糊匹配）
  const results = []
  for (const seg of segments) {
    const poi = matchPoi(seg)
    if (poi && !results.find(r => r.id === poi.id)) results.push(poi)
  }

  // 🆕 Step 4: 兜底（标点/顺序词都没拆出来？对整段尝试 matchPoi）
  if (results.length === 0) {
    const poi = matchPoi(text.replace(/[、,，—→\s和与及还有以及]+/g, ''))
    if (poi) results.push(poi)
  }

  if (results.length >= 1) {
    return { pois: results, ordered }
  }
  return null
}

// ========== 主入口：多意图解析 ==========
// 🎯 语义优先级：plan-route > multi-poi（互斥）；其余 time-budget / layer-control / map-control / travel-mode 可共存
export function parseIntents(text) {
  if (!text || typeof text !== 'string') return []
  const raw = text.trim()
  if (!raw) return []
  const t = normalizeText(raw)
  console.log('[意图解析] 📥 原始:', JSON.stringify(raw), '→ 归一化:', JSON.stringify(t))

  const results = []
  const seen = new Set()
  let planRouteHit = false   // 🆕 标记 plan-route 是否已命中

  for (const rule of INTENT_PATTERNS) {
    // 🆕 plan-route 优先：已命中则跳过 multi-poi
    if (planRouteHit && rule.name === 'multi-poi') continue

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
      // 🆕 plan-route 命中后标记，阻止后续 multi-poi
      if (rule.name === 'plan-route') planRouteHit = true
      const result = { intent: rule.name, slots: slot, raw: t }
      results.push(result)
      console.log('[意图解析] ✅', rule.name, slot)
    }
  }

  if (results.length === 0) console.warn('[意图解析] ❌ 无法识别:', t)
  return results
}