# 4.4 时长约束路线推荐
# 两阶段策略：
#   Phase 1: 粗筛 — 按 flow_index 取 top N，缩小候选集
#   Phase 2: 精算 — 真实路网距离贪心 + TSP 排序
import math
import time

from back.algorithms.dijkstra import shortest_path_dijkstra
from back.services.route_service import plan_route, _stitch_segments


def recommend_by_duration(graph_builder, max_duration_min,
                          origin_xy=None, mode='walk',
                          candidate_poi_ids=None):
    t0 = time.perf_counter()

    pois = _fetch_candidate_pois(candidate_poi_ids)
    if not pois:
        print('[duration-recommend] ❌ 候选 POI 为空')
        return None

    start_coord = origin_xy
    if start_coord is None and pois:
        start_coord = [pois[0]['lon'], pois[0]['lat']]

    # Phase 1: 粗筛 — 按 flow_index 取 top 40，避免对 216 个 POI 全跑 Dijkstra
    CANDIDATE_LIMIT = 40
    pois_sorted = sorted(pois, key=lambda p: p['flow_index'], reverse=True)
    top_pois = pois_sorted[:CANDIDATE_LIMIT]
    print(f'[duration-recommend] 候选 POI {len(pois)} → 粗筛 top {len(top_pois)}')

    # Phase 2: 真实路网距离贪心
    selected, excluded = _greedy_real_density(
        graph_builder, top_pois, start_coord, max_duration_min, mode
    )

    if len(selected) < 2:
        print(f'[duration-recommend] ❌ 时间预算 {max_duration_min}min 太紧，'
              f'只能选 {len(selected)} 个 POI')
        scheme = _build_fallback_scheme(selected, excluded, max_duration_min)
        return {"schemeList": [scheme]}

    # Phase 3: TSP 重新排序（起点固定为 origin）
    selected_coords = [[p['lon'], p['lat']] for p in selected]
    selected_names = [p['name'] for p in selected]
    tsp_order = _tsp_optimize(graph_builder, selected_coords, start_coord, mode)

    if tsp_order is None:
        tsp_order = list(range(len(selected_coords)))

    ordered_coords = [selected_coords[i] for i in tsp_order]
    ordered_names = [selected_names[i] for i in tsp_order]
    ordered_selected = [selected[i] for i in tsp_order]

    # Phase 4: stitch 拼接路线
    coords_for_stitch = [start_coord] + ordered_coords
    names_for_stitch = ['出发点'] + ordered_names
    scheme = _stitch_segments(
        graph_builder, coords_for_stitch, list(range(len(coords_for_stitch))),
        mode=mode, blocked_segment_id=None, poi_names=names_for_stitch,
    )

    if scheme is None:
        print('[duration-recommend] ❌ 路径拼接失败')
        return None

    # 补充统计字段
    total_stay = sum(p['stay_min'] for p in ordered_selected)
    total_move_min = scheme['total_time_min']
    budget_used = min(1.0, (total_stay + total_move_min) / max_duration_min)

    scheme['schemeId'] = 'duration-recommend'
    scheme['schemeName'] = f'{max_duration_min}分钟时长推荐'
    scheme['includedPois'] = [
        {
            'gid': p['gid'],
            'name': p['name'],
            'stay_min': p['stay_min'],
            'flow_index': p['flow_index'],
            'density': p.get('_density', 0),
            'lon': p['lon'],
            'lat': p['lat'],
        }
        for p in ordered_selected
    ]
    scheme['excludedPois'] = [
        {
            'gid': p['gid'],
            'name': p['name'],
            'stay_min': p['stay_min'],
            'flow_index': p['flow_index'],
            'reason': p.get('_exclude_reason', '时间不足'),
        }
        for p in excluded
    ]
    scheme['totalStayMin'] = round(total_stay, 1)
    scheme['totalMoveMin'] = round(total_move_min, 1)
    scheme['budgetUsedPercent'] = round(budget_used * 100, 1)
    scheme['budgetMaxMin'] = max_duration_min
    scheme['algorithmName'] = 'real-network-greedy + TSP'
    scheme['backend_calc_ms'] = round((time.perf_counter() - t0) * 1000, 1)

    print(f'[duration-recommend] ✅ 选中 {len(ordered_selected)} POI / 排除 {len(excluded)} '
          f'/ 总耗时 {total_stay + total_move_min:.0f}min / 预算使用率 {budget_used*100:.0f}%'
          f' / TSP顺序={tsp_order}')

    return {"schemeList": [scheme]}


