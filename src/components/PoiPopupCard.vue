<!--
  【统一悬浮 POI 弹窗卡片】
  所有页面（首页 / 单点规划 / 多景点规划）复用此组件
  浮于地图上层（通过 MapContainer Overlay），同一时刻只展示一张
-->
<template>
  <div v-if="visible && poiData" class="poi-popup-bubble sticky-card">
    <!-- 头部操作按钮 -->
    <button class="popup-close" @click="emit('close')" title="关闭">✕</button>
    <button class="tts-btn" :class="{ speaking: ttsSpeaking }"
      :title="ttsSpeaking ? '⏹️ 停止播报' : '🔊 朗读景点介绍'"
      @click="toggleSpeakPoi">
      {{ ttsSpeaking ? '⏹️' : '🔊' }}
    </button>

    <!-- 头部：缩略图 + 文字 -->
    <div class="poi-header">
      <img v-if="poiData.imageUrl" :src="poiData.imageUrl" class="poi-thumb" @error="handleImageError" />
      <div class="poi-header-text">
        <h3 class="poi-name">{{ poiData.name }}</h3>
        <div class="poi-meta">
          <span v-if="poiData.type" class="poi-tag">{{ poiData.type }}</span>
          <span v-if="poiData.openTime" class="poi-meta-item">🕐{{ poiData.openTime }}</span>
          <span v-if="poiData.ticketPrice" class="poi-meta-item">🎫{{ poiData.ticketPrice }}</span>
          <span v-if="poiData.crowdIndex != null" class="poi-meta-item">👥 人流{{ poiData.crowdIndex }}/5</span>
        </div>
      </div>
    </div>

    <p v-if="poiData.address" class="poi-addr">📍 {{ poiData.address }}</p>

    <p
      v-if="poiData.description"
      class="poi-desc" :class="{ expanded: descExpanded }"
      @click="descExpanded = !descExpanded">
      {{ poiData.description }}
      <span class="desc-toggle">{{ descExpanded ? '收起' : '展开' }}</span>
    </p>

    <p v-if="poiData.stayDuration != null" class="poi-meta-line">⏱️ 建议停留 {{ poiData.stayDuration }} 分钟</p>

    <!-- 🆕 外部插槽：首页用它放 AI 推荐助手 -->
    <slot />

    <!-- 动作按钮区：根据 mode 显示不同按钮 -->
    <div class="popup-action-row">
      <!-- 首页：加入规划 -->
      <template v-if="mode === 'home'">
        <button class="btn-primary popup-join" @click="emit('join-plan')">📍 加入规划</button>
      </template>

      <!-- 单点规划：设起点 / 设终点 -->
      <template v-else-if="mode === 'point-plan'">
        <button class="btn-primary popup-half" @click="emit('set-start')">📍 设起点</button>
        <button class="btn-secondary popup-half" @click="emit('set-end')">🎯 设终点</button>
      </template>

      <!-- 多景点规划：加入景点列表 -->
      <template v-else-if="mode === 'multi-spot'">
        <button
          v-if="!isPoiAdded"
          class="btn-primary popup-join"
          @click="emit('add-to-list')"
        >➕ 加入景点列表</button>
        <button v-else class="btn-secondary popup-join" disabled>✅ 已在列表中</button>
      </template>
    </div>
    <div class="popup-tail"></div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { speak, stopSpeak } from '@/utils/speech'

const props = defineProps({
  poiData: { type: Object, default: null },
  visible: { type: Boolean, default: false },
  mode: {
    type: String,
    default: 'home',
    validator: (v) => ['home', 'point-plan', 'multi-spot'].includes(v)
  },
  isPoiAdded: { type: Boolean, default: false }
})

const emit = defineEmits([
  'close',
  'join-plan',
  'set-start',
  'set-end',
  'add-to-list'
])

// ========== TTS 播报 ==========
const ttsSpeaking = ref(false)
function toggleSpeakPoi() {
  if (ttsSpeaking.value) {
    stopSpeak(); ttsSpeaking.value = false; return
  }
  if (!props.poiData) return
  const p = props.poiData
  const parts = [`欢迎来到${p.name}`]
  const t = p.type?.trim?.()
  if (t && !/null|undefined/i.test(t)) parts.push(`这是一处${t}`)
  const a = p.address?.trim?.()
  if (a && !/null|undefined/i.test(a)) parts.push(`地点位于${a}`)
  parts.push(`建议停留${p.stayDuration || 30}分钟`)
  const text = parts.join('，') + '。'
  const r = speak(text, { onEnd: () => ttsSpeaking.value = false }, { profile: 'poi' })
  if (r.ok) ttsSpeaking.value = true
}

// 切换 POI 时停止朗读
import { watch } from 'vue'
watch(() => props.poiData?.id, () => {
  if (ttsSpeaking.value) { stopSpeak(); ttsSpeaking.value = false }
  descExpanded.value = false
})

const descExpanded = ref(false)

