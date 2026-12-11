/**
 * 语音统一封装
 * TTS：Web Speech API 本地合成（全浏览器支持）
 * ASR：MediaRecorder 录音 → 后端代理腾讯云（国内通用 ⭐ 优先）
 *      fallback: webkitSpeechRecognition（Chrome 翻墙能用）
 */

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:5000').replace(/\/$/, '')

// ========== 浏览器能力探测 ==========
export const hasTTS = () => typeof window !== 'undefined' && 'speechSynthesis' in window
export const hasMediaRecorder = () => {
  if (typeof window === 'undefined') return false
  return 'MediaRecorder' in window && !!navigator.mediaDevices?.getUserMedia
}
export const hasNativeASR = () => {
  if (typeof window === 'undefined') return false
  return 'webkitSpeechRecognition' in window || 'SpeechRecognition' in window
}
export const hasASR = () => hasMediaRecorder() || hasNativeASR()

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
/**
 * 启动语音识别
 * 策略：MediaRecorder + FunASR 离线后端 ⭐ 优先（不受网络影响，支持长语音）
 *       → 兜底 webkitSpeechRecognition（Chrome/Edge 内置，国内可能网络错误）
 *       → 最后唤起文本输入框
 * @param {Object} opts
 * @param {Function} opts.onPartial  临时字幕
 * @param {Function} opts.onFinal    最终文字
 * @param {Function} opts.onStatus   状态提示文字
 * @param {Function} opts.onError    错误（code）
 * @param {Function} opts.onFallbackToText 原生不可用时回调，唤起文本输入
 */
export function startListen(opts) {
  if (_ttsSpeaking) return { ok: false, reason: '正在播报' }
  if (_asrListening) return { ok: false, reason: '已经在收音中' }

  // ⭐ 1. MediaRecorder + FunASR 离线后端（最稳，长语音支持好）
  if (hasMediaRecorder()) {
    console.log('[ASR] 🎙️ 走【MediaRecorder + FunASR 离线后端】通道')
    return _startBackend(opts)
  }

  // 2. 浏览器原生（Chrome/Edge 内置，国内可能因为网络失败）
  if (hasNativeASR()) {
    console.log('[ASR] 🎙️ 走【原生 webkitSpeechRecognition】通道')
    return _startNative(opts, false)
  }

  // 3. 最后兜底：文本输入
  console.warn('[ASR] 🔴 无可用语音能力，走【文本输入】通道')
  opts.onStatus?.('⚠️ 浏览器不支持语音识别，请直接输入文字')
  opts.onFallbackToText?.()
  return { ok: false, reason: 'no_asr' }
}

// ======= 引擎 1：MediaRecorder + FunASR 离线后端 ⭐ 默认 =======
let _mr = null, _stream = null, _chunks = []
let _recTimer = null, _recStart = 0, _secTicker = null

function _startBackend({ onPartial, onFinal, onStatus, onError, onFallbackToText }, autoFallback = false) {
  _asrListening = true
  _chunks = []
  _recStart = Date.now()
  onStatus?.('🎙️ 开始录音…（最长 30 秒，说完点小熊猫停止）')

  navigator.mediaDevices.getUserMedia({ audio: true })
    .then(stream => {
      _stream = stream
      // ⭐ 诊断：检查 track 是否真正活跃
      const tracks = stream.getAudioTracks()
      console.log('[ASR] 🎤 音频 tracks:', tracks.length, tracks.map(t => ({ enabled: t.enabled, readyState: t.readyState, label: t.label })))
      if (tracks.length === 0 || tracks.every(t => !t.enabled || t.readyState !== 'live')) {
        console.warn('[ASR] ⚠️ 音频 track 不可用，录音可能失败！')
      }

      // ⭐ 选择 mimeType：优先简单的 audio/webm（Edge/Chrome 兼容性最好）
      let mime = 'audio/webm'
      // 顺序调整：先试 audio/webm（无 codec 限制），再试 opus
      for (const c of ['audio/webm', 'audio/webm;codecs=opus', 'audio/webm;codecs=vp8', 'audio/ogg;codecs=opus']) {
        if (MediaRecorder.isTypeSupported?.(c)) { mime = c; break }
      }
      console.log('[ASR Backend] mime:', mime)
      _mr = new MediaRecorder(stream, { mimeType: mime })

      // ⭐ dataavailable 加诊断日志
      _mr.ondataavailable = (e) => {
        if (e.data?.size > 0) {
          _chunks.push(e.data)
          console.log('[ASR] 📦 chunk +', e.data.size, 'B  (total chunks:', _chunks.length, ', total bytes:', _chunks.reduce((s, c) => s + c.size, 0), ')')
        }
      }
      _mr.onstop = async () => { await _finalizeBackend({ onPartial, onFinal, onStatus, onError, onFallbackToText }) }
      _mr.onerror = (e) => {
        console.error('[ASR] MediaRecorder 错误:', e)
        _cleanup(); _asrListening = false
        onError?.('record_error')
        _tryFallbackToText({ onStatus, onError, onFallbackToText }, '⚠️ 录音出错，请改为文字输入')
      }

      _mr.start(1000)
      let sec = 0
      _secTicker = setInterval(() => { sec++; onPartial?.(`🎤 ${sec}s…`) }, 1000)
      _recTimer = setTimeout(() => {
        if (_mr?.state === 'recording') { onStatus?.('⏰ 30 秒到'); _mr.stop() }
      }, 30000)
    })
    .catch(err => {
      console.error('[ASR] 麦克风权限:', err)
      _asrListening = false; onError?.('no_permission')
      onStatus?.('⚠️ 无法访问麦克风')
    })
  return { ok: true }
}

