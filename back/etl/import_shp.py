"""

SHP → PostGIS ETL 脚本

======================



输入: E:/GCSJ3/data/ 下 4 个 SHP (chengdu_walk_road / subway_station / subway_line / scenic_points)

输出: PostGIS 四表 (walk_edge / metro_station / metro_line / poi)



预处理:

  1. 坐标系统一转 WGS-84（SHP 已是 WGS-84，跳过但做断言）

  2. 步行路网: highway 类型筛选 + 短碎边剔除 + 端点 node_from/node_to 拓扑生成

  3. 地铁站点: ref 字段解析 line_ids

  4. 景点 POI: 中文列重命名 + stay_min / flow_index / image_url 模拟补全



运行前提:

  pip install geopandas shapely pyproj psycopg2

  PostgreSQL + PostGIS 已启动，数据库已建

  python sql/create_tables.sql



运行:

  cd E:/GCSJ3

  python -m back.etl.import_shp

    cd E:/GCSJ3

.venv/Scripts/python.exe -m back.etl.import_shp

"""



import os

import sys

import math

import random

import hashlib

import logging

from collections import defaultdict



import geopandas as gpd

from shapely import wkt

from shapely.geometry import LineString, Point



sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))



log = logging.getLogger("etl")

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")



DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")

DATA_DIR = os.path.normpath(DATA_DIR)



WALK_ROAD = os.path.join(DATA_DIR, "chengdu_walk_road.shp")

SUB_STATION = os.path.join(DATA_DIR, "chengdu_subway_station.shp")

SUB_LINE = os.path.join(DATA_DIR, "chengdu_subway_line.shp")

SCENIC = os.path.join(DATA_DIR, "chengdu_scenic_points.shp")



ALLOWED_HIGHWAY = {

    "footway", "pedestrian", "steps", "path",

    "primary", "primary_link",

    "secondary", "secondary_link",

    "tertiary", "tertiary_link",

    "residential", "unclassified", "living_street",

    "road", "service", "track",

}

MIN_EDGE_LENGTH_M = 15





def _node_id(lon, lat):

    raw = f"{round(lon, 5):.5f}_{round(lat, 5):.5f}"

    return "n_" + hashlib.md5(raw.encode()).hexdigest()[:10]





def _haversine(lon1, lat1, lon2, lat2):

    R = 6371000

    p1, p2 = math.radians(lat1), math.radians(lat2)

    dp = math.radians(lat2 - lat1)

    dl = math.radians(lon2 - lon1)

    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2

    return R * 2 * math.asin(math.sqrt(a))





# ============================================================

# 1. 步行路网

# ============================================================

def _safe_read_shp(path):

    """pyogrio read shp+dbf, encoding auto fallback"""

    for enc in ('utf-8', 'gbk', 'gb18030', 'latin-1'):

        try:

            return gpd.read_file(path, encoding=enc)

        except (UnicodeDecodeError, ValueError):

            continue

    raise RuntimeError(f'{path} cannot be read with any encoding')


def load_walk_road():

    log.info("=== 1. 读取步行路网 ===")

    gdf = _safe_read_shp(WALK_ROAD)

    log.info(f"  原始行数: {len(gdf)}")

    assert str(gdf.crs).startswith("EPSG:4326"), f"CRS 必须是 WGS-84，实际是 {gdf.crs}"



    log.info(f"  highway 类型分布:")

    for hw, cnt in gdf["highway"].value_counts().head(20).items():

        log.info(f"    {hw:20s}  {cnt}")



    gdf = gdf[gdf["highway"].isin(ALLOWED_HIGHWAY)].copy()

    log.info(f"  筛选后 (保留步行可达类型): {len(gdf)}")



    gdf["length_m"] = gdf.geometry.apply(

        lambda g: sum(_haversine(g.coords[i][0], g.coords[i][1],

                                  g.coords[i + 1][0], g.coords[i + 1][1])

                       for i in range(len(g.coords) - 1))

        if g and not g.is_empty else 0

    )



    before = len(gdf)

    gdf = gdf[gdf["length_m"] >= MIN_EDGE_LENGTH_M].copy()

    log.info(f"  短碎边剔除 (<{MIN_EDGE_LENGTH_M}m): {before} → {len(gdf)} (删掉 {before - len(gdf)})")



    log.info("  生成 node_from / node_to 拓扑...")

    node_coords = {}

    records = []

    for idx, row in gdf.iterrows():

        geom = row.geometry

        if geom is None or geom.is_empty:

            continue

        coords = list(geom.coords)

        if len(coords) < 2:

            continue

        (x1, y1), (x2, y2) = coords[0], coords[-1]

        n1 = _node_id(x1, y1)

        n2 = _node_id(x2, y2)

        node_coords.setdefault(n1, (x1, y1))

        node_coords.setdefault(n2, (x2, y2))

        name_val = row.get("name")

        road_name = str(name_val).strip() if name_val and not str(name_val).lower() == "nan" else None

        records.append({

            "osm_id": int(row["osm_id"]) if row.get("osm_id") else None,

            "road_name": road_name,

            "road_type": row.get("highway"),

            "node_from": n1,

            "node_to": n2,

            "length_m": round(row["length_m"], 2),

            "blocked": False,

            "geom_wkt": geom.wkt,

        })



    log.info(f"  最终边数: {len(records)}, 唯一节点数: {len(node_coords)}")

    return records, node_coords





