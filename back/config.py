# 全局配置：数据库连接、端口
# 全局配置：数据库连接、端口（个人本地环境）
class Config:
    # Flask
    PORT = 5000
    DEBUG = True

    # ---------- PostGIS 连接 ----------
    DB_HOST = "localhost"
    DB_PORT = 5432
    DB_NAME = "chengdu_gis"
    DB_USER = "postgres"
    DB_PASS = "654321"

    # ---------- 路径规划参数 ----------
    WALK_SPEED_MS = 1.2
    METRO_SPEED_MS = 22.22
    TRANSFER_TIME_SEC = 300