# 路径规划业务层
# 编排流程：坐标匹配 → 选算法 → 求解 → 组装 GeoJSON
import time

from back.algorithms.dijkstra import shortest_path_dijkstra
from back.algorithms.astar import shortest_path_astar


# ---------- 辅助：节点名解析 ----------
def _resolve_node_names(graph, path_node_ids):
    """
    把路径上的 node_id 解析成可读名字
    metro_123 → 从 metro_station 表拿站名
    普通 walk 节点 → 保持 node_id（或从 walk_node 表拿名字，如果有）
    """
    names = {}
    metro_gids = set()
    for nid in path_node_ids:
        names[nid] = nid  # 默认用 node_id
        if nid.startswith('metro_'):
            try:
                metro_gids.add(int(nid.split('_', 1)[1]))
            except (ValueError, IndexError):
                pass

    if metro_gids:
        try:
            from back.db.connection import get_connection
            conn = get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT gid, name FROM metro_station WHERE gid = ANY(%s)",
                        (list(metro_gids),)
                    )
                    for row in cur.fetchall():
                        node_id = f"metro_{row['gid']}"
                        names[node_id] = row['name']
            finally:
                conn.close()
        except Exception:
            pass  # PostGIS 不可用时静默跳过

    return names


def plan_route(graph, origin_xy, dest_xy, mode='walk', algorithm='astar',
               blocked_segment_id=None):
    """
    参数:
      graph:              GraphBuilder 实例（有 .graph / .nearest_node / .node_coords）
      origin_xy, dest_xy: [lon, lat]
      mode:               'walk' | 'metro'
      algorithm:          'dijkstra' | 'astar'
      blocked_segment_id: 可选，临时屏蔽的边标识（edge_id 属性）
    返回: { total_distance_m, total_time_min, segments, geometry, ... } 或 None
    """
    g = graph.graph
    t0 = time.perf_counter()

    # 1. 坐标匹配（🆕 metro 模式优先 metro 节点）
    start = graph.nearest_node(origin_xy[0], origin_xy[1], mode=mode)
    end   = graph.nearest_node(dest_xy[0], dest_xy[1],   mode=mode)
    if start is None or end is None:
        print(f'[plan_route] ❌ nearest_node 返回 None (mode={mode})')
        return None

    from back.algorithms.haversine import haversine_m
    node_coords = graph.node_coords
    start_snap_dist = haversine_m(origin_xy[0], origin_xy[1],
                                  node_coords[start][0], node_coords[start][1])
    end_snap_dist = haversine_m(dest_xy[0], dest_xy[1],
                                node_coords[end][0], node_coords[end][1])
    SNAP_WARN_THRESHOLD = 500
    snap_warnings = []
    if start_snap_dist > SNAP_WARN_THRESHOLD:
        snap_warnings.append(f"起点偏离路网节点 {start_snap_dist:.0f}m，可能不在路网覆盖范围内")
    if end_snap_dist > SNAP_WARN_THRESHOLD:
        snap_warnings.append(f"终点偏离路网节点 {end_snap_dist:.0f}m，可能不在路网覆盖范围内")
    print(f'[plan_route] mode={mode}, start={start} snap偏差={start_snap_dist:.0f}m, end={end} snap偏差={end_snap_dist:.0f}m')

    # 2. 封闭路段绕行：临时删边
    removed_edges = []  # 保存被删的边，跑完后还原
    if blocked_segment_id:
        # 🔴 两种匹配模式：
        #   walk_57          → 精确匹配一条 walk_edge
        #   metro_line_3     → 前缀匹配，屏蔽 metro_3_* 整条地铁线
        prefix_match = None
        if blocked_segment_id.startswith('metro_line_'):
            line_gid = blocked_segment_id.replace('metro_line_', '')
            prefix_match = f'metro_{line_gid}_'

        for u, v, attrs in list(g.edges(data=True)):
            eid = attrs.get('edge_id', '')
            if eid == blocked_segment_id:          # 精确匹配 walk_edge
                removed_edges.append((u, v, attrs))
                g.remove_edge(u, v)
            elif prefix_match and eid.startswith(prefix_match):  # 前缀匹配地铁线
                removed_edges.append((u, v, attrs))
                g.remove_edge(u, v)

        if removed_edges:
            print(f'[plan_route] 🚧 封闭屏蔽 {len(removed_edges)} 条边: {blocked_segment_id}')

    # 3. mode 严格过滤：walk 模式屏蔽 metro/transfer 边
    allowed_modes = _allowed_edge_modes(mode)
    filtered_edges = []
    for u, v, attrs in list(g.edges(data=True)):
        if attrs.get('mode', 'walk') not in allowed_modes:
            filtered_edges.append((u, v, attrs))
            g.remove_edge(u, v)

    # 4. 选算法求解 + 还边（try/finally 保证无论成功失败都还原）
    try:
        if algorithm == 'dijkstra':
            path, cost_sec, length_m = shortest_path_dijkstra(g, start, end)
        else:
            path, cost_sec, length_m = shortest_path_astar(g, start, end)

        # 🆕 调试：不可达时打印连通性分析
        if path is None:
            import networkx as _nx
            # 去掉 mode 限制后再查（看看是不是 mode 过滤导致不可达）
            if filtered_edges:
                # 暂时还原所有边再测
                for u, v, attrs in filtered_edges:
                    g.add_edge(u, v, **attrs)
                try:
                    full_path = _nx.shortest_path(g, start, end, weight='weight')
                    print(f'[plan_route] 🔍 mode={mode} 下不可达，但去掉 mode 限制后可达！'
                          f'→ 原因可能是起点/终点是 walk 节点但中间必须走 metro，或反之')
                except _nx.NetworkXNoPath:
                    print(f'[plan_route] 🔍 即使去掉所有限制，{start}→{end} 仍不可达！'
                          f'→ 这是真的路网断了（不同连通分量）')
                finally:
                    # 恢复过滤状态
                    for u, v, attrs in filtered_edges:
                        if g.has_edge(u, v):
                            g.remove_edge(u, v)
            else:
                print(f'[plan_route] 🔍 {start}→{end} 不可达（模式过滤后仍不可达）')

    except Exception as e:
        print(f'[plan_route] ❌ 算法异常: {e}')
        raise
    finally:
        # 5. 还边（无论成功与否）
        for u, v, attrs in filtered_edges:
            g.add_edge(u, v, **attrs)
        for u, v, attrs in removed_edges:
            g.add_edge(u, v, **attrs)

    # 5. 组装轨迹 GeoJSON coords + 节点名
    node_names = _resolve_node_names(g, path)
    coords = [[g.nodes[n]['lon'], g.nodes[n]['lat']] for n in path]

    if start_snap_dist > 10:
        coords.insert(0, [origin_xy[0], origin_xy[1]])
    if end_snap_dist > 10:
        coords.append([dest_xy[0], dest_xy[1]])

    # 6. 组装 segments（带节点名 + 换乘标注 + 段轨迹）
    segments = []
    if start_snap_dist > 10:
        real_start = [origin_xy[0], origin_xy[1]]
        snap_start = [g.nodes[path[0]]['lon'], g.nodes[path[0]]['lat']]
        real_snap = haversine_m(real_start[0], real_start[1], snap_start[0], snap_start[1])
        segments.append({
            "mode": "access",
            "from": "USER_ORIGIN", "to": path[0],
            "fromName": "起点(用户选择)",
            "toName": node_names.get(path[0], path[0]),
            "distance_m": round(real_snap, 1),
            "time_sec":   round(real_snap / 1.4, 1),
            "coords": [real_start, snap_start],
            "isSnapFix": True,
        })

    for i in range(len(path) - 1):
        u, v = path[i], path[i + 1]
        edge = g[u][v]
        mode = edge.get('mode', 'walk')
        seg_coords = [coords[i + (1 if start_snap_dist > 10 else 0)],
                      coords[i + 1 + (1 if start_snap_dist > 10 else 0)]]
        seg = {
            "mode": mode,
            "from": u, "to": v,
            "fromName": node_names.get(u, u),
            "toName":   node_names.get(v, v),
            "distance_m": round(edge.get('length_m', 0), 1),
            "time_sec":   round(edge.get('weight', 0), 1),
            "coords":     seg_coords,
        }
        if mode == 'transfer':
            if u.startswith('metro_'):
                seg['transferNote'] = f"🚇 从 {node_names.get(u, '地铁')} 出站步行"
            elif v.startswith('metro_'):
                seg['transferNote'] = f"🚶 步行到 {node_names.get(v, '地铁')} 进站"
        elif mode == 'metro':
            seg['transferNote'] = f"🚇 {node_names.get(u,'')} → {node_names.get(v,'')}"
        segments.append(seg)

    if end_snap_dist > 10:
        snap_end = [g.nodes[path[-1]]['lon'], g.nodes[path[-1]]['lat']]
        real_end = [dest_xy[0], dest_xy[1]]
        real_snap = haversine_m(snap_end[0], snap_end[1], real_end[0], real_end[1])
        segments.append({
            "mode": "access",
            "from": path[-1], "to": "USER_DEST",
            "fromName": node_names.get(path[-1], path[-1]),
            "toName": "终点(用户选择)",
            "distance_m": round(real_snap, 1),
            "time_sec":   round(real_snap / 1.4, 1),
            "coords": [snap_end, real_end],
            "isSnapFix": True,
        })

    # 7. 🆕 调试日志：打印 segment 明细
    mode_counter = {}
    for s in segments:
        m = s['mode']
        mode_counter[m] = mode_counter.get(m, 0) + 1
    print(f'[plan_route] ✅ path {start}→{end} ({mode})')
    print(f'[plan_route]    📊 segments: {mode_counter}')
    for i, s in enumerate(segments):
        print(f'[plan_route]    [{i}] {s["mode"]:8s} {s["fromName"]} → {s["toName"]} ({s["distance_m"]:.0f}m)')

    # 8. 换乘次数 = 相邻段 mode 切换次数（跳过 transfer，只计 walk ↔ metro）
    transit_count = 0
    prev_mode = None
    for s in segments:
        m = s['mode']
        if m == 'transfer':
            continue
        if prev_mode is not None and m != prev_mode:
            transit_count += 1
        prev_mode = m

    calc_ms = round((time.perf_counter() - t0) * 1000, 1)

    access_dist_m = sum(s['distance_m'] for s in segments if s.get('isSnapFix'))
    access_time_sec = sum(s['time_sec'] for s in segments if s.get('isSnapFix'))

    return {
        "start_node": start,
        "end_node": end,
        "start_snap_distance_m": round(start_snap_dist, 1),
        "end_snap_distance_m":   round(end_snap_dist, 1),
        "snap_warnings":        snap_warnings,
        "isSnapAdjusted":       start_snap_dist > SNAP_WARN_THRESHOLD or end_snap_dist > SNAP_WARN_THRESHOLD,
        "total_distance_m": round(length_m + access_dist_m, 1),
        "total_time_sec":   round(cost_sec + access_time_sec, 1),
        "total_time_min":   round((cost_sec + access_time_sec) / 60, 1),
        "transit_count":    transit_count,
        "segments": segments,
        "geometry": {
            "type": "LineString",
            "coordinates": coords
        },
        "backend_calc_ms": calc_ms,
        "algorithm": algorithm,
    }


