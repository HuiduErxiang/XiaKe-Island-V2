"""Import the original taxonomy and check that each association resolves."""
from cang import connect
from pathlib import Path

src = Path('/root/huidu/ai-awesome-material-platform/backend/database.sqlite')
with connect() as db:
    db.execute('ATTACH DATABASE ? AS legacy', (src.as_uri()+'?mode=ro',))
    db.execute('BEGIN IMMEDIATE')
    for table in ('categories','tags','material_tags','path_tag_mapping'):
        db.execute(f'CREATE TABLE {table} AS SELECT * FROM legacy.{table}')
        print(table, db.execute(f'SELECT count(*) FROM main.{table}').fetchone()[0])
    db.execute('CREATE UNIQUE INDEX category_id ON categories(id)')
    db.execute('CREATE UNIQUE INDEX tag_id ON tags(id)')
    db.execute('CREATE UNIQUE INDEX asset_tag ON material_tags(material_id,tag_id)')
    print('unresolved',db.execute("""SELECT count(*) FROM material_tags m
        LEFT JOIN assets a ON m.material_id=a.id LEFT JOIN tags t ON m.tag_id=t.id
        WHERE a.id IS NULL OR t.id IS NULL""").fetchone()[0])
    db.execute("""CREATE VIEW asset_tags AS SELECT a.id asset_id,t.id tag_id,t.name
        FROM assets a JOIN material_tags m ON a.id=m.material_id JOIN tags t ON t.id=m.tag_id""")
