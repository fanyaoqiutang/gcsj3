"""
AI 推荐助手接口
  /api/recommend/similar   同分类标签的相似景点推荐
  /api/recommend/nearby    PostGIS 空间查询的附近景点推荐
  /api/recommend/agent     🤖 大模型智能推荐
"""
import os
import json
import logging
import requests
from flask import Blueprint, request, jsonify
from back.db.connection import get_connection

log = logging.getLogger(__name__)
recommend_bp = Blueprint('recommend', __name__)


def _parse_spot_id(raw):
    """容错解析 id：支持 int / str / 'poi_flask_57' / None"""
    if raw is None:
        return None
    try:
        return int(raw)
    except (ValueError, TypeError):
        import re
        m = re.search(r'(\d+)', str(raw))
        return int(m.group(1)) if m else None


def _row_to_poi(row, distance_m=None):
    return {
        'id': row['id'],
        'name': row['name'],
        'address': row['address'],
        'type': row['type'],
        'lon': float(row['lon']) if row['lon'] is not None else None,
        'lat': float(row['lat']) if row['lat'] is not None else None,
        'description': row['intro'],
        'imageUrl': row['image_url'],
        'openTime': row['open_time'],
        'ticketPrice': row['ticket_price'],
        'distanceM': distance_m
    }


# ============================================================
# 1) 相似推荐：同 type 分类标签
# ============================================================
@recommend_bp.route('/similar', methods=['GET'])
def similar():
    spot_id = _parse_spot_id(request.args.get('id'))
    limit   = request.args.get('limit', default=5, type=int)
    if not spot_id:
        return jsonify({'error': '缺少 id 参数'}), 400
    limit = min(max(limit, 1), 20)

    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT type FROM scenic_spot WHERE id = %s", (spot_id,))
            row = cur.fetchone()
            if not row or not row['type']:
                conn.close()
                return jsonify([])
            target_type = row['type']

            cur.execute("""
                SELECT id, name, address, type, lon, lat,
                       intro, image_url, open_time, ticket_price
                FROM scenic_spot
                WHERE type = %s AND id != %s
                ORDER BY RANDOM()
                LIMIT %s
            """, (target_type, spot_id, limit))
            rows = cur.fetchall()
        conn.close()
        return jsonify([_row_to_poi(r) for r in rows])
    except Exception as e:
        log.error('similar recommend error: %s', e)
        return jsonify([]), 200


# ============================================================
# 2) 附近推荐：PostGIS 空间 KNN
# ============================================================
@recommend_bp.route('/nearby', methods=['GET'])
def nearby():
    spot_id   = _parse_spot_id(request.args.get('id'))
    lon       = request.args.get('lon', type=float)
    lat       = request.args.get('lat', type=float)
    radius_m  = request.args.get('radius', default=3000, type=int)
    limit     = request.args.get('limit', default=5, type=int)
    limit     = min(max(limit, 1), 20)

    point_sql = None
    params = []
    if spot_id:
        point_sql = "SELECT geom FROM scenic_spot WHERE id = %s"
        params = [spot_id]
    elif lon is not None and lat is not None:
        point_sql = "SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326) AS geom"
        params = [lon, lat]
    else:
        return jsonify({'error': '需提供 id 或 lon+lat'}), 400

    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute(point_sql, params)
            ref = cur.fetchone()
            if not ref:
                conn.close()
                return jsonify([])
            ref_geom = ref['geom']

            cur.execute("""
                SELECT s.id, s.name, s.address, s.type, s.lon, s.lat,
                       s.intro, s.image_url, s.open_time, s.ticket_price,
                       ROUND(ST_Distance(s.geom::geography, %s::geography)) AS distance_m
                FROM scenic_spot s
                WHERE s.id != %s
                  AND ST_DWithin(s.geom, %s, %s)
                ORDER BY ST_Distance(s.geom::geography, %s::geography)
                LIMIT %s
            """, (ref_geom, spot_id or -1, ref_geom, radius_m, ref_geom, limit))
            rows = cur.fetchall()
        conn.close()
        return jsonify([_row_to_poi(r, float(r['distance_m'])) for r in rows])
    except Exception as e:
        log.error('nearby recommend error: %s', e)
        return jsonify([]), 200