def plan_multi_poi_route(graph, poi_coords, mode='walk', preserved_order=False,
                          blocked_segment_id=None, poi_names=None):
    """
    多景点游览路线规划（4.3 多维度方案：walk-only vs metro 对比）
      preserved_order=False → TSP 启发式自动排序 → 每种启发式同时出 walk-only + metro
      preserved_order=True  → 按用户传入顺序  → 同时出 walk-only + metro
    poi_names: 可选，每个 POI 对应的名字列表（和 poi_coords 等长）
    返回 { schemeList: [ {...}, ... ] }  最多 4 个方案（2启发式 × 2mode）
    """
    from back.algorithms.tsp import _build_pairwise_distances, nearest_neighbor, farthest_insertion

    if not poi_coords or len(poi_coords) < 2:
        return None

    BASE_MODES = ['walk', 'metro']

    def _build_order_schemes(order_idx, base_id, base_name, tsp_algo):
        out = []
        for m in BASE_MODES:
            scheme = _stitch_segments(graph, poi_coords, order_idx, m,
                                      blocked_segment_id, poi_names=poi_names)
            if scheme is None:
                continue
            scheme['tsp_algorithm'] = tsp_algo
            scheme['visit_order'] = order_idx
            scheme['routeMode'] = m
            scheme['schemeName'] = f"{base_name}{'·地铁' if m == 'metro' else ''}"
            scheme['schemeId'] = f"{base_id}-{m}"
            out.append(scheme)
        return out

    # ---------- TSP 自动排序（用 walk-only 距离矩阵求顺序） ----------
    if not preserved_order and len(poi_coords) > 2:
        dist_matrix, _ = _build_pairwise_distances(poi_coords, graph)

        schemes = []
        algo_label_map = {'nearest-neighbor': 'A', 'farthest-insertion': 'B'}
        for algo_name, order_fn in [('nearest-neighbor', nearest_neighbor),
                                     ('farthest-insertion', farthest_insertion)]:
            order_idx, _ = order_fn(dist_matrix, start_idx=0)
            base_id = f"multi-{algo_label_map[algo_name]}"
            schemes.extend(_build_order_schemes(
                order_idx, base_id, _label_for_algo(algo_name), algo_name))

        if schemes:
            return {"schemeList": schemes}

    # ---------- 手动排序 / 降级 ----------
    schemes = _build_order_schemes(
        list(range(len(poi_coords))), 'multi-manual', '按用户顺序', 'preserved-order')
    if not schemes:
        return None
    return {"schemeList": schemes}