# ============================================================

# 2. 地铁站点

# ============================================================

def load_subway_station():

    log.info("=== 2. 读取地铁站点 ===")

    gdf = _safe_read_shp(SUB_STATION)

    log.info(f"  原始行数: {len(gdf)}")

    assert str(gdf.crs).startswith("EPSG:4326"), f"CRS 必须是 WGS-84，实际是 {gdf.crs}"



    records = []

    for idx, row in gdf.iterrows():

        geom = row.geometry

        if geom is None or geom.is_empty:

            continue

        name = str(row.get("name", "")).strip()

        ref = str(row.get("ref", "") or "").strip()

        line_ids = []

        if ref:

            for part in ref.replace(",", "/").replace(";", "/").split("/"):

                part = part.strip()

                if part:

                    try:

                        line_ids.append(int(part))

                    except ValueError:

                        line_ids.append(hash(part) % 100 + 1)

        transfer_min = 5 if len(line_ids) >= 2 else 3

        transfer = len(line_ids) >= 2

        records.append({

            "name": name,

            "line_ids": line_ids,

            "transfer_min": transfer_min,

            "transfer": transfer,

            "geom_wkt": Point(geom.x, geom.y).wkt,

        })



    log.info(f"  地铁站点: {len(records)} (换乘站: {sum(1 for r in records if r['transfer'])})")

    return records





# ============================================================

# 3. 地铁线路

# ============================================================

def load_subway_line():

    log.info("=== 3. 读取地铁线路 ===")

    gdf = _safe_read_shp(SUB_LINE)

    log.info(f"  原始行数: {len(gdf)}")

    assert str(gdf.crs).startswith("EPSG:4326"), f"CRS 必须是 WGS-84，实际是 {gdf.crs}"



    merged = defaultdict(list)

    for idx, row in gdf.iterrows():

        geom = row.geometry

        if geom is None or geom.is_empty:

            continue

        key = row.get("osm_id") or idx

        merged[key].append(geom)



    records = []

    for key, geoms in merged.items():

        if len(geoms) == 1:

            line = geoms[0]

        else:

            all_coords = []

            for g in geoms:

                all_coords.extend(list(g.coords))

            line = LineString(all_coords)

        records.append({

            "name": None,

            "color": None,

            "geom_wkt": line.wkt,

        })



    log.info(f"  合并后地铁线路: {len(records)}")

    return records





# ============================================================

# 4. 景点 POI

# ============================================================

def load_scenic():

    log.info("=== 4. 读取景点 POI ===")

    gdf = _safe_read_shp(SCENIC)

    log.info(f"  原始行数: {len(gdf)}")

    assert str(gdf.crs).startswith("EPSG:4326"), f"CRS 必须是 WGS-84，实际是 {gdf.crs}"



    log.info(f"  类型分布:")

    for t, cnt in gdf["类型"].value_counts().head(15).items():

        log.info(f"    {str(t):20s}  {cnt}")



    stay_rules = [

        ("历史遗迹", 120), ("历史古迹", 120), ("博物馆", 120),

        ("公园", 90), ("园林", 90), ("动物园", 90),

        ("景点/周边游", 60), ("自然风光", 60),

        ("古镇", 180), ("古村", 180),

        ("寺庙", 90), ("道观", 90),

    ]



    records = []

    for idx, row in gdf.iterrows():

        geom = row.geometry

        if geom is None or geom.is_empty:

            continue

        name = str(row.get("名称", "")).strip()

        if not name or name == "nan":

            continue

        cat = str(row.get("类型", "")).strip()

        addr = str(row.get("地址", "")).strip()

        stay_min = 60

        for kw, sm in stay_rules:

            if kw in cat:

                stay_min = sm

                break

        flow_index = round(random.uniform(3.0, 9.0), 1)

        records.append({

            "name": name,

            "category": cat,

            "intro": addr if addr and addr != "nan" else f"{name}，位于成都市，是当地知名旅游景点。",

            "image_url": None,

            "stay_min": stay_min,

            "flow_index": flow_index,

            "source": "chengdu_scenic_points",

            "geom_wkt": Point(geom.x, geom.y).wkt,

        })



    log.info(f"  景点 POI: {len(records)} (类型 {len(set(r['category'] for r in records))} 种)")

    return records





