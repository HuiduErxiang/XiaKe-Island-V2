"""Run from a private directory containing files.json and profile.jsonl."""
import sqlite3,json,collections,logging,re,hashlib,signal
from pypdf import PdfReader
logging.disable(logging.CRITICAL)
def timeout(*args):
    raise TimeoutError()
signal.signal(signal.SIGALRM,timeout)
db=sqlite3.connect('pilot.sqlite')
db.executescript("""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS documents(
 sha TEXT PRIMARY KEY, path TEXT NOT NULL, bytes INTEGER, pages INTEGER,
 language_hint TEXT, category_hint TEXT, status TEXT DEFAULT 'inventory');
CREATE TABLE IF NOT EXISTS sources(
 cang_id TEXT PRIMARY KEY, title TEXT, sha TEXT REFERENCES documents);
CREATE TABLE IF NOT EXISTS chunks(
 id INTEGER PRIMARY KEY, sha TEXT REFERENCES documents, page INTEGER,
 part INTEGER, body TEXT, UNIQUE(sha,page,part));
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(body, tokenize='trigram');
""")
files=json.load(open('files.json'))
profile={i:(n,l,k) for i,n,l,k in map(json.loads,open('profile.jsonl'))}
assert len(profile)==len(set(r[3] for r in files))
groups=collections.defaultdict(list)
with db:
    for i,title,path,h,size in files:
        if i in profile:
            n,l,k=profile[i]
            db.execute('INSERT OR IGNORE INTO documents(sha,path,bytes,pages,language_hint,category_hint) VALUES(?,?,?,?,?,?)',(h,path,size,n,l,k))
            if n: groups[l,k].append((n,h,path))
        db.execute('INSERT OR IGNORE INTO sources VALUES(?,?,?)',(i,title,h))
for g in groups.values():
    g.sort(key=lambda r:abs(r[0]-12))
sample=[g[j] for j in range(15) for g in groups.values() if j<len(g)][:15]
for n,h,path in sample:
    if db.execute('select status from documents where sha=?',(h,)).fetchone()[0]=='indexed':continue
    signal.alarm(30)
    try:
        with open(path,'rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==h
        pdf=PdfReader(path)
        usable=0
        with db:
            for page,obj in enumerate(pdf.pages,1):
                body=re.sub(r'\s+',' ',obj.extract_text()).strip()
                if len(body)<40:continue
                usable+=1
                for idx,start in enumerate(range(0,len(body),700)):
                    chunk=body[start:start+800]
                    key=db.execute('INSERT INTO chunks(sha,page,part,body) VALUES(?,?,?,?)',(h,page,idx,chunk)).lastrowid
                    db.execute('INSERT INTO search(rowid,body) VALUES(?,?)',(key,chunk))
                    if start+800>=len(body):break
            db.execute('UPDATE documents SET status=? WHERE sha=?',('indexed' if usable else 'needs_ocr',h))
    except Exception as e:
        with db:db.execute("UPDATE documents SET status='failed' WHERE sha=?",(h,))
        print(type(e).__name__)
    finally:signal.alarm(0)
print(db.execute('select status,count(*),sum(pages) from documents group by status').fetchall())
print(db.execute('select count(*),sum(length(body)) from chunks').fetchone())
for term in ['患者的','治疗方案','研究','cancer','patients']:
    if len(term)<3:continue
    print(term,db.execute('select count(distinct sha) from search join chunks on chunks.id=search.rowid where search match ?', (term,)).fetchone())
print(db.execute('pragma integrity_check').fetchone(),db.execute('pragma foreign_key_check').fetchall())