function handleImageError(e) {
  e.target.src = 'data:image/svg+xml;charset=UTF-8,' + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="280" height="160"><rect fill="#ddd" width="280" height="160"/><text x="50%" y="50%" fill="#999" font-family="sans-serif" font-size="16" text-anchor="middle" dy=".3em">暂无图片</text></svg>'
  )
}
</script>

<style scoped>
/* ========== 卡片容器 ========== */
.poi-popup-bubble {
  position: relative;
  width: 260px;
  padding: 12px 12px 14px;
  max-height: 480px;
  overflow-y: auto;
  animation: bubble-in 0.22s cubic-bezier(.2,.9,.3,1.2);
}
@keyframes bubble-in {
  from { opacity: 0; transform: translateY(10px) scale(0.96); }
  to   { opacity: 1; transform: translateY(0) scale(1); }
}

/* ========== 关闭按钮 ========== */
.popup-close {
  position: absolute; top: 5px; right: 6px;
  width: 22px; height: 22px; border-radius: 50%;
  border: none; background: rgba(0,0,0,0.04);
  cursor: pointer; font-size: 12px; color: #888;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.15s; z-index: 2;
}
.popup-close:hover { background: #e74c3c; color: #fff; }

/* ========== TTS 朗读按钮 ========== */
.tts-btn {
  position: absolute; top: 5px; right: 32px;
  width: 22px; height: 22px; border-radius: 50%;
  border: 1px solid rgba(196,69,54,0.4);
  background: #fff; cursor: pointer; font-size: 11px;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.15s; z-index: 2;
}
.tts-btn:hover { background: var(--color-primary, #c44536); color: #fff; }
.tts-btn.speaking {
  background: var(--color-primary, #c44536); color: #fff;
  animation: tts-breathe 1.4s ease-in-out infinite;
}
@keyframes tts-breathe {
  0%,100% { transform:scale(1); }
  50%     { transform:scale(1.15); }
}

/* ========== 头部 ========== */
.poi-header {
  display: flex; gap: 10px; margin-bottom: 6px;
}
.poi-thumb {
  width: 64px; height: 64px; object-fit: cover;
  border-radius: 6px; flex-shrink: 0; background: #f0ebe3;
}
.poi-header-text { flex: 1; min-width: 0; padding-right: 44px; }
.poi-name {
  margin: 0 0 4px; font-size: 15px; font-weight: 700;
  color: var(--color-text, #333); line-height: 1.25;
  display: -webkit-box;
  -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden;
}
.poi-meta { display: flex; flex-wrap: wrap; gap: 3px; }
.poi-tag {
  font-size: 10px; font-weight: 600;
  color: var(--color-primary, #c44536);
  background: rgba(196,69,54,0.1); border-radius: 8px; padding: 1px 7px;
}
.poi-meta-item {
  font-size: 10px; color: #8b7355;
  background: #f5ebe0; border-radius: 6px; padding: 1px 6px;
}

/* ========== 地址 + 描述 ========== */
.poi-addr {
  font-size: 11px; color: #7a6a54; line-height: 1.4;
  margin: 0 0 4px;
  display: -webkit-box;
  -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden;
}
.poi-desc {
  font-size: 12px; color: #555; line-height: 1.55;
  margin: 0; cursor: pointer;
  display: -webkit-box;
  -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; transition: all 0.2s;
}
.poi-desc.expanded { -webkit-line-clamp: unset; }
.desc-toggle {
  color: var(--color-primary, #c44536);
  font-size: 11px; font-weight: 600; margin-left: 2px;
}
.poi-meta-line {
  font-size: 11px; color: #7a6a54; margin: 4px 0 0;
}

/* ========== 按钮区 ========== */
.popup-action-row {
  display: flex; gap: 6px; margin-top: 8px;
}
.popup-action-row .btn-primary,
.popup-action-row .btn-secondary {
  padding: 7px; font-size: 12px; text-align: center;
  border-radius: var(--radius-btn); cursor: pointer;
  transition: all 0.15s;
}
.popup-join { width: 100%; }
.popup-half { flex: 1; }
.btn-primary {
  background: var(--color-primary, #c44536); color: #fff;
  border: none;
}
.btn-primary:hover:not(:disabled) { background: #a8382b; }
.btn-secondary {
  background: #fff; color: var(--color-primary, #c44536);
  border: 1px solid var(--color-primary, #c44536);
}
.btn-secondary:hover:not(:disabled) { background: rgba(196,69,54,0.08); }
.btn-secondary:disabled { opacity: 0.6; cursor: not-allowed; }

/* ========== 气泡尾巴 ========== */
.popup-tail {
  position: absolute;
  bottom: -7px;
  left: 50%;
  transform: translateX(-50%);
  width: 0; height: 0;
  border-left: 7px solid transparent;
  border-right: 7px solid transparent;
  border-top: 7px solid var(--color-card, #fff);
  filter: drop-shadow(0 2px 2px rgba(0,0,0,0.12));
}
</style>
