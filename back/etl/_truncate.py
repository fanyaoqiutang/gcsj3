from back.db.connection import get_connection
conn = get_connection()
cur = conn.cursor()
for t in ["walk_edge", "metro_station", "metro_line", "poi"]:
    cur.execute(f"TRUNCATE {t} CASCADE")
    print(f"truncated {t}")
conn.commit()
conn.close()
print("done")
