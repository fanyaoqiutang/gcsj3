# psycopg2 连接，每次请求新建连接
# 生产环境可换成连接池 psycopg2.pool.ThreadedConnectionPool
import os
import locale

# ⚠️ 必须在 import psycopg2 之前设置！
# psycopg2 C 扩展握手时会用系统 locale 解码服务器发来的消息。
# Windows 中文系统默认 locale 是 GBK，但我们数据库是 UTF8，
# 握手阶段服务器还没收到 client_encoding 参数，直接用服务器编码发消息，
# 此时 psycopg2 用 GBK 去解 UTF8 的 parameter status 包 → UnicodeDecodeError。
# 这里强制把 C 层 locale 设成 UTF-8，让 psycopg2 从握手第一包就正确解码。
os.environ['PGCLIENTENCODING'] = 'UTF8'
for _loc in ('C.UTF-8', 'en_US.UTF-8', 'Chinese (Simplified)_China.65001'):
    try:
        locale.setlocale(locale.LC_ALL, _loc)
        break
    except locale.Error:
        continue

import psycopg2
from psycopg2.extras import RealDictCursor      # 用于返回字典格式的查询结果
from back.config import Config

def get_connection():   # 创建数据库连接
    return psycopg2.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        dbname=Config.DB_NAME,
        user=Config.DB_USER,
        password=Config.DB_PASS,
        options="-c client_encoding=UTF8",
        cursor_factory=RealDictCursor
    )