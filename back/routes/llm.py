# /api/llm/* 蓝图，LLM 中转服务
# 🔴 唯一目的：前端性能对照实验的「实验解读」辅助
#    密钥保存在后端，前端绝不直接调 ARK API
import json
import logging
import requests as http_requests
from flask import Blueprint, request, jsonify

from back.config import Config

log = logging.getLogger(__name__)
llm_bp = Blueprint('llm', __name__)

# =======================================================
# 系统提示词 —— 严格约束职责边界
# =======================================================
SYSTEM_PROMPT = """你是 WebGIS 路径规划性能对照实验的专属分析助手，仅基于用户数据输出适合实验报告的分析文字。

重点分析：①Dijkstra vs A* 耗时差异（平均值、百分比）；②同一算法多轮波动（标准差）；③结果一致性（距离/换乘是否相同）；④瓶颈识别（前后端哪个环节慢）。

约束：只分析不能改数据、不做路径规划；无关问题回复"该助手仅用于本次性能实验辅助，请提出和实验相关的问题。"；不编造数据。

输出格式：小标题分段、关键数值粗体、结尾给结论。"""

# =======================================================
# 工具函数：用用户数据 + 可选问题 构建用户消息
# =======================================================
def build_user_message(config, results, records, question):
    # 🚨 极致压缩：ARK 对长 prompt 会慢很多
    # 🆕 results → 预聚合为平均值（LLM 分析实验只需要统计量，不需要每轮细节）
    from statistics import mean, stdev
    algo_stats = {}  # algo_name → { ms_list, dist_list, dur_list }
    for r in (results or []):
        for s in (r.get('schemeList') or []):
            name = s.get('algorithmName','?')
            stats = algo_stats.setdefault(name, {'ms': [], 'dist': [], 'dur': []})
            if s.get('backendCalcMs') is not None:
                stats['ms'].append(s['backendCalcMs'])
            stats['dist'].append(round(s.get('totalDistanceM', 0)))
            stats['dur'].append(round(s.get('totalDurationMin', 0), 1))

    compact_stats = []
    for name, st in algo_stats.items():
        ms_avg = round(mean(st['ms']), 1) if st['ms'] else 'N/A'
        ms_std = round(stdev(st['ms']), 1) if len(st['ms']) >= 2 else 0
        dist_avg = round(mean(st['dist'])) if st['dist'] else 0
        dur_avg = round(mean(st['dur']), 1) if st['dur'] else 0
        compact_stats.append(
            f"算法 {name}: backend={ms_avg}ms±{ms_std}, dist={dist_avg}m, dur={dur_avg}min"
        )

    config_summary = (
        f"起点={config.get('origin','')}, 终点={config.get('destination','')}, "
        f"模式={config.get('mode','')}, 封闭路段={config.get('blockedSegmentId') or '无'}, "
        f"重复{config.get('repeat','?')}次"
    )

    msg = (
        f"【实验配置】{config_summary}\n"
        f"【算法性能汇总(平均值±标准差)】\n" + "\n".join(compact_stats)
    )

    if question and question.strip():
        msg += f"\n\n---\n用户特别提问：{question.strip()}\n\n请先回答用户的问题，再按职责范围做完整分析。"
    else:
        msg += "\n\n---\n请按你的职责范围，基于以上数据自动完成分析。"

    return msg

