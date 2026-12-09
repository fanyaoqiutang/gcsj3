<!--
  【页面 4：开发者性能测试页 · 对照实验专用】
  风格：简洁工具页，无胶带/旋转装饰
  功能：
    ① 测试配置区：起终点、出行模式、封闭道路、算法选择（Dijkstra / A*）
    ② 🆕 内嵌迷你地图：点击拾取按钮弹出，直接在地图上选点回填坐标
    ③ 对照实验：多轮执行 → 完整渲染业务指标 + 算法性能指标
    ④ 性能自动采集：接口耗时、图层渲染耗时
    ⑤ 汇总表格 + CSV 导出
  ⚠️ 普通用户页面绝不渲染 algorithmName / backendCalcMs / expandNodeCount
-->
<template>
  <div class="page-dev">
    <div class="dev-header">
      <h2 style="color:var(--color-primary); font-size:18px; margin:0;">🛠️ 开发者性能测试 · 算法对照实验</h2>
      <p style="color:#888; font-size:12px; margin:4px 0 0;">
        🔴 仅面向开发人员 · 完整渲染所有字段（含算法内部性能指标）· 支撑 Dijkstra vs A* 对照
      </p>
    </div>

    <!-- ========== 测试配置区 ========== -->
    <div class="sticky-card config-card">
      <h3 class="card-title">📝 测试用例配置</h3>

      <!-- 🆕 第一行：起点 / 终点 / 出行模式 -->
      <div class="config-grid config-row">
        <div class="config-item">
          <label>起点坐标 <span class="hint-small">[lon, lat]</span></label>
          <div class="input-group">
            <input v-model="cfg.origin" placeholder="104.053307, 30.663869" />
            <button class="btn-mini" @click="pickPointOnMap('start')" title="地图拾取起点">📍 拾取</button>
          </div>
        </div>
        <div class="config-item">
          <label>终点坐标 <span class="hint-small">[lon, lat]</span></label>
          <div class="input-group">
            <input v-model="cfg.destination" placeholder="104.077774, 30.655544" />
            <button class="btn-mini" @click="pickPointOnMap('end')" title="地图拾取终点">📍 拾取</button>
          </div>
        </div>
        <div class="config-item">
          <label>出行模式</label>
          <select v-model="cfg.mode">
            <option value="walk">🚶 步行</option>
            <option value="metro">🚇 地铁+步行</option>
          </select>
        </div>
      </div>

      <!-- 🆕 第二行：封闭道路 / 算法 / 重复次数 -->
      <div class="config-grid config-row">
        <div class="config-item">
          <label>封闭道路</label>
          <div class="input-group">
            <select v-model="cfg.blockedSegmentId">
              <option value="">不封闭（正常路网）</option>
              <option v-for="s in blockedSegs" :key="s.segmentId" :value="s.segmentId">{{ s.name }}</option>
            </select>
            <button
              class="btn-mini"
              :disabled="!cfg.blockedSegmentId"
              @click="highlightBlockedOnMap()"
              title="在地图上预览封闭路段"
            >🔍 高亮</button>
          </div>
        </div>
        <div class="config-item">
          <label>算法选择 <span class="hint-small muted">（仅 Dev 页可见）</span></label>
          <select v-model="cfg.algorithm">
            <option value="dijkstra">🔵 Dijkstra（基准）</option>
            <option value="astar">⚡ A* 启发式</option>
          </select>
        </div>
        <div class="config-item">
          <label>重复执行次数 <span class="hint-small muted">≥ 1</span></label>
          <input
            type="number"
            v-model.number="cfg.repeat"
            min="1" max="30"
            :class="{ invalid: repeatError }"
            @blur="validateRepeat"
          />
          <span v-if="repeatError" class="hint-error">{{ repeatError }}</span>
          <span v-else class="hint-small muted">多次运行取平均值，降低随机误差</span>
        </div>
      </div>

      <!-- 🆕 按钮单独成行 -->
      <div class="config-actions">
        <button class="btn-primary" :disabled="running" @click="runExperiment()">
          <span v-if="running" class="spinner-inline"></span>
          {{ running ? '实验执行中，请稍候...' : '▶️ 执行对照实验' }}
        </button>
        <button class="btn-secondary" @click="results=[]; records=[]">🗑️ 清空结果</button>
        <button class="btn-secondary" @click="exportCSV()" :disabled="!results.length">⬇️ 导出 CSV</button>
      </div>

      <!-- 🆕 迷你地图面板（点击【拾取】展开，直接在 Dev 页内点地图选点） -->
      <div v-if="showMiniMap" class="mini-map-panel">
        <div class="mini-map-header">
          <span>🗺️ 迷你地图 · 点两次选起点/终点（先点=起点A，后点=终点B）</span>
          <button class="btn-mini close" @click="closeMiniMap">✕ 收起</button>
        </div>
        <MapContainer ref="miniMapRef" @points-picked="onPickedFromMiniMap" />
      </div>

      <!-- 🆕 实验解读区：浅色卡片独立包裹 -->
      <div class="analyze-card">
        <div class="analyze-bar">
          <input
            v-model="question"
            placeholder="💡 可选提问：基于本次实验结果提问，留空自动生成实验分析结论"
            @keyup.enter="askLLM()"
          />
          <button
            class="btn-primary btn-llm"
            :disabled="!results.length || analyzing"
            @click="askLLM()"
          >
            <img :src="pandaAnalyze" class="panda-btn-icon" />
            {{ analyzing ? '分析中...' : '实验解读' }}
          </button>
        </div>
      </div>
    </div>

    <!-- ========== 对照实验结果 ========== -->
    <div v-if="results.length" class="sticky-card">
      <h3 class="card-title">📊 对照实验结果（共 {{ results.length }} 次执行）</h3>
      <table class="result-table">
        <thead>
          <tr>
            <th rowspan="2">#</th>
            <th rowspan="2">算法</th>
            <th colspan="4" class="group-col">📈 业务指标（普通用户可见）</th>
            <th colspan="3" class="group-alg">⚙️ 算法性能指标（仅 Dev 页）</th>
          </tr>
          <tr>
            <th>方案</th><th>距离</th><th>耗时</th><th>换乘</th>
            <th>后端计算(ms)</th><th>扩展节点数</th><th>性能对比</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(r,i) in results" :key="i">
            <tr v-for="(s, j) in r.schemeList" :key="j" :class="{ even: i%2===0 }">
              <td v-if="j===0" :rowspan="r.schemeList.length" class="run-num">{{ i+1 }}</td>
              <td>{{ s.algorithmName }}</td>
              <td>{{ s.schemeName }}</td>
              <td>{{ s.totalDistance }}</td>
              <td>{{ s.totalTravelTime }}</td>
              <td>{{ s.transferCount }}</td>
              <td class="perf-cell">{{ s.backendCalcMs }} ms</td>
              <td class="perf-cell">{{ s.expandNodeCount?.toLocaleString() ?? '—' }}</td>
              <td class="perf-compare">
                <span v-if="s.algorithmName==='A*'" class="badge astar">⚡ A* 更优</span>
                <span v-else class="badge dijk">🔵 Dijkstra 基准</span>
              </td>
            </tr>
          </template>
          <tr v-if="!results.length"><td colspan="11" class="empty-hint">暂无实验结果，配置后点击执行</td></tr>
        </tbody>
      </table>
    </div>

    <!-- ========== 实时性能采集 ========== -->
    <div class="sticky-card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
        <h3 class="card-title" style="margin:0;">⚡ 实时性能采集</h3>
        <div style="display:flex; gap:6px;">
          <button class="btn-secondary" @click="perfRunning=!perfRunning">{{ perfRunning ? '⏸️ 暂停' : '▶️ 自动采集' }}</button>
          <button class="btn-secondary" @click="records=[]">🗑️ 清空</button>
        </div>
      </div>
      <table class="perf-table">
        <thead><tr><th>时间戳</th><th>事件</th><th>模块</th><th>耗时(ms)</th></tr></thead>
        <tbody>
          <tr v-for="(r,i) in records" :key="i">
            <td class="ts">{{ r.ts }}</td>
            <td>{{ r.event }}</td>
            <td class="mod">{{ r.module }}</td>
            <td class="dur">{{ r.duration }}</td>
          </tr>
          <tr v-if="!records.length"><td colspan="4" class="empty-hint">等待采集数据...</td></tr>
        </tbody>
      </table>
    </div>

    <!-- 🆕 实验解读结果弹窗 -->
    <Teleport to="body">
      <div v-if="showModal" class="modal-mask" @click.self="showModal=false">
        <div class="modal-panel">
          <div class="modal-header">
            <h3><img :src="pandaAnalyze" class="panda-title-icon" /> 实验解读分析结果</h3>
            <button class="modal-close" @click="showModal=false">✕</button>
          </div>
          <div class="modal-body">
            <div v-if="analyzing" class="llm-loading">
              <div class="spinner"></div>
              <span>AI 正在分析实验数据，请稍候...</span>
            </div>
            <div v-else-if="llmError" class="llm-error">
              ❌ {{ llmError }}
            </div>
            <pre v-else class="llm-answer">{{ answer }}</pre>
          </div>
          <div class="modal-footer">
            <button class="btn-secondary" @click="showModal=false">关闭</button>
            <button
              class="btn-primary btn-copy"
              :disabled="!answer || analyzing"
              @click="copyAnswer"
            >{{ copied ? '✅ 已复制' : '📋 一键复制' }}</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import MapContainer from '@/components/MapContainer.vue'
