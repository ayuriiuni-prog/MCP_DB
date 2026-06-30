import sqlite3

conn = sqlite3.connect("data/metadata.db")
print(
    "pg_site indexed rels:",
    conn.execute(
        """
        SELECT COUNT(*) FROM table_relationship tr
        JOIN db_object src ON src.id = tr.source_object_id
        JOIN source_server ss ON ss.id = src.server_id
        WHERE ss.name = 'pg_site'
        """
    ).fetchone()[0],
)
wh = conn.execute(
    "SELECT COUNT(*) FROM table_relationship WHERE left_qualified LIKE 'site.warehouse.%'"
).fetchone()[0]
print(f"warehouse rels: {wh}")
rows = conn.execute(
    """
    SELECT tr.left_qualified, tr.right_qualified, tr.join_type,
           src.schema_name || '.' || src.object_name AS source
    FROM table_relationship tr
    JOIN db_object src ON src.id = tr.source_object_id
    JOIN source_server ss ON ss.id = src.server_id
    WHERE ss.name = 'pg_site' AND tr.left_qualified LIKE 'site.warehouse.%'
    LIMIT 10
    """
).fetchall()
for r in rows:
    print(r)
