"""Build a separate, resumable index in the current private directory."""
import hashlib, json, re, sqlite3
import pymupdf as pdf

pdf.TOOLS.mupdf_display_errors(False)
pdf.TOOLS.mupdf_display_warnings(False)
db = sqlite3.connect('library.sqlite')
db.executescript("""
PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS documents(
 sha TEXT PRIMARY KEY,path TEXT, pages INTEGER,status TEXT, problem TEXT);
CREATE TABLE IF NOT EXISTS sources(
 cang_id TEXT PRIMARY KEY,title TEXT,sha TEXT REFERENCES documents);
CREATE TABLE IF NOT EXISTS page_stats(
 sha TEXT REFERENCES documents,page INTEGER,chars INTEGER,PRIMARY KEY(sha,page));
CREATE TABLE IF NOT EXISTS chunks(
 id INTEGER PRIMARY KEY,sha TEXT,page INTEGER,part INTEGER,body TEXT,
 FOREIGN KEY(sha,page) REFERENCES page_stats,UNIQUE(sha,page,part));
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(body,tokenize='trigram');
""")
for i,(ident,title,path,h,size) in enumerate(json.load(open('files.json')),1):
    with db:
        db.execute("insert or ignore into documents values(?,?,0,'pending',null)",(h,path))
        db.execute("insert or ignore into sources values(?,?,?)",(ident,title,h))
    if db.execute('select status from documents where sha=?',(h,)).fetchone()[0]!='pending':
        continue
    try:
        with open(path,'rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=h:
                raise ValueError('File changed')
        with pdf.open(path) as doc, db:
            if doc.needs_pass or not doc.page_count:
                raise ValueError('Unreadable')
            usable=0
            for page in doc:
                n=page.number+1
                text=re.sub(r'\s+',' ',page.get_text()).strip()
                db.execute('insert into page_stats values(?,?,?)',(h,n,len(text)))
                if len(text)<40: continue
                usable+=1
                for pos in range(0,len(text),700):
                    chunk=text[pos:pos+800]
                    row=db.execute('insert into chunks(sha,page,part,body) values(?,?,?,?)',(h,n,pos//700,chunk))
                    db.execute('insert into search(rowid,body) values(?,?)',(row.lastrowid,chunk))
                    if pos+800>=len(text): break
            db.execute('update documents set pages=?,status=?,problem=? where sha=?',
                       (len(doc),'indexed' if usable else 'needs_ocr','repaired' if doc.is_repaired else None,h))
    except Exception as exc:
        with db:
            db.execute("update documents set status='failed',problem=? where sha=?",(type(exc).__name__,h))
    if i%25==0: print(i,flush=True)
print(db.execute('select status,count(*),sum(pages) from documents group by status').fetchall())
print(db.execute('select count(*),sum(length(body)) from chunks').fetchone())