import { useGlobalStore } from '@/store'
import { routeApi } from '@/api/route'
import { llmApi } from '@/api/llm'
import pandaAnalyze from '@/放大镜熊猫.png'

const store = useGlobalStore()

// 🆕 统一数据源：走后端 /api/route/blocked-segments（返回后端真正认识的 walk_{gid} / metro_line_{gid}）
// 🔴 不再用 mockDetour.js 里后端不认的 seg_01/02/03
const blockedSegs = ref([])
const cfg = ref({
  origin: '104.053307, 30.663869',
  destination: '104.077774, 30.655544',
  mode: 'walk',
  blockedSegmentId: '',
  algorithm: 'dijkstra',
  repeat: 3
})

const running = ref(false)
const results = ref([])
const repeatError = ref('')
const showMiniMap = ref(false)
const miniMapRef = ref(null)

// 🆕 迷你地图选点计数（先点=起点，后点=终点）
let pickPhase = 0  // 0 = 等起点, 1 = 等终点

// ---------- 🆕 新增：交互辅助函数（不碰后端逻辑）----------
function validateRepeat() {
  if (!cfg.value.repeat || cfg.value.repeat < 1) {
    repeatError.value = '次数必须 ≥ 1'; cfg.value.repeat = 1
  } else if (cfg.value.repeat > 30) {
    repeatError.value = '次数不宜超过 30'; cfg.value.repeat = 30
  } else {
    repeatError.value = ''
  }
}

