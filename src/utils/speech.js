/**
 * Web Speech API 统一封装（TTS 播报 + ASR 识别）
 * 互斥保证：同一时间只存在一个语音实例（TTS 播报时禁止启动 ASR，反之亦然）
 * 单例模式：全局只有一个 speechSynthesis / SpeechRecognition 实例
 */

// ========== 浏览器能力探测 ==========
export const hasTTS = () => typeof window !== 'undefined' && 'speechSynthesis' in window
export const hasASR = () => typeof window !== 'undefined' && ('webkitSpeechRecognition' in window || 'SpeechRecognition' in window)

// ========== 内部互斥锁 ==========
let _ttsSpeaking = false
let _asrListening = false
let _recognitionInstance = null

// ========== 🎛️ 全局用户 TTS 设置（个性化 + localStorage 持久化） ==========
const TTS_SETTINGS_LS = 'travelmap:ttsSettings'
const DEFAULT_SETTINGS = { rate: 1.0, pitch: 1.0, volume: 1, voiceName: null, profile: 'custom' }

export function getTtsSettings() {
  try {
    const raw = localStorage.getItem(TTS_SETTINGS_LS)
    if (raw) return { ...DEFAULT_SETTINGS, ...JSON.parse(raw) }
  } catch {}
  return { ...DEFAULT_SETTINGS }
}
export function saveTtsSettings(s) {
  try { localStorage.setItem(TTS_SETTINGS_LS, JSON.stringify(s)) } catch {}
}

// ========== 🔴 语音列表缓存（解决 Chrome 异步加载问题） ==========
// Chrome 里 speechSynthesis.getVoices() 首次调用返回 []，必须等 voiceschanged 事件
let _voicesCache = []
function _warmupVoices() {
  if (!hasTTS()) return
  _voicesCache = window.speechSynthesis.getVoices()
  if (!_voicesCache.length) {
    window.speechSynthesis.addEventListener('voiceschanged', () => {
      _voicesCache = window.speechSynthesis.getVoices()
    }, { once: true })
  }
}
_warmupVoices()   // 模块加载时就启动预热

/** 调试工具：列出当前浏览器所有可用中文语音（DevTools 控制台跑一下） */
export function listVoices() {
  const voices = _voicesCache.length ? _voicesCache : (hasTTS() ? window.speechSynthesis.getVoices() : [])
  const zh = voices.filter(v => v.lang?.toLowerCase().startsWith('zh'))
  console.log('[TTS] 中文语音列表:', zh.length, '种')
  zh.forEach((v, i) => console.log(`  ${i + 1}. "${v.name}"  [${v.lang}]`))
  return zh
}

// ========== TTS：播报 / 停止 ==========
/**
 * 语音音效预设 — 自然范围版
 * Web Speech API 硬限制：浏览器本地合成引擎，调再多也是"机器感"
 * 真实 AI 语音请换 Edge（Windows Azure Neural TTS）或接云端 TTS API
 * —— 调参数能做的：让它"没那么假"、听着舒服点
 */
export const TTS_PROFILES = {
  // 景点讲解：慢 + 甜 + 温柔，听着像导游在耳边说话
  poi:      { rate: 0.75, pitch: 1.25, volume: 1, voiceHint: 'female_warm' },
  // 指令反馈：快 + 平，确认感强，利落不拖沓
  feedback: { rate: 1.25, pitch: 0.95, volume: 1, voiceHint: 'female' },
  // 路线旁白：最慢 + 最低沉，像导航大叔
  narration:{ rate: 0.7,  pitch: 0.8,  volume: 1, voiceHint: 'male' },
  // 兜底
  default:  { rate: 1.0,  pitch: 1.0,  volume: 1, voiceHint: 'female' },
}

/**
 * 朗读文本（中文）
 * @param {string} text
 * @param {{ onEnd?: Function, onError?: Function }} cb
 * @param {{ profile?: keyof typeof TTS_PROFILES, rate?: number, pitch?: number, volume?: number, voiceName?: string }} opts
 *   profile — 预设风格名（poi/feedback/narration/default）
 *   rate/pitch/volume/voiceName — 显式传了会覆盖 profile 的值
 * @returns {{ ok: boolean, reason?: string }} 启动结果
 */
