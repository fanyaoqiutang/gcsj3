# /api/route/* 蓝图，路径规划接口
from flask import Blueprint, request, current_app, jsonify
from back.services.route_service import plan_route, plan_multi_poi_route


route_bp = Blueprint('route', __name__)


@route_bp.route('/plan', methods=['POST'])
def plan():
    """
    单点→单点路径规划
    请求 JSON:
    {
      "origin":            [104.0778, 30.6555],
      "destination":       [104.0533, 30.6639],
      "mode":              "walk",           // walk | metro
      "algorithm":         "astar",          // dijkstra | astar
      "blockedSegmentId":  "walk_123"        // 可选：临时屏蔽的边 edge_id
    }
    """
    data = request.get_json(silent=True) or {}
    origin  = data.get('origin')
    dest    = data.get('destination')
    mode    = data.get('mode', 'walk')
    algo    = data.get('algorithm', 'astar')
    blocked = data.get('blockedSegmentId')

    if not origin or not dest:
        return jsonify({"error": "origin 和 destination 必填"}), 400

    result = plan_route(current_app.graph_builder, origin, dest, mode, algo,
                        blocked_segment_id=blocked)

    if result is None:
        return jsonify({"error": "无可达路径"}), 404

    geojson = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": result['geometry'],
            "properties": {
                "mode": mode,
                "distance":   result['total_distance_m'],
                "duration":   int(result['total_time_min']),
                "transitCount": result['transit_count'],
                "algorithm":  algo
            }
        }]
    }
    return jsonify({
        "geojson": geojson,
        "segments": result['segments'],
        "metrics": {
            "distance":      result['total_distance_m'],
            "duration":      int(result['total_time_min']),
            "transitCount":  result['transit_count']
        },
        "algorithmName": algo,
        "backendCalcMs":  result.get('backend_calc_ms'),
    })


@route_bp.route('/multi-poi', methods=['POST'])
def multi_poi():
    """
    多景点游览路线规划（TSP 或按用户顺序）
    请求 JSON:
    {
      "poiCoords":         [[104.0778,30.6555], [104.0533,30.6639], ...],
      "mode":              "walk",             // walk | metro
      "preservedOrder":    false,              // true=按用户顺序; false=TSP自动排序
      "blockedSegmentId":  null                // 可选：临时屏蔽的边
    }
    返回: { schemeList: [ {...}, {...} ] }
      每个 scheme 含完整 geojson / segments / metrics / tsp_algorithm
    """
    data = request.get_json(silent=True) or {}
    coords     = data.get('poiCoords') or []
    mode       = data.get('mode', 'walk')
    preserved  = bool(data.get('preservedOrder', False))
    blocked    = data.get('blockedSegmentId')

    if len(coords) < 2:
        return jsonify({"error": "poiCoords 至少需要 2 个坐标"}), 400

    result = plan_multi_poi_route(
        current_app.graph_builder, coords, mode=mode,
        preserved_order=preserved, blocked_segment_id=blocked,
    )

    if result is None:
        return jsonify({"error": "多景点规划失败（可能部分点位无连通路径）"}), 404

    return jsonify(result)


@route_bp.route('/blocked-segments', methods=['GET'])
def blocked_segments():
    """
    查询当前系统中可临时封闭的道路边列表（前端用来让用户选封闭哪条）

    PostGIS 模式：返回 walk_edge 表中 blocked=TRUE 的边 + 一些重点路段建议
    测试模式：    返回测试图里所有 walk_test_* / metro_test_* 边

    返回格式（对齐前端 mockDetour.js）:
    [
      {
        "segmentId": "walk_123",
        "name":      "春熙路-天府广场",
        "mode":      "walk",          // walk | metro
        "length_m":  450.2,
        "hint":      "临时交通管制，建议绕行"
      },
      ...
    ]
    """
    graph_builder = current_app.graph_builder

    # ---------- PostGIS 模式 ----------
    if graph_builder.use_postgis:
        try:
            from back.db.connection import get_connection
            conn = get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT gid, node_from, node_to, road_name,
                               ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                               ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
                        FROM walk_edge
                        WHERE blocked = TRUE
                        LIMIT 50
                    """)
                    rows = cur.fetchall()
                    return jsonify([
                        {
                            "segmentId": f"walk_{r['gid']}",
                            "name":      r['road_name'] or f"边 {r['gid']}",
                            "mode":      "walk",
                            "length_m":  round(float(r['length_m'] or 0), 1),
                            "hint":      "道路封闭，临时管制",
                            "geojson":   r['geojson'],
                        }
                        for r in rows
                    ])
            finally:
                conn.close()
        except Exception:
            return jsonify([]), 200

    # ---------- 测试模式：把图里所有边都列出来让前端选 ----------
    g = graph_builder.graph
    result = []
    for idx, (u, v, attrs) in enumerate(g.edges(data=True)):
        eid = attrs.get('edge_id', f'test_{idx}')
        result.append({
            "segmentId": eid,
            "name":      f"{u} → {v}",
            "mode":      attrs.get('mode', 'walk'),
            "length_m":  round(attrs.get('length_m', 0), 1),
            "hint":      "模拟封闭，测试绕行效果",
        })
    return jsonify(result)