# ------------------------------------------------------------
# Phase 2: 真实路网距离贪心
# ------------------------------------------------------------
def _greedy_real_density(graph_builder, pois, start_coord, max_duration_min, mode):
    """
    价值密度 = flow_index / (stay_min + 真实路网移动时间)
    用 Dijkstra 按需计算 a→b 的真实路网时间，带缓存。
    """
    # 预匹配所有 POI 到路网节点
    g = graph_builder.graph
    allowed_modes = _allowed_edge_modes(mode)

    poi_nodes = {}
    for p in pois:
        n = graph_builder.nearest_node(p['lon'], p['lat'], mode=mode)
        poi_nodes[p['gid']] = n

    start_node = graph_builder.nearest_node(start_coord[0], start_coord[1], mode=mode)

    # 距离缓存：(from_gid, to_gid) → (distance_m, time_sec)
    # gid=__start__ 代表出发点
    dist_cache = {}

    def _real_travel_time_min(from_gid, to_gid):
        key = (from_gid, to_gid)
        if key in dist_cache:
            return dist_cache[key]

        if from_gid == '__start__':
            fn = start_node
        else:
            fn = poi_nodes.get(from_gid)
        tn = poi_nodes.get(to_gid)

        if fn is None or tn is None:
            dist_cache[key] = float('inf')
            return float('inf')

        # 临时过滤 mode
        filtered = []
        to_filter = []
        for u, v, attrs in list(g.edges(data=True)):
            if attrs.get('mode', 'walk') not in allowed_modes:
                to_filter.append((u, v, attrs))
        for u, v, attrs in to_filter:
            if g.has_edge(u, v):
                filtered.append((u, v, attrs))
                g.remove_edge(u, v)

        try:
            _, cost_sec, length_m = shortest_path_dijkstra(g, fn, tn)
        except Exception:
            cost_sec, length_m = None, None
        finally:
            for u, v, attrs in filtered:
                g.add_edge(u, v, **attrs)

        if cost_sec is None:
            dist_cache[key] = float('inf')
            return float('inf')

        t_min = cost_sec / 60.0
        dist_cache[key] = t_min
        return t_min

    # 贪心循环
    remaining_budget = max_duration_min
    selected = []
    excluded = []
    current_gid = '__start__'
    candidates = list(pois)

    while candidates:
        best = None
        best_density = -1
        best_move_min = 0

        for c in candidates:
            move_min = _real_travel_time_min(current_gid, c['gid'])
            if move_min == float('inf'):
                continue
            total_for_this = c['stay_min'] + move_min
            if total_for_this > remaining_budget:
                continue
            density = c['flow_index'] / max(total_for_this, 0.1)
            if density > best_density:
                best_density = density
                best = c
                best_move_min = move_min

        if best is None:
            for c in candidates:
                excluded.append({**c, '_exclude_reason': '时间预算不足或路网不通'})
            break

        best['_density'] = round(best_density, 4)
        best['_move_min'] = round(best_move_min, 1)
        selected.append(best)
        remaining_budget -= (best['stay_min'] + best_move_min)
        current_gid = best['gid']
        candidates.remove(best)

    return selected, excluded


# ------------------------------------------------------------
# Phase 3: TSP 排序（起点固定）
# ------------------------------------------------------------
def _tsp_optimize(graph_builder, coords, start_coord, mode):
    """
    对选中的 POI 跑 nearest-neighbor + 2-opt，起点固定为 start_coord。
    返回游览顺序索引列表 [0..n-1]（对应 coords 的索引）。
    """
    from back.algorithms.tsp import nearest_neighbor, two_opt

    n = len(coords)
    if n <= 2:
        return list(range(n))

    # 把起点加在最前面一起构建距离矩阵
    all_coords = [start_coord] + coords
    dist, nodes = _build_dist_matrix(all_coords, graph_builder, mode)

    if dist is None:
        return list(range(n))

    # nearest-neighbor，start_idx=0（起点在矩阵最前）
    order_nn, _ = nearest_neighbor(dist, start_idx=0, _perf=False)
    # 去掉起点（order_nn[0] 是 0 即 start_coord）
    poi_order_nn = [i - 1 for i in order_nn[1:]]

    # 2-opt 优化（同样 start_idx=0 固定起点）
    order_opt, _ = two_opt(list(range(n + 1)), dist, start_idx=0, _perf=False)
    poi_order_opt = [i - 1 for i in order_opt[1:] if i > 0]

    # 选总距离更短的
    total_nn = _order_total_dist(poi_order_nn, dist, 0)
    total_opt = _order_total_dist(poi_order_opt, dist, 0)

    if total_opt < total_nn:
        print(f'[duration-recommend] TSP: 2-opt 优化优于 NN ({total_opt:.0f}m < {total_nn:.0f}m)')
        return poi_order_opt
    else:
        print(f'[duration-recommend] TSP: NN 更优或持平 ({total_nn:.0f}m)')
        return poi_order_nn


