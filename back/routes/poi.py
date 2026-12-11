from flask import Blueprint, request, jsonify
from back.db.connection import get_connection

poi_bp = Blueprint('poi', __name__)

@poi_bp.route('/search', methods=['GET'])
def search():
    keyword = request.args.get('keyword', '').strip()
    kw = f"%{keyword}%" if keyword else "%"

    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.id, s.name, s.address, s.type, s.intro, s.image_url,
                       s.open_time, s.ticket_price,
                       p.stay_min,
                       ST_X(s.geom) AS lon, ST_Y(s.geom) AS lat
                FROM scenic_spot s
                LEFT JOIN poi p ON p.name = s.name
                WHERE s.name ILIKE %s
                LIMIT 50
            """, (kw,))
            rows = cur.fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        print(f'[poi/search] ❌ SQL 错误: {e}', flush=True)
        import traceback; traceback.print_exc()
        return jsonify([]), 200
def list_types():
    """返回非空去重的景点 type 列表（供前端动态构建分类分组）"""
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT type FROM scenic_spot
                WHERE type IS NOT NULL AND TRIM(type) != ''
                ORDER BY type
            """)
            rows = cur.fetchall()
        conn.close()
        return jsonify([r['type'] for r in rows])
    except Exception as e:
        print(f'[poi/types] ❌ SQL 错误: {e}', flush=True)
        import traceback; traceback.print_exc()
        return jsonify([]), 200


@poi_bp.route('/list', methods=['GET'])
def list_all():
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.id, s.name, s.address, s.type, s.intro, s.image_url,
                       s.open_time, s.ticket_price,
                       p.stay_min,
                       ST_X(s.geom) AS lon, ST_Y(s.geom) AS lat
                FROM scenic_spot s
                LEFT JOIN poi p ON p.name = s.name
                ORDER BY s.name
            """)
            rows = cur.fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        print(f'[poi/list] ❌ SQL 错误: {e}', flush=True)
        import traceback; traceback.print_exc()
        return jsonify([]), 200