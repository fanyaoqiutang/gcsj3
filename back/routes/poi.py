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
                SELECT id, name, address, type, intro, image_url,
                       open_time, ticket_price,
                       ST_X(geom) AS lon, ST_Y(geom) AS lat
                FROM scenic_spot
                WHERE name ILIKE %s
                LIMIT 50
            """, (kw,))
            rows = cur.fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        return jsonify([]), 200


@poi_bp.route('/types', methods=['GET'])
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
        return jsonify([]), 200


@poi_bp.route('/list', methods=['GET'])
def list_all():
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name, address, type, intro, image_url,
                       open_time, ticket_price,
                       ST_X(geom) AS lon, ST_Y(geom) AS lat
                FROM scenic_spot
                ORDER BY name
            """)
            rows = cur.fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])
    except Exception as e:
        return jsonify([]), 200