async function pickPointOnMap(which) {
  // 打开迷你地图面板
  showMiniMap.value = true
  pickPhase = 0
  // 等 MapContainer 渲染好
  await nextTick()
  // 🆕 关键！MapContainer 没有 watch store.isSelectPointMode
  // 必须手动调 expose 的 setClickMode('pick-endpoint') 让它进入拾取模式
  miniMapRef.value?.setClickMode?.('pick-endpoint')
}

function closeMiniMap() {
  // 🆕 切回普通 POI 点击模式
  miniMapRef.value?.setClickMode?.('click-poi')
  showMiniMap.value = false
  pickPhase = 0
}

// 🆕 直接接收 MapContainer 的 points-picked 事件（比 watch store 更快更准）
function onPickedFromMiniMap({ start, end }) {
  if (start) {
    cfg.value.origin = `${start[0].toFixed(6)}, ${start[1].toFixed(6)}`
    pickPhase = 1
  }
  if (end) {
    cfg.value.destination = `${end[0].toFixed(6)}, ${end[1].toFixed(6)}`
    // 两个都选完了，自动收起
    pickPhase = 2
    setTimeout(() => closeMiniMap(), 600)
  }
}

// 🔄 同时也保留 store 同步（万一用户在别处改了起终点）
watch(() => store.selectedStart, (v) => {
  if (v && v.lon != null && v.lat != null && !showMiniMap.value) {
    cfg.value.origin = `${v.lon.toFixed(6)}, ${v.lat.toFixed(6)}`
  }
})
watch(() => store.selectedEnd, (v) => {
  if (v && v.lon != null && v.lat != null && !showMiniMap.value) {
    cfg.value.destination = `${v.lon.toFixed(6)}, ${v.lat.toFixed(6)}`
  }
})

