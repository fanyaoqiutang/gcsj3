import os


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
    DB_PASS = "1234"  # 本地联调适配（黄依冉本机），待与王茜确认是否改为读环境变量

    # ---------- 路径规划参数 ----------
    WALK_SPEED_MS = 1.2
    METRO_SPEED_MS = 22.22
    TRANSFER_TIME_SEC = 300

    # ---------- ARK LLM 中转（实验解读用）----------
    # 🔴 密钥仅保存在后端，前端绝不直接调 ARK API
    ARK_URL = 'https://ark.cn-beijing.volces.com/api/v3/chat/completions'
    ARK_API_KEY = os.getenv("ARK_API_KEY", "")
    ARK_MODEL = 'doubao-seed-2-1-turbo-260628'