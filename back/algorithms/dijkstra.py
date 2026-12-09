
# ========================================================

# Dijkstra 最短路径 —— 薄封装 NetworkX.dijkstra_path

# 边权：默认用 'weight' 字段（graph_builder 写入的秒数代价）

# ========================================================
import networkx as nx

def shortest_path_dijkstra(graph, source, target, weight='weight'):
    """
    返回 (path_list, total_weight, path_length_m)
    path_list: [node_id, node_id, ...]
    total_weight: 累计边权（秒）
    """
    import time as _time
    _t0 = _time.perf_counter()
    print(f'[ALGO-Dijkstra] ➡️  进入 Dijkstra  shortest_path_dijkstra(graph, {source}, {target})')
    try:
        path = nx.dijkstra_path(graph, source, target, weight=weight)
        cost = nx.dijkstra_path_length(graph, source, target, weight=weight)
        # 总距离（米）—— 累计 length_m 属性
        length_m = sum(graph[path[i]][path[i+1]].get('length_m', 0) for i in range(len(path)-1))
        _ms = (_time.perf_counter() - _t0) * 1000
        print(f'[ALGO-Dijkstra] ✅  结果: 节点数={len(path)}, 代价={cost:.1f}s, 距离={length_m:.1f}m, 内部耗时={_ms:.2f}ms')
        return path, cost, length_m
    except nx.NetworkXNoPath:
        _ms = (_time.perf_counter() - _t0) * 1000
        print(f'[ALGO-Dijkstra] ❌  不可达 (内部耗时={_ms:.2f}ms)')
        return None, None, None