def _build_dist_matrix(coords, graph_builder, mode):
    """
    构建 coords 两两之间的真实路网时间矩阵（分钟）。
    """
    g = graph_builder.graph
    allowed_modes = _allowed_edge_modes(mode)
    n = len(coords)

    nodes = [graph_builder.nearest_node(c[0], c[1], mode=mode) for c in coords]

    dist = [[float('inf')] * n for _ in range(n)]
    for i in range(n):
        dist[i][i] = 0

    filtered = []
    to_filter = []
    for u, v, attrs in list(g.edges(data=True)):
        if attrs.get('mode', 'walk') not in allowed_modes:
            to_filter.append((u, v, attrs))
    for u, v, attrs in to_filter:
        if g.has_edge(u, v):
            filtered.append((u, v, attrs))
            g.remove_edge(u, v)

    try:
        for i in range(n):
            for j in range(i + 1, n):
                if nodes[i] is None or nodes[j] is None:
                    continue
                if dist[j][i] != float('inf'):
                    dist[i][j] = dist[j][i]
                    continue
                _, cost_sec, _ = shortest_path_dijkstra(g, nodes[i], nodes[j])
                if cost_sec is not None:
                    t_min = cost_sec / 60.0
                    dist[i][j] = dist[j][i] = round(t_min, 2)
    finally:
        for u, v, attrs in filtered:
            g.add_edge(u, v, **attrs)

    return dist, nodes


def _order_total_dist(poi_order, dist_matrix, start_idx_in_matrix):
    """
    计算游览顺序的总移动时间（从 start 出发）。
    poi_order: [idx_in_pois, ...]
    dist_matrix: 包含 start 在 [0] 的完整矩阵
    """
    total = 0
    prev = start_idx_in_matrix
    for poi_idx in poi_order:
        matrix_idx = poi_idx + 1  # 因为 start 在 [0]
        d = dist_matrix[prev][matrix_idx]
        if d == float('inf'):
            return float('inf')
        total += d
        prev = matrix_idx
    return total


def _allowed_edge_modes(user_mode):
    if user_mode == 'walk':
        return {'walk'}
    return {'walk', 'metro', 'transfer'}


# ------------------------------------------------------------
# 候选 POI 拉取
# ------------------------------------------------------------
def _fetch_candidate_pois(poi_ids=None):
    try:
        from back.db.connection import get_connection
        conn = get_connection()
        with conn.cursor() as cur:
            if poi_ids:
                cur.execute("""
                    SELECT gid, name, stay_min, flow_index,
                           ST_X(geom) AS lon, ST_Y(geom) AS lat
                    FROM poi WHERE gid = ANY(%s) AND stay_min > 0
                """, (list(poi_ids),))
            else:
                cur.execute("""
                    SELECT gid, name, stay_min, flow_index,
                           ST_X(geom) AS lon, ST_Y(geom) AS lat
                    FROM poi WHERE stay_min > 0
                """)
            rows = cur.fetchall()
        conn.close()
        pois = []
        for r in rows:
            pois.append({
                'gid': r['gid'],
                'name': r['name'],
                'stay_min': float(r['stay_min'] or 60),
                'flow_index': float(r['flow_index'] or 3),
                'lon': float(r['lon']),
                'lat': float(r['lat']),
            })
        return pois
    except Exception as e:
        print(f'[duration-recommend] ❌ 拉取 POI 失败: {e}')
        return []


# ------------------------------------------------------------
# 降级方案
# ------------------------------------------------------------
def _build_fallback_scheme(selected, excluded, max_duration_min):
    if not selected:
        return {
            'schemeId': 'duration-recommend',
            'schemeName': f'{max_duration_min}分钟时长推荐',
            'includedPois': [],
            'excludedPois': excluded,
            'message': f'时间预算 {max_duration_min} 分钟太紧，至少需要 2 个景点才能规划路线',
            'total_time_min': 0,
            'total_distance_m': 0,
            'transitCount': 0,
            'geojson': {'type': 'FeatureCollection', 'features': []},
            'segments': [],
        }
    p = selected[0]
    return {
        'schemeId': 'duration-recommend',
        'schemeName': f'{max_duration_min}分钟时长推荐',
        'includedPois': [{
            'gid': p['gid'], 'name': p['name'],
            'stay_min': p['stay_min'], 'flow_index': p['flow_index'],
            'density': p.get('_density', 0),
            'lon': p['lon'], 'lat': p['lat'],
        }],
        'excludedPois': excluded,
        'message': f'时间预算 {max_duration_min} 分钟，仅能游览 1 个景点，无法生成完整路线',
        'total_time_min': 0,
        'total_distance_m': 0,
        'transitCount': 0,
        'geojson': {'type': 'FeatureCollection', 'features': []},
        'segments': [],
    }