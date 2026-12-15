
# ========================================================

# 路网图构建器

# USE_POSTGIS = True  → 从 PostGIS 的 walk_edge 表加载

# USE_POSTGIS = False → 用内置测试小图（10节点+地铁）
#

# 输出：NetworkX.Graph（无向图，道路双向可通）

# 每个节点有 lon/lat 属性

# 每条边有 length_m（米）、weight（秒）、mode（walk/metro）

# ========================================================
import networkx as nx
import logging

log = logging.getLogger(__name__)

class GraphBuilder:
    def __init__(self):
        self.graph = nx.Graph()
        self.use_postgis = False
        # 反向索引：node_id → [lon, lat]（用于坐标匹配）
        self.node_coords = {}

    # ---------- 加载入口 ----------
    def load(self):
        self.use_postgis = True
        self._load_from_postgis()
        self._build_node_coords()
        log.info(f"✅ 图加载完成: {self.graph.number_of_nodes()} 节点, {self.graph.number_of_edges()} 边")

    # ---------- PostGIS 模式 ----------
    def _load_from_postgis(self):
        from back.db.connection import get_connection
        from back.config import Config
        import math as _m

        conn = get_connection()
        try:
            with conn.cursor() as cur:
                # 1. 读步行路网边
                # 🆕 修 bug：WHERE blocked = FALSE 会跳过 blocked=NULL 的边！
                #    NULL = FALSE 在 SQL 里结果是 NULL（非 TRUE）→ 所有 NULL 边被跳过
                cur.execute("""
                    SELECT gid,
                           ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                           ST_X(ST_StartPoint(ST_Transform(geom, 4326))) AS x1,
                           ST_Y(ST_StartPoint(ST_Transform(geom, 4326))) AS y1,
                           ST_X(ST_EndPoint(ST_Transform(geom, 4326)))   AS x2,
                           ST_Y(ST_EndPoint(ST_Transform(geom, 4326)))   AS y2,
                           ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geojson
                    FROM walk_edge
                    WHERE blocked IS DISTINCT FROM TRUE;
                """)
                import json as _json
                import hashlib as _hl
                all_rows = cur.fetchall()
                walk_edge_count = len(all_rows)

                MERGE_RADIUS_M = 300
                MERGE_RADIUS_DEG = MERGE_RADIUS_M / 85000
                CELL_DEG = MERGE_RADIUS_DEG * 1.3

                endpoints = []
                edges_info = []
                for row in all_rows:
                    x1, y1 = float(row['x1']), float(row['y1'])
                    x2, y2 = float(row['x2']), float(row['y2'])
                    length = float(row['length_m'] or 0)
                    endpoints.append((x1, y1))
                    idx_s = len(endpoints) - 1
                    endpoints.append((x2, y2))
                    idx_e = len(endpoints) - 1
                    edges_info.append({
                        'gid': row['gid'],
                        'length': length,
                        'idx_s': idx_s,
                        'idx_e': idx_e,
                        'geojson': row['geojson'],
                    })

                grid = {}
                for i, (lon, lat) in enumerate(endpoints):
                    cx, cy = int(lon / CELL_DEG), int(lat / CELL_DEG)
                    grid.setdefault((cx, cy), []).append(i)

                parent = list(range(len(endpoints)))
                def _uf_find(x):
                    while parent[x] != x:
                        parent[x] = parent[parent[x]]
                        x = parent[x]
                    return x
                def _uf_union(a, b):
                    ra, rb = _uf_find(a), _uf_find(b)
                    if ra != rb:
                        parent[ra] = rb

                for (cx, cy), idxs in grid.items():
                    nbrs = []
                    for ddx in (-1, 0, 1):
                        for ddy in (-1, 0, 1):
                            for ni in grid.get((cx + ddx, cy + ddy), []):
                                nbrs.append(ni)
                    for a in idxs:
                        ax, ay = endpoints[a]
                        for b in nbrs:
                            if b <= a:
                                continue
                            bx, by = endpoints[b]
                            if abs(ax - bx) > MERGE_RADIUS_DEG or abs(ay - by) > MERGE_RADIUS_DEG:
                                continue
                            if _m.hypot((ax - bx) * 85000, (ay - by) * 111000) < MERGE_RADIUS_M:
                                _uf_union(a, b)

                node_groups = {}
                for i in range(len(endpoints)):
                    node_groups.setdefault(_uf_find(i), []).append(i)

                merged_id = [None] * len(endpoints)
                merged_coords = {}
                for root, members in node_groups.items():
                    lons = [endpoints[i][0] for i in members]
                    lats = [endpoints[i][1] for i in members]
                    avg_lon = sum(lons) / len(lons)
                    avg_lat = sum(lats) / len(lats)
                    h = _hl.md5(f"{avg_lon:.5f}_{avg_lat:.5f}".encode()).hexdigest()[:12]
                    new_nid = f"n_{h}"
                    merged_coords[new_nid] = (avg_lon, avg_lat)
                    for i in members:
                        merged_id[i] = new_nid

                _edge_coords_cache = {}
                for ei, info in enumerate(edges_info):
                    if info['length'] <= 0:
                        continue
                    n1 = merged_id[info['idx_s']]
                    n2 = merged_id[info['idx_e']]
                    if n1 == n2:
                        continue
                    weight = info['length'] / Config.WALK_SPEED_MS
                    edge_coords = None
                    if info['geojson']:
                        try:
                            gj = _json.loads(info['geojson'])
                            edge_coords = gj.get('coordinates', [])
                        except Exception:
                            pass
                    self.graph.add_node(n1, lon=merged_coords[n1][0], lat=merged_coords[n1][1])
                    self.graph.add_node(n2, lon=merged_coords[n2][0], lat=merged_coords[n2][1])
                    existing = self.graph.get_edge_data(n1, n2)
                    if existing and existing.get('mode') == 'walk':
                        if edge_coords and len(edge_coords) > (existing.get('_ec_count', 2) or 2):
                            existing['edge_coords'] = edge_coords
                            existing['_ec_count'] = len(edge_coords)
                    else:
                        self.graph.add_edge(n1, n2, length_m=info['length'], weight=weight,
                                            mode='walk', edge_id=f"walk_{info['gid']}",
                                            edge_coords=edge_coords,
                                            _ec_count=len(edge_coords) if edge_coords else 2)

                _walk_nodes_before = set(n for n in self.graph.nodes() if not str(n).startswith('metro_'))
                try:
                    cc_list = sorted(nx.connected_components(self.graph), key=len, reverse=True)
                    MIN_CC_SIZE = 10
                    kept = set()
                    removed = 0
                    for cc in cc_list:
                        if len(cc) >= MIN_CC_SIZE:
                            kept.update(cc)
                        else:
                            removed += len(cc)
                    for nid in list(_walk_nodes_before):
                        if nid not in kept:
                            self.graph.remove_node(nid)
                    log.info(f"   walk_edge 合并加载: {walk_edge_count} 原始边 → "
                             f"{len(cc_list)} 分量 → 保留 {sum(1 for c in cc_list if len(c)>=MIN_CC_SIZE)} 个大分量 "
                             f"(>= {MIN_CC_SIZE} 节点), 清理 {removed} 个孤立节点")

                    cc_after = sorted(nx.connected_components(self.graph), key=len, reverse=True)
                    if len(cc_after) > 1:
                        main_cc = cc_after[0]
                        main_coords = {n: (self.graph.nodes[n]['lon'], self.graph.nodes[n]['lat']) for n in main_cc}
                        BRIDGE_THRESHOLD_M = 3000
                        BRIDGE_MAX_PER_CC = 2
                        bridged = 0
                        for cc in cc_after[1:]:
                            cc_coords = [(n, self.graph.nodes[n]['lon'], self.graph.nodes[n]['lat']) for n in cc]
                            local_best = []
                            for nid, lon, lat in cc_coords:
                                best_d, best_main = float('inf'), None
                                for mn, (mx, my) in main_coords.items():
                                    d = _m.hypot((mx - lon) * 85000, (my - lat) * 111000)
                                    if d < best_d:
                                        best_d, best_main = d, mn
                                local_best.append((best_d, nid, best_main))
                            local_best.sort()
                            for d, nid, main_nid in local_best[:BRIDGE_MAX_PER_CC]:
                                if d > BRIDGE_THRESHOLD_M:
                                    break
                                if self.graph.has_edge(nid, main_nid):
                                    continue
                                w = Config.WALK_SPEED_MS
                                self.graph.add_edge(
                                    nid, main_nid,
                                    length_m=round(d, 1),
                                    weight=(d / w) * 1.3,
                                    mode='walk',
                                    edge_id=f"bridge_{nid}_{main_nid}",
                                    edge_coords=[
                                        [cc_coords[0][1], cc_coords[0][2]],
                                        [main_coords[main_nid][0], main_coords[main_nid][1]],
                                    ],
                                    _ec_count=2,
                                )
                                bridged += 1
                        if bridged > 0:
                            log.info(f"   🔗 跨分量虚拟桥接: {bridged} 条 (阈值={BRIDGE_THRESHOLD_M}m, 每分量最多 {BRIDGE_MAX_PER_CC})")
                except Exception as e:
                    log.warning(f"   连通性检查跳过: {e}")

                # 2. 读地铁站点
                cur.execute("""
                    SELECT gid, name, transfer_min,
                           ST_X(ST_Transform(geom, 4326)) AS x,
                           ST_Y(ST_Transform(geom, 4326)) AS y
                    FROM metro_station;
                """)
                stations = cur.fetchall()
                station_ids = {}  # gid → metro node_id

                for s in stations:
                    node_id = f"metro_{s['gid']}"
                    self.graph.add_node(node_id, lon=float(s['x']), lat=float(s['y']))
                    station_ids[s['gid']] = node_id

                log.info(f"   metro_station 加载完毕 ({len(stations)} 个站点)")

                # 3. 地铁线路：按线路顺序把站点串起来
                #    用 metro_line 的 geom 拆点得到精确顺序
                cur.execute("""
                    SELECT gid, name AS line_name,
                           ST_Transform(geom, 4326) AS geom
                    FROM metro_line;
                """)
                metro_edge_count = 0
                for line in cur.fetchall():
                    # 用 ST_DumpPoints 拿到线路上所有坐标点
                    cur2 = conn.cursor()
                    cur2.execute("""
                        SELECT ST_X((dp).geom) AS px,
                               ST_Y((dp).geom) AS py
                        FROM (SELECT ST_DumpPoints(%s::geometry) AS dp) sub;
                    """, (line['geom'],))
                    pts = [(float(r['px']), float(r['py'])) for r in cur2.fetchall()]
                    cur2.close()

                    # 对每个 pt 找最近的 metro_station 节点
                    line_stations = []
                    for px, py in pts:
                        best_gid, best_d = None, float('inf')
                        for s in stations:
                            d = _m.hypot((float(s['x'])-px)*85000,
                                         (float(s['y'])-py)*111000)
                            if d < best_d:
                                best_d, best_gid = d, s['gid']
                        if best_gid is not None and best_d < 300:  # 300m 内才匹配
                            if not line_stations or line_stations[-1] != best_gid:
                                line_stations.append(best_gid)

                    # 连边：相邻站点
                    for i in range(len(line_stations) - 1):
                        s1, s2 = line_stations[i], line_stations[i+1]
                        n1, n2 = station_ids[s1], station_ids[s2]
                        if self.graph.has_edge(n1, n2):
                            continue
                        attrs1 = self.graph.nodes[n1]
                        attrs2 = self.graph.nodes[n2]
                        dist = _m.hypot((attrs2['lon']-attrs1['lon'])*85000,
                                        (attrs2['lat']-attrs1['lat'])*111000)
                        weight = dist / Config.METRO_SPEED_MS + Config.TRANSFER_TIME_SEC
                        self.graph.add_edge(n1, n2, length_m=dist, weight=weight,
                                            mode='metro',
                                            edge_id=f"metro_{line['gid']}_{i}")
                        metro_edge_count += 1

                log.info(f"   metro_line 连边完毕 ({metro_edge_count} 条 metro 边)")

                # 4. 换乘边：每个 metro 站点 ↔ 图里半径内最近的 walk 节点
                transfer_threshold_m = 1500   # 🆕 从 500m 放宽到 1500m
                transfer_max_links = 5       # 🆕 从 3 增到 5，覆盖更多 POI

                # 🆕 从 graph.nodes() 重新取 walk 节点（孤立清理后 walk_node_ids 已过时）
                walk_node_list = [
                    (nid,
                     self.graph.nodes[nid].get('lon', 0),
                     self.graph.nodes[nid].get('lat', 0))
                    for nid in self.graph.nodes()
                    if not str(nid).startswith('metro_')  # 过滤掉 metro 节点
                ]

                transfer_count = 0
                for s in stations:
                    metro_nid = station_ids[s['gid']]
                    sx, sy = float(s['x']), float(s['y'])

                    # 找最近的 N 个 walk 节点
                    candidates = []
                    for wnid, wx, wy in walk_node_list:
                        d = _m.hypot((wx-sx)*85000, (wy-sy)*111000)
                        if d < transfer_threshold_m:
                            candidates.append((d, wnid))

                    candidates.sort()
                    for rank, (d, wnid) in enumerate(candidates[:transfer_max_links]):
                        if self.graph.has_edge(metro_nid, wnid):
                            continue
                        self.graph.add_edge(
                            metro_nid, wnid,
                            length_m=round(d, 1),
                            weight=Config.TRANSFER_TIME_SEC,
                            mode='transfer',
                            edge_id=f"transfer_{s['gid']}_{rank}",
                        )
                        transfer_count += 1

                log.info(f"   换乘边构建完毕 ({transfer_count} 条 transfer 边, "
                         f"阈值={transfer_threshold_m}m, 每站最多 {transfer_max_links} 个)")

        finally:
            conn.close()

    # ---------- 坐标匹配：找最近节点 ----------
    def nearest_node(self, lon, lat, mode='walk'):
        """给定经纬度，返回图中最近节点的 node_id
           mode 参数影响优先级：
             - mode='metro' → 优先 metro 节点（3km 内），再回退 walk
             - mode='walk'   → 优先 walk 节点（2km 内），再回退 metro
             - 兜底返回最近的任意节点
        """
        import math as _m
        WALK_THRESHOLD_M = 2000
        METRO_THRESHOLD_M = 3000
        best, best_d = None, float('inf')
        best_metro, best_metro_d = None, float('inf')
        for nid, (nx, ny) in self.node_coords.items():
            d = _m.hypot((nx-lon)*85000, (ny-lat)*111000)
            if nid.startswith('metro_'):
                if d < best_metro_d:
                    best_metro_d, best_metro = d, nid
            else:
                if d < best_d:
                    best_d, best = d, nid
        # 🆕 根据 mode 决定优先哪种
        if mode == 'metro':
            if best_metro is not None and best_metro_d <= METRO_THRESHOLD_M:
                return best_metro
            if best is not None and best_d <= WALK_THRESHOLD_M:
                return best
        else:
            if best is not None and best_d <= WALK_THRESHOLD_M:
                return best
            if best_metro is not None and best_metro_d <= WALK_THRESHOLD_M:
                return best_metro
        return best or best_metro

    def _build_node_coords(self):
        for nid, attrs in self.graph.nodes(data=True):
            self.node_coords[nid] = (attrs.get('lon', 0), attrs.get('lat', 0))