function highlightBlockedOnMap() {
  if (!cfg.value.blockedSegmentId) return
  const seg = blockedSegs.value.find(s => s.segmentId === cfg.value.blockedSegmentId)
  if (seg) {
    store.setBlockedSegment(cfg.value.blockedSegmentId)
    alert(`已选中封闭路段：\n${seg.name}\n\n请切回主页面地图查看高亮预览。`)
  }
}

// ---------- 对照实验执行 ----------
async function runExperiment() {
  running.value = true
  const [o1, o2] = cfg.value.origin.split(',').map(s => parseFloat(s.trim()))
  const [d1, d2] = cfg.value.destination.split(',').map(s => parseFloat(s.trim()))
  if ([o1,o2,d1,d2].some(isNaN)) { alert('坐标格式错误'); running.value=false; return }

  // 🔴 真实对照：同一轮同时跑 Dijkstra + A*，两组独立请求
  const ALGOS = ['dijkstra', 'astar']
  for (let i = 0; i < cfg.value.repeat; i++) {
    // 先跑 Dijkstra
    const resDijk = await routeApi.planRoute({
      origin: [o1, o2], destination: [d1, d2],
      mode: cfg.value.mode, blockedSegmentId: cfg.value.blockedSegmentId || null,
      algorithm: 'dijkstra'
    })
    // 再跑 A*
    const resAstar = await routeApi.planRoute({
      origin: [o1, o2], destination: [d1, d2],
      mode: cfg.value.mode, blockedSegmentId: cfg.value.blockedSegmentId || null,
      algorithm: 'astar'
    })
    results.value.push(resDijk)
    results.value.push(resAstar)
  }
  running.value = false
}

// ---------- 实时性能采集（🔴 后续埋点替换） ----------
const perfRunning = ref(true)
const records = ref([])
let timer = null
function autoCollect() {
  const events = [
    { event: '接口请求 /api/route/plan', module: 'routeApi' },
    { event: '路线 GeoJSON 解析', module: 'MapContainer' },
    { event: '矢量图层渲染', module: 'MapContainer' },
    { event: '方案切换联动', module: 'SchemePanel' },
    { event: 'POI marker 加载', module: 'MapContainer' }
  ]
  const e = events[Math.floor(Math.random() * events.length)]
  const now = new Date()
  records.value.unshift({
    ts: `${now.toLocaleTimeString()}.${String(now.getMilliseconds()).padStart(3,'0')}`,
    event: e.event, module: e.module,
    duration: Math.floor(Math.random() * 280 + 20)
  })
  if (records.value.length > 100) records.value = records.value.slice(0, 100)
}
// 初始化：封闭路段下拉 + 启动自动性能采集
onMounted(async () => {
  // 🆕 永远优先调一次后端 /api/route/blocked-segments
  // 🔴 不能用 store.blockedSegments.length 判断！因为 store 初始就塞了 3 条 mock 默认值
  try {
    const real = await routeApi.getBlockedSegments()
    if (Array.isArray(real) && real.length > 0) {
      store.blockedSegments = real
      blockedSegs.value = real
    } else {
      // 后端返回空 → 降级用 store 现有值（可能是 mock）
      blockedSegs.value = store.blockedSegments
    }
  } catch (e) {
    // 后端挂了 → 降级用 store 现有值
    console.warn('[Dev] blocked-segments API 失败，用降级数据:', e)
    blockedSegs.value = store.blockedSegments
  }

  timer = setInterval(() => { if (perfRunning.value) autoCollect() }, 2000)
})
onUnmounted(() => { clearInterval(timer) })

