"""Build a separate, complete candidate, then switch the private current link."""
from pathlib import Path
import sqlite3,os,subprocess,sys
root=Path.cwd()
out=root/'with-ocr'
out.mkdir(exist_ok=True)
src=sqlite3.connect('file:library.sqlite?mode=ro',uri=True)
db=sqlite3.connect(out/'library.sqlite')
src.backup(db)
db.execute('attach database ? as ocr',(str(root/'ocr.sqlite'),))
db.execute('pragma foreign_keys=on')
with db:
    for h,n in db.execute("select sha,pages from documents where status='needs_ocr'").fetchall():
        pages=db.execute('select page,body,confidence,error from ocr.scans where sha=? order by page',(h,)).fetchall()
        if len(pages)!=n: raise RuntimeError('Incomplete OCR')
        used=0
        for page,body,score,error in pages:
            if error or len(body)<40 or score<0.75:continue
            used+=1
            for pos in range(0,len(body),700):
                chunk=body[pos:pos+800]
                row=db.execute('insert into chunks(sha,page,part,body) values(?,?,?,?)',(h,page,pos//700,chunk))
                db.execute('insert into search(rowid,body) values(?,?)',(row.lastrowid,chunk))
                if pos+800>=len(body):break
        if used: db.execute("update documents set status='ocr_pending_review' where sha=?",(h,))
db.close()
if not (out/'files.json').exists(): (out/'files.json').symlink_to(root/'files.json')
subprocess.run([sys.executable,str(root/'retrieve.py'),'--build'],cwd=out,check=True)
db=sqlite3.connect(out/'library.sqlite')
assert db.execute('pragma integrity_check').fetchone()==('ok',)
assert not db.execute('pragma foreign_key_check').fetchall()
assert db.execute('select count(*) from metadata').fetchone()==db.execute('select count(distinct sha) from chunks').fetchone()
assert db.execute('select count(*) from search').fetchone()==db.execute('select count(*) from chunks').fetchone()
subprocess.run([sys.executable,str(root/'retrieve.py'),'胃癌治疗'],cwd=out,stdout=subprocess.DEVNULL,check=True)
(root/'next-index').symlink_to(out)
os.replace(root/'next-index',root/'current')
print(db.execute('select status,count(*) from documents group by status').fetchall())