async function _finalizeBackend({ onPartial, onFinal, onStatus, onError, onFallbackToText }) {
  clearTimeout(_recTimer); clearInterval(_secTicker)
  const t = (Date.now() - _recStart) / 1000

  // ⭐ 诊断：录音数据量
  const totalBytes = _chunks.reduce((s, c) => s + c.size, 0)
  console.log('[ASR FunASR] 🎙️ 录音', t.toFixed(1), 's | chunks:', _chunks.length, '| total:', totalBytes, 'B')

  if (t < 0.5) { _tryFallbackToText({ onStatus, onError, onFallbackToText }, '⚠️ 录音时间太短，请改为文字输入'); return }

  // ⭐ 关键：如果录音数据量异常小（< 10KB），说明没录到有效音频
  if (totalBytes < 10240) {
    console.warn('[ASR FunASR] ⚠️ 录音数据量异常小（< 10KB），可能没录到有效音频')
    _cleanup(); _asrListening = false
    _tryFallbackToText({ onStatus, onError, onFallbackToText }, '⚠️ 没录到有效声音，请靠近麦克风或改为文字输入')
    return
  }

  onPartial?.('⏳ 离线识别中…'); onStatus?.('⏳ 上传 FunASR…')
  const blob = new Blob(_chunks, { type: _mr?.mimeType || 'audio/webm' })
  _cleanup(); _asrListening = false

  try {
    const form = new FormData()
    form.append('audio', blob, 'rec.webm')
    const resp = await fetch(`${API_BASE}/api/asr/transcribe`, { method: 'POST', body: form })
    const data = await resp.json()
    console.log('[ASR FunASR] 后端返回:', resp.status, data)
    onStatus?.('')

    // FunASR 返回格式：{code, text, msg?}
    if (data.code === 200 && data.text) {
      const text = data.text.trim()
      console.log('[ASR FunASR] ✅ 离线识别成功:', text)
      onFinal?.(text)
    } else if (data.code === 201) {
      console.warn('[ASR FunASR] 没识别到有效文字')
      onError?.('empty_result')
      _tryFallbackToText({ onStatus, onError, onFallbackToText }, '⚠️ 没听清，改为文字输入吧')
    } else if (data.code === 503) {
      // 模型还在加载中（首次启动 Flask 需要等 ~30-60s）
      console.warn('[ASR FunASR] ⏳ 模型加载中，请稍后再试')
      onStatus?.('⚠️ FunASR 模型加载中，稍等几秒再试…')
      onError?.('model_loading')
      _tryFallbackToText({ onStatus, onError, onFallbackToText }, '⚠️ FunASR 模型首次加载中（~30s），先改为文字输入')
    } else {
      console.warn('[ASR FunASR] ❌', data.msg || '识别失败', '(HTTP', resp.status, ')')
      onError?.('transcribe_fail')
      _tryFallbackToText({ onStatus, onError, onFallbackToText }, `⚠️ ${data.msg || '离线识别失败'}，改为文字输入`)
    }
  } catch (e) {
    console.error('[ASR FunASR] ❌ 上传/后端异常:', e)
    onError?.('upload_fail')
    _tryFallbackToText({ onStatus, onError, onFallbackToText }, '⚠️ 后端连接失败，请改为文字输入')
  }
}