# ============================================================
# 3) 🤖 Agent 智能推荐（大模型 + PostGIS 混合）
# ============================================================
# 🔑 在这里替换成你自己的 LLM Key！
#    方案 A（推荐）：设环境变量  set LLM_API_KEY=sk-xxx
#    方案 B（懒人）：直接把下面 LLM_API_KEY 改成你的 key 字符串
# ============================================================
LLM_API_KEY  = os.environ.get('LLM_API_KEY', 'sk-9cd3ccb1d73944c38b6015097250548d')                    # ← 🔑 key
LLM_API_URL  = 'https://api.deepseek.com/v1/chat/completions'       # ← 🔑 换你的 API 地址
LLM_MODEL    = 'deepseek-chat'                                      # ← 🔑 换你的模型名


def _get_pool_context(conn, spot_id):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM scenic_spot WHERE id = %s", (spot_id,))
        cur_spot = cur.fetchone()
        if not cur_spot:
            return None, []
        cur.execute("""
            SELECT id, name, type, address, intro, open_time, ticket_price,
                   ST_X(geom) AS lon, ST_Y(geom) AS lat
            FROM scenic_spot
            WHERE ST_DWithin(geom, %s, 5000)
              AND id != %s
            LIMIT 30
        """, (cur_spot['geom'], spot_id))
        pool = cur.fetchall()
        return cur_spot, pool


def _call_llm(cur_spot, pool, user_hint=''):
    if not LLM_API_KEY:
        log.warning('LLM_API_KEY 未配置，走规则兜底推荐')
        return _rule_fallback(cur_spot, pool)

    pool_text = json.dumps([
        {'id': p['id'], 'name': p['name'], 'type': p['type'], 'intro': (p['intro'] or '')[:60]}
        for p in pool
    ], ensure_ascii=False)

    prompt = f"""你是成都旅游推荐助手。
当前景点：{cur_spot['name']}（{cur_spot['type']}），简介：{(cur_spot.get('intro') or '')[:80]}
用户偏好补充：{user_hint or '无，基于当前景点智能推荐'}
候选景点池（附近5km内）：{pool_text}

请从中选 3-5 个最值得推荐的景点，理由要简短。输出严格 JSON 格式：
{{
  "reasons": ["理由1", "理由2"],
  "picks": [{{"id": 数字id, "reason": "为什么推荐它"}}]
}}"""

    try:
        resp = requests.post(
            LLM_API_URL,
            headers={'Authorization': f'Bearer {LLM_API_KEY}', 'Content-Type': 'application/json'},
            json={'model': LLM_MODEL, 'messages': [{'role': 'user', 'content': prompt}], 'temperature': 0.6},
            timeout=10
        )
        content = resp.json()['choices'][0]['message']['content'].strip()
        if content.startswith('```'):
            content = content.split('\n', 1)[1].rsplit('```', 1)[0]
        return json.loads(content)
    except Exception as e:
        log.error('LLM call failed: %s', e)
        return _rule_fallback(cur_spot, pool)


def _rule_fallback(cur_spot, pool):
    import random
    target_type = cur_spot['type']
    same = [p for p in pool if p['type'] == target_type]
    rest = [p for p in pool if p['type'] != target_type]
    picks = random.sample(same, min(3, len(same))) + random.sample(rest, min(2, len(rest)))
    return {
        'reasons': ['基于 PostGIS 空间索引检索附近景点', f'优先同分类「{target_type}」景点'],
        'picks': [{'id': p['id'], 'reason': f'附近的{p["type"]}类景点'} for p in picks[:5]]
    }


@recommend_bp.route('/agent', methods=['GET'])
def agent():
    spot_id   = _parse_spot_id(request.args.get('id'))
    user_hint = request.args.get('hint', default='')
    if not spot_id:
        return jsonify({'error': '缺少 id 参数'}), 400

    try:
        conn = get_connection()
        cur_spot, pool = _get_pool_context(conn, spot_id)
        if not cur_spot:
            conn.close()
            return jsonify({'reasons': [], 'picks': []})

        result = _call_llm(cur_spot, pool, user_hint)
        pick_ids = [p['id'] for p in result.get('picks', [])]

        picked_rows = []
        if pick_ids:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT id, name, address, type, lon, lat,
                           intro, image_url, open_time, ticket_price
                    FROM scenic_spot WHERE id = ANY(%s)
                """, (pick_ids,))
                rows = cur.fetchall()
                row_map = {r['id']: r for r in rows}
                picked_rows = [_row_to_poi(row_map[i]) for i in pick_ids if i in row_map]
        conn.close()

        return jsonify({
            'mode': 'llm' if LLM_API_KEY else 'rule_fallback',
            'reasons': result.get('reasons', []),
            'picks': picked_rows,
            'pickReasons': {p['id']: p['reason'] for p in result.get('picks', [])}
        })
    except Exception as e:
        log.error('agent recommend error: %s', e)
        return jsonify({'mode': 'error', 'reasons': [], 'picks': []}), 200
