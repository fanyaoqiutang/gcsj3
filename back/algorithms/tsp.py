"""
TSP 启发式算法 — 多景点游览次序求解

提供两种启发式：
  - nearest_neighbor       最近邻贪心：从起点开始每次走最近的未访问点
  - farthest_insertion     最远插入：先找最远两点建初始骨架，逐个插入使增量最小

输入/输出约定：
  coords: List[[lon, lat]]   —— 用户选定的 POI 坐标
  输出：访问顺序 idx 列表（不含回到起点的环），以及总距离
"""

def _build_pairwise_distances(coords, graph_builder):
    """
    用后端最短路跑两两 POI 之间的距离矩阵（单位米）
    dist[i][j] = 从 coords[i] 到 coords[j] 的真实路网距离；不连通则为 None
    """
    from back.algorithms.dijkstra import shortest_path_dijkstra

    n = len(coords)
    dist = [[None] * n for _ in range(n)]

    # 先把每个 POI 匹配到图节点
    nodes = [graph_builder.nearest_node(c[0], c[1]) for c in coords]

    for i in range(n):
        dist[i][i] = 0
        for j in range(i + 1, n):
            if nodes[i] is None or nodes[j] is None:
                continue
            if dist[j][i] is not None:  # 已算过
                dist[i][j] = dist[j][i]
                continue
            _, _, length_m = shortest_path_dijkstra(
                graph_builder.graph, nodes[i], nodes[j]
            )
            if length_m is not None:
                dist[i][j] = dist[j][i] = round(length_m, 1)
    return dist, nodes

def nearest_neighbor(dist, start_idx=0):
    """
    从 start_idx 出发，每次走最近的未访问点。
    返回 (order_idx_list, total_distance_m)
    order 是开放路径 [start, ..., end]，不回到起点。
    """
    n = len(dist)
    visited = [False] * n
    order = [start_idx]
    visited[start_idx] = True
    total = 0.0

    cur = start_idx
    for _ in range(n - 1):
        best_next, best_d = -1, float('inf')
        for j in range(n):
            if visited[j]:
                continue
            d = dist[cur][j]
            if d is not None and d < best_d:
                best_d, best_next = d, j
        if best_next == -1:
            # 剩余点不连通，把没访问的按索引硬塞进去保证全部覆盖
            leftovers = [j for j in range(n) if not visited[j]]
            order.extend(leftovers)
            break
        order.append(best_next)
        visited[best_next] = True
        total += best_d
        cur = best_next

    return order, round(total, 1)

def farthest_insertion(dist, start_idx=0):
    """
    最远插入：先找距 start 最远的点建初始骨架，
    逐个把未访问点插到 tour 中使路径增量最小的位置。
    返回 (order_idx_list, total_distance_m)
    """
    n = len(dist)
    if n <= 2:
        # 距离起点最远的那个当终点
        if n == 2:
            far = 1 if (dist[0][1] or 0) > 0 else 0
            return [start_idx, far], dist[0][1] or 0
        return list(range(n)), 0

    # 找距 start_idx 最远的点
    far_idx, far_d = -1, -1
    for j in range(n):
        if j == start_idx or dist[start_idx][j] is None:
            continue
        if dist[start_idx][j] > far_d:
            far_d, far_idx = dist[start_idx][j], j

    # 初始环（后续会剪开成开放路径）
    tour = [start_idx, far_idx, start_idx]
    visited = {start_idx, far_idx}

    while True:
        # 找距当前 tour 最远的未访问点
        best_new, best_min = -1, -1
        for u in range(n):
            if u in visited:
                continue
            # u 到 tour 上最近一点的距离（作为"最远插入"的选择依据）
            min_d = min(
                (dist[u][v] for v in tour
                 if v != u and dist[u][v] is not None),
                default=-1
            )
            if min_d > best_min:
                best_min, best_new = min_d, u
        if best_new == -1:
            break

        # 在 tour 中找插入位置：使 d(a,new) + d(new,b) - d(a,b) 最小
        best_k, best_delta = -1, float('inf')
        for k in range(len(tour) - 1):
            a, b = tour[k], tour[k + 1]
            d_ua = dist[best_new][a]
            d_ub = dist[best_new][b]
            d_ab = dist[a][b]
            if d_ua is None or d_ub is None or d_ab is None:
                continue
            delta = d_ua + d_ub - d_ab
            if delta < best_delta:
                best_delta, best_k = delta, k + 1

        if best_k == -1:
            break
        tour.insert(best_k, best_new)
        visited.add(best_new)

    # 把环剪开成开放路径：去掉最后重复的 start_idx
    order = tour[:-1]
    # 如果 start_idx 不是 order[0]，旋转一下让它开头
    if start_idx in order and order[0] != start_idx:
        order = order[order.index(start_idx):] + order[:order.index(start_idx)]

    # 🆕 兜底：确保所有 POI 都出现在 order 里（nearest_neighbor 已有，farthest_insertion 漏了）
    all_indices = set(range(n))
    visited_in_order = set(order)
    leftovers = sorted(all_indices - visited_in_order)
    if leftovers:
        print(f'[TSP farthest-insertion] 兜底补齐孤立点: {leftovers}')
        order.extend(leftovers)

    # 算总距离
    total = sum(
        (dist[order[i]][order[i + 1]] or 0)
        for i in range(len(order) - 1)
    )
    return order, round(total, 1)