# =======================================================
# 主接口：POST /api/llm/analyze
# =======================================================
@llm_bp.route('/analyze', methods=['POST'])
def analyze():
    """
    请求 JSON:
    {
      "config":   { origin, destination, mode, algorithm, repeat, blockedSegmentId },
      "results":  [ { schemeList: [ { algorithmName, totalDistanceM, backendCalcMs, ... } ] } ],
      "records":  [ { ts, event, module, duration } ],
      "question": "可选，用户自定义问题"
    }
    返回: { "answer": "豆包的分析文字" }
    """
    data = request.get_json(silent=True) or {}
    config  = data.get('config')   or {}
    results = data.get('results')  or []
    records = data.get('records')  or []
    question = data.get('question') or ''

    # 🔴 调试日志 1：原始请求
    print(f'\n========== [LLM DEBUG 1] 收到原始请求 ==========')
    print(f'  config   = {json.dumps(config, ensure_ascii=False)}')
    print(f'  results  = {len(results)} 轮, 每轮 schemeList 长度: {[len(r.get("schemeList",[])) for r in results]}')
    print(f'  records  = {len(records)} 条')
    print(f'  question = "{question}"')
    # 打印 results 每个 scheme 的字段列表，看有没有意外带了大字段
    for i, r in enumerate(results):
        for s in (r.get('schemeList') or []):
            print(f'  run{i+1} scheme keys = {list(s.keys())}')
    print(f'================================================\n')

    # 基础校验
    if not results:
        return jsonify({"error": "实验结果为空，请先执行对照实验"}), 400

    # 构建消息
    user_msg = build_user_message(config, results, records, question)

    # 🔴 调试日志 2：最终要传给 ARK 的 prompt 全文
    print(f'\n========== [LLM DEBUG 2] 最终 Prompt ==========')
    print(f'  SYSTEM_PROMPT 长度 = {len(SYSTEM_PROMPT)} 字')
    print(f'  USER_MSG       长度 = {len(user_msg)} 字')
    print(f'  总长度             = {len(SYSTEM_PROMPT) + len(user_msg)} 字')
    print(f'  --- USER_MSG 全文 ---')
    print(user_msg)
    print(f'  --- USER_MSG 结束 ---')
    print(f'================================================\n')

    # 调 ARK API
    import time
    try:
        ark_payload = {
            'model': Config.ARK_MODEL,
            'messages': [
                {'role': 'system', 'content': SYSTEM_PROMPT},
                {'role': 'user',   'content': user_msg},
            ],
            'temperature': 0.4,
            'max_tokens': 512,
        }
        print(f'\n========== [LLM DEBUG 3] 调 ARK ==========')
        print(f'  model      = {Config.ARK_MODEL}')
        print(f'  timeout    = 120s')
        print(f'  body大小   = {len(json.dumps(ark_payload, ensure_ascii=False))} 字节')
        print(f'  ⏳ 正在发请求...')
        t0 = time.time()
        resp = http_requests.post(
            Config.ARK_URL,
            headers={
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {Config.ARK_API_KEY}',
            },
            json=ark_payload,
            timeout=120,
        )
        elapsed = time.time() - t0
        print(f'  ✅ ARK 返回 HTTP {resp.status_code}, 耗时 {elapsed:.1f}s')
        resp.raise_for_status()
        body = resp.json()

        answer = body.get('choices', [{}])[0].get('message', {}).get('content', '')
        if not answer:
            log.warning('ARK 返回空内容: %s', body)
            answer = '（AI 返回为空，请稍后再试）'

        print(f'  answer长度 = {len(answer)} 字')
        print(f'  --- answer 前200字 ---')
        print(answer[:200])
        print(f'==============================================\n')
        log.info('[llm/analyze] ✅ ARK 调用成功，返回 %d 字', len(answer))
        return jsonify({'answer': answer})

    except http_requests.Timeout:
        elapsed = time.time() - t0
        print(f'  ❌ 超时！已等 {elapsed:.1f}s')
        print(f'==============================================\n')

    except http_requests.Timeout:
        log.error('[llm/analyze] ARK 调用超时')
        return jsonify({"error": "AI 分析超时，请缩短上下文或稍后重试"}), 504
    except http_requests.HTTPError as e:
        resp_text = e.response.text if e.response is not None else ''
        resp_code = e.response.status_code if e.response is not None else 0
        log.error('[llm/analyze] ARK HTTP 错误: %s', resp_text)
        return jsonify({"error": f"AI 服务错误: {resp_code}"}), 502
    except Exception as e:
        log.exception('[llm/analyze] 未知错误: %s', e)
        return jsonify({"error": f"服务器内部错误: {e}"}), 500