# ============================================================

# 入库

# ============================================================

def insert_to_db(walk_edges, node_coords, stations, lines, pois, dry_run=False):

    if dry_run:

        log.info("  [DRY-RUN] 跳过数据库写入")

        return



    from back.db.connection import get_connection



    conn = get_connection()

    try:

        cur = conn.cursor()



        # ---------- 先清空旧数据（覆盖式更新）----------

        log.info("  清空旧数据 ...")

        cur.execute("TRUNCATE TABLE poi, metro_station, metro_line, walk_edge CASCADE")

        # 重置 SERIAL 自增计数器

        cur.execute("SELECT setval(pg_get_serial_sequence('poi',         'gid'),  1, false)")

        cur.execute("SELECT setval(pg_get_serial_sequence('metro_station','gid'),  1, false)")

        cur.execute("SELECT setval(pg_get_serial_sequence('metro_line',   'gid'),  1, false)")

        cur.execute("SELECT setval(pg_get_serial_sequence('walk_edge',    'gid'),  1, false)")

        log.info("    ✅ 四表已清空")



        # walk_edge

        log.info("  写入 walk_edge ...")

        for rec in walk_edges:

            cur.execute("""

                INSERT INTO walk_edge (osm_id, road_name, road_type,

                                       node_from, node_to, length_m, blocked, geom)

                VALUES (%s, %s, %s, %s, %s, %s, %s, ST_GeomFromText(%s, 4326))

            """, (rec["osm_id"], rec["road_name"], rec["road_type"],

                  rec["node_from"], rec["node_to"], rec["length_m"],

                  rec["blocked"], rec["geom_wkt"]))

        log.info(f"    插入 {len(walk_edges)} 条")



        # metro_station

        log.info("  写入 metro_station ...")

        for rec in stations:

            cur.execute("""

                INSERT INTO metro_station (name, line_ids, transfer_min, transfer, geom)

                VALUES (%s, %s::integer[], %s, %s, ST_GeomFromText(%s, 4326))

            """, (rec["name"], rec["line_ids"], rec["transfer_min"],

                  rec["transfer"], rec["geom_wkt"]))

        log.info(f"    插入 {len(stations)} 条")



        # metro_line

        log.info("  写入 metro_line ...")

        for rec in lines:

            cur.execute("""

                INSERT INTO metro_line (name, color, geom)

                VALUES (%s, %s, ST_GeomFromText(%s, 4326))

            """, (rec["name"], rec["color"], rec["geom_wkt"]))

        log.info(f"    插入 {len(lines)} 条")



        # poi

        log.info("  写入 poi ...")

        for rec in pois:

            cur.execute("""

                INSERT INTO poi (name, category, intro, image_url,

                                 stay_min, flow_index, source, geom)

                VALUES (%s, %s, %s, %s, %s, %s, %s, ST_GeomFromText(%s, 4326))

            """, (rec["name"], rec["category"], rec["intro"], rec["image_url"],

                  rec["stay_min"], rec["flow_index"], rec["source"], rec["geom_wkt"]))

        log.info(f"    插入 {len(pois)} 条")



        conn.commit()

        log.info("  ✅ 入库完成")

    except Exception as e:

        conn.rollback()

        log.error(f"  ❌ 入库失败: {e}")

        raise

    finally:

        conn.close()





# ============================================================

# main

# ============================================================

def main(dry_run=False):

    log.info("=" * 60)

    log.info("ETL 开始")

    log.info(f"数据目录: {DATA_DIR}")

    log.info("=" * 60)



    walk_edges, node_coords = load_walk_road()

    stations = load_subway_station()

    lines = load_subway_line()

    pois = load_scenic()



    log.info("\n" + "=" * 60)

    log.info("汇总")

    log.info(f"  walk_edge:     {len(walk_edges):>7d} 边")

    log.info(f"  walk 节点:     {len(node_coords):>7d} 点")

    log.info(f"  metro_station: {len(stations):>7d} 站")

    log.info(f"  metro_line:    {len(lines):>7d} 线")

    log.info(f"  poi:           {len(pois):>7d} 景点")

    log.info("=" * 60 + "\n")



    insert_to_db(walk_edges, node_coords, stations, lines, pois, dry_run=dry_run)





if __name__ == "__main__":

    dry = "--dry" in sys.argv

    main(dry_run=dry)