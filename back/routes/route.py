# /api/route/* 蓝图，路径规划接口
from flask import Blueprint, request, current_app, jsonify
from back.services.route_service import plan_route, plan_multi_poi_route


route_bp = Blueprint('route', __name__)


@route_bp.route('/recommend-by-duration', methods=['POST'])
def recommend_by_duration():
    """
    4.4 时长约束路线推荐
    请求 JSON:
    {
      "maxDurationMin":   300,          // 必填，总游览时长（分钟）
      "origin":           [104.07, 30.65], // 可选，出发点
      "mode":             "walk",        // 可选，walk | metro
      "candidatePoiIds":  [1, 2, ...]   // 可选，候选 POI gid 列表
    }
    返回: { schemeList: [ {...} ] }
      每个 scheme 额外包含 includedPois / excludedPois / totalStayMin / budgetUsedPercent
    """
    from back.services.duration_recommend import recommend_by_duration as _recommend

    data = request.get_json(silent=True) or {}
    max_min = data.get('maxDurationMin')
    if not max_min or not isinstance(max_min, (int, float)) or max_min <= 0:
        return jsonify({"error": "maxDurationMin 必填且 > 0"}), 400

    origin = data.get('origin')
    mode = data.get('mode', 'walk')
    candidate_ids = data.get('candidatePoiIds')

    result = _recommend(
        current_app.graph_builder,
        max_duration_min=max_min,
        origin_xy=origin,
        mode=mode,
        candidate_poi_ids=candidate_ids,
    )

    if result is None:
        return jsonify({"error": "推荐失败（可能 POI 数据为空或路网不可达）"}), 404

    return jsonify(result)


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

    def _build_scheme(result, label):
        return {
            "schemeName": label,
            "geojson": {
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "geometry": result['geometry'],
                    "properties": {
                        "mode": mode,
                        "distance": result['total_distance_m'],
                        "duration": int(result['total_time_min']),
                        "transitCount": result['transit_count'],
                        "algorithm": algo
                    }
                }]
            },
            "segments": result['segments'],
            "total_distance_m": result['total_distance_m'],
            "total_time_min": int(result['total_time_min']),
            "transitCount": result['transit_count'],
            "algorithmName": algo,
            "backendCalcMs": result.get('backend_calc_ms'),
            "isBlocked": label.startswith('🚧'),
            "isSnapAdjusted": result.get('isSnapAdjusted', False),
            "snapWarnings": result.get('snap_warnings', []),
            "startSnapDistanceM": result.get('start_snap_distance_m', 0),
            "endSnapDistanceM":   result.get('end_snap_distance_m', 0),
        }

    if blocked:
        normal = plan_route(current_app.graph_builder, origin, dest, mode, algo,
                            blocked_segment_id=None)
        detour = plan_route(current_app.graph_builder, origin, dest, mode, algo,
                            blocked_segment_id=blocked)
        if normal is None and detour is None:
            return jsonify({"error": "无可达路径"}), 404
        schemes = []
        if normal:
            schemes.append(_build_scheme(normal, "推荐路线（原始）"))
        if detour:
            schemes.append(_build_scheme(detour, "🚧 绕行路线（已封闭）"))
        return jsonify({"schemeList": schemes})

    result = plan_route(current_app.graph_builder, origin, dest, mode, algo,
                        blocked_segment_id=None)
    if result is None:
        return jsonify({"error": "无可达路径"}), 404
    return jsonify({"schemeList": [_build_scheme(result, "推荐路线")]})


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
    poi_names  = data.get('poiNames') or None  # 🆕 前端可选传入 POI 名字

    # 🆕 调试日志：打印入参
    print(f'\n[multi-poi] ⚙️ preservedOrder={preserved} (前端传 preservedOrder={data.get("preservedOrder")})')
    print(f'[multi-poi] 📍 输入 {len(coords)} 个坐标')
    if poi_names:
        print(f'[multi-poi] 📛 名字: {poi_names}')

    if len(coords) < 2:
        return jsonify({"error": "poiCoords 至少需要 2 个坐标"}), 400

    result = plan_multi_poi_route(
        current_app.graph_builder, coords, mode=mode,
        preserved_order=preserved, blocked_segment_id=blocked,
        poi_names=poi_names,  # 🆕 传名字
    )

    if result is None:
        return jsonify({"error": "多景点规划失败（可能部分点位无连通路径）"}), 404

    # 🆕 调试日志：打印每个 scheme 的 visit_order
    for s in result.get('schemeList', []):
        vo = s.get('visit_order', [])
        print(f'[multi-poi] scheme={s.get("schemeName")} visit_order={vo} (len={len(vo)})')
    print(f'[multi-poi] 输入 {len(coords)} 个坐标 → {len(result["schemeList"])} 个方案')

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
                    # ===== 1️⃣ 真实标记 blocked=TRUE 的路段 =====
                    cur.execute("""
                        SELECT gid, node_from, node_to, road_name,
                               ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                               ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
                        FROM walk_edge
                        WHERE blocked = TRUE
                        LIMIT 50
                    """)
                    real_blocked = cur.fetchall()

                    result = []

                    for r in real_blocked:
                        result.append({
                            "segmentId": f"walk_{r['gid']}",
                            "name":      r['road_name'] or f"walk_edge_{r['gid']}",
                            "mode":      "walk",
                            "length_m":  round(float(r['length_m'] or 0), 1),
                            "hint":      "⚠️ 真实管制",
                            "isSuggestion": False,
                            "geojson":   r['geojson'],
                        })

                    # ===== 2️⃣ 兜底：最长的 10 条主干道（模拟施工/拥堵） =====
                    if not real_blocked:
                        cur.execute("""
                            SELECT gid, node_from, node_to, road_name,
                                   ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                                   ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
                            FROM walk_edge
                            ORDER BY length_m DESC
                            LIMIT 10
                        """)
                        for r in cur.fetchall():
                            road = r['road_name'] or f"主干道 edge_{r['gid']}"
                            result.append({
                                "segmentId": f"walk_{r['gid']}",
                                "name":      road,
                                "mode":      "walk",
                                "length_m":  round(float(r['length_m'] or 0), 1),
                                "hint":      "🛠️ 模拟施工封路",
                                "isSuggestion": True,
                                "geojson":   r['geojson'],
                            })

                    # ===== 3️⃣ 地铁线路（🚇 自动去重 + 记录同线反向 gid） =====
                    cur.execute("""
                        SELECT gid, name AS line_name,
                               ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                               ST_X(ST_StartPoint(ST_Transform(geom, 4326))) AS sx,
                               ST_Y(ST_StartPoint(ST_Transform(geom, 4326))) AS sy,
                               ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
                        FROM metro_line
                    """)
                    all_lines = cur.fetchall()

                    # 🔴 去重：起点 < 500m + 长度差 < 5% → 同线上下行
                    # 构建「代表 gid → 所有同线 gid」的映射
                    kept = []  # [(gid, length, sx, sy)] 已保留的代表
                    gid_groups = {}  # 代表 gid → [所有同线 gid 列表]
                    for r in sorted(all_lines, key=lambda x: float(x['length_m'] or 0), reverse=True):
                        sx, sy = float(r['sx'] or 0), float(r['sy'] or 0)
                        lm = float(r['length_m'] or 0)
                        dup_of = None
                        for kgid, kl, ksx, ksy in kept:
                            dist_m = ((ksx - sx) * 85000) ** 2 + ((ksy - sy) * 111000) ** 2
                            dist_m = dist_m ** 0.5
                            len_diff = abs(kl - lm) / max(kl, lm) if max(kl, lm) > 0 else 1
                            if dist_m < 500 and len_diff < 0.05:
                                dup_of = kgid
                                break
                        if dup_of:
                            gid_groups[dup_of].append(r['gid'])  # 同线反向 gid
                        else:
                            kept.append((r['gid'], lm, sx, sy))
                            gid_groups[r['gid']] = [r['gid']]

                        if len(kept) >= 5:
                            break

                    # 输出去重后的代表线路
                    gid_to_row = {r['gid']: r for r in all_lines}
                    for kgid, group in gid_groups.items():
                        if kgid not in gid_to_row:
                            continue
                        r = gid_to_row[kgid]
                        line_name = r['line_name'] or f"地铁线_{kgid}"
                        result.append({
                            "segmentId": f"metro_line_{kgid}",
                            "blockedSegmentIds": [f"metro_line_{g}" for g in group],  # 🆕 所有同线 gid
                            "name":      line_name,
                            "mode":      "metro",
                            "length_m":  round(float(r['length_m'] or 0), 1),
                            "hint":      f"🚇 模拟整线停运（屏蔽 {len(group)} 条上下行）",
                            "isSuggestion": True,
                            "geojson":   r['geojson'],
                        })

                    return jsonify(result)
            finally:
                conn.close()
        except Exception as e:
            print(f'[blocked-segments] PostGIS 异常: {e}')
            # PostGIS 挂了 → 从内存图里取所有边（测试模式兜底）
            g = graph_builder.graph
            result = []
            for idx, (u, v, attrs) in enumerate(g.edges(data=True)):
                eid = attrs.get('edge_id', f'edge_{idx}')
                result.append({
                    "segmentId": eid,
                    "name":      f"{u[:12]} → {v[:12]}",
                    "mode":      attrs.get('mode', 'walk'),
                    "length_m":  round(attrs.get('length_m', 0), 1),
                    "hint":      "🛠️ 内存图模拟封闭",
                    "isSuggestion": True,
                })
            return jsonify(result)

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