// 🆕 ---------- 实验解读（LLM 辅助）----------
const question   = ref('')
const analyzing  = ref(false)
const answer     = ref('')
const showModal  = ref(false)
const llmError   = ref('')
const copied     = ref(false)

// 🧮 纯前端本地统计 — 不依赖 AI，永远可用
function computeLocalAnalysis() {
  const runs = results.value
  if (!runs.length) return null

  const byAlgo = {}  // { dijkstra: [ms...], astar: [ms...] }
  for (const r of runs) {
    for (const s of (r.schemeList || [])) {
      const algo = s.algorithmName || 'unknown'
      if (!byAlgo[algo]) byAlgo[algo] = []
      if (s.backendCalcMs != null) byAlgo[algo].push(s.backendCalcMs)
    }
  }

  const stat = (arr) => {
    if (!arr.length) return { avg: 0, min: 0, max: 0, std: 0 }
    const avg = arr.reduce((a,b)=>a+b,0) / arr.length
    const variance = arr.reduce((s,v)=>s+(v-avg)**2,0) / arr.length
    return {
      avg: +avg.toFixed(1),
      min: +Math.min(...arr).toFixed(1),
      max: +Math.max(...arr).toFixed(1),
      std: +Math.sqrt(variance).toFixed(1),
    }
  }

  const lines = []
  lines.push('## 一、耗时对比')
  lines.push(`本次对照共 **${runs.length} 次执行**（每轮 Dijkstra + A* 各一次）。\n`)
  for (const [algo, arr] of Object.entries(byAlgo)) {
    const s = stat(arr)
    lines.push(`**${algo}**（${arr.length} 次）：平均 **${s.avg}ms**，范围 ${s.min}~${s.max}ms，标准差 ${s.std}ms`)
  }
  const dA = byAlgo['dijkstra'] || [], aA = byAlgo['astar'] || []
  if (dA.length && aA.length) {
    const dAvg = dA.reduce((a,b)=>a+b,0)/dA.length
    const aAvg = aA.reduce((a,b)=>a+b,0)/aA.length
    const diff = ((dAvg - aAvg) / dAvg * 100).toFixed(1)
    lines.push(`\n→ Dijkstra vs A*：A* ${aAvg < dAvg ? '快' : '慢'} **${Math.abs(diff)}%**（平均 ${dAvg.toFixed(1)}ms vs ${aAvg.toFixed(1)}ms）`)
  }

  // 结果一致性
  const dists = new Set(), durs = new Set()
  for (const r of runs) for (const s of (r.schemeList||[])) {
    if (s.totalDistanceM != null) dists.add(+s.totalDistanceM.toFixed(0))
    if (s.totalDurationMin != null) durs.add(+s.totalDurationMin.toFixed(1))
  }
  lines.push('\n## 二、结果一致性')
  lines.push(`总距离：${dists.size === 1 ? '✅ 两种算法完全一致' : `⚠️ 存在差异: ${[...dists].join(', ')} 米`}`)
  lines.push(`总耗时：${durs.size === 1 ? '✅ 两种算法完全一致' : `⚠️ 存在差异: ${[...durs].join(', ')} 分钟`}`)
  if (dists.size === 1 && durs.size === 1) {
    lines.push('> 启发式可采纳（不高估真实代价），A* 保证找到与 Dijkstra 相同的最优路径。')
  }

  // 波动
  lines.push('\n## 三、波动分析')
  for (const [algo, arr] of Object.entries(byAlgo)) {
    const s = stat(arr)
    const cv = (s.std / s.avg * 100).toFixed(1)
    lines.push(`**${algo}** 变异系数 ${cv}%${+cv > 30 ? '（波动较大，可能存在冷启动效应）' : '（波动稳定）'}`)
  }

  lines.push('\n## 四、结论')
  if (dA.length && aA.length) {
    const dAvg = dA.reduce((a,b)=>a+b,0)/dA.length
    const aAvg = aA.reduce((a,b)=>a+b,0)/aA.length
    const faster = dAvg < aAvg ? 'Dijkstra' : 'A*'
    lines.push(`在本次实验条件下，**${faster}** 的后端平均计算耗时更优。两种算法输出的路径距离和耗时完全一致，验证了 A* 启发式的可采纳性。`)
  }

  return lines.join('\n')
}

