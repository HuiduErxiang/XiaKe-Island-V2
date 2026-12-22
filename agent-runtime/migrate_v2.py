import json,sqlite3,sys,os,shutil
from pathlib import Path
from cang import DB
from retrieve import tokens
import joblib

base=Path('/root/jarvis-pilot')
legacy=Path('/root/huidu/ai-awesome-material-platform/backend/database.sqlite')
old=Path('/var/lib/jarvis-agents/queue.db')
def reader(path):
    return sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
def vectors(c,folder):
    tf,model,v,ids=joblib.load(folder/'vectors.joblib')
    assert len(ids)==c.execute('select count(*) from chunks').fetchone()[0]
    c.execute('CREATE TABLE IF NOT EXISTS embeddings(chunk_id INTEGER PRIMARY KEY REFERENCES chunks, vector BLOB NOT NULL CHECK(length(vector)=512))')
    c.execute('delete from embeddings')
    c.executemany('insert into embeddings values(?,?)',((int(i),row.astype('<f4').tobytes()) for i,row in zip(ids,v)))
    joblib.dump((tf,model),folder/'lsa-v2.joblib')
    c.execute("insert or replace into settings values('model',?)",(str(folder/'lsa-v2.joblib'),))

def prepare():
    assert not DB.exists()
    folder=(base/'current').resolve()
    c=sqlite3.connect(DB)
    reader(folder/'library.sqlite').backup(c)
    c.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
    INSERT INTO settings VALUES('name','藏经阁v2');
    CREATE TABLE assets(id TEXT PRIMARY KEY, job_id TEXT UNIQUE, title TEXT, text TEXT, analysis TEXT, created REAL,
        scope TEXT NOT NULL CHECK(scope IN ('public','private')), sha TEXT REFERENCES documents, legacy_json TEXT);
    CREATE VIEW public_assets AS SELECT id,job_id,title,text,analysis,created FROM assets WHERE scope='public';
    CREATE INDEX visibility ON assets(scope,created);
    """)
    src=reader(legacy)
    src.row_factory=sqlite3.Row
    with c:
        for row in src.execute('select * from cang_materials'):
            h=c.execute('select sha from sources where cang_id=?',(row['id'],)).fetchone()[0]
            c.execute("insert into assets(id,title,sha,scope,legacy_json) values(?,?,?,'private',?)",
                      (row['id'],row['name'],h,json.dumps(dict(row),ensure_ascii=False)))
        assert c.execute('select count(*) from assets').fetchone()==(309,)
        vectors(c,folder)
        c.execute('create view asset_knowledge as select a.id asset_id,m.data from assets a join metadata m using(sha)')
        c.execute('create view asset_chunks as select a.id asset_id,c.* from assets a join chunks c using(sha)')
        c.execute('create view content_versions as select j.id job_id,j.result draft,a.text final from jobs j left join public_assets a on a.job_id=j.id where j.role="content"')
    check(c)

def cutover():
    backup=base/'queue-pre-v2.sqlite'
    assert not backup.exists()
    reader(old).backup(sqlite3.connect(backup))
    c=sqlite3.connect(DB)
    c.execute('attach database ? as prev',(str(backup),))
    with c:
        c.execute('BEGIN IMMEDIATE')
        assert not c.execute("select 1 from prev.jobs where status='running'").fetchone()
        for table in ['jobs','asset_provenance']:
            c.execute(c.execute('select sql from prev.sqlite_master where name=?',(table,)).fetchone()[0])
            c.execute(f'insert into main.{table} select * from prev.{table}')
        c.execute("insert into assets select *,'public',null,null from prev.assets")
        for oldname,newname in [('jobs','jobs'),('assets','public_assets'),('asset_provenance','asset_provenance')]:
            assert not c.execute(f'select * from prev.{oldname} except select * from main.{newname}').fetchone()
        c.execute("create view asset_relations as select p.asset_id,j.value parent_id from asset_provenance p,json_each(p.parent_ids) j")
        c.execute('pragma user_version=2')
    print(c.execute('select scope,count(*) from assets group by scope').fetchall(),c.execute('select count(*) from jobs').fetchone())
    c.close()
    shutil.chown(DB,user='jarvis-store',group='jarvis-store')
    DB.chmod(0o600)

def check(c):
    assert c.execute('pragma integrity_check').fetchone()==('ok',)
    assert not c.execute('pragma foreign_key_check').fetchall()
    print(c.execute('select count(*) from embeddings').fetchone())

def sync():
    folder=(base/'current').resolve()
    if folder==base: return
    c=sqlite3.connect(DB,timeout=60)
    if c.execute("select value from settings where key='model'").fetchone()[0]==str(folder/'lsa-v2.joblib'):return
    c.execute("pragma foreign_keys=on")
    c.execute("attach database ? as stage",(str(folder/'library.sqlite'),))
    with c:
        c.execute('BEGIN IMMEDIATE')
        assert not c.execute('select * from main.chunks except select * from stage.chunks').fetchone()
        c.execute('insert into main.chunks select * from stage.chunks where id not in (select id from main.chunks)')
        c.execute('insert into main.search(rowid,body) select id,body from main.chunks where id not in (select chunk_id from embeddings)')
        c.execute('update main.documents set status=(select status from stage.documents d where d.sha=main.documents.sha)')
        c.execute('insert or replace into main.metadata select * from stage.metadata')
        vectors(c,folder)
        check(c)
    c.close()

if __name__=='__main__':
    os.umask(0o077)
    {'prepare':prepare,'cutover':cutover,'sync':sync}[sys.argv[1]]()
