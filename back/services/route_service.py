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
            from back.db.connection import get_connection, fix_garbled_string
            conn = get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT gid, name FROM metro_station WHERE gid = ANY(%s)",
                        (list(metro_gids),)
                    )
                    for row in cur.fetchall():
                        node_id = f"metro_{row['gid']}"
                        # 🆕 用 fix_garbled_string 兜底修复可能的 GBK 乱码
                        raw_name = row['name'] or ''
                        names[node_id] = fix_garbled_string(raw_name) or raw_name or node_id
            finally:
                conn.close()
        except Exception:
            pass  # PostGIS 不可用时静默跳过

    # 🆕 walk 节点：如果 node_id 是纯数字（如 '123'），尝试生成可读描述
    # graph_builder 的 walk 节点通常用 node_from/node_to（数据库数字）
    # 这里用经纬度做 fallback 描述，避免前端显示一堆数字 ID
    for nid in path_node_ids:
        if nid in names:
            continue  # 已有 metro 站名
        # 如果 node_id 只是纯数字（数据库原始 ID），给个友好描述
        if nid.isdigit() or (nid.startswith('node_') and nid[5:].isdigit()):
            lon = graph.graph.nodes.get(nid, {}).get('lon', 0)
            lat = graph.graph.nodes.get(nid, {}).get('lat', 0)
            names[nid] = f"附近路段({lon:.3f},{lat:.3f})" if lon and lat else f"路段节点{nid}"

    return names