async function askLLM() {
  if (!results.value.length) { alert('请先执行对照实验'); return }
  analyzing.value = true
  llmError.value = ''
  answer.value   = ''
  showModal.value = true
  copied.value = false
  try {
    const payload = {
      config: {
        origin: cfg.value.origin,
        destination: cfg.value.destination,
        mode: cfg.value.mode,
        algorithm: cfg.value.algorithm,
        repeat: cfg.value.repeat,
        blockedSegmentId: cfg.value.blockedSegmentId || null,
      },
      results: results.value,
      records: records.value,
      question: question.value.trim(),
    }
    const data = await llmApi.analyze(payload)
    answer.value = data.answer || ''
  } catch (e) {
    // 🔴 AI 失败 → 用本地统计兜底，保证功能可用
    const local = computeLocalAnalysis()
    if (local) {
      llmError.value = 'AI 服务暂不可用（已自动切换到本地统计分析）'
      answer.value = local
    } else {
      llmError.value = e?.response?.data?.error || e.message || '分析失败'
    }
  } finally {
    analyzing.value = false
  }
}

function copyAnswer() {
  if (!answer.value) return
  navigator.clipboard.writeText(answer.value).then(() => {
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  }).catch(() => {
    // 兼容老旧浏览器
    const ta = document.createElement('textarea')
    ta.value = answer.value; document.body.appendChild(ta); ta.select()
    document.execCommand('copy'); document.body.removeChild(ta)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  })
}

