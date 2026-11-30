# 路径规划业务层
# 编排流程：坐标匹配 → 选算法 → 求解 → 组装 GeoJSON
import time

from back.algorithms.dijkstra import shortest_path_dijkstra
from back.algorithms.astar import shortest_path_astar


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

    # 1. 坐标匹配
    start = graph.nearest_node(origin_xy[0], origin_xy[1])
    end   = graph.nearest_node(dest_xy[0], dest_xy[1])
    if start is None or end is None:
        return None

    # 2. 封闭路段绕行：临时删边
    removed_edges = []  # 保存被删的边，跑完后还原
    if blocked_segment_id:
        for u, v, attrs in list(g.edges(data=True)):
            if attrs.get('edge_id') == blocked_segment_id:
                removed_edges.append((u, v, attrs))
                g.remove_edge(u, v)

    # 3. mode 严格过滤：walk 模式屏蔽 metro/transfer 边
    allowed_modes = _allowed_edge_modes(mode)
    filtered_edges = []
    for u, v, attrs in list(g.edges(data=True)):
        if attrs.get('mode', 'walk') not in allowed_modes:
            filtered_edges.append((u, v, attrs))
            g.remove_edge(u, v)

    # 4. 选算法求解
    try:
        if algorithm == 'dijkstra':
            path, cost_sec, length_m = shortest_path_dijkstra(g, start, end)
        else:
            path, cost_sec, length_m = shortest_path_astar(g, start, end)
    finally:
        # 5. 还边（无论成功与否）
        for u, v, attrs in filtered_edges:
            g.add_edge(u, v, **attrs)
        for u, v, attrs in removed_edges:
            g.add_edge(u, v, **attrs)

    if path is None:
        return None

    # 5. 组装轨迹 GeoJSON coords
    coords = [[g.nodes[n]['lon'], g.nodes[n]['lat']] for n in path]

    # 6. 组装 segments
    segments = []
    for i in range(len(path) - 1):
        u, v = path[i], path[i + 1]
        edge = g[u][v]
        segments.append({
            "mode": edge.get('mode', 'walk'),
            "from": u, "to": v,
            "distance_m": round(edge.get('length_m', 0), 1),
            "time_sec":   round(edge.get('weight', 0), 1),
        })

    # 7. 换乘次数 = 相邻段 mode 切换次数（跳过 transfer，只计 walk ↔ metro）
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

    return {
        "start_node": start,
        "end_node": end,
        "total_distance_m": round(length_m, 1),
        "total_time_sec":   round(cost_sec, 1),
        "total_time_min":   round(cost_sec / 60, 1),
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
                          blocked_segment_id=None):
    """
    多景点游览路线规划
      preserved_order=False → TSP 启发式自动排序（最近邻 + 最远插入 → 两个方案）
      preserved_order=True  → 按用户传入顺序逐段规划拼接成完整路线
    返回 { schemeList: [ {...}, ... ] }  每个 scheme 含完整 GeoJSON + 统计
    """
    from back.algorithms.tsp import _build_pairwise_distances, nearest_neighbor, farthest_insertion

    if not poi_coords or len(poi_coords) < 2:
        return None

    # ---------- TSP 自动排序 ----------
    if not preserved_order and len(poi_coords) > 2:
        dist_matrix, _ = _build_pairwise_distances(poi_coords, graph)

        # 两个启发式，各出一个方案
        schemes = []
        for algo_name, order_fn in [('nearest-neighbor', nearest_neighbor),
                                     ('farthest-insertion', farthest_insertion)]:
            order_idx, _ = order_fn(dist_matrix, start_idx=0)
            scheme = _stitch_segments(graph, poi_coords, order_idx, mode,
                                      blocked_segment_id)
            if scheme is not None:
                scheme['tsp_algorithm'] = algo_name
                scheme['visit_order'] = order_idx
                scheme['schemeName'] = _label_for_algo(algo_name)
                schemes.append(scheme)

        if schemes:
            return {"schemeList": schemes}
        # TSP 失败则降级走 preserved_order

    # ---------- 手动排序 / 降级 ----------
    scheme = _stitch_segments(graph, poi_coords, list(range(len(poi_coords))),
                              mode, blocked_segment_id)
    if scheme is None:
        return None
    scheme['tsp_algorithm'] = 'preserved-order'
    scheme['visit_order'] = list(range(len(poi_coords)))
    scheme['schemeName'] = '按用户顺序'
    return {"schemeList": [scheme]}


def _stitch_segments(graph, coords, order_idx, mode, blocked_segment_id):
    """
    按给定顺序依次调 plan_route，把每段的 segments + GeoJSON 拼接
    """
    all_segments = []
    all_coords = []
    total_distance = 0.0
    total_time_sec = 0.0
    total_transit = 0
    backend_calc_ms = 0.0

    for seg_i in range(len(order_idx) - 1):
        i = order_idx[seg_i]
        j = order_idx[seg_i + 1]
        piece = plan_route(
            graph, coords[i], coords[j],
            mode=mode, algorithm='astar',
            blocked_segment_id=blocked_segment_id,
        )
        if piece is None:
            return None  # 有一段不通则整条放弃

        # 第一段保留全部 coords；后续段去掉首点（和上一段末点重复）
        seg_coords = piece['geometry']['coordinates']
        if seg_i == 0:
            all_coords.extend(seg_coords)
        else:
            all_coords.extend(seg_coords[1:])

        all_segments.extend(piece['segments'])
        total_distance += piece['total_distance_m']
        total_time_sec += piece['total_time_sec']
        total_transit += piece['transit_count']
        backend_calc_ms += piece.get('backend_calc_ms', 0)

    if not all_coords:
        return None

    return {
        "schemeId": "multi",
        "total_distance_m": round(total_distance, 1),
        "total_time_min":   round(total_time_sec / 60, 1),
        "transitCount":     total_transit,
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