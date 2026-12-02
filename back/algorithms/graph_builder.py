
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
        from back.config import Config
        self.use_postgis = Config.USE_POSTGIS
        if self.use_postgis:
            self._load_from_postgis()
        else:
            self._load_test_graph()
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
                cur.execute("""
                    SELECT gid, node_from, node_to,
                           ST_Length(ST_Transform(geom, 4326)::geography) AS length_m,
                           ST_X(ST_StartPoint(geom)) AS x1, ST_Y(ST_StartPoint(geom)) AS y1,
                           ST_X(ST_EndPoint(geom))   AS x2, ST_Y(ST_EndPoint(geom))   AS y2
                    FROM walk_edge
                    WHERE blocked = FALSE;
                """)
                for row in cur.fetchall():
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
                log.info(f"   walk_edge 加载完毕 ({len(walk_node_ids)} 个 walk 节点)")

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
                transfer_threshold_m = 500   # 地铁站点 500m 内的 walk 节点算换乘点
                transfer_max_links = 3       # 每个地铁站点最多连几个 walk 节点

                # 预先把 walk 节点坐标取出来遍历更快
                walk_node_list = [(nid,
                                   self.graph.nodes[nid].get('lon', 0),
                                   self.graph.nodes[nid].get('lat', 0))
                                  for nid in walk_node_ids]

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

    # ---------- 测试小图模式 ----------
    def _load_test_graph(self):
        """
        手写一个成都核心区的模拟路网（10节点 + 2条地铁）
        节点名用真实地名，坐标用真实位置近似值
        """
        import math as _m

        walk_nodes = {
            '春熙路':   (104.0778, 30.6555),
            '太古里':   (104.0770, 30.6547),
            '天府广场': (104.0668, 30.6573),
            '人民公园': (104.0606, 30.6610),
            '宽窄巷子': (104.0533, 30.6639),
            '杜甫草堂': (104.0284, 30.6629),
            '武侯祠':   (104.0424, 30.6402),
            '锦里':     (104.0429, 30.6399),
            '望江楼':   (104.0969, 30.6363),
            '东客站':   (104.1545, 30.6080),
        }

        # 地铁站点（独立节点，加 metro_ 前缀避免和 walk 节点对冲突）
        metro_stations = {
            'metro_春熙路':   walk_nodes['春熙路'],
            'metro_天府广场': walk_nodes['天府广场'],
            'metro_人民公园': walk_nodes['人民公园'],
            'metro_宽窄巷子': walk_nodes['宽窄巷子'],
        }

        walk_edges = [
            ('春熙路', '天府广场'),
            ('春熙路', '太古里'),
            ('天府广场', '人民公园'),
            ('人民公园', '宽窄巷子'),
            ('宽窄巷子', '杜甫草堂'),
            ('天府广场', '武侯祠'),
            ('武侯祠', '锦里'),
            ('春熙路', '望江楼'),
            ('望江楼', '东客站'),
            ('人民公园', '杜甫草堂'),
            ('太古里', '天府广场'),
            ('太古里', '人民公园'),
            ('武侯祠', '望江楼'),
            ('宽窄巷子', '太古里'),
        ]

        # 地铁线路（走 metro_ 节点，和 walk 节点完全隔离）
        metro_edges = [
            ('metro_春熙路',   'metro_天府广场'),
            ('metro_天府广场', 'metro_人民公园'),
            ('metro_人民公园', 'metro_宽窄巷子'),
        ]

        # 换乘边：步行节点 ↔ 地铁节点，代价 = TRANSFER_TIME_SEC
        transfer_edges = [
            ('春熙路',   'metro_春熙路'),
            ('天府广场', 'metro_天府广场'),
            ('人民公园', 'metro_人民公园'),
            ('宽窄巷子', 'metro_宽窄巷子'),
        ]

        def _dist(a, b):
            pa = walk_nodes.get(a) or metro_stations[a]
            pb = walk_nodes.get(b) or metro_stations[b]
            return _m.hypot((pb[0]-pa[0])*85000, (pb[1]-pa[1])*111000)

        for name, (lon, lat) in walk_nodes.items():
            self.graph.add_node(name, lon=lon, lat=lat)
        for name, (lon, lat) in metro_stations.items():
            self.graph.add_node(name, lon=lon, lat=lat)

        for idx, (a, b) in enumerate(walk_edges):
            d = _dist(a, b)
            self.graph.add_edge(a, b, length_m=d, weight=d / 1.2,
                                mode='walk', edge_id=f'walk_test_{idx}')

        for idx, (a, b) in enumerate(metro_edges):
            d = _dist(a, b)
            self.graph.add_edge(a, b, length_m=d, weight=d / 22.22 + 300,
                                mode='metro', edge_id=f'metro_test_{idx}')

        # 换乘边：距离几乎为 0，代价 = TRANSFER_TIME_SEC
        for idx, (walk_n, metro_n) in enumerate(transfer_edges):
            self.graph.add_edge(walk_n, metro_n, length_m=5,
                                weight=300,
                                mode='transfer', edge_id=f'transfer_test_{idx}')

        log.info("   测试小图构建完成")

    # ---------- 坐标匹配：找最近节点 ----------
    def nearest_node(self, lon, lat):
        """给定经纬度，返回图中最近节点的 node_id（优先非 metro_ 前缀的步行节点）"""
        import math as _m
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
        # 优先步行节点；如果最近步行节点 > 50m，再考虑 metro 节点
        if best is not None and best_d <= 50:
            return best
        return best or best_metro

    def _build_node_coords(self):
        for nid, attrs in self.graph.nodes(data=True):
            self.node_coords[nid] = (attrs.get('lon', 0), attrs.get('lat', 0))