function _cleanup() {
  clearTimeout(_recTimer); clearInterval(_secTicker)
  if (_stream) { _stream.getTracks().forEach(t => t.stop()); _stream = null }
  _mr = null; _chunks = []
}

// ======= 引擎 2：原生 webkitSpeechRecognition（Chrome/Edge 内置） =======
function _startNative(opts, fallbackToBackend = true) {
  const { onPartial, onFinal, onStatus, onError, onFallbackToText } = opts
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition
  const rec = new SR()
  rec.lang = 'zh-CN'; rec.interimResults = true; rec.continuous = true; rec.maxAlternatives = 1
  _recognitionInstance = rec; _asrListening = true
  onStatus?.('🎙️ 请说话…')
  let finalText = '', dispatched = false

  const force = setTimeout(() => { if (_asrListening && !dispatched) try { rec.stop() } catch (_) {} }, 10000)
  rec.onresult = (e) => {
    let interim = ''
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i]
      if (r.isFinal) finalText += r[0].transcript || ''
      else interim += r[0].transcript
    }
    onPartial?.(finalText + interim)
  }
  rec.onerror = (e) => {
    console.warn('[ASR Native] ❌ error:', e.error)
    _asrListening = false; _recognitionInstance = null
    clearTimeout(force)

    onError?.(e.error)
    // 🔁 原生不work → 切 FunASR 离线后端（如果可用）
    if (fallbackToBackend && hasMediaRecorder() && e.error !== 'no-speech' && e.error !== 'aborted') {
      console.warn('[ASR Native] 🔁 切 MediaRecorder + FunASR 离线后端…')
      onStatus?.('⚠️ 原生识别不可用，切离线识别…')
      setTimeout(() => _startBackend(opts), 400)
      return
    }
    // 最后兜底
    if (e.error !== 'no-speech' && e.error !== 'aborted') {
      _tryFallbackToText(opts, `⚠️ 语音识别出错（${e.error}），请改为文字输入`)
    }
  }
  rec.onend = () => {
    clearTimeout(force)
    _asrListening = false; _recognitionInstance = null; onStatus?.('')
    if (dispatched) return
    const text = finalText.trim()
    if (!text) return
    dispatched = true
    console.log('[ASR Native] ✅ 识别成功:', text)
    onFinal?.(text)
  }
  try { rec.start() } catch (err) {
    console.warn('[ASR Native] start() 抛异常:', err.message)
    _asrListening = false
    if (fallbackToBackend && hasMediaRecorder()) {
      console.log('[ASR] 🔁 切 MediaRecorder + FunASR 离线后端…')
      return _startBackend(opts)
    }
    _tryFallbackToText(opts, '⚠️ 语音启动失败，请改为文字输入')
    return { ok: false, reason: err.message }
  }
  return { ok: true }
}

export function stopListen() {
  if (_mr?.state === 'recording') {
    _mr.stop()
    // ⭐ 不能同步调 _cleanup()！会立刻清 _chunks，而 MediaRecorder.onstop 还没触发
    // _finalizeBackend 里会调 _cleanup()，让它来收尾
    return
  }
  // MediaRecorder 不在录（可能没启动或已经停了），直接清理
  _cleanup()
  if (_recognitionInstance) { try { _recognitionInstance.stop() } catch (_) {}; _recognitionInstance = null }
  _asrListening = false
}

export function isListening() { return _asrListening }

/** 根据原始文本匹配指令（已废弃，保留空壳避免外部 import 报错） */
// 🔴 旧兼容层已删除，新路径走 parseIntents

// ========== 🆕 统一 Fallback + 文本输入入口 ==========

/** 所有语音通道都挂时：打警告 + 提示文字 + 唤起文本输入 */
function _tryFallbackToText({ onStatus, onError, onFallbackToText }, statusMsg) {
  console.warn('[ASR] 🔴 所有语音通道不可用，唤起文本输入')
  onStatus?.(statusMsg)
  onFallbackToText?.()
}

/**
 * 公开方法：文本输入框走 onFinal → parseIntents → handleIntent 统一链路
 * App.vue 的文本输入 submit 时调这个即可
 * @param {string} text 用户输入的文字
 * @param {Object} opts 同 startListen 的 opts（onFinal 必传）
 */
export function submitTextCommand(text, { onFinal, onStatus } = {}) {
  const trimmed = (text || '').trim()
  if (!trimmed) return
  console.log('[ASR] 📝 文本输入通道:', JSON.stringify(trimmed))
  onStatus?.('')
  onFinal?.(trimmed)
}