def _stitch_segments(graph, coords, order_idx, mode, blocked_segment_id, poi_names=None):
    """
    按给定顺序依次调 plan_route，把每段的 GeoJSON 拼接
    ⚠️ 不做任何直线 fallback！路网不通就是不通
    """
    all_segments = []
    all_coords = []
    total_distance = 0.0
    total_time_sec = 0.0
    total_transit = 0
    backend_calc_ms = 0.0
    failed_segments = []  # 🆕 记录失败的段
    seg_pieces = []  # 🆕 记录每段成功返回的 piece

    for seg_i in range(len(order_idx) - 1):
        i = order_idx[seg_i]
        j = order_idx[seg_i + 1]
        from_name = poi_names[i] if poi_names else f'点{i+1}'
        to_name   = poi_names[j] if poi_names else f'点{j+1}'

        piece = plan_route(
            graph, coords[i], coords[j],
            mode=mode, algorithm='astar',
            blocked_segment_id=blocked_segment_id,
        )

        # 🆕 主模式不通 → 尝试地铁（哪怕用户选了 walk）
        if piece is None and mode != 'metro':
            piece = plan_route(
                graph, coords[i], coords[j],
                mode='metro', algorithm='astar',
                blocked_segment_id=blocked_segment_id,
            )
            if piece is not None:
                print(f'[multi-poi] 💡 {from_name}→{to_name} walk 不通，metro 打通了')

        if piece is None:
            # 🆕 真的不通 → 明确记录，不造假
            print(f'[multi-poi] ❌ 路段 {from_name}({coords[i]}) → {to_name}({coords[j]}) 路网不通，跳过')
            failed_segments.append({
                'fromName': from_name, 'toName': to_name,
                'fromCoord': coords[i], 'toCoord': coords[j]
            })
            seg_pieces.append(None)
            continue

        # 成功：拼接 coords
        seg_coords = piece['geometry']['coordinates']
        if seg_i == 0:
            all_coords.extend(seg_coords)
        else:
            all_coords.extend(seg_coords[1:])

        total_distance += piece['total_distance_m']
        total_time_sec += piece['total_time_sec']
        total_transit += piece['transit_count']
        backend_calc_ms += piece.get('backend_calc_ms', 0)
        seg_pieces.append(piece)

        # 本 segment 带 coords + mode 统计（🆕 保留地铁/换乘信息）
        km = round(piece['total_distance_m'] / 1000, 1)
        node_segs = piece.get('segments', [])
        mode_set = set(s.get('mode', 'walk') for s in node_segs)
        has_metro = 'metro' in mode_set
        has_transfer = 'transfer' in mode_set
        primary_mode = 'metro' if has_metro else 'walk'
        seg_transit = piece.get('transit_count', 0)
        all_segments.append({
            "fromLabel": from_name,
            "toLabel":   to_name,
            "distanceKm": km,
            "distanceM":  round(piece['total_distance_m'], 1),
            "durationMin": round(piece['total_time_min'], 1),
            "primaryMode": primary_mode,          # 🆕 'metro' | 'walk'
            "hasMetro": has_metro,                # 🆕 是否含地铁
            "hasTransfer": has_transfer,          # 🆕 是否含换乘
            "transferCount": seg_transit,         # 🆕 这段内换乘次数
            "coords":     seg_coords,
            "isFallback": False,
            "nodeSegments": node_segs,            # 🆕 嵌套节点级（含 mode='metro'）
        })

    if not all_coords:
        print(f'[multi-poi] 所有段都不通，整条放弃')
        return None

    scheme = {
        "schemeId": "multi",
        "total_distance_m": round(total_distance, 1),
        "total_time_min":   round(total_time_sec / 60, 1),
        "transitCount":     total_transit,
        "isPartial":        len(failed_segments) > 0,     # 🆕 标记不完整
        "failedSegments":   failed_segments,               # 🆕 哪些段失败了
        "geojson": {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": all_coords},
                "properties": {"mode": mode}
            }]
        },
        "segments": all_segments,
        "backend_calc_ms": round(backend_calc_ms, 1),
    }
    return scheme


def _allowed_edge_modes(user_mode):
    """
    根据用户选择的出行方式，返回图中允许参与最短路的边 mode 集合

    用户 mode      →  允许的边 mode
    -------------------------------------
    'walk'        →  {'walk'}                    纯步行，屏蔽地铁和换乘
    'metro'       →  {'walk', 'metro', 'transfer'} 地铁+步行混合
    其他/未知     →  {'walk', 'metro', 'transfer'} 全放行
    """
    if user_mode == 'walk':
        return {'walk'}
    return {'walk', 'metro', 'transfer'}


def _label_for_algo(name):
    return {
        'nearest-neighbor':    '方案A（最近邻启发）',
        'farthest-insertion':  '方案B（最远插入启发）',
    }.get(name, name)