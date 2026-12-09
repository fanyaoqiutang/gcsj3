// =======================================================
// 【LLM 中转 API】
// 仅用于 DevPerformancePage 的「实验解读」辅助
// 前端调自己的后端 /api/llm/analyze，密钥在后端，安全不暴露
// =======================================================
import { http } from './index'

export const llmApi = {
  async analyze(payload) {
    const { data } = await http.post('/api/llm/analyze', payload, {
      timeout: 120000  // AI 分析需要时间，单独放宽到 2 分钟
    })
    return data
  }
}