export function speak(text, cb = {}, opts = {}) {
  if (!hasTTS()) return { ok: false, reason: 'TTS 不支持' }
  if (_asrListening) { stopListen() }
  window.speechSynthesis.cancel()

  // 合并优先级（从低到高）：
  // 1. profile 默认值 → 2. localStorage 用户全局设置 → 3. opts 显式值覆盖
  const profile = TTS_PROFILES[opts.profile] || TTS_PROFILES.default
  const userS   = getTtsSettings()
  const cfg = {
    ...profile,
    // 用户设置覆盖 profile（但 profile 里的 voiceHint 保留用于自动选声）
    rate:    userS.rate,
    pitch:   userS.pitch,
    volume:  userS.volume,
    voiceName: userS.voiceName || null,
    ...opts,
  }

  const utter = new SpeechSynthesisUtterance(text)
  utter.lang   = 'zh-CN'
  utter.rate   = clamp(cfg.rate, 0.1, 10)
  utter.pitch  = clamp(cfg.pitch, 0, 2)
  utter.volume = clamp(cfg.volume, 0, 1)

  utter.onstart = () => { _ttsSpeaking = true }
  utter.onend   = () => { _ttsSpeaking = false; cb.onEnd?.() }
  utter.onerror  = (e) => { _ttsSpeaking = false; cb.onError?.(e) }

  utter.voice = pickVoice(cfg.voiceName, cfg.voiceHint)

  window.speechSynthesis.speak(utter)
  return { ok: true }
}

/** 从缓存里挑选最合适的中文语音 */
function pickVoice(explicitName, hint = 'female') {
  // 🔴 用缓存，不再每次都 getVoices()
  let voices = _voicesCache.length ? _voicesCache : (hasTTS() ? window.speechSynthesis.getVoices() : [])
  if (!voices.length) {
    console.warn('[TTS] 语音列表为空，将使用浏览器默认语音。在 DevTools 控制台执行 listVoices() 查看可用语音')
    return null
  }
  const zhVoices = voices.filter(v => v.lang?.toLowerCase().startsWith('zh'))
  if (!zhVoices.length) {
    console.warn('[TTS] 无中文语音，将使用第一个可用语音')
    return voices[0] || null
  }

  // 1. 显式指定了具体语音名 → 精确匹配
  if (explicitName) {
    const exact = zhVoices.find(v => v.name === explicitName)
    if (exact) { console.log('[TTS] 命中指定语音:', explicitName); return exact }
  }

  // 2. 根据 hint 选最合适的中文语音
  let picked = null
  if (hint === 'female' || hint === 'female_warm') {
    picked = zhVoices.find(v => /晓晓|云希|晓伊|雅楠|晓梦|晓晨|玲玲|佳怡|晓涵|晓睿|云健|晓秋|female|woman|girl/i.test(v.name))
  } else if (hint === 'male') {
    picked = zhVoices.find(v => /云野|晓凯|晓宇|晓峰|云扬|云舟|male|man|boy/i.test(v.name))
  }
  if (!picked) picked = zhVoices[0]

  console.log('[TTS] 命中语音:', picked.name, 'lang:', picked.lang, '(hint:', hint + ')')
  return picked
}

function clamp(v, lo, hi) {
  const n = Number(v)
  if (Number.isNaN(n)) return lo
  return Math.max(lo, Math.min(hi, n))
}

export function stopSpeak() {
  if (hasTTS()) window.speechSynthesis.cancel()
  _ttsSpeaking = false
}

export function isSpeaking() { return _ttsSpeaking }

// ========== ASR：识别 / 停止 ==========
// 固定指令集（正则匹配）
const COMMAND_RULES = [
  { re: /打开.{0,4}(地铁|线路)|开启.{0,4}(地铁|线路)/i,   action: 'layer:metro:on'     },
  { re: /关闭.{0,4}(地铁|线路)|关闭.{0,4}地铁/i,          action: 'layer:metro:off'    },
  { re: /打开.{0,4}(poi|景点|兴趣点)|开启.{0,4}(poi|景点)/i, action: 'layer:poi:on'    },
  { re: /关闭.{0,4}(poi|景点|兴趣点)|关闭.{0,4}poi/i,     action: 'layer:poi:off'      },
  { re: /关闭.{0,4}所有.{0,4}图层|隐藏.{0,4}所有.{0,4}图层|全部.{0,4}关闭/i, action: 'layer:all:off' },
  { re: /清除.{0,4}路线|清空.{0,4}路线|删除.{0,4}路线/i,  action: 'route:clear'        },
  { re: /地图.{0,4}复位|地图.{0,4}重置|回到.{0,4}成都/i,  action: 'map:reset'          },
]