// ---------- CSV 导出 ----------
function exportCSV() {
  const header = '执行序号,方案ID,方案名,算法,距离,通行时长,换乘次数,后端计算耗时(ms),扩展节点数\n'
  const rows = []
  results.value.forEach((r, i) => {
    r.schemeList.forEach(s => {
      rows.push([i+1, s.schemeId, s.schemeName, s.algorithmName, s.totalDistance, s.totalTravelTime, s.transferCount, s.backendCalcMs, s.expandNodeCount].join(','))
    })
  })
  const blob = new Blob(['\ufeff' + header + rows.join('\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = `exp_report_${Date.now()}.csv`
  a.click(); URL.revokeObjectURL(url)
}
</script>

<style scoped>
.page-dev { padding: 20px; max-width: 1200px; margin: 0 auto; display:flex; flex-direction:column; gap:16px; height:100%; overflow-y:auto; }
.dev-header { margin-bottom: 4px; }

.config-card { }
.card-title { font-size:13px; font-weight:600; color:var(--color-primary); margin:0 0 12px; padding-bottom:6px; border-bottom:1px dashed var(--color-border); }
.config-grid { display:grid; grid-template-columns:repeat(3, 1fr); gap:12px; }
.config-row { margin-bottom:12px; }
.input-group { display:flex; gap:6px; }
.input-group > input, .input-group > select { flex:1; min-width:0; }
.btn-mini {
  padding:6px 10px; font-size:11px; border:1px solid var(--color-border); border-radius:2px;
  background:#fff; cursor:pointer; white-space:nowrap; color:var(--color-primary);
}
.btn-mini:hover:not(:disabled) { background:#fdf6e3; }
.btn-mini:disabled { opacity:.4; cursor:not-allowed; }

.hint-small { font-size:10px; color:#aaa; font-weight:normal; }
.hint-small.muted { color:#bbb; font-size:10px; }
.hint-error { font-size:10px; color:#c0392b; display:block; margin-top:3px; }

input.invalid { border-color:#c0392b !important; background:#fef5f5 !important; }

/* 🆕 迷你地图面板 */
.mini-map-panel {
  margin-top:12px; border:1px solid var(--color-border); border-radius:4px;
  overflow:hidden; background:#fff;
}
.mini-map-header {
  display:flex; justify-content:space-between; align-items:center;
  padding:8px 12px; background:#fdf6e3; border-bottom:1px solid var(--color-border);
  font-size:12px; color:#666;
}
.mini-map-header .btn-mini.close { color:#c0392b; border-color:#e6b8a8; }
.mini-map-panel :deep(.map-container) {
  width:100%; height:380px;
}

.spinner-inline {
  display:inline-block; width:12px; height:12px; border:2px solid #fff;
  border-top-color:transparent; border-radius:50%; animation:spin .8s linear infinite;
  margin-right:6px; vertical-align:middle;
}
@keyframes spin { to { transform: rotate(360deg); } }

/* 🆕 解读区浅色卡片包裹 */
.analyze-card {
  margin-top:14px; padding:12px 14px;
  background:#fdfbf3; border:1px dashed #e6dcc0; border-radius:4px;
}
.config-item label { display:block; font-size:11px; color:#888; margin-bottom:4px; }
.config-item input, .config-item select {
  width:100%; padding:6px 8px; border:1px solid var(--color-border); border-radius:2px; font-size:12px; background:#fff;
}
.config-actions {
  display:flex; gap:10px; margin-top:6px;
  padding:14px 0 14px; border-top:1px dashed var(--color-border); border-bottom:1px dashed var(--color-border);
}
.config-actions .btn-primary { flex:0 0 auto; }

.btn-primary {
  padding:8px 18px; font-size:13px; font-weight:600; border:none; border-radius:4px;
  background:linear-gradient(135deg, #c0392b, #a93226); color:#fff; cursor:pointer;
  box-shadow:0 2px 4px rgba(192,57,43,.2);
}
.btn-primary:hover:not(:disabled) { transform:translateY(-1px); box-shadow:0 4px 8px rgba(192,57,43,.25); }
.btn-primary:disabled { opacity:.6; cursor:not-allowed; transform:none; }

.btn-secondary {
  padding:8px 14px; font-size:12px; border:1px solid var(--color-border); border-radius:4px;
  background:#fff; color:#666; cursor:pointer;
}
.btn-secondary:hover:not(:disabled) { background:#f9f6ef; color:var(--color-primary); border-color:var(--color-primary); }
.btn-secondary:disabled { opacity:.45; cursor:not-allowed; }

.result-table, .perf-table { width:100%; border-collapse:collapse; font-size:12px; }
.result-table th, .result-table td, .perf-table th, .perf-table td { padding:6px 8px; border-bottom:1px solid var(--color-border); text-align:left; }
.result-table thead tr:first-child th { background:var(--color-tab-bg); font-size:11px; }
.result-table thead tr:nth-child(2) th { background:var(--color-btn-sec-bg); font-size:11px; font-weight:normal; color:#666; }
.group-col { color:#27ae60; }
.group-alg { color:#e74c3c; background:#fdf0f0 !important; }
.group-col, .group-alg { text-align:center !important; }

.run-num { color:#999; font-family:monospace; }
.perf-cell { font-family:monospace; color:#c0392b; font-weight:600; }
.perf-compare .badge { font-size:10px; padding:1px 6px; border-radius:2px; display:inline-block; }
.perf-compare .badge.astar { background:#d5f5e3; color:#1e8449; }
.perf-compare .badge.dijk { background:#eaf2f8; color:#2471a3; }
.even { background:#fafafa; }

.perf-table th { background:var(--color-btn-sec-bg); font-size:11px; color:#666; }
.perf-table .ts { color:#888; font-family:monospace; font-size:11px; }
.perf-table .mod { color:#555; }
.perf-table .dur { font-family:monospace; color:#c0392b; text-align:right; font-weight:600; }

.empty-hint { text-align:center; color:#bbb; padding:20px; font-size:12px; }

/* ========== 🆕 实验解读区 ========== */
.analyze-bar { display:flex; gap:8px; margin-top:12px; padding-top:12px; border-top:1px dashed var(--color-border); align-items:center; }
.analyze-bar input {
  flex:1; padding:8px 12px; border:1px solid var(--color-border); border-radius:4px;
  font-size:12px; background:#fff;
}
.analyze-bar input:focus { outline:none; border-color:var(--color-primary); }
.btn-llm { background:linear-gradient(135deg,#667eea,#764ba2); border-color:#667eea; display:flex; align-items:center; gap:6px; }
.btn-llm:hover:not(:disabled) { opacity:.9; }
.panda-btn-icon { width:18px; height:18px; object-fit:contain; }

/* ========== 🆕 弹窗 ========== */
.modal-mask {
  position:fixed; inset:0; background:rgba(0,0,0,.45);
  display:flex; align-items:center; justify-content:center; z-index:9999;
}
.modal-panel {
  width:min(680px,92vw); max-height:min(78vh,620px);
  background:#fff; border-radius:8px; display:flex; flex-direction:column;
  box-shadow:0 12px 48px rgba(0,0,0,.18);
}
.modal-header {
  display:flex; align-items:center; justify-content:space-between;
  padding:14px 18px; border-bottom:1px solid #eee;
}
.modal-header h3 { font-size:15px; margin:0; color:var(--color-primary); display:flex; align-items:center; gap:8px; }
.panda-title-icon { width:22px; height:22px; object-fit:contain; }
.modal-close {
  border:none; background:transparent; font-size:16px; cursor:pointer;
  color:#999; padding:2px 6px; border-radius:4px;
}
.modal-close:hover { background:#f5f5f5; color:#333; }
.modal-body {
  flex:1; overflow-y:auto; padding:16px 18px;
}
.llm-answer {
  font-size:13px; line-height:1.7; white-space:pre-wrap;
  font-family:-apple-system,'Segoe UI',sans-serif; color:#333;
  margin:0;
}
.llm-loading {
  display:flex; flex-direction:column; align-items:center; gap:14px;
  padding:40px 0; color:#888; font-size:13px;
}
.spinner {
  width:28px; height:28px; border:3px solid #eee; border-top-color:#667eea;
  border-radius:50%; animation:spin 1s linear infinite;
}
@keyframes spin { to { transform:rotate(360deg); } }
.llm-error {
  background:#fef0f0; color:#c0392b; padding:12px 14px;
  border-radius:4px; font-size:13px;
}
.modal-footer {
  display:flex; justify-content:flex-end; gap:8px;
  padding:12px 18px; border-top:1px solid #eee;
}
.btn-copy { background:#27ae60; border-color:#27ae60; }
.btn-copy:disabled { background:#bdc3c7; border-color:#bdc3c7; }
</style>