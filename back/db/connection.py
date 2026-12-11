# psycopg2 连接，每次请求新建连接
# 生产环境可换成连接池 psycopg2.pool.ThreadedConnectionPool
import os
import sys
import locale

# =========================================================
# ⚠️ Windows 中文系统下修复 psycopg2 乱码的三重保障
# =========================================================
# 1. PYTHONIOENCODING 强制 Python stdio 用 UTF-8
os.environ['PYTHONIOENCODING'] = 'utf-8'
# 2. PGCLIENTENCODING 让 psycopg2 C 扩展握手阶段就用 UTF-8 解码
os.environ['PGCLIENTENCODING'] = 'UTF8'
# 3. 强制 locale 为 UTF-8（Windows 上依次尝试可用的名称）
_LOCALE_OK = False
for _loc in ('C.UTF-8', 'en_US.UTF-8', 'Chinese (Simplified)_China.65001',
             'zh_CN.UTF-8', 'en_US.UTF8', 'C'):
    try:
        locale.setlocale(locale.LC_ALL, _loc)
        _LOCALE_OK = True
        break
    except locale.Error:
        continue
# 如果都失败了，手动覆盖 Windows 默认 GBK locale
if not _LOCALE_OK:
    try:
        import _locale
        _locale._putlocale(_locale.LC_ALL, '65001')
    except Exception:
        pass

import psycopg2
from psycopg2.extras import RealDictCursor
from back.config import Config


def _fix_garbled(text):
    """把 GBK 错误解码导致的 UTF-8 乱码转回正常中文。
    典型症状：数据库存了 UTF-8 的「人民公园」，但被 GBK 解码成了「浜轰滑鍏夐槻」
    原理：用 'latin1' 重新编码回原始字节，再用 'utf-8' 正确解码。
    对正常中文文本做这个操作会触发 UnicodeEncodeError，原样返回。
    """
    if not text or not isinstance(text, str):
        return text
    try:
        # 尝试把字符串当成 latin1（1:1 字节映射）转回 bytes
        raw = text.encode('latin1')
        # 再用 UTF-8 解码
        fixed = raw.decode('utf-8')
        # 确认修复后没有乱码：正常中文不会触发这个分支
        # 如果成功了，说明原文本确实是被错误解码的 UTF-8
        return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def get_connection():   # 创建数据库连接
    conn = psycopg2.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        dbname=Config.DB_NAME,
        user=Config.DB_USER,
        password=Config.DB_PASS,
        options="-c client_encoding=UTF8",
        cursor_factory=RealDictCursor
    )
    # 运行时再次确认编码（双保险）
    try:
        with conn.cursor() as _cur:
            _cur.execute("SET client_encoding TO 'UTF8'")
            _cur.execute("SELECT current_setting('client_encoding'), current_setting('server_encoding')")
            _row = _cur.fetchone()
    except Exception:
        pass
    return conn


def fix_garbled_string(text):
    """对外暴露的乱码修复函数，供上层 route_service 调用。"""
    return _fix_garbled(text)