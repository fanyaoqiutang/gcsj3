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

    🆕 duration_recommend 模块可选：不存在时返回 501 让前端走本地贪心
    """
    import importlib
    data = request.get_json(silent=True) or {}
    max_min = data.get('maxDurationMin')
    if not max_min or not isinstance(max_min, (int, float)) or max_min <= 0:
        return jsonify({"error": "maxDurationMin 必填且 > 0"}), 400

    try:
        mod = importlib.import_module('back.services.duration_recommend')
        _recommend = getattr(mod, 'recommend_by_duration', None)
        if not _recommend:
            raise ImportError('recommend_by_duration 函数不存在')
    except (ImportError, ModuleNotFoundError):
        return jsonify({"error": "时长推荐模块未就绪，请使用手动规划模式", "moduleMissing": True}), 501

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

    import traceback

    # 🔴 封闭路段对比：同时计算「原始」和「封闭后」两套方案
    # 类似单点规划 /plan 接口的做法，让前端能清晰对比
    try:
        if blocked:
            # 先算不封闭的原始方案
            normal_result = plan_multi_poi_route(
                current_app.graph_builder, coords, mode=mode,
                preserved_order=preserved, blocked_segment_id=None,
                poi_names=poi_names,
            )
            # 再算封闭后的绕行方案
            blocked_result = plan_multi_poi_route(
                current_app.graph_builder, coords, mode=mode,
                preserved_order=preserved, blocked_segment_id=blocked,
                poi_names=poi_names,
            )

            if normal_result is None and blocked_result is None:
                return jsonify({"error": "多景点规划失败（可能部分点位无连通路径）"}), 404

            # 🔴 判断封闭路段是否真的影响了路径
            is_affected = True
            if normal_result and blocked_result:
                n_total = normal_result['schemeList'][0].get('total_distance_m', 0)
                b_total = blocked_result['schemeList'][0].get('total_distance_m', 0)
                if n_total > 0 and abs(n_total - b_total) / n_total < 0.01:  # 差异 < 1%
                    is_affected = False

            # 🔴 合并两个方案列表，打标签
            combined = []
            if normal_result:
                for s in normal_result['schemeList']:
                    s['isBlocked'] = False
                    s['schemeName'] = s.get('schemeName', '推荐路线') + '（原始）'
                    combined.append(s)
            if blocked_result:
                for s in blocked_result['schemeList']:
                    s['isBlocked'] = True
                    s['schemeName'] = '🚧 ' + s.get('schemeName', '绕行路线') + '（已封闭）'
                    combined.append(s)

            result = {"schemeList": combined, "blockedComparison": {"isAffected": is_affected, "blockedSegmentId": blocked}}
        else:
            result = plan_multi_poi_route(
                current_app.graph_builder, coords, mode=mode,
                preserved_order=preserved, blocked_segment_id=None,
                poi_names=poi_names,
            )
    except Exception as exc:
        tb = traceback.format_exc()
        print(f'\n🔴 [multi-poi] 后端崩溃！traceback:\n{tb}')
        import logging
        logging.getLogger(__name__).error('[multi-poi] 崩溃: %s', tb)
        return jsonify({"error": f"后端崩溃: {exc}", "traceback": tb}), 500

    if result is None:
        return jsonify({"error": "多景点规划失败（可能部分点位无连通路径）"}), 404

    # 🆕 调试日志：打印每个 scheme 的 visit_order
    for s in result.get('schemeList', []):
        vo = s.get('visit_order', [])
        bl = '🚧' if s.get('isBlocked') else ''
        print(f'[multi-poi] {bl} scheme={s.get("schemeName")} mode={s.get("routeMode")} algo={s.get("tsp_algorithm")} visit_order={vo} score={s.get("score")}')
    print(f'[multi-poi] 输入 {len(coords)} 个坐标 → {len(result["schemeList"])} 个方案')

    return jsonify(result)


@route_bp.route('/blocked-segments', methods=['GET'])
def blocked_segments():
    """
    查询当前系统中可临时封闭的道路边列表（前端用来让用户选封闭哪条）

    策略变更：不再列出全图所有边（几千米选一条不现实），
    而是精选 8-10 条「典型干扰场景」——确保每条都能在常见起终点规划里
    产生明显绕行差异，让用户真能对比出「绕」 vs 「不绕」的效果。

    返回格式:
    [
      {
        "segmentId": "walk_123",
        "name":      "宽窄巷子周边·长顺上街",
        "mode":      "walk",
        "length_m":  450.2,
        "hint":      "🛠️ 模拟施工封路 → 绕行后可能多走 300m"
      },
      ...
    ]
    """
    graph_builder = current_app.graph_builder
    g = graph_builder.graph
    result = []

    if graph_builder.use_postgis:
        try:
            from back.db.connection import get_connection
            conn = get_connection()
            try:
                with conn.cursor() as cur:
                    # ===== 1️⃣ 真实 blocked=TRUE 的路段（如果有）=====
                    cur.execute("""
                        SELECT gid, road_name,
                               ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                               ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
                        FROM walk_edge WHERE blocked = TRUE LIMIT 5
                    """)
                    for r in cur.fetchall():
                        result.append({
                            "segmentId": f"walk_{r['gid']}",
                            "name":      r['road_name'] or f"管制路段_{r['gid']}",
                            "mode":      "walk",
                            "length_m":  round(float(r['length_m'] or 0), 1),
                            "hint":      "⚠️ 真实管制",
                            "geojson":   r['geojson'],
                        })

                    # ===== 2️⃣ 精选 5 条典型主干道（按景点 POI 密度覆盖）=====
                    # 不再 ORDER BY length_m DESC，而是按「周边 POI 数量」降序
                    cur.execute("""
                        SELECT we.gid, we.road_name,
                               ST_Length(ST_Transform(we.geom, 4326)::geography) AS length_m,
                               ST_AsGeoJSON(ST_Transform(we.geom, 4326)) AS geojson
                        FROM walk_edge we
                        JOIN (
                            SELECT gid,
                                   (SELECT count(*) FROM scenic_spot sp
                                    WHERE ST_DWithin(
                                        ST_Transform(we.geom, 4326),
                                        ST_Transform(sp.geom, 4326), 0.003
                                    )) AS poi_count
                            FROM walk_edge we
                            WHERE blocked IS DISTINCT FROM TRUE
                        ) sub ON sub.gid = we.gid
                        WHERE sub.poi_count >= 1
                        ORDER BY sub.poi_count DESC,
                                 ST_Length(ST_Transform(we.geom, 4326)::geography) DESC
                        LIMIT 5
                    """)
                    for r in cur.fetchall():
                        road = r['road_name'] or f"景点主干道_{r['gid']}"
                        result.append({
                            "segmentId": f"walk_{r['gid']}",
                            "name":      road,
                            "mode":      "walk",
                            "length_m":  round(float(r['length_m'] or 0), 1),
                            "hint":      "🛠️ 模拟施工（景点密集区）",
                            "geojson":   r['geojson'],
                        })

                    # ===== 3️⃣ 地铁代表线（5 条，去重同线）=====
                    cur.execute("""
                        SELECT gid, name AS line_name,
                               ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                               ST_X(ST_StartPoint(ST_Transform(geom, 4326))) AS sx,
                               ST_Y(ST_StartPoint(ST_Transform(geom, 4326))) AS sy,
                               ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
                        FROM metro_line
                    """)
                    all_lines = cur.fetchall()
                    # 去重同线上下行
                    kept = []
                    gid_groups = {}
                    for r in sorted(all_lines, key=lambda x: float(x['length_m'] or 0), reverse=True):
                        sx, sy = float(r['sx'] or 0), float(r['sy'] or 0)
                        lm = float(r['length_m'] or 0)
                        dup_of = None
                        for kgid, kl, ksx, ksy in kept:
                            dist_m = ((ksx - sx) * 85000) ** 2 + ((ksy - sy) * 111000) ** 2
                            dist_m = dist_m ** 0.5
                            len_diff = abs(kl - lm) / max(kl, lm) if max(kl, lm) > 0 else 1
                            if dist_m < 500 and len_diff < 0.05:
                                dup_of = kgid; break
                        if dup_of:
                            gid_groups[dup_of].append(r['gid'])
                        else:
                            kept.append((r['gid'], lm, sx, sy))
                            gid_groups[r['gid']] = [r['gid']]
                        if len(kept) >= 5: break

                    gid_to_row = {r['gid']: r for r in all_lines}
                    for kgid, group in gid_groups.items():
                        if kgid not in gid_to_row: continue
                        r = gid_to_row[kgid]
                        result.append({
                            "segmentId": f"metro_line_{kgid}",
                            "blockedSegmentIds": [f"metro_line_{g}" for g in group],
                            "name":      r['line_name'] or f"地铁线_{kgid}",
                            "mode":      "metro",
                            "length_m":  round(float(r['length_m'] or 0), 1),
                            "hint":      f"🚇 整线停运（屏蔽 {len(group)} 条上下行）",
                            "isSuggestion": True,
                            "geojson":   r['geojson'],
                        })

                    if result:
                        return jsonify(result)
            finally:
                conn.close()
        except Exception as e:
            print(f'[blocked-segments] PostGIS 异常: {e}')

    # ---------- 测试/降级模式：从内存图精选 ----------
    # 精选 8 条最长 walk + 地铁代表线；name 用可读描述而非节点 ID
    def _readable_edge_name(u, v, attrs):
        """根据边两端 node 的经纬度 + 长度，生成人类可读的路段描述"""
        lon_u, lat_u = g.nodes[u].get('lon', 0), g.nodes[u].get('lat', 0)
        lon_v, lat_v = g.nodes[v].get('lon', 0), g.nodes[v].get('lat', 0)
        lm = attrs.get('length_m', 0)
        # 方位词：东西南北
        mid_lon = (lon_u + lon_v) / 2
        mid_lat = (lat_u + lat_v) / 2
        # 用节点总数的经纬度范围当参照
        all_lons = [g.nodes[n]['lon'] for n in g.nodes() if 'lon' in g.nodes[n]]
        all_lats = [g.nodes[n]['lat'] for n in g.nodes() if 'lat' in g.nodes[n]]
        if all_lons and all_lats:
            lo_min, lo_max = min(all_lons), max(all_lons)
            la_min, la_max = min(all_lats), max(all_lats)
            h_pos = '西' if mid_lon < (lo_min + lo_max) / 2 else '东'
            v_pos = '南' if mid_lat < (la_min + la_max) / 2 else '北'
        else:
            h_pos = v_pos = '中'
        # 长度分级
        if lm > 1500:
            road_type = '主干道'
        elif lm > 500:
            road_type = '次干道'
        else:
            road_type = '连廊路段'
        return f"{v_pos}{h_pos}部·{road_type}（{int(lm)}m）"

    test_items = []
    for u, v, attrs in g.edges(data=True):
        eid = attrs.get('edge_id', '')
        mode = attrs.get('mode', 'walk')
        lm = attrs.get('length_m', 0)
        if mode == 'walk' and lm > 100:
            test_items.append((lm, eid, mode, u, v, attrs))
    test_items.sort(key=lambda x: -x[0])  # 长度降序
    for lm, eid, mode, u, v, attrs in test_items[:8]:
        # 🆕 从内存图节点生成 geojson 坐标串，让前端能在地图上画出红色虚线
        lon_u, lat_u = g.nodes[u].get('lon', 0), g.nodes[u].get('lat', 0)
        lon_v, lat_v = g.nodes[v].get('lon', 0), g.nodes[v].get('lat', 0)
        geojson_obj = {
            "type": "LineString",
            "coordinates": [[lon_u, lat_u], [lon_v, lat_v]]
        }
        result.append({
            "segmentId": eid,
            "name":      _readable_edge_name(u, v, attrs),
            "mode":      mode,
            "length_m":  round(lm, 1),
            "hint":      "🛠️ 模拟施工/管制封路",
            "geojson":   geojson_obj,  # 🆕 降级模式也返回坐标
        })
    # 地铁代表线
    for u, v, attrs in g.edges(data=True):
        eid = attrs.get('edge_id', '')
        if eid.startswith('metro_') and '_line_' not in eid:
            line_gid = eid.split('_')[1] if '_' in eid else eid
            prefix = f'metro_line_{line_gid}'
            if not any(r['segmentId'] == prefix for r in result):
                result.append({
                    "segmentId": prefix,
                    "name":      f"地铁 {line_gid} 号线（整线停运）",
                    "mode":      "metro",
                    "hint":      "🚇 模拟地铁整线停运，强制绕行",
                })
    return jsonify(result[:12])