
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
                    SELECT gid, node_from, node_to,
                           ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                           ST_X(ST_StartPoint(geom)) AS x1, ST_Y(ST_StartPoint(geom)) AS y1,
                           ST_X(ST_EndPoint(geom))   AS x2, ST_Y(ST_EndPoint(geom))   AS y2
                    FROM walk_edge
                    WHERE blocked IS DISTINCT FROM TRUE;
                """)
                walk_edge_count = 0
                for row in cur.fetchall():
                    walk_edge_count += 1
                    n1, n2 = str(row['node_from']), str(row['node_to'])
                    length = float(row['length_m'] or 0)
                    if length <= 0:
                        continue
                    weight = length / Config.WALK_SPEED_MS
                    self.graph.add_node(n1, lon=row['x1'], lat=row['y1'])
                    self.graph.add_node(n2, lon=row['x2'], lat=row['y2'])
                    self.graph.add_edge(n1, n2, length_m=length, weight=weight,
                                        mode='walk', edge_id=f"walk_{row['gid']}")

                walk_node_ids = set(self.graph.nodes())
                # 🆕 连通性检查
                try:
                    largest_cc = max(nx.connected_components(self.graph), key=len)
                    connected_nodes = len(largest_cc)
                    isolated = len(walk_node_ids) - connected_nodes
                    log.info(f"   walk_edge 加载: {walk_edge_count} 条边, {len(walk_node_ids)} 节点, "
                             f"最大连通分量 {connected_nodes} 节点, 孤立 {isolated} 个")
                    # 孤立节点清理
                    if isolated > 0:
                        for nid in list(walk_node_ids):
                            if nid not in largest_cc:
                                self.graph.remove_node(nid)
                        log.info(f"   🗑️ 已清理 {isolated} 个孤立 walk 节点")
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