/**
 * 启动语音识别
 * @param {(text: string) => void} onPartial   实时中间结果
 * @param {(text: string) => void} onFinal     🆕 主回调：任何 final 文本都抛过来（推荐用这个）
 * @param {(action: string, rawText: string) => void} onMatched  兼容旧固定指令（兜底）
 * @param {(msg: string) => void} onStatus     状态回调（提示用户）
 * @returns {{ ok: boolean, reason?: string }}
 */
export function startListen({ onPartial, onFinal, onMatched, onStatus }) {
  if (!hasASR()) return { ok: false, reason: '仅 Chrome 支持' }
  if (_ttsSpeaking) return { ok: false, reason: '正在播报，请先停止' }
  if (_asrListening) return { ok: false, reason: '已经在收音中' }

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition
  const rec = new SR()
  rec.lang = 'zh-CN'
  rec.interimResults = true
  rec.continuous = false    // 🎯 关键！false = 说完安静后自动停，不自动重启
  rec.maxAlternatives = 1

  _recognitionInstance = rec
  _asrListening = true
  onStatus?.('🎙️ 请说话…（说完点麦克风停止）')

  let finalText = ''
  let hasDispatched = false
  let _manuallyStopped = false   // 🆕 手动停止标志

  // 🆕 最长 10 秒强制停止（防浏览器一直等）
  const forceStopTimer = setTimeout(() => {
    if (_asrListening && !hasDispatched) {
      console.log('[ASR] ⏰ 超时 10s，强制停止')
      _manuallyStopped = true
      try { rec.stop() } catch (_) {}
    }
  }, 10000)

  rec.onresult = (e) => {
    let interim = ''
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i]
      if (r.isFinal) {
        const seg = r[0].transcript || ''
        finalText += seg
        console.log('[ASR] 🎙️ Final段:', JSON.stringify(seg), '（累积:', JSON.stringify(finalText) + '）')
      } else {
        interim += r[0].transcript
      }
    }
    const live = finalText + interim
    onPartial?.(live)
  }

  rec.onerror = (e) => {
    _asrListening = false
    _recognitionInstance = null
    console.log('[ASR] ⚠️ onerror:', e.error)
    if (e.error === 'network') {
      const hint = '⚠️ 语音识别网络不通：Chrome/Edge 的语音识别依赖 Google 云端服务，国内网络无法直连。请开启代理/VPN 后重试，或改用手动输入命令模式。'
      console.error(hint)
      onStatus?.('⚠️ 语音识别网络不通，请用手动输入命令')
      return
    }
    if (e.error !== 'no-speech' && e.error !== 'aborted') {
      onStatus?.(`⚠️ 识别出错：${e.error}`)
    }
  }

  /** onend：不管是手动停、安静自动停、还是超时停，都在这里统一抛 */
  rec.onend = () => {
    clearTimeout(forceStopTimer)
    console.log('[ASR] 📍 onend, 手动停?', _manuallyStopped, 'finalText=', JSON.stringify(finalText))
    _asrListening = false
    _recognitionInstance = null
    onStatus?.('')

    if (hasDispatched) return
    const text = finalText.trim()
    if (!text) {
      console.log('[ASR] ⚠️ onend 但没有累积到任何文本')
      return
    }
    hasDispatched = true
    console.log('[ASR] 📤 ✅ 最终抛送:', JSON.stringify(text), _manuallyStopped ? '（手动停止）' : '（自动停止）')
    onFinal?.(text)
    const matched = matchCommand(text)
    if (matched) onMatched?.(matched, text)
  }

  try { rec.start() } catch (err) {
    _asrListening = false
    return { ok: false, reason: err.message }
  }
  return { ok: true }
}

export function stopListen() {
  if (_recognitionInstance) {
    _recognitionInstance._manuallyStopped = true  // 🆕 标记为手动停止
    try { _recognitionInstance.stop() } catch (_) {}
  }
  _asrListening = false
  _recognitionInstance = null
}

export function isListening() { return _asrListening }

/** 根据原始文本匹配指令 */
export function matchCommand(text) {
  if (!text) return null
  for (const rule of COMMAND_RULES) {
    if (rule.re.test(text)) return rule.action
  }
  return null
}

/** 指令 → 人类可读反馈文本（给 TTS 播报用） */
export function commandFeedback(action) {
  return ({
    'layer:metro:on':  '好的，已打开地铁图层',
    'layer:metro:off': '好的，已关闭地铁图层',
    'layer:poi:on':    '好的，已打开景点图层',
    'layer:poi:off':   '好的，已关闭景点图层',
    'layer:all:off':   '好的，所有图层已关闭',
    'route:clear':     '好的，路线已清除',
    'map:reset':       '好的，地图已复位到成都',
  })[action] || '抱歉，我没听清楚'
}