def plan_route(graph, origin_xy, dest_xy, mode='walk', algorithm='astar',
               blocked_segment_id=None, verbose=True):
    """
    verbose=False → 内部 stitch 调用时静默，避免多景点时刷屏
    """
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

        # 🆕 先收集到 to_remove，遍历完快照后统一删（避免遍历时删边影响迭代）
        # 🆕 prefix_match 只删 metro mode 的边！避免误删 transfer/walk 边
        to_remove = []
        for u, v, attrs in list(g.edges(data=True)):
            eid = attrs.get('edge_id', '')
            edge_mode = attrs.get('mode', 'walk')
            if eid == blocked_segment_id:
                to_remove.append((u, v, attrs))
            elif prefix_match and eid.startswith(prefix_match) and edge_mode == 'metro':
                # 🆕 加 edge_mode == 'metro' 过滤！防止 metro_285_transfer_xxx 被误匹配
                to_remove.append((u, v, attrs))

        for u, v, attrs in to_remove:
            if g.has_edge(u, v):   # 防御性：可能已被 mode filter 或前面删过
                removed_edges.append((u, v, attrs))
                g.remove_edge(u, v)

        if removed_edges:
            if verbose:
                print(f'[plan_route] 🚧 封闭屏蔽 {len(removed_edges)} 条边: {blocked_segment_id}')

    # 3. mode 严格过滤：walk 模式屏蔽 metro/transfer 边
    allowed_modes = _allowed_edge_modes(mode)
    filtered_edges = []
    # 🆕 同样：先收集后统一删 + has_edge 防御
    to_filter = []
    for u, v, attrs in list(g.edges(data=True)):
        if attrs.get('mode', 'walk') not in allowed_modes:
            to_filter.append((u, v, attrs))
    for u, v, attrs in to_filter:
        if g.has_edge(u, v):
            filtered_edges.append((u, v, attrs))
            g.remove_edge(u, v)

    # 4. 选算法求解 + 还边（try/finally 保证无论成功失败都还原）
    try:
        print(f'[plan_route] 🧭  algorithm="{algorithm}" → ', end='')
        if algorithm == 'dijkstra':
            print('进入 Dijkstra 分支')
            path, cost_sec, length_m = shortest_path_dijkstra(g, start, end)
        else:
            print('进入 A* 分支')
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

    if path is None:
        return None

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
        if mode == 'walk' and edge.get('edge_coords') and len(edge['edge_coords']) > 2:
            ec = edge['edge_coords']
            u_coord = coords[i + (1 if start_snap_dist > 10 else 0)]
            v_coord = coords[i + 1 + (1 if start_snap_dist > 10 else 0)]
            import math as _m
            def _d(a, b): return _m.hypot(a[0]-b[0], a[1]-b[1])
            if _d(ec[0], u_coord) > _d(ec[0], v_coord):
                ec = ec[::-1]
            seg_coords = list(ec)
            if _d(seg_coords[0], u_coord) > 0.0005:
                seg_coords.insert(0, u_coord)
            if _d(seg_coords[-1], v_coord) > 0.0005:
                seg_coords.append(v_coord)
        else:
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

    # 7. 精简日志：只打一行汇总，不逐段遍历
    mode_counter = {}
    for s in segments:
        m = s['mode']
        mode_counter[m] = mode_counter.get(m, 0) + 1
    if verbose:
        print(f'[plan_route] ✅ segments={mode_counter}  dist={length_m:.0f}m  time={cost_sec/60:.1f}min')

    # 8. 换乘次数 = 相邻段 mode 切换次数（跳过 transfer，只计 walk ↔ metro）
    # access 段归为 walk（access 是 snap 补偿的步行接驳，不是独立出行方式）
    transit_count = 0
    prev_mode = None
    for s in segments:
        m = s['mode']
        if m == 'transfer':
            continue
        if m == 'access':
            m = 'walk'   # 🆕 access 视为 walk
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
    多景点游览路线规划 —— 多算法并行 + 按 mode 独立评分排序取 Top K
      preserved_order=False → TSP 算法池 × 2mode → 每种 mode 内评分排序取 Top K=2
      preserved_order=True  → 按用户顺序 × 2mode（不做 TSP）
    返回 { schemeList: [ {...}, ... ] }  每种 mode 最多 2 个，已按 score 升序
    """
    from back.algorithms.tsp import (
        _build_pairwise_distances,
        nearest_neighbor, farthest_insertion, two_opt,
    )

    if not poi_coords or len(poi_coords) < 2:
        return None

    # ========== 🆕 性能监测：分 3 阶段计时 ==========
    import time as _time
    _T_ALL = _time.perf_counter()
    _perf = {
        'dist_matrix_ms': 0.0,   # 两两 POI Dijkstra 距离矩阵
        'tsp_pool_ms': 0.0,      # TSP 算法池（nearest + farthest + 2opt）
        'stitch_ms': 0.0,        # 逐段 plan_route stitch
        'stitch_count': 0,       # stitch 调用次数
        'mode': mode,
    }

    # 🔴 左侧出行方式决定后端返回哪些 mode（二选一，不混）
    # mode='walk'   → 只返回纯步行方案
    # mode='metro'  → 只返回地铁+步行混合方案（地铁方案里自然包含步行接驳段）
    ALL_MODES = ['walk'] if mode == 'walk' else ['metro']
    K_TOP = 2  # 按游览顺序配对后，保留前几组

    def _scheme_score(s):
        """综合评分：时间权重 60% + 距离权重 30% + 换乘惩罚 5"""
        time_min = s.get('total_time_min', 0)
        dist_km  = s.get('total_distance_m', 0) / 1000
        transit  = s.get('transitCount', 0) or 0
        return time_min * 0.6 + dist_km * 0.3 + transit * 5

    def _stitch_with_meta(order_idx, m, algo_name):
        """stitch 一条游览顺序为 walk/metro scheme 并打上算法元信息"""
        scheme = _stitch_segments(graph, poi_coords, order_idx, m,
                                  blocked_segment_id, poi_names=poi_names)
        if scheme is None:
            return None
        scheme['tsp_algorithm'] = algo_name
        scheme['visit_order']   = list(order_idx)
        scheme['routeMode']     = m
        scheme['schemeId']      = f"multi-{algo_name}-{'-'.join(str(x) for x in order_idx)[:20]}-{m}"
        scheme['score']         = _scheme_score(scheme)
        return scheme

    # ---------- TSP 自动排序 ----------
    if not preserved_order and len(poi_coords) > 2:
        _t0 = _time.perf_counter()
        dist_matrix, _ = _build_pairwise_distances(poi_coords, graph)
        _perf['dist_matrix_ms'] = round((_time.perf_counter() - _t0) * 1000, 2)

        _t1 = _time.perf_counter()
        # 2 种 TSP 启发式（距离矩阵估分，0 成本）
        candidates = []
        for algo_name, algo_fn in [
            ('nearest-neighbor',   nearest_neighbor),
            ('farthest-insertion', farthest_insertion),
        ]:
            order_idx, total = algo_fn(dist_matrix, 0)
            candidates.append((algo_name, order_idx, total))

        # 如果两种启发式产出相同游览顺序 → 对它跑 2-opt 看能不能优化出不同的
        seen = set(tuple(o) for _, o, _ in candidates)
        if len(seen) < K_TOP:
            # 选距离矩阵估分更好的那个跑 2-opt
            candidates.sort(key=lambda x: x[2] or float('inf'))
            base_name, base_order, _ = candidates[0]
            opt_order, opt_total = two_opt(list(base_order), dist_matrix, 0)
            opt_tup = tuple(opt_order)
            if opt_tup not in seen and opt_total < (candidates[0][2] or 0) - 1e-6:
                candidates.append((f'{base_name}+2opt', opt_order, opt_total))
                seen.add(opt_tup)

        # 按距离矩阵估分排序 → 取前 K 种不同游览顺序
        candidates.sort(key=lambda x: x[2] or float('inf'))
        unique_candidates = []
        seen2 = set()
        for name, order, total in candidates:
            tup = tuple(order)
            if tup not in seen2:
                seen2.add(tup)
                unique_candidates.append((name, order, total))
            if len(unique_candidates) >= K_TOP:
                break

        _perf['tsp_pool_ms'] = round((_time.perf_counter() - _t1) * 1000, 2)
        print(f'[multi-poi] TSP 算法候选: {[(n, o) for n, o, _ in unique_candidates]}')

        # 🔴 只对 Top K 种游览顺序做完整 stitch
        _t2 = _time.perf_counter()
        raw_schemes = []
        for algo_name, order_idx, _ in unique_candidates:
            for m in ALL_MODES:
                s = _stitch_with_meta(order_idx, m, algo_name)
                if s:
                    raw_schemes.append(s)

        _perf['stitch_ms'] = round((_time.perf_counter() - _t2) * 1000, 2)
        _perf['stitch_count'] = len(raw_schemes)

        if raw_schemes:
            group_map = {}
            for s in raw_schemes:
                ok = '-'.join(str(x) for x in s['visit_order'])
                if ok not in group_map:
                    group_map[ok] = {'walk': None, 'metro': None, 'best_score': float('inf')}
                g = group_map[ok]
                g[s['routeMode']] = s
                g['best_score'] = min(g['best_score'], s['score'])

            ordered_groups = sorted(group_map.values(), key=lambda g: g['best_score'])

            result = []
            for rank, g in enumerate(ordered_groups[:K_TOP], start=1):
                for m in ['walk', 'metro']:
                    s = g[m]
                    if s:
                        s['rankInMode'] = rank
                        tag = '·地铁' if m == 'metro' else ''
                        s['schemeName'] = f"推荐路线{rank}{tag}"
                        result.append(s)

            # 🆕 性能汇总挂到每个 scheme 里
            _total_ms = round((_time.perf_counter() - _T_ALL) * 1000, 2)
            _perf['total_ms'] = _total_ms
            for s in result:
                s['algoPerformance'] = dict(_perf)
            _print_perf_summary(_perf)
            return {"schemeList": result}

    # ---------- 手动排序：用户自定义顺序 ----------
    # 走到这里说明 preserved_order=True 或 POI 数量 <= 2
    _t0m = _time.perf_counter()
    dist_matrix_manual, _ = _build_pairwise_distances(poi_coords, graph)
    _perf['dist_matrix_ms'] = round((_time.perf_counter() - _t0m) * 1000, 2)

    _t1m = _time.perf_counter()
    # Top 1：用户原顺序
    manual_candidates = [('用户原顺序', list(range(len(poi_coords))), 0)]
    # Top 2：用户原顺序经过 2-opt 优化（距离矩阵估分）
    opt_order, opt_total = two_opt(list(range(len(poi_coords))), dist_matrix_manual, 0)
    if tuple(opt_order) != tuple(range(len(poi_coords))):
        manual_candidates.append(('用户顺序+2opt优化', opt_order, opt_total))
    _perf['tsp_pool_ms'] = round((_time.perf_counter() - _t1m) * 1000, 2)

    _t2m = _time.perf_counter()
    raw_schemes = []
    for algo_name, order_idx, _ in manual_candidates:
        for m in ALL_MODES:
            s = _stitch_with_meta(order_idx, m, algo_name)
            if s:
                raw_schemes.append(s)
    _perf['stitch_ms'] = round((_time.perf_counter() - _t2m) * 1000, 2)
    _perf['stitch_count'] = len(raw_schemes)

    if not raw_schemes:
        return None

    # 手动模式也按游览顺序配对 → 排序 → 截断
    group_map = {}
    for s in raw_schemes:
        ok = '-'.join(str(x) for x in s['visit_order'])
        if ok not in group_map:
            group_map[ok] = {'walk': None, 'metro': None, 'best_score': float('inf')}
        g = group_map[ok]
        g[s['routeMode']] = s
        g['best_score'] = min(g['best_score'], s['score'])

    ordered_groups = sorted(group_map.values(), key=lambda g: g['best_score'])

    result = []
    for rank, g in enumerate(ordered_groups[:K_TOP], start=1):
        for m in ['walk', 'metro']:
            s = g[m]
            if s:
                s['rankInMode'] = rank
                tag = '·地铁' if m == 'metro' else ''
                if s['tsp_algorithm'] == 'preserved-order':
                    s['schemeName'] = f"按用户顺序{tag}"
                else:
                    s['schemeName'] = f"推荐路线{rank}{tag}"
                result.append(s)

    _total_ms = round((_time.perf_counter() - _T_ALL) * 1000, 2)
    _perf['total_ms'] = _total_ms
    for s in result:
        s['algoPerformance'] = dict(_perf)
    _print_perf_summary(_perf)
    return {"schemeList": result}


def _print_perf_summary(p):
    """打印漂亮的性能对照表到后端控制台（独立辅助函数，纯打印）"""
    t = p.get('total_ms', 0)
    dm = p.get('dist_matrix_ms', 0)
    tp = p.get('tsp_pool_ms', 0)
    st = p.get('stitch_ms', 0)
    cnt = p.get('stitch_count', 0)
    if t < 1:
        print(f'[multi-poi] ⚡ 性能汇总 (mode={p.get("mode","?")}, 总计 <1ms)')
        return
    print('\n' + '=' * 60)
    print(f'[multi-poi] ⚡ 性能汇总 (mode={p.get("mode","?")}, 总计 {t:.1f}ms)')
    print('-' * 60)
    print(f'  🧩 两两距离矩阵 (Dijkstra)  {dm:>8.2f}ms  ({dm/t*100:.0f}%)')
    print(f'  🧠 TSP 算法池 排序          {tp:>8.2f}ms  ({tp/t*100:.0f}%)')
    print(f'  🧵 逐段 stitch ({cnt}次)    {st:>8.2f}ms  ({st/t*100:.0f}%)')
    print('=' * 60 + '\n')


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
            verbose=False,
        )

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